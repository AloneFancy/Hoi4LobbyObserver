from __future__ import annotations

import json
from email.message import Message
from threading import Thread
from types import SimpleNamespace
from typing import cast
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from unittest.mock import patch

from web_server import (
    LobbyHTTPServer,
    LobbyService,
    PublicSteamProfileError,
    _SteamCommunityRedirectHandler,
    _extract_public_join_game_link,
    fetch_public_profile_join_game,
)


STEAM_ID = "76561197960265728"
OWNER_STEAM_ID = "76561198000000000"
LOBBY_ID = "109775242758092895"


class PublicProfileJoinGameTests(unittest.TestCase):
    def test_extracts_public_join_game_uri_for_selected_app(self) -> None:
        page = f"""
            <a href="steam://joinlobby/394360/{LOBBY_ID}/{OWNER_STEAM_ID}">
                <span>JOIN GAME</span>
            </a>
        """

        result = _extract_public_join_game_link(page, 394360)

        self.assertEqual(
            result,
            {
                "app_id": "394360",
                "lobby_id": LOBBY_ID,
                "owner_steam_id": OWNER_STEAM_ID,
                "join_url": (
                    f"steam://joinlobby/394360/{LOBBY_ID}/{OWNER_STEAM_ID}"
                ),
            },
        )

    def test_ignores_links_not_for_selected_game_or_without_join_label(self) -> None:
        page = f"""
            <a href="steam://joinlobby/394360/{LOBBY_ID}">Profile</a>
            <a href="steam://joinlobby/236850/1234567890123456789">
                Join Game
            </a>
        """

        self.assertIsNone(_extract_public_join_game_link(page, 394360))

    def test_rejects_multiple_distinct_join_game_lobbies(self) -> None:
        page = f"""
            <a href="steam://joinlobby/394360/{LOBBY_ID}">Join Game</a>
            <a href="steam://joinlobby/394360/109775242758092896">Join Game</a>
        """

        with self.assertRaises(PublicSteamProfileError):
            _extract_public_join_game_link(page, 394360)

    def test_fetch_uses_only_numeric_profile_url_and_parses_html(self) -> None:
        page = (
            f'<a href="steam://joinlobby/394360/{LOBBY_ID}">Join Game</a>'
        ).encode("utf-8")
        headers = Message()
        headers["Content-Type"] = "text/html; charset=utf-8"

        class FakeResponse:
            def __init__(self) -> None:
                self.headers = headers

            def __enter__(self) -> FakeResponse:
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def geturl(self) -> str:
                return f"https://steamcommunity.com/profiles/{STEAM_ID}/"

            def read(self, _limit: int) -> bytes:
                return page

        class FakeOpener:
            request: Request | None = None
            timeout: float | None = None

            def open(self, request: Request, timeout: float) -> FakeResponse:
                self.request = request
                self.timeout = timeout
                return FakeResponse()

        opener = FakeOpener()
        with patch("web_server.build_opener", return_value=opener):
            result = fetch_public_profile_join_game(int(STEAM_ID), 394360)

        self.assertEqual(result["lobby_id"], LOBBY_ID)
        self.assertEqual(
            opener.request.full_url,
            f"https://steamcommunity.com/profiles/{STEAM_ID}/",
        )
        self.assertGreater(opener.timeout, 0)

    def test_redirect_handler_rejects_non_steam_hosts(self) -> None:
        handler = _SteamCommunityRedirectHandler()
        request = Request(f"https://steamcommunity.com/profiles/{STEAM_ID}/")

        with self.assertRaises(URLError):
            handler.redirect_request(
                request,
                None,
                302,
                "Found",
                {},
                "http://127.0.0.1/private",
            )

    def test_http_endpoint_returns_public_join_link(self) -> None:
        service = SimpleNamespace(app_id=394360)
        server = LobbyHTTPServer(
            ("127.0.0.1", 0), cast(LobbyService, service)
        )
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with patch(
                "web_server.fetch_public_profile_join_game",
                return_value={
                    "app_id": "394360",
                    "lobby_id": LOBBY_ID,
                    "owner_steam_id": OWNER_STEAM_ID,
                    "join_url": (
                        f"steam://joinlobby/394360/{LOBBY_ID}/{OWNER_STEAM_ID}"
                    ),
                },
            ) as lookup:
                request = Request(
                    f"http://127.0.0.1:{server.server_port}/api/steam/profile/join-game",
                    data=json.dumps({"steam_id": STEAM_ID}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(request) as response:
                    payload = json.loads(response.read())

            lookup.assert_called_once_with(int(STEAM_ID), 394360)
            self.assertEqual(payload["lobby_id"], LOBBY_ID)
            self.assertEqual(payload["steam_id"], STEAM_ID)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_http_endpoint_rejects_nonlocal_origins(self) -> None:
        service = SimpleNamespace(app_id=394360)
        server = LobbyHTTPServer(
            ("127.0.0.1", 0), cast(LobbyService, service)
        )
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            request = Request(
                f"http://127.0.0.1:{server.server_port}/api/steam/profile/join-game",
                data=json.dumps({"steam_id": STEAM_ID}).encode("utf-8"),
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


if __name__ == "__main__":
    unittest.main()
