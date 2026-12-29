from __future__ import annotations

import ctypes
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from typing import cast
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import main
from parser import parse_lobby
from steam_game import SteamGameError
from steam_client import SteamClient, SteamworksError, _parse_game_server_ip
from web_server import LobbyHTTPServer, LobbyService


class LobbyNetworkMetadataTests(unittest.TestCase):
    def test_parser_accepts_every_steam_metadata_field_and_preserves_values(self) -> None:
        source = SimpleNamespace(
            get_lobby_id=Mock(return_value=123),
            get_lobby_owner=Mock(return_value=76561198000000001),
            get_lobby_member_count=Mock(return_value=3),
            get_lobby_member_limit=Mock(return_value=8),
            get_lobby_data_count=Mock(return_value=6),
            get_lobby_data_by_index=Mock(
                side_effect=[
                    ("name", "Multiplayer room"),
                    ("mods", "Kaiserreich"),
                    ("status", "RUNNING;JOINING;TAG"),
                    ("version", "1.16.9"),
                    ("checksum", "checksum|abcdef12"),
                    ("CSteamID", "76561198000000001"),
                ]
            ),
        )

        lobby = parse_lobby(source, 0)

        self.assertEqual(lobby.lobby_id, 123)
        self.assertEqual(lobby.current_players, 3)
        self.assertEqual(lobby.max_players, 8)
        self.assertEqual(lobby.host_steam_id, 76561198000000001)
        self.assertEqual(
            lobby.metadata,
            {
                "name": "Multiplayer room",
                "mods": "Kaiserreich",
                "status": "RUNNING;JOINING;TAG",
                "version": "1.16.9",
                "checksum": "checksum|abcdef12",
                "CSteamID": "76561198000000001",
            },
        )

    def test_parser_rejects_inconsistent_steam_lobby_counts(self) -> None:
        source = SimpleNamespace(
            get_lobby_id=Mock(return_value=123),
            get_lobby_owner=Mock(return_value=0),
            get_lobby_member_count=Mock(return_value=9),
            get_lobby_member_limit=Mock(return_value=8),
            get_lobby_data_count=Mock(return_value=0),
            get_lobby_data_by_index=Mock(),
        )

        with self.assertRaisesRegex(ValueError, "exceeds its limit"):
            parse_lobby(source, 0)

    def test_friend_lobby_metadata_keeps_every_steam_field(self) -> None:
        client = SteamClient.__new__(SteamClient)
        client._matchmaking = object()
        client._timeout_seconds = 3.0
        client._api = SimpleNamespace(
            SteamAPI_ISteamMatchmaking_RequestLobbyData=lambda *_args: True,
            SteamAPI_RunCallbacks=Mock(),
        )
        client._ensure_connected = Mock()
        client.get_lobby_data_count = Mock(return_value=3)
        client.get_lobby_data_by_index = Mock(
            side_effect=[
                ("name", "Room name"),
                ("mod", "Mod list"),
                ("custom_field", "Steam value"),
            ]
        )

        metadata = client._request_lobby_metadata(123)

        self.assertEqual(
            metadata,
            {
                "name": "Room name",
                "mod": "Mod list",
                "custom_field": "Steam value",
            },
        )

    def test_inspection_marks_signed_in_account_in_member_profiles(self) -> None:
        local_steam_id = 76561198000000001
        other_steam_id = 76561198000000002
        member_ids = iter((local_steam_id, other_steam_id))
        client = SteamClient.__new__(SteamClient)
        client._user = object()
        client._matchmaking = object()
        client._api = SimpleNamespace(
            SteamAPI_ISteamUser_GetSteamID=lambda _user: local_steam_id,
            SteamAPI_ISteamMatchmaking_GetLobbyMemberByIndex=lambda *_args: next(
                member_ids
            ),
            SteamAPI_ISteamMatchmaking_LeaveLobby=Mock(),
        )
        client.join_lobby = Mock(return_value=(True, "Joined"))
        client.get_lobby_member_count = Mock(return_value=2)
        client.get_lobby_owner = Mock(return_value=other_steam_id)
        client.get_profile_info = Mock(
            return_value={"name": "Other member", "avatar_rgba": ""}
        )
        client.get_lobby_data_count = Mock(return_value=0)
        client.get_lobby_game_server = Mock(return_value={})
        client._read_host_network = lambda _metadata, _server: {}
        client.estimate_host_relay_ping = Mock(return_value={})
        client.get_lobby_member_limit = Mock(return_value=8)

        result = client.inspect_lobby(123)

        self.assertEqual(
            [member["steam_id"] for member in result["members"]],
            [str(local_steam_id), str(other_steam_id)],
        )
        self.assertTrue(result["members"][0]["is_observer"])
        self.assertFalse(result["members"][1]["is_observer"])
        self.assertEqual(client.get_profile_info.call_count, 2)

    def test_inherited_steam_app_id_is_cleared(self) -> None:
        with patch.dict(os.environ, {"SteamAppId": "394360"}):
            SteamClient._clear_inherited_steam_app_id()

            self.assertNotIn("SteamAppId", os.environ)

    def test_relay_ping_location_bindings_match_flat_api_signatures(self) -> None:
        client = SteamClient.__new__(SteamClient)
        client._api = Mock()

        client._configure_functions()

        self.assertEqual(
            client._api.SteamAPI_ISteamNetworkingUtils_ParsePingLocationString.argtypes,
            [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p],
        )
        self.assertIs(
            client._api.SteamAPI_ISteamNetworkingUtils_ParsePingLocationString.restype,
            ctypes.c_bool,
        )
        self.assertEqual(
            client._api.SteamAPI_ISteamNetworkingUtils_ConvertPingLocationToString.argtypes,
            [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int],
        )
        self.assertIsNone(
            client._api.SteamAPI_ISteamNetworkingUtils_ConvertPingLocationToString.restype
        )
        self.assertEqual(
            client._api.SteamAPI_ISteamUtils_GetAppID.argtypes,
            [ctypes.c_void_p],
        )
        self.assertIs(
            client._api.SteamAPI_ISteamUtils_GetAppID.restype,
            ctypes.c_uint32,
        )

    def test_runtime_app_id_mismatch_shuts_down_steamworks(self) -> None:
        shutdown = Mock()
        client = SteamClient.__new__(SteamClient)
        client.app_id = 236850
        client.game_name = "Europa Universalis IV"
        client._api = SimpleNamespace(
            SteamAPI_IsSteamRunning=lambda: True,
            SteamAPI_InitFlat=lambda _error_buffer: 0,
            SteamAPI_Shutdown=shutdown,
        )
        client._has_init_flat = True
        client._get_matchmaking = lambda: 1
        client._get_utils = lambda: 2
        client._get_utils_app_id = lambda _utils: 394360
        client._get_friends = lambda: 3
        client._get_user = lambda: 4
        client._get_networking_utils = None

        with self.assertRaisesRegex(
            SteamworksError,
            r"Steamworks initialized for AppID 394360, but Europa Universalis IV",
        ):
            client.initialize()

        self.assertFalse(client._initialized)
        shutdown.assert_called_once_with()

    def test_shared_ping_location_is_validated_for_lobby_and_expiry(self) -> None:
        presence = {
            "active": "1",
            "lobby": "123",
            "updated": "1000",
            "parts": "2",
            "location0": "relay-",
            "location1": "marker",
        }

        marker, status = SteamClient._read_shared_ping_location(
            presence, 123, now=1100
        )

        self.assertEqual(marker, "relay-marker")
        self.assertEqual(status, "ready")
        self.assertEqual(
            SteamClient._read_shared_ping_location(presence, 456, now=1100),
            ("", "lobby_mismatch"),
        )
        self.assertEqual(
            SteamClient._read_shared_ping_location(presence, 123, now=1200),
            ("", "host_location_expired"),
        )

    def test_shared_ping_location_rejects_missing_chunks(self) -> None:
        marker, status = SteamClient._read_shared_ping_location(
            {
                "active": "1",
                "lobby": "123",
                "updated": "1000",
                "parts": "1",
            },
            123,
            now=1000,
        )

        self.assertEqual(marker, "")
        self.assertEqual(status, "invalid_host_location")

    def test_reserved_metadata_keys_are_normalized_and_parsed(self) -> None:
        network = SteamClient._read_host_network(
            {
                "__gameserverIP": "2130706433",
                "__gameserverPort": "27015",
                "__gameserverSteamID": "76561198000000000",
            },
            {"ip_address": "", "port": None, "server_steam_id": ""},
        )

        self.assertEqual(network["ip_address"], "127.0.0.1")
        self.assertEqual(network["port"], 27015)
        self.assertEqual(network["server_steam_id"], "76561198000000000")
        self.assertEqual(network["address_status"], "advertised")
        self.assertEqual(network["ping_status"], "not_published")
        self.assertEqual(network["loss_status"], "not_published")

    def test_zero_endpoint_with_server_identity_reports_unavailable_reason(self) -> None:
        network = SteamClient._read_host_network(
            {
                "__gameserverIP": "0",
                "__gameserverPort": "0",
                "__gameserverSteamID": "76561198000000000",
            },
            {"ip_address": "", "port": None, "server_steam_id": ""},
        )

        self.assertEqual(network["ip_address"], "")
        self.assertIsNone(network["port"])
        self.assertEqual(network["address_status"], "steam_identity_only")
        self.assertEqual(network["ping_status"], "not_published")
        self.assertEqual(network["loss_status"], "not_published")

    def test_dotted_reserved_metadata_ip_is_preserved(self) -> None:
        network = SteamClient._read_host_network(
            {"__gameserverIP": "203.0.113.4"},
            {"ip_address": "", "port": None, "server_steam_id": ""},
        )

        self.assertEqual(network["ip_address"], "203.0.113.4")

    def test_numeric_reserved_metadata_ip_uses_steam_host_order(self) -> None:
        self.assertEqual(_parse_game_server_ip("3405803780"), "203.0.113.4")

    def test_game_server_api_ip_uses_steam_host_order(self) -> None:
        def get_lobby_game_server(
            _matchmaking: object,
            _lobby_id: int,
            ip_pointer: object,
            port_pointer: object,
            steam_id_pointer: object,
        ) -> bool:
            ctypes.cast(ip_pointer, ctypes.POINTER(ctypes.c_uint32))[0] = 0x7F000001
            ctypes.cast(port_pointer, ctypes.POINTER(ctypes.c_uint16))[0] = 27015
            ctypes.cast(steam_id_pointer, ctypes.POINTER(ctypes.c_uint64))[0] = 42
            return True

        client = SteamClient.__new__(SteamClient)
        client._api = SimpleNamespace(
            SteamAPI_ISteamMatchmaking_GetLobbyGameServer=get_lobby_game_server
        )
        client._matchmaking = object()

        result = client.get_lobby_game_server(123)

        self.assertEqual(result["ip_address"], "127.0.0.1")
        self.assertEqual(result["port"], 27015)
        self.assertEqual(result["server_steam_id"], "42")


