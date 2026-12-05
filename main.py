"""Serve a configured Steam game's lobbies as a refreshable local webpage."""

from __future__ import annotations

import argparse
import sys
import webbrowser

from steam_client import SteamworksError
from web_server import LobbyHTTPServer, LobbyService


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
    service = LobbyService()
    server: LobbyHTTPServer | None = None
    try:
        service.start()
        server = LobbyHTTPServer((args.host, args.port), service)
        url = f"http://{args.host}:{server.server_port}"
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
    except SteamworksError as error:
        print(f"Steamworks error for {service.game_name}: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Server error for {service.game_name}: {error}", file=sys.stderr)
        return 1
    finally:
        if server is not None:
            server.server_close()
        service.close()


if __name__ == "__main__":
    raise SystemExit(main())
