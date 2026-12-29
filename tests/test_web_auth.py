from __future__ import annotations

import json
from threading import Thread
from typing import cast
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from web_auth import (
    OPENID_NS,
    SESSION_COOKIE,
    STEAM_OPENID_ENDPOINT,
    HostedAuthForbidden,
    HostedAuthRequired,
    HostedFriendService,
)
from web_server import LobbyHTTPServer, LobbyService


STEAM_ID = "76561198000000000"
SESSION_SECRET = "test-session-secret-with-at-least-32-bytes"


def _friend_snapshot(steam_id: str = STEAM_ID) -> dict[str, object]:
    return {
        "status": "ok",
        "account": {"steam_id": steam_id, "name": "Test account"},
        "friend_count": 1,
        "friends": [
            {
                "steam_id": "76561198000000001",
                "name": "Test friend",
                "avatar_rgba": "",
                "avatar_width": 0,
                "avatar_height": 0,
                "presence": {"country": "Testland", "year": "1940"},
                "lobby_id": "109775242303454052",
                "lobby_metadata": {
                    "status": "RUNNING",
                    "mod": "Mod list",
                    "desc": "Description",
                    "custom_field": "Steam value",
                },
                "lobby_metadata_error": "",
            }
        ],
    }


class SteamOpenIDTests(unittest.TestCase):
    def test_openid_assertion_is_verified_with_steam(self) -> None:
        service = HostedFriendService(
            "https://lobbies.example.test",
            SESSION_SECRET,
        )
        state = "test-state"
        expected_return_to = (
            f"{service.public_base_url}/auth/steam/callback?state={state}"
        )
        parameters = {
            "openid.ns": OPENID_NS,
            "openid.mode": "id_res",
            "openid.op_endpoint": STEAM_OPENID_ENDPOINT,
            "openid.claimed_id": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
            "openid.identity": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
            "openid.return_to": expected_return_to,
            "openid.response_nonce": "20261206140000",
            "openid.assoc_handle": "test-handle",
            "openid.signed": (
                "op_endpoint,claimed_id,identity,return_to,response_nonce,assoc_handle"
            ),
            "openid.sig": "test-signature",
        }

        class _Response:
            def __enter__(self) -> _Response:
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def read(self, _limit: int) -> bytes:
                return b"is_valid:true\n"

        opener = Mock()
        opener.open.return_value = _Response()
        with patch("web_auth.build_opener", return_value=opener):
            self.assertEqual(
                service._verify_openid_assertion(parameters, expected_return_to),
                STEAM_ID,
            )
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, STEAM_OPENID_ENDPOINT)
        self.assertIn(b"openid.mode=check_authentication", request.data)

    def test_openid_rejects_unsigned_identity_fields(self) -> None:
        service = HostedFriendService(
            "https://lobbies.example.test",
            SESSION_SECRET,
        )
        state = "test-state"
        expected_return_to = (
            f"{service.public_base_url}/auth/steam/callback?state={state}"
        )
        parameters = {
            "openid.ns": OPENID_NS,
            "openid.mode": "id_res",
            "openid.op_endpoint": STEAM_OPENID_ENDPOINT,
            "openid.claimed_id": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
            "openid.identity": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
            "openid.return_to": expected_return_to,
            "openid.response_nonce": "nonce",
            "openid.assoc_handle": "handle",
            "openid.signed": "return_to",
            "openid.sig": "signature",
        }

        with self.assertRaises(HostedAuthForbidden):
            service._verify_openid_assertion(parameters, expected_return_to)


class HostedFriendServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = HostedFriendService(
            "http://127.0.0.1:8000",
            SESSION_SECRET,
            assertion_verifier=lambda _parameters, _return_to: STEAM_ID,
        )
        self.session_cookie, self.status = self._sign_in()

    def _sign_in(self) -> tuple[str, dict[str, object]]:
        _, state = self.service.start_login()
        return self.service.complete_login({"state": state}, state)

    def test_pairing_is_bound_to_the_signed_in_steam_account(self) -> None:
        pairing = self.service.create_pairing(
            self.session_cookie,
            str(self.status["csrf_token"]),
        )
        with self.assertRaises(HostedAuthForbidden):
            self.service.claim_pairing(
                str(pairing["pair_code"]),
                "76561198000000002",
            )

        claim = self.service.claim_pairing(str(pairing["pair_code"]), STEAM_ID)
        self.assertEqual(claim["status"], "ok")
        with self.assertRaises(HostedAuthForbidden):
            self.service.claim_pairing(str(pairing["pair_code"]), STEAM_ID)

    def test_login_state_is_one_use_and_csrf_is_required(self) -> None:
        _, state = self.service.start_login()
        self.service.complete_login({"state": state}, state)
        with self.assertRaises(HostedAuthForbidden):
            self.service.complete_login({"state": state}, state)

        with self.assertRaises(HostedAuthForbidden):
            self.service.create_pairing(self.session_cookie, "wrong-csrf-token")

    def test_snapshot_is_private_to_session_and_cleared_on_disconnect(self) -> None:
        pairing = self.service.create_pairing(
            self.session_cookie,
            str(self.status["csrf_token"]),
        )
        claim = self.service.claim_pairing(str(pairing["pair_code"]), STEAM_ID)
        access_token = str(claim["access_token"])
        self.service.update_companion(access_token, _friend_snapshot())

        result = self.service.friend_data(self.session_cookie)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["connected"])
        self.assertEqual(len(result["friends"]), 1)
        self.assertEqual(
            result["friends"][0]["lobby_metadata"],
            {
                "status": "RUNNING",
                "mod": "Mod list",
                "desc": "Description",
                "custom_field": "Steam value",
            },
        )

        other_cookie, _ = self._sign_in()
        self.assertFalse(self.service.auth_status(other_cookie)["companion_connected"])
        self.assertEqual(
            self.service.friend_data(other_cookie)["status"],
            "companion_disconnected",
        )
        self.service.disconnect_companion(
            self.session_cookie,
            str(self.status["csrf_token"]),
        )
        self.assertEqual(
            self.service.friend_data(self.session_cookie)["status"],
            "companion_disconnected",
        )
        with self.assertRaises(HostedAuthRequired):
            self.service.update_companion(access_token, _friend_snapshot())

    def test_pairing_and_snapshot_expire_without_persistence(self) -> None:
        now = [1000.0]
        service = HostedFriendService(
            "http://127.0.0.1:8000",
            SESSION_SECRET,
            assertion_verifier=lambda _parameters, _return_to: STEAM_ID,
            clock=lambda: now[0],
        )
        cookie, status = self._sign_in_for(service)
        pairing = service.create_pairing(cookie, str(status["csrf_token"]))
        now[0] += 301
        with self.assertRaises(HostedAuthForbidden):
            service.claim_pairing(str(pairing["pair_code"]), STEAM_ID)

    def test_stale_companion_snapshot_is_discarded(self) -> None:
        now = [1000.0]
        service = HostedFriendService(
            "http://127.0.0.1:8000",
            SESSION_SECRET,
            assertion_verifier=lambda _parameters, _return_to: STEAM_ID,
            clock=lambda: now[0],
        )
        cookie, status = self._sign_in_for(service)
        pairing = service.create_pairing(cookie, str(status["csrf_token"]))
        claim = service.claim_pairing(str(pairing["pair_code"]), STEAM_ID)
        service.update_companion(str(claim["access_token"]), _friend_snapshot())

        now[0] += 181
        self.assertEqual(
            service.friend_data(cookie)["status"],
            "companion_disconnected",
        )

    @staticmethod
    def _sign_in_for(
        service: HostedFriendService,
    ) -> tuple[str, dict[str, object]]:
        _, state = service.start_login()
        return service.complete_login({"state": state}, state)

    def test_friend_snapshot_rejects_mismatched_account(self) -> None:
        pairing = self.service.create_pairing(
            self.session_cookie,
            str(self.status["csrf_token"]),
        )
        claim = self.service.claim_pairing(str(pairing["pair_code"]), STEAM_ID)
        with self.assertRaises(HostedAuthForbidden):
            self.service.update_companion(
                str(claim["access_token"]),
                _friend_snapshot("76561198000000002"),
            )


class HostedFriendEndpointTests(unittest.TestCase):
    def test_pairing_update_and_private_read_endpoints(self) -> None:
        service = HostedFriendService(
            "http://127.0.0.1:8000",
            SESSION_SECRET,
            assertion_verifier=lambda _parameters, _return_to: STEAM_ID,
        )
        _, state = service.start_login()
        cookie, auth = service.complete_login({"state": state}, state)
        server = LobbyHTTPServer(
            ("127.0.0.1", 0),
            cast(LobbyService, object()),
            service,
        )
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"
            forbidden_pair_request = Request(
                f"{base_url}/api/companion/pair",
                data=b"",
                headers={
                    "Cookie": f"{SESSION_COOKIE}={cookie}",
                    "Origin": "https://attacker.example",
                    "X-CSRF-Token": str(auth["csrf_token"]),
                },
                method="POST",
            )
            with self.assertRaises(HTTPError) as forbidden:
                urlopen(forbidden_pair_request)
            self.assertEqual(forbidden.exception.code, 403)
            forbidden.exception.close()

            pair_request = Request(
                f"{base_url}/api/companion/pair",
                data=b"",
                headers={
                    "Cookie": f"{SESSION_COOKIE}={cookie}",
                    "Origin": service.origin,
                    "X-CSRF-Token": str(auth["csrf_token"]),
                },
                method="POST",
            )
            with urlopen(pair_request) as response:
                pairing = json.loads(response.read())

            claim_request = Request(
                f"{base_url}/api/companion/claim",
                data=json.dumps(
                    {
                        "pair_code": pairing["pair_code"],
                        "steam_id": STEAM_ID,
                    }
                ).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(claim_request) as response:
                claim = json.loads(response.read())

            update_request = Request(
                f"{base_url}/api/companion/update",
                data=json.dumps(_friend_snapshot()).encode(),
                headers={
                    "Authorization": f"Bearer {claim['access_token']}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urlopen(update_request) as response:
                self.assertEqual(json.loads(response.read())["status"], "ok")

            read_request = Request(
                f"{base_url}/api/companion/data",
                headers={"Cookie": f"{SESSION_COOKIE}={cookie}"},
            )
            with urlopen(read_request) as response:
                payload = json.loads(response.read())
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["account"]["steam_id"], STEAM_ID)

            with self.assertRaises(HTTPError) as error:
                urlopen(f"{base_url}/api/companion/data")
            self.assertEqual(error.exception.code, 401)
            error.exception.close()

            logout_request = Request(
                f"{base_url}/api/auth/logout",
                headers={
                    "Cookie": f"{SESSION_COOKIE}={cookie}",
                    "Origin": service.origin,
                    "X-CSRF-Token": str(auth["csrf_token"]),
                },
                method="POST",
            )
            with urlopen(logout_request) as response:
                self.assertEqual(response.status, 200)
                self.assertIn("Max-Age=0", response.headers["Set-Cookie"])

            status_request = Request(
                f"{base_url}/api/auth/status",
                headers={"Cookie": f"{SESSION_COOKIE}={cookie}"},
            )
            with urlopen(status_request) as response:
                self.assertFalse(json.loads(response.read())["authenticated"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
