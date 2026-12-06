"""Serve a configured Steam game's lobbies as a refreshable local webpage."""

from __future__ import annotations

import argparse
import sys
import webbrowser

from steam_client import SteamworksError
from web_server import LobbyHTTPServer, LobbyService
from web_auth import HostedAuthError, HostedFriendService


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Serve the configured Steam game's lobby monitor webpage."
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"Host interface to bind (default: {DEFAULT_HOST}).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Port to listen on (default: {DEFAULT_PORT}).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the monitor webpage in the default browser on startup.",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not open a browser automatically when launched as a frozen executable.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else argv
    args = parse_args(raw_argv)
    service: LobbyService | None = None
    server: LobbyHTTPServer | None = None
    try:
        auth_service = HostedFriendService.from_environment()
        service = LobbyService()
        service.start()
        server = LobbyHTTPServer((args.host, args.port), service, auth_service)
        url = f"http://{args.host}:{server.server_port}"
        if auth_service is not None:
            url = f"{auth_service.public_base_url} (Steam web sign-in enabled)"
        print(
            f"{service.game_name} Lobby Monitor running at {url} "
            f"(AppID {service.app_id}; Ctrl+C to stop)."
        )
        should_open = args.open or (
            getattr(sys, "frozen", False) and not args.no_open and len(raw_argv) == 0
        )
        if should_open:
            webbrowser.open(url)
        server.serve_forever()
        return 0
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    except (HostedAuthError, SteamworksError) as error:
        game_name = service.game_name if service is not None else "Configured game"
        print(f"Startup error for {game_name}: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Server error for {service.game_name}: {error}", file=sys.stderr)
        return 1
    finally:
        if server is not None:
            server.server_close()
        if service is not None:
            service.close()


if __name__ == "__main__":
    raise SystemExit(main())
