from __future__ import annotations

import ctypes
from types import SimpleNamespace
import unittest

from steam_client import SteamClient, _parse_game_server_ip


class LobbyNetworkMetadataTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
