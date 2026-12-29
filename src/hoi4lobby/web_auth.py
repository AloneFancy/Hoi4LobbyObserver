"""Steam OpenID sessions and ephemeral local-companion friend-data relay."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


STEAM_OPENID_ENDPOINT = "https://steamcommunity.com/openid/login"
OPENID_NS = "http://specs.openid.net/auth/2.0"
OPENID_IDENTIFIER_SELECT = "http://specs.openid.net/auth/2.0/identifier_select"
OPENID_CALLBACK_PATH = "/auth/steam/callback"
SESSION_COOKIE = "hoi4_session"
LOGIN_STATE_COOKIE = "hoi4_login_state"
SESSION_TTL_SECONDS = 12 * 60 * 60
LOGIN_STATE_TTL_SECONDS = 5 * 60
PAIRING_TTL_SECONDS = 5 * 60
COMPANION_CONNECT_TIMEOUT_SECONDS = 5 * 60
COMPANION_STALE_SECONDS = 3 * 60
COMPANION_UPDATE_INTERVAL_SECONDS = 30
MAX_COMPANION_BODY_BYTES = 8 * 1024 * 1024
MAX_FRIEND_LOBBY_METADATA_ITEMS = 1024
MAX_FRIEND_LOBBY_METADATA_KEY_LENGTH = 255
MAX_FRIEND_LOBBY_METADATA_VALUE_LENGTH = 8192
MAX_FRIENDS = 500
MAX_AVATAR_BYTES = 512 * 512 * 4
MAX_ACTIVE_SESSIONS = 5000
MAX_LOGIN_STATES = 10000
_STEAM_ID_RE = re.compile(r"^[0-9]{17}$")


class HostedAuthError(RuntimeError):
    """Raised when authentication or companion relay validation fails."""

    status_code = 400


class HostedAuthRequired(HostedAuthError):
    status_code = 401


class HostedAuthForbidden(HostedAuthError):
    status_code = 403


class HostedAuthUnavailable(HostedAuthError):
    status_code = 503


class HostedAuthUpstreamError(HostedAuthError):
    status_code = 502


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


@dataclass(slots=True)
class _WebSession:
    session_id: str
    steam_id: str
    csrf_token: str
    expires_at: float
    pairing_code: str = ""
    companion_token_hash: bytes | None = None
    friend_data: dict[str, object] | None = None
    last_update: float = 0.0


@dataclass(slots=True)
class _Pairing:
    session_id: str
    expires_at: float
    failed_attempts: int = 0


class HostedFriendService:
    """Stores web sessions and companion snapshots in memory only."""

    def __init__(
        self,
        public_base_url: str,
        session_secret: str,
        assertion_verifier: Callable[[Mapping[str, str], str], str] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        parsed = urlsplit(public_base_url.rstrip("/"))
        try:
            parsed_port = parsed.port
        except ValueError as error:
            raise HostedAuthError("PUBLIC_BASE_URL contains an invalid port.") from error
        if (
            parsed.scheme not in ("https", "http")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed_port == 0
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            raise HostedAuthError(
                "PUBLIC_BASE_URL must be an origin such as https://lobbies.example.com."
            )
        if parsed.scheme != "https" and parsed.hostname not in (
            "localhost",
            "127.0.0.1",
            "::1",
        ):
            raise HostedAuthError("Hosted Steam sign-in requires an HTTPS public URL.")
        if len(session_secret.encode("utf-8")) < 32:
            raise HostedAuthError("SESSION_SECRET must contain at least 32 bytes.")

        self.public_base_url = f"{parsed.scheme}://{parsed.netloc}"
        self.origin = self.public_base_url
        self.secure_cookies = parsed.scheme == "https"
        self._secret = session_secret.encode("utf-8")
        self._assertion_verifier = assertion_verifier or self._verify_openid_assertion
        self._clock = clock
        self._lock = threading.RLock()
        self._sessions: dict[str, _WebSession] = {}
        self._login_states: dict[str, float] = {}
        self._pairings: dict[str, _Pairing] = {}
        self._companion_tokens: dict[bytes, str] = {}

    @classmethod
    def from_environment(cls) -> HostedFriendService | None:
        public_base_url = os.environ.get("PUBLIC_BASE_URL", "").strip()
        session_secret = os.environ.get("SESSION_SECRET", "").strip()
        if not public_base_url and not session_secret:
            return None
        if not public_base_url or not session_secret:
            raise HostedAuthError(
                "Set both PUBLIC_BASE_URL and SESSION_SECRET to enable hosted sign-in."
            )
        return cls(public_base_url, session_secret)

    def start_login(self) -> tuple[str, str]:
        state = secrets.token_urlsafe(32)
        with self._lock:
            self._purge_expired_locked()
            if len(self._login_states) >= MAX_LOGIN_STATES:
                raise HostedAuthUnavailable("Too many active Steam sign-in attempts.")
            self._login_states[state] = self._clock() + LOGIN_STATE_TTL_SECONDS

        callback = (
            f"{self.public_base_url}{OPENID_CALLBACK_PATH}?"
            f"{urlencode({'state': state})}"
        )
        parameters = {
            "openid.ns": OPENID_NS,
            "openid.mode": "checkid_setup",
            "openid.return_to": callback,
            "openid.realm": f"{self.public_base_url}/",
            "openid.identity": OPENID_IDENTIFIER_SELECT,
            "openid.claimed_id": OPENID_IDENTIFIER_SELECT,
        }
        return f"{STEAM_OPENID_ENDPOINT}?{urlencode(parameters)}", state

    def complete_login(
        self,
        parameters: Mapping[str, str],
        state_cookie: str,
    ) -> tuple[str, dict[str, object]]:
        state = parameters.get("state", "")
        if not state or not hmac.compare_digest(state, state_cookie):
            raise HostedAuthForbidden("Steam sign-in state did not match this browser.")

        with self._lock:
            self._purge_expired_locked()
            if self._login_states.pop(state, None) is None:
                raise HostedAuthForbidden("Steam sign-in state is expired or already used.")

        expected_return_to = (
            f"{self.public_base_url}{OPENID_CALLBACK_PATH}?"
            f"{urlencode({'state': state})}"
        )
        openid_parameters = {
            key: value for key, value in parameters.items() if key.startswith("openid.")
        }
        steam_id = self._assertion_verifier(openid_parameters, expected_return_to)
        if not _is_steam_id(steam_id):
            raise HostedAuthForbidden("Steam returned an invalid account identifier.")

        session = _WebSession(
            session_id=secrets.token_urlsafe(32),
            steam_id=steam_id,
            csrf_token=secrets.token_urlsafe(32),
            expires_at=self._clock() + SESSION_TTL_SECONDS,
        )
        with self._lock:
            self._purge_expired_locked()
            if len(self._sessions) >= MAX_ACTIVE_SESSIONS:
                raise HostedAuthUnavailable(
                    "The hosted service has reached its active session limit."
                )
            self._sessions[session.session_id] = session
        return self._session_cookie_value(session.session_id), {
            "mode": "hosted",
            "authenticated": True,
            "steam_id": steam_id,
            "csrf_token": session.csrf_token,
            "companion_connected": False,
        }

    def auth_status(self, session_cookie: str) -> dict[str, object]:
        with self._lock:
            self._purge_expired_locked()
            session = self._session_from_cookie_locked(session_cookie)
            if session is None:
                return {"mode": "hosted", "authenticated": False}
            return {
                "mode": "hosted",
                "authenticated": True,
                "steam_id": session.steam_id,
                "csrf_token": session.csrf_token,
                "companion_connected": self._is_companion_connected(session),
            }

    def logout(self, session_cookie: str, csrf_token: str) -> None:
        with self._lock:
            self._purge_expired_locked()
            session = self._require_session_locked(session_cookie)
            self._check_csrf(session, csrf_token)
            self._remove_session_locked(session)

    def create_pairing(
        self, session_cookie: str, csrf_token: str
    ) -> dict[str, object]:
        with self._lock:
            self._purge_expired_locked()
            session = self._require_session_locked(session_cookie)
            self._check_csrf(session, csrf_token)
            self._revoke_companion_locked(session)
            code = secrets.token_urlsafe(12)
            expires_at = self._clock() + PAIRING_TTL_SECONDS
            self._pairings[code] = _Pairing(session.session_id, expires_at)
            session.pairing_code = code
            return {
                "status": "ok",
                "pair_code": code,
                "expires_in": PAIRING_TTL_SECONDS,
                "server_url": self.public_base_url,
            }

    def claim_pairing(self, code: str, steam_id: str) -> dict[str, object]:
        if not _is_steam_id(steam_id):
            raise HostedAuthError("A valid SteamID64 is required.")
        with self._lock:
            self._purge_expired_locked()
            pairing = self._pairings.get(code)
            if pairing is None:
                raise HostedAuthForbidden("Pairing code is invalid or expired.")
            session = self._sessions.get(pairing.session_id)
            if session is None:
                self._pairings.pop(code, None)
                raise HostedAuthForbidden("The web sign-in session has expired.")
            if not hmac.compare_digest(session.steam_id, steam_id):
                pairing.failed_attempts += 1
                if pairing.failed_attempts >= 5:
                    self._pairings.pop(code, None)
                    session.pairing_code = ""
                raise HostedAuthForbidden(
                    "The companion's Steam account does not match the signed-in web account."
                )

            self._pairings.pop(code, None)
            session.pairing_code = ""
            self._revoke_companion_locked(session)
            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode("ascii")).digest()
            session.companion_token_hash = token_hash
            session.last_update = self._clock()
            self._companion_tokens[token_hash] = session.session_id
            return {
                "status": "ok",
                "access_token": token,
                "update_interval_seconds": COMPANION_UPDATE_INTERVAL_SECONDS,
            }

    def update_companion(
        self, access_token: str, payload: Mapping[str, object]
    ) -> dict[str, object]:
        token_hash = hashlib.sha256(access_token.encode("utf-8")).digest()
        with self._lock:
            self._purge_expired_locked()
            session_id = self._companion_tokens.get(token_hash)
            session = self._sessions.get(session_id or "")
            if session is None or session.companion_token_hash != token_hash:
                raise HostedAuthRequired("Companion authorization is invalid or expired.")
            expected_steam_id = session.steam_id

        friend_data = _sanitize_friend_snapshot(payload, expected_steam_id)
        friend_data["fetched_at"] = datetime.now(timezone.utc).isoformat()

        with self._lock:
            self._purge_expired_locked()
            session_id = self._companion_tokens.get(token_hash)
            session = self._sessions.get(session_id or "")
            if session is None or session.companion_token_hash != token_hash:
                raise HostedAuthRequired("Companion authorization is invalid or expired.")
            session.friend_data = friend_data
            session.last_update = self._clock()
        return {
            "status": "ok",
            "update_interval_seconds": COMPANION_UPDATE_INTERVAL_SECONDS,
        }

    def friend_data(self, session_cookie: str) -> dict[str, object]:
        with self._lock:
            self._purge_expired_locked()
            session = self._require_session_locked(session_cookie)
            connected = self._is_companion_connected(session)
            if not connected or session.friend_data is None:
                return {
                    "status": "companion_disconnected",
                    "connected": False,
                    "steam_id": session.steam_id,
                    "friends": [],
                }
            return {
                **session.friend_data,
                "connected": True,
                "last_seen_seconds": max(
                    0, int(self._clock() - session.last_update)
                ),
            }

    def disconnect_companion(
        self, session_cookie: str, csrf_token: str
    ) -> None:
        with self._lock:
            self._purge_expired_locked()
            session = self._require_session_locked(session_cookie)
            self._check_csrf(session, csrf_token)
            self._revoke_companion_locked(session)

    def stop_companion(self, access_token: str) -> None:
        token_hash = hashlib.sha256(access_token.encode("utf-8")).digest()
        with self._lock:
            self._purge_expired_locked()
            session_id = self._companion_tokens.get(token_hash)
            session = self._sessions.get(session_id or "")
            if session is None or session.companion_token_hash != token_hash:
                raise HostedAuthRequired("Companion authorization is invalid or expired.")
            self._revoke_companion_locked(session)

    def _verify_openid_assertion(
        self, parameters: Mapping[str, str], expected_return_to: str
    ) -> str:
        required = {
            "openid.ns",
            "openid.mode",
            "openid.op_endpoint",
            "openid.claimed_id",
            "openid.identity",
            "openid.return_to",
            "openid.response_nonce",
            "openid.assoc_handle",
            "openid.signed",
            "openid.sig",
        }
        if not required.issubset(parameters):
            raise HostedAuthForbidden("Steam's OpenID response is incomplete.")
        if parameters["openid.ns"] != OPENID_NS:
            raise HostedAuthForbidden("Steam's OpenID namespace is invalid.")
        if parameters["openid.mode"] != "id_res":
            raise HostedAuthForbidden("Steam did not complete sign-in.")
        if parameters["openid.op_endpoint"] != STEAM_OPENID_ENDPOINT:
            raise HostedAuthForbidden("Steam's OpenID provider endpoint is invalid.")
        if parameters["openid.return_to"] != expected_return_to:
            raise HostedAuthForbidden("Steam's OpenID callback URL did not match.")

        signed = set(parameters["openid.signed"].split(","))
        if not {
            "op_endpoint",
            "claimed_id",
            "identity",
            "return_to",
            "response_nonce",
            "assoc_handle",
        }.issubset(signed):
            raise HostedAuthForbidden("Steam's OpenID response omitted signed fields.")

        claimed_match = re.fullmatch(
            r"https://steamcommunity\.com/openid/id/([0-9]{17})",
            parameters["openid.claimed_id"],
        )
        identity_match = re.fullmatch(
            r"https://steamcommunity\.com/openid/id/([0-9]{17})",
            parameters["openid.identity"],
        )
        if (
            claimed_match is None
            or identity_match is None
            or claimed_match.group(1) != identity_match.group(1)
        ):
            raise HostedAuthForbidden("Steam's OpenID account identifier is invalid.")

        verification_parameters = {
            key: value for key, value in parameters.items()
        }
        verification_parameters["openid.mode"] = "check_authentication"
        request = Request(
            STEAM_OPENID_ENDPOINT,
            data=urlencode(verification_parameters).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with build_opener(_NoRedirectHandler()).open(request, timeout=10) as response:
                body = response.read(8192).decode("utf-8", errors="replace")
        except (OSError, URLError) as error:
            raise HostedAuthUpstreamError(
                f"Could not validate Steam sign-in: {error}"
            ) from error
        if "is_valid:true" not in body.splitlines():
            raise HostedAuthForbidden("Steam did not validate the OpenID response.")
        return claimed_match.group(1)

    def _session_cookie_value(self, session_id: str) -> str:
        signature = hmac.new(
            self._secret, session_id.encode("ascii"), hashlib.sha256
        ).digest()
        encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
        return f"{session_id}.{encoded_signature}"

    def _session_from_cookie_locked(self, cookie_value: str) -> _WebSession | None:
        session_id, separator, supplied_signature = cookie_value.partition(".")
        if not separator or not session_id or not supplied_signature:
            return None
        expected = self._session_cookie_value(session_id).partition(".")[2]
        if not hmac.compare_digest(expected, supplied_signature):
            return None
        session = self._sessions.get(session_id)
        if session is None or session.expires_at <= self._clock():
            return None
        return session

    def _require_session_locked(self, cookie_value: str) -> _WebSession:
        session = self._session_from_cookie_locked(cookie_value)
        if session is None:
            raise HostedAuthRequired("Sign in with Steam before using this feature.")
        return session

    @staticmethod
    def _check_csrf(session: _WebSession, supplied_token: str) -> None:
        if not supplied_token or not hmac.compare_digest(
            session.csrf_token, supplied_token
        ):
            raise HostedAuthForbidden("The request's CSRF token is invalid.")

    def _is_companion_connected(self, session: _WebSession) -> bool:
        return bool(
            session.companion_token_hash is not None
            and session.friend_data is not None
            and session.last_update
            and self._clock() - session.last_update <= COMPANION_STALE_SECONDS
        )

    def _revoke_companion_locked(self, session: _WebSession) -> None:
        if session.companion_token_hash is not None:
            self._companion_tokens.pop(session.companion_token_hash, None)
        if session.pairing_code:
            self._pairings.pop(session.pairing_code, None)
        session.pairing_code = ""
        session.companion_token_hash = None
        session.friend_data = None
        session.last_update = 0.0

    def _remove_session_locked(self, session: _WebSession) -> None:
        self._revoke_companion_locked(session)
        self._sessions.pop(session.session_id, None)

    def _purge_expired_locked(self) -> None:
        now = self._clock()
        for state, expiry in list(self._login_states.items()):
            if expiry <= now:
                self._login_states.pop(state, None)
        for code, pairing in list(self._pairings.items()):
            if pairing.expires_at <= now or pairing.session_id not in self._sessions:
                self._pairings.pop(code, None)
        for session in list(self._sessions.values()):
            if session.expires_at <= now:
                self._remove_session_locked(session)
            elif session.companion_token_hash is not None and session.last_update:
                stale_after = (
                    COMPANION_STALE_SECONDS
                    if session.friend_data is not None
                    else COMPANION_CONNECT_TIMEOUT_SECONDS
                )
                if now - session.last_update > stale_after:
                    self._revoke_companion_locked(session)


def _is_steam_id(value: str) -> bool:
    return bool(
        isinstance(value, str)
        and _STEAM_ID_RE.fullmatch(value)
        and 0 < int(value) <= 0xFFFFFFFFFFFFFFFF
    )


def _sanitize_friend_snapshot(
    payload: Mapping[str, object], expected_steam_id: str
) -> dict[str, object]:
    if payload.get("status") != "ok":
        raise HostedAuthError("The companion sent an unsuccessful friend snapshot.")
    account = payload.get("account")
    if not isinstance(account, dict) or account.get("steam_id") != expected_steam_id:
        raise HostedAuthForbidden("Companion data does not belong to this Steam account.")
    account_name = account.get("name", "")
    if not isinstance(account_name, str) or len(account_name) > 256:
        raise HostedAuthError("The companion sent an invalid account name.")

    friend_count = payload.get("friend_count")
    raw_friends = payload.get("friends")
    if (
        not isinstance(friend_count, int)
        or isinstance(friend_count, bool)
        or not 0 <= friend_count <= 100_000
        or not isinstance(raw_friends, list)
        or len(raw_friends) > MAX_FRIENDS
    ):
        raise HostedAuthError("The companion sent an invalid friends list.")

    friends: list[dict[str, object]] = []
    for raw_friend in raw_friends:
        if not isinstance(raw_friend, dict):
            raise HostedAuthError("The companion sent an invalid friend entry.")
        steam_id = raw_friend.get("steam_id")
        name = raw_friend.get("name", "")
        if not _is_steam_id(steam_id):
            raise HostedAuthError("The companion sent an invalid friend SteamID64.")
        if not isinstance(name, str) or len(name) > 256:
            raise HostedAuthError("The companion sent an invalid friend name.")

        avatar = raw_friend.get("avatar_rgba", "")
        width = raw_friend.get("avatar_width", 0)
        height = raw_friend.get("avatar_height", 0)
        if (
            not isinstance(avatar, str)
            or len(avatar) > (MAX_AVATAR_BYTES * 4 // 3) + 8
            or not isinstance(width, int)
            or isinstance(width, bool)
            or not isinstance(height, int)
            or isinstance(height, bool)
            or not 0 <= width <= 512
            or not 0 <= height <= 512
        ):
            raise HostedAuthError("The companion sent an invalid avatar.")
        if avatar:
            try:
                decoded_avatar = base64.b64decode(avatar, validate=True)
            except (ValueError, binascii.Error) as error:
                raise HostedAuthError("The companion sent an invalid avatar.") from error
            if (
                len(decoded_avatar) > MAX_AVATAR_BYTES
                or len(decoded_avatar) != width * height * 4
            ):
                raise HostedAuthError("The companion sent an invalid avatar size.")

        raw_presence = raw_friend.get("presence", {})
        if not isinstance(raw_presence, dict):
            raise HostedAuthError("The companion sent invalid friend presence.")
        presence: dict[str, str] = {}
        for key in ("country", "year"):
            value = raw_presence.get(key)
            if value is not None:
                if not isinstance(value, str) or len(value) > 256:
                    raise HostedAuthError("The companion sent invalid friend presence.")
                presence[key] = value

        lobby_id = raw_friend.get("lobby_id", "")
        if (
            not isinstance(lobby_id, str)
            or (lobby_id and (not lobby_id.isascii() or not lobby_id.isdecimal()))
            or len(lobby_id) > 20
        ):
            raise HostedAuthError("The companion sent an invalid lobby ID.")

        raw_metadata = raw_friend.get("lobby_metadata", {})
        if (
            not isinstance(raw_metadata, dict)
            or len(raw_metadata) > MAX_FRIEND_LOBBY_METADATA_ITEMS
        ):
            raise HostedAuthError("The companion sent invalid lobby metadata.")
        metadata: dict[str, str] = {}
        for key, value in raw_metadata.items():
            if (
                not isinstance(key, str)
                or len(key) > MAX_FRIEND_LOBBY_METADATA_KEY_LENGTH
                or not isinstance(value, str)
                or len(value) > MAX_FRIEND_LOBBY_METADATA_VALUE_LENGTH
            ):
                raise HostedAuthError("The companion sent invalid lobby metadata.")
            metadata[key] = value

        metadata_error = raw_friend.get("lobby_metadata_error", "")
        if not isinstance(metadata_error, str) or len(metadata_error) > 1024:
            raise HostedAuthError("The companion sent an invalid metadata error.")
        friends.append(
            {
                "steam_id": steam_id,
                "name": name,
                "avatar_rgba": avatar,
                "avatar_width": width,
                "avatar_height": height,
                "presence": presence,
                "lobby_id": lobby_id,
                "lobby_metadata": metadata,
                "lobby_metadata_error": metadata_error,
            }
        )

    return {
        "status": "ok",
        "account": {"steam_id": expected_steam_id, "name": account_name},
        "friend_count": friend_count,
        "friends": friends,
    }


def cookie_header(
    name: str,
    value: str,
    *,
    secure: bool,
    max_age: int,
) -> str:
    attributes = [
        f"{name}={value}",
        "Path=/",
        f"Max-Age={max_age}",
        "HttpOnly",
        "SameSite=Lax",
    ]
    if secure:
        attributes.append("Secure")
    return "; ".join(attributes)


def clear_cookie_header(name: str, *, secure: bool) -> str:
    return cookie_header(name, "", secure=secure, max_age=0)
