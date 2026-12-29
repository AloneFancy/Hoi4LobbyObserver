"""Serve a configured Steam game's lobbies as a refreshable local webpage."""

from __future__ import annotations

import argparse
import ctypes
import errno
import os
from pathlib import Path
import subprocess
import sys
import time
import webbrowser

try:
    from .steam_client import SteamworksError
    from .steam_game import SteamGameError, close_supported_games, launch_steam_game
    from .web_server import DEFAULT_GAME_APP_ID, LobbyHTTPServer, LobbyService
    from .web_auth import HostedAuthError, HostedFriendService
except ImportError:
    from steam_client import SteamworksError
    from steam_game import SteamGameError, close_supported_games, launch_steam_game
    from web_server import DEFAULT_GAME_APP_ID, LobbyHTTPServer, LobbyService
    from web_auth import HostedAuthError, HostedFriendService


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


def _wait_for_process_exit(process_id: int) -> None:
    if process_id <= 0 or process_id == os.getpid():
        raise ValueError("A different positive process ID is required.")

    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [
            ctypes.c_uint32,
            ctypes.c_int,
            ctypes.c_uint32,
        ]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int

        process_handle = kernel32.OpenProcess(0x00100000, False, process_id)
        if not process_handle:
            error_code = ctypes.get_last_error()
            if error_code == 87:
                return
            raise ctypes.WinError(error_code)
        try:
            result = kernel32.WaitForSingleObject(process_handle, 0xFFFFFFFF)
            if result == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
            if result != 0:
                raise OSError(f"Unexpected process wait result: {result}.")
        finally:
            kernel32.CloseHandle(process_handle)
        return

    while True:
        try:
            os.kill(process_id, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)


def _restart_application(
    arguments: list[str],
    script_path: Path,
    reopen_existing_page: bool,
    launch_selected_game: bool = False,
) -> None:
    restart_arguments: list[str] = []
    skip_wait_pid = False
    for argument in arguments:
        if skip_wait_pid:
            skip_wait_pid = False
        elif argument == "--wait-for-pid":
            skip_wait_pid = True
        elif argument not in ("--launch-selected-game",) and not argument.startswith(
            "--wait-for-pid="
        ):
            restart_arguments.append(argument)

    if reopen_existing_page:
        restart_arguments = [
            argument
            for argument in restart_arguments
            if argument not in ("--open", "--no-open")
        ]
        restart_arguments.append("--no-open")
    if launch_selected_game:
        restart_arguments.append("--launch-selected-game")
    restart_arguments.extend(("--wait-for-pid", str(os.getpid())))

    if getattr(sys, "frozen", False):
        command = [sys.executable, *restart_arguments]
    else:
        command = [sys.executable, str(script_path), *restart_arguments]
    subprocess.Popen(command)


def _restore_default_after_startup_failure(
    service: LobbyService,
    error: Exception,
) -> bool:
    try:
        restored_default = service.reset_to_default_game()
    except SteamworksError as reset_error:
        print(f"Startup error for {service.game_name}: {error}", file=sys.stderr)
        print(
            "Could not restore the Hearts of Iron IV configuration: "
            f"{reset_error}",
            file=sys.stderr,
        )
        return False

    if not restored_default:
        print(f"Startup error for {service.game_name}: {error}", file=sys.stderr)
        return False

    print(
        f"{service.game_name} could not start. Restored Hearts of Iron IV "
        "and restarting."
    )
    return True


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
    parser.add_argument(
        "--wait-for-pid",
        type=int,
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--launch-selected-game",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else argv
    script_path = Path(__file__).resolve()
    args = parse_args(raw_argv)
    if args.wait_for_pid is not None:
        try:
            _wait_for_process_exit(args.wait_for_pid)
        except (OSError, ValueError) as error:
            print(f"Could not wait for the previous monitor to exit: {error}", file=sys.stderr)
            return 1

    service: LobbyService | None = None
    server: LobbyHTTPServer | None = None
    restart_requested = False
    reopen_existing_page = False
    launch_selected_game_after_restart = False
    restore_previous_game_if_close_fails = False
    steam_started = False
    exit_code = 0
    try:
        auth_service = HostedFriendService.from_environment()
        service = LobbyService()
        service.start()
        steam_started = True
        try:
            server = LobbyHTTPServer((args.host, args.port), service, auth_service)
        except OSError as error:
            if args.port != DEFAULT_PORT or error.errno != errno.EADDRINUSE:
                raise
            print(
                f"Port {DEFAULT_PORT} is occupied; selecting an available port."
            )
            server = LobbyHTTPServer((args.host, 0), service, auth_service)
        if args.launch_selected_game:
            try:
                if service.app_id is None:
                    raise SteamworksError(
                        "Steam AppID was unavailable after service startup."
                    )
                if launch_steam_game(service.app_id):
                    server.game_launch_status = "requested"
                    print(f"Asked Steam to launch {service.game_name}.")
                else:
                    server.game_launch_status = "not_installed"
                    print(
                        f"{service.game_name} is not installed; the lobby monitor "
                        "will run without launching the game.",
                        file=sys.stderr,
                    )
            except SteamGameError as error:
                print(
                    f"Could not launch {service.game_name} through Steam: {error}",
                    file=sys.stderr,
                )
                server.game_launch_status = "failed"
                exit_code = 1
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
        restart_requested = server.restart_requested
        reopen_existing_page = restart_requested
        launch_selected_game_after_restart = server.launch_game_requested
        restore_previous_game_if_close_fails = server.launch_game_requested
    except KeyboardInterrupt:
        print("\nStopped.")
    except (HostedAuthError, SteamworksError) as error:
        if isinstance(error, SteamworksError) and service is not None:
            restart_requested = _restore_default_after_startup_failure(service, error)
            launch_selected_game_after_restart = restart_requested
            if not restart_requested:
                exit_code = 1
        else:
            exit_code = 1
            game_name = service.game_name if service is not None else "Configured game"
            print(f"Startup error for {game_name}: {error}", file=sys.stderr)
    except OSError as error:
        if service is not None and not steam_started:
            restart_requested = _restore_default_after_startup_failure(service, error)
            launch_selected_game_after_restart = restart_requested
            if not restart_requested:
                exit_code = 1
        else:
            game_name = service.game_name if service is not None else "Configured game"
            print(f"Server error for {game_name}: {error}", file=sys.stderr)
            exit_code = 1
    finally:
        if server is not None:
            server.server_close()
        if service is not None:
            service.close()

    if restart_requested:
        if launch_selected_game_after_restart and service is not None:
            try:
                close_supported_games(
                    service.app_id
                    if service.app_id is not None
                    else DEFAULT_GAME_APP_ID
                )
            except SteamGameError as error:
                print(
                    f"Could not safely close the current Steam game: {error}",
                    file=sys.stderr,
                )
                if restore_previous_game_if_close_fails:
                    if service.app_id is None:
                        print(
                            "Could not restore the previous game selection because "
                            "the previous AppID is unavailable.",
                            file=sys.stderr,
                        )
                        return 1
                    try:
                        service.save_game_config(service.app_id, service.game_name)
                    except (OSError, SteamworksError, ValueError) as restore_error:
                        print(
                            "Could not restore the previous game selection: "
                            f"{restore_error}",
                            file=sys.stderr,
                        )
                        return 1
                launch_selected_game_after_restart = False
        try:
            _restart_application(
                raw_argv,
                script_path,
                reopen_existing_page,
                launch_selected_game=launch_selected_game_after_restart,
            )
        except OSError as error:
            print(f"Could not reopen the lobby monitor: {error}", file=sys.stderr)
            return 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
