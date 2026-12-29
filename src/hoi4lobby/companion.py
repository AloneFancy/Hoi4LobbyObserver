"""Relay the locally signed-in Steam user's visible HOI4 friend presence."""

from __future__ import annotations

import argparse
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)

try:
    from .steam_client import SteamClient, SteamworksError
except ImportError:
    from steam_client import SteamClient, SteamworksError


DEFAULT_INTERVAL_SECONDS = 30
MAX_SERVER_RESPONSE_BYTES = 16 * 1024


class CompanionRequestError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Share visible Steam presence with your web session or opt in to a Steam relay estimate."
    )
    parser.add_argument("--server", help="Hosted monitor origin, for example https://lobbies.example.com")
    parser.add_argument("--pair-code", help="One-time code shown by the signed-in web session")
    parser.add_argument(
        "--share-relay-estimate",
        action="store_true",
        help="Temporarily share your Steam relay location with Steam friends for this lobby.",
    )
    parser.add_argument(
        "--lobby-id",
        help="Lobby ID to associate with --share-relay-estimate.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_INTERVAL_SECONDS,
        help=f"Seconds between updates (default: {DEFAULT_INTERVAL_SECONDS}).",
    )
    return parser.parse_args(argv)


def _run_relay_location_sharing(args: argparse.Namespace) -> int:
    lobby_id = str(args.lobby_id or "")
    if (
        not lobby_id
        or len(lobby_id) > 20
        or not lobby_id.isascii()
        or not lobby_id.isdecimal()
        or not 0 < int(lobby_id) <= 0xFFFFFFFFFFFFFFFF
    ):
        print("--lobby-id must be a positive 64-bit decimal lobby ID.", file=sys.stderr)
        return 2
    if not 10 <= args.interval <= 120:
        print("--interval must be between 10 and 120 seconds.", file=sys.stderr)
        return 2

    client: SteamClient | None = None
    initialized = False
    try:
        client = SteamClient()
        client.initialize()
        initialized = True
        print(
            "Sharing a temporary Steam relay location with your Steam friends "
            f"for lobby {lobby_id}. No IP address is shared."
        )
        while True:
            if client.publish_relay_location(int(lobby_id)):
                print("Relay location shared; friends can estimate relay-route RTT.")
            else:
                print("Waiting for Steam to calculate a relay location.")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopping relay-location sharing.")
        return 0
    except (SteamworksError, OSError, ValueError) as error:
        print(f"Relay-location sharing error: {error}", file=sys.stderr)
        return 1
    finally:
        if client is not None:
            if initialized:
                try:
                    client.stop_relay_location_sharing()
                except SteamworksError as error:
                    print(
                        f"Could not deactivate the shared relay location: {error}",
                        file=sys.stderr,
                    )
            client.close()


def _validate_server_url(value: str) -> str:
    parsed = urlsplit(value.rstrip("/"))
    if (
        parsed.scheme not in ("https", "http")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("--server must be an HTTPS origin without a path or query.")
    if parsed.scheme != "https" and parsed.hostname not in (
        "localhost",
        "127.0.0.1",
        "::1",
    ):
        raise ValueError("The companion requires HTTPS except when testing on localhost.")
    return f"{parsed.scheme}://{parsed.netloc}"


def _request_json(
    url: str,
    payload: dict[str, object] | None = None,
    *,
    access_token: str = "",
) -> dict[str, object]:
    headers = {"Accept": "application/json"}
    body = None
    method = "GET"
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    request = Request(url, data=body, headers=headers, method=method)
    opener = build_opener(_NoRedirectHandler())
    try:
        with opener.open(request, timeout=20) as response:
            response_body = response.read(MAX_SERVER_RESPONSE_BYTES + 1)
            if len(response_body) > MAX_SERVER_RESPONSE_BYTES:
                raise CompanionRequestError(502, "The hosted service response was too large.")
            result = json.loads(response_body)
    except HTTPError as error:
        try:
            response_body = error.read(MAX_SERVER_RESPONSE_BYTES).decode(
                "utf-8", errors="replace"
            )
            response = json.loads(response_body)
            message = (
                response.get("error", "The hosted service rejected the request.")
                if isinstance(response, dict)
                else "The hosted service rejected the request."
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            message = "The hosted service rejected the request."
        finally:
            error.close()
        raise CompanionRequestError(error.code, str(message)) from error
    except (OSError, URLError, TimeoutError) as error:
        raise CompanionRequestError(0, f"Could not reach the hosted service: {error}") from error
    except json.JSONDecodeError as error:
        raise CompanionRequestError(502, "The hosted service returned invalid JSON.") from error

    if not isinstance(result, dict):
        raise CompanionRequestError(502, "The hosted service returned an invalid response.")
    return result


def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.share_relay_estimate:
        if args.server or args.pair_code:
            print(
                "--share-relay-estimate cannot be combined with --server or --pair-code.",
                file=sys.stderr,
            )
            return 2
        return _run_relay_location_sharing(args)
    if args.lobby_id:
        print("--lobby-id requires --share-relay-estimate.", file=sys.stderr)
        return 2
    if not args.server:
        print("--server is required for hosted companion mode.", file=sys.stderr)
        return 2
    if not args.pair_code:
        print("--pair-code is required for hosted companion mode.", file=sys.stderr)
        return 2
    try:
        server = _validate_server_url(args.server)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    if not 10 <= args.interval <= 120:
        print("--interval must be between 10 and 120 seconds.", file=sys.stderr)
        return 2
    if not args.pair_code or len(args.pair_code) > 64:
        print("--pair-code must be the one-time code from the website.", file=sys.stderr)
        return 2

    client: SteamClient | None = None
    access_token = ""
    try:
        client = SteamClient()
        client.initialize()
        print("Connected to the signed-in Steam client. Pairing with the web session...")
        while True:
            snapshot = client.get_friend_lobbies()
            if not access_token:
                pairing = _request_json(
                    f"{server}/api/companion/claim",
                    {
                        "pair_code": args.pair_code,
                        "steam_id": str(snapshot["account"]["steam_id"]),
                    },
                )
                access_token = str(pairing.get("access_token", ""))
                if pairing.get("status") != "ok" or not access_token:
                    raise CompanionRequestError(
                        502, "The hosted service did not issue companion authorization."
                    )
                print("Paired with the matching Steam account.")

            response = _request_json(
                f"{server}/api/companion/update",
                snapshot,
                access_token=access_token,
            )
            if response.get("status") != "ok":
                raise CompanionRequestError(502, "The hosted service did not accept the update.")
            print(
                f"Presence updated for {len(snapshot['friends'])} currently visible HOI4 friend(s)."
            )
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopping companion.")
        return 0
    except (SteamworksError, CompanionRequestError, OSError, ValueError) as error:
        print(f"Companion error: {error}", file=sys.stderr)
        return 1
    finally:
        if access_token:
            try:
                _request_json(
                    f"{server}/api/companion/stop",
                    {},
                    access_token=access_token,
                )
            except CompanionRequestError:
                pass
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(run())
