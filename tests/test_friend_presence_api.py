from __future__ import annotations

import json
from threading import Thread
from types import SimpleNamespace
from typing import cast
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from web_server import LobbyHTTPServer, LobbyRequestHandler, LobbyService


class _FakeService:
    def __init__(self) -> None:
        self.friend_query_count = 0

    def get_friend_lobbies(self) -> dict[str, object]:
        self.friend_query_count += 1
        return {
            "status": "ok",
            "account": {"steam_id": "76561198000000000", "name": "Local player"},
            "friend_count": 1,
            "friends": [],
        }


class FriendPresenceEndpointTests(unittest.TestCase):
    def test_friend_presence_endpoint_returns_live_service_payload(self) -> None:
        service = _FakeService()
        server = LobbyHTTPServer(
            ("127.0.0.1", 0), cast(LobbyService, service)
        )
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with urlopen(
                f"http://127.0.0.1:{server.server_port}/api/steam/friends/lobbies"
            ) as response:
                payload = json.loads(response.read())

            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["account"]["name"], "Local player")
            self.assertEqual(service.friend_query_count, 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_friend_presence_endpoint_rejects_nonlocal_origin(self) -> None:
        service = _FakeService()
        server = LobbyHTTPServer(
            ("127.0.0.1", 0), cast(LobbyService, service)
        )
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            request = Request(
                f"http://127.0.0.1:{server.server_port}/api/steam/friends/lobbies",
                headers={"Origin": "https://example.invalid"},
            )
            with self.assertRaises(HTTPError) as error:
                urlopen(request)

            self.assertEqual(error.exception.code, 403)
            error.exception.close()
            self.assertEqual(service.friend_query_count, 0)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_loopback_guard_rejects_remote_clients(self) -> None:
        request = SimpleNamespace(
            client_address=("192.0.2.10", 12345),
            headers={},
        )

        self.assertFalse(LobbyRequestHandler._is_local_request(request))

    def test_local_origin_is_accepted(self) -> None:
        request = SimpleNamespace(
            client_address=("127.0.0.1", 12345),
            headers={"Origin": "http://localhost:8000"},
        )

        self.assertTrue(LobbyRequestHandler._is_local_request(request))


if __name__ == "__main__":
    unittest.main()