class GameConfigIntegrationTests(unittest.TestCase):
    def test_saves_custom_game_configuration_and_requires_restart(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            config_directory = Path(temporary_directory)
            service = LobbyService(game_config_directory=config_directory)
            server = LobbyHTTPServer(("127.0.0.1", 0), service)
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                request = Request(
                    f"http://127.0.0.1:{server.server_port}/api/game",
                    data=json.dumps(
                        {"app_id": "529340", "game_name": "Victoria 3"}
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(request) as response:
                    payload = json.loads(response.read())

                self.assertEqual(response.status, 200)
                self.assertEqual(payload["app_id"], 529340)
                self.assertTrue(payload["restart_required"])
                self.assertEqual(
                    (config_directory / "steam_appid.txt").read_text(encoding="ascii"),
                    "529340\n",
                )
                self.assertEqual(
                    (config_directory / "game_name.txt").read_text(encoding="utf-8"),
                    "Victoria 3\n",
                )
                self.assertTrue(server.restart_requested)
                self.assertTrue(server.launch_game_requested)
                thread.join(timeout=3)
                self.assertFalse(thread.is_alive())
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_failed_custom_game_resets_to_hoi4_once(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            config_directory = Path(temporary_directory)
            service = LobbyService(game_config_directory=config_directory)
            service.save_game_config(529340, "Victoria 3")

            self.assertTrue(service.reset_to_default_game())
            self.assertEqual(
                (config_directory / "steam_appid.txt").read_text(encoding="ascii"),
                "394360\n",
            )
            self.assertEqual(
                (config_directory / "game_name.txt").read_text(encoding="utf-8"),
                "Hearts of Iron IV\n",
            )
            self.assertFalse(service.reset_to_default_game())

    def test_close_waits_for_steam_shutdown_before_returning(self) -> None:
        class SlowSteamClient:
            game_name = "Europa Universalis IV"
            app_id = 236850

            def __init__(self) -> None:
                self.query_started = Event()
                self.finish_query = Event()
                self.closed = Event()

            def initialize(self) -> None:
                return

            def query_lobbies_sync(self) -> list[object]:
                self.query_started.set()
                if not self.finish_query.wait(3):
                    raise TimeoutError("Test query was not released.")
                return []

            def close(self) -> None:
                self.closed.set()

        client = SlowSteamClient()
        service = LobbyService(client_factory=lambda: cast(SteamClient, client))
        service.start()
        query_thread = Thread(
            target=service.get_snapshot,
            kwargs={"force_refresh": True},
        )
        query_thread.start()
        self.assertTrue(client.query_started.wait(2))

        close_finished = Event()

        def close_service() -> None:
            service.close()
            close_finished.set()

        close_thread = Thread(target=close_service)
        close_thread.start()
        try:
            self.assertFalse(close_finished.wait(0.1))
            self.assertFalse(client.closed.is_set())
        finally:
            client.finish_query.set()
            close_thread.join(3)
            query_thread.join(3)

        self.assertTrue(close_finished.is_set())
        self.assertTrue(client.closed.is_set())
        self.assertFalse(close_thread.is_alive())
        self.assertFalse(query_thread.is_alive())

    def test_startup_failure_relaunches_after_restoring_default_game(self) -> None:
        class FailedStartService:
            game_name = "Victoria 3"

            def __init__(
                self, restored_default: bool, startup_error: Exception
            ) -> None:
                self.restored_default = restored_default
                self.startup_error = startup_error
                self.closed = False
                self.app_id = 529340

            def start(self) -> None:
                raise self.startup_error

            def reset_to_default_game(self) -> bool:
                return self.restored_default

            def close(self) -> None:
                self.closed = True

        for error_type in (SteamworksError, OSError):
            for restored_default, expected_exit_code in ((True, 0), (False, 1)):
                with self.subTest(
                    error_type=error_type.__name__,
                    restored_default=restored_default,
                ):
                    service = FailedStartService(
                        restored_default,
                        error_type("Steam initialization failed."),
                    )
                    with (
                        patch("main.LobbyService", return_value=service),
                        patch(
                            "main.HostedFriendService.from_environment",
                            return_value=None,
                        ),
                        patch("main.close_supported_games"),
                        patch("main._restart_application") as restart,
                    ):
                        result = main.main([])

                    self.assertEqual(result, expected_exit_code)
                    self.assertTrue(service.closed)
                    if restored_default:
                        restart.assert_called_once()
                    else:
                        restart.assert_not_called()

    def test_failed_game_close_restores_previous_config_without_launching(self) -> None:
        class FakeService:
            app_id = 236850
            game_name = "Europa Universalis IV"

            def __init__(self) -> None:
                self.saved_config: tuple[int, str] | None = None

            def start(self) -> None:
                return

            def close(self) -> None:
                return

            def save_game_config(self, app_id: int, game_name: str) -> None:
                self.saved_config = (app_id, game_name)

        class FakeServer:
            server_port = 8000
            restart_requested = True
            launch_game_requested = True

            def serve_forever(self) -> None:
                return

            def server_close(self) -> None:
                return

        service = FakeService()
        server = FakeServer()
        with (
            patch("main.LobbyService", return_value=service),
            patch(
                "main.HostedFriendService.from_environment",
                return_value=None,
            ),
            patch("main.LobbyHTTPServer", return_value=server),
            patch(
                "main.close_supported_games",
                side_effect=SteamGameError("The game did not close."),
            ),
            patch("main._restart_application") as restart,
        ):
            result = main.main([])

        self.assertEqual(result, 0)
        self.assertEqual(service.saved_config, (236850, "Europa Universalis IV"))
        restart.assert_called_once()
        self.assertFalse(restart.call_args.kwargs["launch_selected_game"])

    def test_default_port_conflict_falls_back_to_ephemeral_port(self) -> None:
        class FakeService:
            app_id = 394360
            game_name = "Hearts of Iron IV"

            def start(self) -> None:
                return

            def close(self) -> None:
                return

        class NonBlockingProbeServer(LobbyHTTPServer):
            def serve_forever(self, poll_interval: float = 0.5) -> None:
                return

        service = FakeService()
        output = io.StringIO()
        with socket.socket() as occupied_server:
            occupied_server.setsockopt(
                socket.SOL_SOCKET, socket.SO_REUSEADDR, 1
            )
            occupied_server.bind(("127.0.0.1", 0))
            occupied_server.listen()
            occupied_port = occupied_server.getsockname()[1]

            with (
                patch("main.DEFAULT_PORT", occupied_port),
                patch("main.LobbyService", return_value=service),
                patch(
                    "main.HostedFriendService.from_environment",
                    return_value=None,
                ),
                patch("main.LobbyHTTPServer", NonBlockingProbeServer),
                redirect_stdout(output),
            ):
                result = main.main([])

        self.assertEqual(result, 0)
        self.assertIn(f"Port {occupied_port} is occupied", output.getvalue())
        self.assertIn(
            "Lobby Monitor running at http://127.0.0.1:",
            output.getvalue(),
        )
        self.assertNotIn(
            f"running at http://127.0.0.1:{occupied_port} ",
            output.getvalue(),
        )

    def test_restart_waits_for_parent_and_reuses_script_without_duplicate_tab(self) -> None:
        script_path = Path("C:/app/main.py")
        with (
            patch("main.sys.frozen", False, create=True),
            patch("main.sys.executable", "python.exe"),
            patch("main.os.getpid", return_value=4321),
            patch("main.subprocess.Popen") as popen,
        ):
            main._restart_application(
                ["--wait-for-pid", "111", "--open", "--port", "8000"],
                script_path,
                True,
            )

        popen.assert_called_once_with(
            [
                "python.exe",
                str(script_path),
                "--port",
                "8000",
                "--no-open",
                "--wait-for-pid",
                "4321",
            ]
        )

    def test_restart_forwards_game_launch_and_replaces_stale_internal_flags(self) -> None:
        with (
            patch("main.sys.frozen", False, create=True),
            patch("main.sys.executable", "python.exe"),
            patch("main.os.getpid", return_value=4321),
            patch("main.subprocess.Popen") as popen,
        ):
            main._restart_application(
                [
                    "--launch-selected-game",
                    "--wait-for-pid",
                    "111",
                    "--launch-selected-game",
                ],
                Path("C:/app/main.py"),
                True,
                launch_selected_game=True,
            )

        popen.assert_called_once_with(
            [
                "python.exe",
                str(Path("C:/app/main.py")),
                "--no-open",
                "--launch-selected-game",
                "--wait-for-pid",
                "4321",
            ]
        )

    def test_wait_for_process_exit_blocks_until_process_ends(self) -> None:
        process = main.subprocess.Popen(
            [
                main.sys.executable,
                "-c",
                "import time; time.sleep(0.3)",
            ]
        )
        started = time.monotonic()
        try:
            main._wait_for_process_exit(process.pid)
        finally:
            self.assertEqual(process.wait(timeout=2), 0)

        self.assertGreaterEqual(time.monotonic() - started, 0.1)

    def test_rejects_invalid_app_id_and_game_name_without_writing(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            config_directory = Path(temporary_directory)
            service = LobbyService(game_config_directory=config_directory)
            server = LobbyHTTPServer(("127.0.0.1", 0), service)
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                invalid_requests = (
                    {"app_id": "4294967296", "game_name": "Invalid"},
                    {"app_id": "394360", "game_name": "Invalid\nName"},
                )
                for body in invalid_requests:
                    request = Request(
                        f"http://127.0.0.1:{server.server_port}/api/game",
                        data=json.dumps(body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(HTTPError) as error:
                        urlopen(request)

                    self.assertEqual(error.exception.code, 400)
                    error.exception.close()
                self.assertFalse((config_directory / "steam_appid.txt").exists())
                self.assertFalse((config_directory / "game_name.txt").exists())
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_rejects_requests_with_nonlocal_origin(self) -> None:
        class NeverSaveService:
            def save_game_config(self, _app_id: int, _game_name: str) -> None:
                raise AssertionError("A nonlocal request must not save settings.")

        server = LobbyHTTPServer(
            ("127.0.0.1", 0), cast(LobbyService, NeverSaveService())
        )
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            request = Request(
                f"http://127.0.0.1:{server.server_port}/api/game",
                data=json.dumps(
                    {"app_id": "394360", "game_name": "Hearts of Iron IV"}
                ).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Origin": "https://example.invalid",
                },
                method="POST",
            )
            with self.assertRaises(HTTPError) as error:
                urlopen(request)

            self.assertEqual(error.exception.code, 403)
            error.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_index_escapes_configured_game_name(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        service = cast(
            LobbyService,
            SimpleNamespace(
                index_path=project_root / "src" / "hoi4lobby" / "static" / "index.html",
                game_name="Example </script>",
                app_id=12345,
            ),
        )
        server = LobbyHTTPServer(("127.0.0.1", 0), service)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/") as response:
                page = response.read().decode("utf-8")
            with urlopen(
                f"http://127.0.0.1:{server.server_port}/api/health"
            ) as response:
                health = json.loads(response.read())

            self.assertIn(
                'body data-game-name="Example &lt;/script&gt;" data-app-id="12345"',
                page,
            )
            self.assertIn("Current: Example &lt;/script&gt; (AppID 12345).", page)
            self.assertIn('id="gameConfigToggle"', page)
            self.assertIn('id="gameConfigPanel" class="game-config" hidden', page)
            self.assertIn('<option value="eu4">Europa Universalis IV</option>', page)
            self.assertIn(
                '<option value="custom">Other game (enter AppID)</option>', page
            )
            self.assertNotIn("__GAME_NAME__", page)
            self.assertNotIn("__GAME_NAME_JSON__", page)
            self.assertEqual(health["app_id"], 12345)
            self.assertEqual(health["game_name"], "Example </script>")
            self.assertEqual(health["game_launch_status"], "not_requested")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
