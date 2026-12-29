"""Local HTTP server and serialized Steamworks worker for the configured game."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime, timezone
from html import escape
from html.parser import HTMLParser
from http.cookies import CookieError, SimpleCookie
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPException
import ipaddress
import json
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

try:
    from .steam_client import (
        SteamClient,
        SteamRequestTimeout,
        SteamworksError,
    )
    from .web_auth import (
        LOGIN_STATE_COOKIE,
        MAX_COMPANION_BODY_BYTES,
        SESSION_COOKIE,
        HostedAuthError,
        HostedFriendService,
        clear_cookie_header,
        cookie_header,
    )
except ImportError:
    from steam_client import (
        SteamClient,
        SteamRequestTimeout,
        SteamworksError,
    )
    from web_auth import (
        LOGIN_STATE_COOKIE,
        MAX_COMPANION_BODY_BYTES,
        SESSION_COOKIE,
        HostedAuthError,
        HostedFriendService,
        clear_cookie_header,
        cookie_header,
    )


def _resolve_static_dir() -> Path:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "static")
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "static")
    candidates.append(Path(__file__).resolve().parent / "static")
    candidates.append(Path(sys.prefix) / "hoi4lobby" / "static")
    for entry in sys.path:
        if entry:
            candidates.append(Path(entry) / "hoi4lobby" / "static")
    candidates.append(Path(__file__).resolve().parent / "static")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return candidates[-1]


STATIC_DIR = _resolve_static_dir()
INDEX_PATH = STATIC_DIR / "index.html"
DEFAULT_GAME_APP_ID = 394360
DEFAULT_GAME_NAME = "Hearts of Iron IV"
STEAM_PROFILE_HOSTS = frozenset({"steamcommunity.com", "www.steamcommunity.com"})
MAX_PUBLIC_PROFILE_HTML_BYTES = 2 * 1024 * 1024
PUBLIC_PROFILE_TIMEOUT_SECONDS = 8


class PublicSteamProfileError(RuntimeError):
    """Raised when a public Steam profile cannot be safely inspected."""


class _SteamCommunityRedirectHandler(HTTPRedirectHandler):
    def redirect_request(
        self,
        request: Request,
        response: Any,
        code: int,
        message: str,
        headers: Any,
        new_url: str,
    ) -> Request | None:
        try:
            target = urlparse(new_url)
        except ValueError as error:
            raise URLError("Steam Community returned an invalid redirect.") from error
        if (
            target.scheme.lower() != "https"
            or target.hostname not in STEAM_PROFILE_HOSTS
        ):
            raise URLError("Steam Community redirected to an unsupported host.")
        return super().redirect_request(
            request, response, code, message, headers, new_url
        )


class _SteamJoinGameAnchorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.join_game_hrefs: list[str] = []
        self._active_href: str | None = None
        self._active_text: list[str] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        if tag.lower() == "a" and self._active_href is None:
            attributes = dict(attrs)
            href = attributes.get("href")
            if href:
                self._active_href = href
                self._active_text = [
                    attributes.get("aria-label") or "",
                    attributes.get("title") or "",
                ]

    def handle_data(self, data: str) -> None:
        if self._active_href is not None:
            self._active_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "a" or self._active_href is None:
            return
        label = " ".join(self._active_text).casefold()
        if "join game" in label:
            self.join_game_hrefs.append(self._active_href)
        self._active_href = None
        self._active_text = []


def _parse_join_lobby_uri(href: str) -> dict[str, str] | None:
    if len(href) > 512:
        return None
    try:
        parsed = urlsplit(href)
    except ValueError:
        return None
    if (
        parsed.scheme.lower() != "steam"
        or parsed.netloc.lower() != "joinlobby"
        or parsed.query
        or parsed.fragment
    ):
        return None

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) not in (2, 3):
        return None
    if any(not part.isascii() or not part.isdecimal() for part in parts):
        return None
    app_id, lobby_id = int(parts[0]), int(parts[1])
    if not 0 < app_id <= 0xFFFFFFFF or not 0 < lobby_id <= 0xFFFFFFFFFFFFFFFF:
        return None

    owner_steam_id = ""
    if len(parts) == 3:
        owner_value = int(parts[2])
        if not 0 < owner_value <= 0xFFFFFFFFFFFFFFFF:
            return None
        owner_steam_id = str(owner_value)

    join_url = f"steam://joinlobby/{app_id}/{lobby_id}"
    if owner_steam_id:
        join_url += f"/{owner_steam_id}"
    return {
        "app_id": str(app_id),
        "lobby_id": str(lobby_id),
        "owner_steam_id": owner_steam_id,
        "join_url": join_url,
    }


def _extract_public_join_game_link(
    html: str, expected_app_id: int
) -> dict[str, str] | None:
    parser = _SteamJoinGameAnchorParser()
    parser.feed(html)
    parser.close()

    matches: dict[str, dict[str, str]] = {}
    for href in parser.join_game_hrefs:
        lobby = _parse_join_lobby_uri(href)
        if lobby is None or int(lobby["app_id"]) != expected_app_id:
            continue
        matches[lobby["join_url"]] = lobby

    if len(matches) > 1:
        raise PublicSteamProfileError(
            "The public profile has multiple JOIN GAME links for this game."
        )
    return next(iter(matches.values()), None)


def fetch_public_profile_join_game(
    steam_id: int, expected_app_id: int
) -> dict[str, str] | None:
    profile_url = f"https://steamcommunity.com/profiles/{steam_id}/"
    request = Request(profile_url, headers={"Accept": "text/html"})
    opener = build_opener(_SteamCommunityRedirectHandler())
    try:
        with opener.open(
            request, timeout=PUBLIC_PROFILE_TIMEOUT_SECONDS
        ) as response:
            final_url = urlparse(response.geturl())
            if (
                final_url.scheme.lower() != "https"
                or final_url.hostname not in STEAM_PROFILE_HOSTS
            ):
                raise PublicSteamProfileError(
                    "Steam Community redirected to an unsupported host."
                )
            content_type = response.headers.get_content_type()
            if content_type not in ("text/html", "application/xhtml+xml"):
                raise PublicSteamProfileError(
                    "Steam Community returned an unexpected profile format."
                )
            content_length = response.headers.get("Content-Length", "")
            if (
                isinstance(content_length, str)
                and content_length.isascii()
                and content_length.isdecimal()
                and len(content_length) <= 10
                and int(content_length) > MAX_PUBLIC_PROFILE_HTML_BYTES
            ):
                raise PublicSteamProfileError(
                    "The Steam Community profile page is too large to inspect."
                )
            body = response.read(MAX_PUBLIC_PROFILE_HTML_BYTES + 1)
            if len(body) > MAX_PUBLIC_PROFILE_HTML_BYTES:
                raise PublicSteamProfileError(
                    "The Steam Community profile page is too large to inspect."
                )
            encoding = response.headers.get_content_charset() or "utf-8"
    except HTTPError as error:
        if error.code == HTTPStatus.NOT_FOUND:
            return None
        raise PublicSteamProfileError(
            f"Steam Community returned HTTP {error.code}."
        ) from error
    except URLError as error:
        raise PublicSteamProfileError(
            f"Could not retrieve the public Steam profile: {error.reason}"
        ) from error
    except TimeoutError as error:
        raise PublicSteamProfileError(
            "Steam Community did not respond before the profile lookup timed out."
        ) from error
    except HTTPException as error:
        raise PublicSteamProfileError(
            "Steam Community returned an invalid HTTP response."
        ) from error
    except OSError as error:
        raise PublicSteamProfileError(
            f"Could not retrieve the public Steam profile: {error}"
        ) from error

    try:
        profile_html = body.decode(encoding, errors="replace")
    except LookupError as error:
        raise PublicSteamProfileError(
            "Steam Community returned an unsupported profile encoding."
        ) from error
    return _extract_public_join_game_link(profile_html, expected_app_id)


class LobbyService:
    """Runs SteamClient on a single dedicated thread and caches lobby snapshots."""

    def __init__(
        self,
        client_factory: Callable[[], SteamClient] = SteamClient,
        static_index_path: Path = INDEX_PATH,
        game_config_directory: Path | None = None,
    ) -> None:
        self._client_factory = client_factory
        self._static_index_path = static_index_path
        self._game_config_directory = game_config_directory
        self._lock = threading.Lock()
        self._requests: queue.Queue[
            tuple[Future[Any], Callable[[SteamClient], Any]] | None
        ] = queue.Queue()
        self._inflight: Future[dict[str, Any]] | None = None
        self._snapshot: dict[str, Any] | None = None
        self._profile_cache: dict[str, dict[str, Any]] = {}
        self._game_name: str | None = None
        self._app_id: int | None = None
        self._ready = threading.Event()
        self._startup_error: BaseException | None = None
        self._closed = False
        self._worker = threading.Thread(
            target=self._run_worker,
            name="steamworks-lobby-worker",
            daemon=True,
        )

    @property
    def index_path(self) -> Path:
        return self._static_index_path

    @property
    def game_name(self) -> str:
        return self._game_name or "Configured game"

    @property
    def app_id(self) -> int | None:
        return self._app_id

    def start(self) -> None:
        self._worker.start()
        self._ready.wait()
        if self._game_config_directory is None:
            self._game_config_directory = Path.cwd()
        if self._startup_error is not None:
            raise self._startup_error

    def save_game_config(self, app_id: int, game_name: str) -> None:
        if not 0 < app_id <= 0xFFFFFFFF:
            raise ValueError("AppID must be a positive 32-bit integer.")
        if not game_name or len(game_name) > 100:
            raise ValueError("Game name must contain 1 to 100 characters.")

        config_directory = self._game_config_directory or Path.cwd()
        with self._lock:
            try:
                (config_directory / "steam_appid.txt").write_text(
                    f"{app_id}\n", encoding="ascii"
                )
                (config_directory / "game_name.txt").write_text(
                    f"{game_name}\n", encoding="utf-8"
                )
            except (OSError, UnicodeError) as error:
                raise SteamworksError(
                    f"Could not save game configuration in {config_directory}: {error}"
                ) from error

    def reset_to_default_game(self) -> bool:
        config_directory = self._game_config_directory or Path.cwd()
        try:
            current_app_id = int(
                (config_directory / "steam_appid.txt")
                .read_text(encoding="ascii")
                .strip()
            )
            current_game_name = (
                config_directory / "game_name.txt"
            ).read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError, ValueError):
            current_app_id = None
            current_game_name = ""

        if (
            current_app_id == DEFAULT_GAME_APP_ID
            and current_game_name == DEFAULT_GAME_NAME
        ):
            return False
        self.save_game_config(DEFAULT_GAME_APP_ID, DEFAULT_GAME_NAME)
        return True

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            inflight = self._inflight
        self._requests.put(None)
        # Do not relaunch while the worker still owns the Steamworks session.
        self._worker.join()
        if inflight is not None and not inflight.done():
            inflight.set_exception(SteamworksError("Lobby service is shutting down."))

    def get_snapshot(self, force_refresh: bool = False) -> dict[str, Any]:
        future: Future[dict[str, Any]] | None = None
        with self._lock:
            if self._closed:
                raise SteamworksError("Lobby service is closed.")
            if not force_refresh and self._snapshot is not None:
                return dict(self._snapshot)
            if self._inflight is None:
                self._inflight = Future()
                self._requests.put((self._inflight, self._execute_query))
            future = self._inflight
        return dict(future.result())

    def join_lobby(self, lobby_id: int) -> dict[str, Any]:
        if not isinstance(lobby_id, int) or isinstance(lobby_id, bool):
            raise ValueError("Lobby ID must be an integer.")
        if not 0 < lobby_id <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Lobby ID must be a positive 64-bit integer.")

        future: Future[dict[str, Any]] = Future()

        def execute_join(client: SteamClient) -> dict[str, Any]:
            joined, message = client.join_lobby(lobby_id)
            return {
                "status": "ok" if joined else "rejected",
                "joined": joined,
                "lobby_id": str(lobby_id),
                "message": message,
            }

        with self._lock:
            if self._closed:
                raise SteamworksError("Lobby service is closed.")
            self._requests.put((future, execute_join))
        return future.result()

    def inspect_lobby(self, lobby_id: int) -> dict[str, Any]:
        if not isinstance(lobby_id, int) or isinstance(lobby_id, bool):
            raise ValueError("Lobby ID must be an integer.")
        if not 0 < lobby_id <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Lobby ID must be a positive 64-bit integer.")

        future: Future[dict[str, Any]] = Future()

        def execute_inspection(client: SteamClient) -> dict[str, Any]:
            return client.inspect_lobby(lobby_id)

        with self._lock:
            if self._closed:
                raise SteamworksError("Lobby service is closed.")
            self._requests.put((future, execute_inspection))
        return future.result()

    def get_friend_lobbies(self) -> dict[str, Any]:
        future: Future[dict[str, Any]] = Future()

        def execute_friend_query(client: SteamClient) -> dict[str, Any]:
            return client.get_friend_lobbies()

        with self._lock:
            if self._closed:
                raise SteamworksError("Lobby service is closed.")
            self._requests.put((future, execute_friend_query))
        return future.result()

    def get_steam_profile(self, steam_id: int) -> dict[str, Any]:
        key = str(steam_id)
        with self._lock:
            cached = self._profile_cache.get(key)
            if cached is not None:
                return dict(cached)

            future: Future[dict[str, Any]] = Future()

            def execute_profile(client: SteamClient) -> dict[str, Any]:
                profile = client.get_profile_info(steam_id)
                return {
                    "status": "ok",
                    "steam_id": key,
                    **profile,
                }

            if self._closed:
                raise SteamworksError("Lobby service is closed.")
            self._requests.put((future, execute_profile))
        profile = future.result()
        with self._lock:
            self._profile_cache[key] = dict(profile)
        return dict(profile)

    def _run_worker(self) -> None:
        client: SteamClient | None = None
        try:
            client = self._client_factory()
            self._game_name = client.game_name
            self._app_id = client.app_id
            client.initialize()
        except BaseException as error:  # noqa: BLE001 - propagate exact startup failure
            self._startup_error = error
            if client is not None:
                client.close()
            self._ready.set()
            return

        self._ready.set()
        try:
            while True:
                request = self._requests.get()
                if request is None:
                    break
                future, operation = request
                try:
                    result = operation(client)
                except Exception as error:
                    with self._lock:
                        if future is self._inflight:
                            self._inflight = None
                    if not future.done():
                        future.set_exception(error)
                else:
                    with self._lock:
                        if future is self._inflight:
                            self._snapshot = result
                            self._inflight = None
                    if not future.done():
                        future.set_result(result)
        finally:
            if client is not None:
                client.close()

    def _execute_query(self, client: SteamClient) -> dict[str, Any]:
        started = time.perf_counter()
        previous_lobbies = self._snapshot["lobbies"] if self._snapshot else []
        try:
            lobbies = client.query_lobbies_sync()
            duration_ms = round((time.perf_counter() - started) * 1000)
            serialized = [lobby.to_dict() for lobby in lobbies]
            return {
                "status": "ok",
                "error": None,
                "count": len(serialized),
                "lobbies": serialized,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "duration_ms": duration_ms,
                "stale": False,
            }
        except SteamRequestTimeout as error:
            duration_ms = round((time.perf_counter() - started) * 1000)
            return {
                "status": "timeout",
                "error": f"{client.game_name}: {error}",
                "count": len(previous_lobbies),
                "lobbies": list(previous_lobbies),
                "fetched_at": (
                    self._snapshot["fetched_at"]
                    if self._snapshot
                    else datetime.now(timezone.utc).isoformat()
                ),
                "duration_ms": duration_ms,
                "stale": bool(previous_lobbies),
            }
        except (SteamworksError, ValueError) as error:
            duration_ms = round((time.perf_counter() - started) * 1000)
            return {
                "status": "error",
                "error": f"{client.game_name}: {error}",
                "count": len(previous_lobbies),
                "lobbies": list(previous_lobbies),
                "fetched_at": (
                    self._snapshot["fetched_at"]
                    if self._snapshot
                    else datetime.now(timezone.utc).isoformat()
                ),
                "duration_ms": duration_ms,
                "stale": bool(previous_lobbies),
            }


class LobbyHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: LobbyService,
        auth_service: HostedFriendService | None = None,
    ) -> None:
        self.service = service
        self.auth_service = auth_service
        self._restart_requested = threading.Event()
        self._restart_lock = threading.Lock()
        self._launch_game_requested = False
        self.game_launch_status = "not_requested"
        super().__init__(server_address, LobbyRequestHandler)

    @property
    def restart_requested(self) -> bool:
        return self._restart_requested.is_set()

    @property
    def launch_game_requested(self) -> bool:
        return self._launch_game_requested

    def request_restart(self, *, launch_game: bool = False) -> None:
        with self._restart_lock:
            if self._restart_requested.is_set():
                self._launch_game_requested = (
                    self._launch_game_requested or launch_game
                )
                return
            self._launch_game_requested = launch_game
            self._restart_requested.set()
        threading.Thread(target=self.shutdown, daemon=True).start()


class LobbyRequestHandler(BaseHTTPRequestHandler):
    server: LobbyHTTPServer

    def log_message(self, format: str, *args: object) -> None:
        # Suppress default stderr access logs on every auto-refresh poll.
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self._serve_index()
            return
        if parsed.path == "/api/lobbies":
            params = parse_qs(parsed.query)
            refresh_arg = params.get("refresh", ["0"])[0].lower()
            force_refresh = refresh_arg in ("1", "true", "yes")
            self._serve_lobbies(force_refresh=force_refresh)
            return
        if parsed.path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "app_id": self.server.service.app_id,
                    "game_name": self.server.service.game_name,
                    "game_launch_status": self.server.game_launch_status,
                },
            )
            return
        if parsed.path == "/api/auth/status":
            self._serve_auth_status()
            return
        if parsed.path == "/auth/steam/login":
            self._start_steam_login()
            return
        if parsed.path == "/auth/steam/callback":
            try:
                query = parse_qs(
                    parsed.query,
                    keep_blank_values=True,
                    max_num_fields=64,
                )
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Too many sign-in fields."})
                return
            self._complete_steam_login(query)
            return
        if parsed.path == "/api/companion/data":
            self._serve_companion_data()
            return
        if parsed.path == "/api/steam/friends/lobbies":
            if not self._is_local_request():
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {
                        "status": "error",
                        "error": "Friend presence is available only from this PC.",
                    },
                )
                return
            self._serve_friend_lobbies()
            return
        if parsed.path.startswith("/api/steam/profile/"):
            raw_steam_id = parsed.path.removeprefix("/api/steam/profile/")
            if not raw_steam_id.isascii() or not raw_steam_id.isdecimal():
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"status": "error", "error": "A numeric Steam ID is required."},
                )
                return
            self._serve_steam_profile(int(raw_steam_id))
            return
        static_assets = {
            "/assets/dashboard.css": (
                "dashboard.css",
                "text/css",
            ),
            "/assets/dashboard.js": (
                "dashboard.js",
                "application/javascript",
            ),
            "/favicon.ico": (
                "assets/undead_cowboy_favicon.ico",
                "image/x-icon",
            ),
            "/assets/undead_cowboy_favicon.ico": (
                "assets/undead_cowboy_favicon.ico",
                "image/x-icon",
            ),
            "/assets/undead_cowboy_logo.png": (
                "assets/undead_cowboy_logo.png",
                "image/png",
            ),
        }
        if parsed.path in static_assets:
            filename, content_type = static_assets[parsed.path]
            self._serve_static_asset(filename, content_type)
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def _is_local_request(self) -> bool:
        try:
            if not ipaddress.ip_address(self.client_address[0]).is_loopback:
                return False
        except ValueError:
            return False

        origin = self.headers.get("Origin")
        if not origin:
            return True
        origin_host = urlparse(origin).hostname
        if origin_host is None:
            return False
        try:
            return ipaddress.ip_address(origin_host).is_loopback
        except ValueError:
            return origin_host.lower() == "localhost"

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/api/refresh", "/api/lobbies/refresh"):
            self._serve_lobbies(force_refresh=True)
            return
        if parsed.path == "/api/auth/logout":
            self._serve_logout()
            return
        if parsed.path == "/api/companion/pair":
            self._serve_create_pairing()
            return
        if parsed.path == "/api/companion/claim":
            self._serve_claim_pairing()
            return
        if parsed.path == "/api/companion/update":
            self._serve_companion_update()
            return
        if parsed.path == "/api/companion/stop":
            self._serve_companion_stop()
            return
        if parsed.path == "/api/companion/disconnect":
            self._serve_companion_disconnect()
            return
        if parsed.path == "/api/steam/profile/join-game":
            self._serve_public_profile_join_game()
            return
        if parsed.path == "/api/join":
            self._serve_join()
            return
        if parsed.path == "/api/inspect":
            self._serve_inspect()
            return
        if parsed.path == "/api/game":
            if not self._is_local_request():
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {
                        "status": "error",
                        "error": "Game settings can only be changed from this PC.",
                    },
                )
                return
            self._serve_game_config()
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def _serve_auth_status(self) -> None:
        if self.server.auth_service is None:
            self._send_json(HTTPStatus.OK, {"mode": "local", "authenticated": False})
            return
        self._send_json(
            HTTPStatus.OK,
            self.server.auth_service.auth_status(
                self._get_cookie(SESSION_COOKIE)
            ),
        )

    def _start_steam_login(self) -> None:
        if self.server.auth_service is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"status": "error", "error": "Hosted Steam sign-in is not configured."},
            )
            return
        try:
            location, state = self.server.auth_service.start_login()
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header(
            "Set-Cookie",
            cookie_header(
                LOGIN_STATE_COOKIE,
                state,
                secure=self.server.auth_service.secure_cookies,
                max_age=300,
            ),
        )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _complete_steam_login(self, query: dict[str, list[str]]) -> None:
        if self.server.auth_service is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"status": "error", "error": "Hosted Steam sign-in is not configured."},
            )
            return
        if any(len(values) != 1 for values in query.values()):
            self._send_auth_error(HostedAuthError("Steam returned duplicate sign-in fields."))
            return
        parameters = {key: values[0] for key, values in query.items()}
        try:
            session_cookie, _ = self.server.auth_service.complete_login(
                parameters,
                self._get_cookie(LOGIN_STATE_COOKIE),
            )
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", "/")
        self.send_header(
            "Set-Cookie",
            cookie_header(
                SESSION_COOKIE,
                session_cookie,
                secure=self.server.auth_service.secure_cookies,
                max_age=12 * 60 * 60,
            ),
        )
        self.send_header(
            "Set-Cookie",
            clear_cookie_header(
                LOGIN_STATE_COOKIE,
                secure=self.server.auth_service.secure_cookies,
            ),
        )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _serve_logout(self) -> None:
        service = self.server.auth_service
        if service is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Hosted sign-in is disabled."})
            return
        if not self._is_expected_origin():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid request origin."})
            return
        try:
            service.logout(
                self._get_cookie(SESSION_COOKIE),
                self.headers.get("X-CSRF-Token", ""),
            )
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header(
            "Set-Cookie",
            clear_cookie_header(SESSION_COOKIE, secure=service.secure_cookies),
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _serve_create_pairing(self) -> None:
        service = self.server.auth_service
        if service is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Hosted sign-in is disabled."})
            return
        if not self._is_expected_origin():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid request origin."})
            return
        try:
            payload = service.create_pairing(
                self._get_cookie(SESSION_COOKIE),
                self.headers.get("X-CSRF-Token", ""),
            )
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self._send_json(HTTPStatus.OK, payload)

    def _serve_claim_pairing(self) -> None:
        service = self.server.auth_service
        if service is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Hosted sign-in is disabled."})
            return
        if self.headers.get("Origin") and not self._is_expected_origin():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid request origin."})
            return
        body = self._read_json_body(4096)
        if body is None:
            return
        code = body.get("pair_code")
        steam_id = body.get("steam_id")
        if not isinstance(code, str) or not isinstance(steam_id, str):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "error": "pair_code and steam_id are required."},
            )
            return
        try:
            payload = service.claim_pairing(code, steam_id)
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self._send_json(HTTPStatus.OK, payload)

    def _serve_companion_update(self) -> None:
        service = self.server.auth_service
        if service is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Hosted sign-in is disabled."})
            return
        if self.headers.get("Origin"):
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"status": "error", "error": "Companion updates must be sent by the local agent."},
            )
            return
        authorization = self.headers.get("Authorization", "")
        scheme, separator, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not separator or not token or len(token) > 256:
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"status": "error", "error": "Companion authorization is required."},
            )
            return
        body = self._read_json_body(MAX_COMPANION_BODY_BYTES)
        if body is None:
            return
        try:
            payload = service.update_companion(token, body)
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self._send_json(HTTPStatus.OK, payload)

    def _serve_companion_stop(self) -> None:
        service = self.server.auth_service
        if service is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Hosted sign-in is disabled."})
            return
        authorization = self.headers.get("Authorization", "")
        scheme, separator, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not separator or not token or len(token) > 256:
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"status": "error", "error": "Companion authorization is required."},
            )
            return
        try:
            service.stop_companion(token)
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self._send_json(HTTPStatus.OK, {"status": "ok"})

    def _serve_companion_disconnect(self) -> None:
        service = self.server.auth_service
        if service is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Hosted sign-in is disabled."})
            return
        if not self._is_expected_origin():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid request origin."})
            return
        try:
            service.disconnect_companion(
                self._get_cookie(SESSION_COOKIE),
                self.headers.get("X-CSRF-Token", ""),
            )
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self._send_json(HTTPStatus.OK, {"status": "ok"})

    def _serve_companion_data(self) -> None:
        service = self.server.auth_service
        if service is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"status": "error", "error": "Hosted sign-in is disabled."},
            )
            return
        try:
            payload = service.friend_data(self._get_cookie(SESSION_COOKIE))
        except HostedAuthError as error:
            self._send_auth_error(error)
            return
        self._send_json(HTTPStatus.OK, payload)

    def _get_cookie(self, name: str) -> str:
        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        morsel = cookies.get(name)
        return morsel.value if morsel is not None else ""

    def _read_json_body(self, max_bytes: int) -> dict[str, Any] | None:
        content_length = self.headers.get("Content-Length", "")
        if not content_length.isascii() or not content_length.isdecimal():
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "A valid JSON body is required."})
            return None
        if len(content_length) > 10 or int(content_length) > max_bytes:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": "Request body is too large."},
            )
            return None
        try:
            body = json.loads(self.rfile.read(int(content_length)))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Request body must be valid JSON."})
            return None
        if not isinstance(body, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Request body must be a JSON object."})
            return None
        return body

    def _is_expected_origin(self) -> bool:
        service = self.server.auth_service
        origin = self.headers.get("Origin")
        if service is None or not origin:
            return False
        parsed = urlparse(origin)
        return (
            parsed.scheme in ("https", "http")
            and parsed.netloc == urlparse(service.origin).netloc
            and parsed.scheme == urlparse(service.origin).scheme
            and not parsed.path
            and not parsed.params
            and not parsed.query
            and not parsed.fragment
        )

    def _send_auth_error(self, error: HostedAuthError) -> None:
        self._send_json(
            HTTPStatus(error.status_code),
            {"status": "error", "error": str(error)},
        )

    def _serve_index(self) -> None:
        index_path = self.server.service.index_path
        try:
            page = index_path.read_text(encoding="utf-8")
        except OSError as error:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": f"Could not load UI template: {error}"},
            )
            return
        body = (
            page.replace("__GAME_NAME__", escape(self.server.service.game_name))
            .replace("__APP_ID__", str(self.server.service.app_id or ""))
            .replace(
                "__GAME_NAME_JSON__",
                json.dumps(self.server.service.game_name).replace("<", "\\u003c"),
            )
            .encode("utf-8")
        )
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _serve_static_asset(self, filename: str, content_type: str) -> None:
        asset_path = self.server.service.index_path.parent / filename
        if not asset_path.is_file():
            asset_path = STATIC_DIR / filename
        try:
            body = asset_path.read_bytes()
        except OSError as error:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": f"Could not load static asset: {error}"},
            )
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        self.wfile.write(body)

    def _serve_lobbies(self, force_refresh: bool) -> None:
        try:
            payload = self.server.service.get_snapshot(force_refresh=force_refresh)
        except (SteamworksError, ValueError) as error:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {
                    "status": "error",
                    "error": str(error),
                    "count": 0,
                    "lobbies": [],
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                    "duration_ms": 0,
                    "stale": False,
                },
            )
            return

        status_map = {
            "ok": HTTPStatus.OK,
            "timeout": HTTPStatus.GATEWAY_TIMEOUT,
            "error": HTTPStatus.SERVICE_UNAVAILABLE,
        }
        http_status = status_map.get(payload.get("status", "ok"), HTTPStatus.OK)
        self._send_json(http_status, payload)

    def _serve_friend_lobbies(self) -> None:
        try:
            payload = self.server.service.get_friend_lobbies()
        except (SteamworksError, ValueError) as error:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"status": "error", "error": str(error), "friends": []},
            )
            return

        payload["fetched_at"] = datetime.now(timezone.utc).isoformat()
        self._send_json(HTTPStatus.OK, payload)

    def _serve_public_profile_join_game(self) -> None:
        if not self._is_local_request():
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {
                    "status": "error",
                    "error": "Public profile lobby lookup is available only from this PC.",
                },
            )
            return

        body = self._read_json_body(1024)
        if body is None:
            return
        raw_steam_id = body.get("steam_id")
        if not isinstance(raw_steam_id, (str, int)) or isinstance(raw_steam_id, bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "error": "A numeric SteamID64 is required."},
            )
            return
        steam_id_text = str(raw_steam_id).strip()
        if (
            len(steam_id_text) != 17
            or not steam_id_text.isascii()
            or not steam_id_text.isdecimal()
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "error": "Enter a 17-digit SteamID64."},
            )
            return
        steam_id = int(steam_id_text)
        if not 0 < steam_id <= 0xFFFFFFFFFFFFFFFF:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "error": "The SteamID64 is outside the valid range."},
            )
            return

        app_id = self.server.service.app_id
        if app_id is None or not 0 < app_id <= 0xFFFFFFFF:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"status": "error", "error": "The configured game AppID is unavailable."},
            )
            return
        try:
            lobby = fetch_public_profile_join_game(steam_id, app_id)
        except PublicSteamProfileError as error:
            self._send_json(
                HTTPStatus.BAD_GATEWAY,
                {"status": "error", "error": str(error)},
            )
            return
        if lobby is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {
                    "status": "not_found",
                    "error": (
                        "No public JOIN GAME link for the configured game was found "
                        "on that profile."
                    ),
                },
            )
            return

        self._send_json(
            HTTPStatus.OK,
            {
                "status": "ok",
                "steam_id": steam_id_text,
                "app_id": lobby["app_id"],
                "lobby_id": lobby["lobby_id"],
                "owner_steam_id": lobby["owner_steam_id"],
                "join_url": lobby["join_url"],
            },
        )

    def _serve_steam_profile(self, steam_id: int) -> None:
        if steam_id <= 0 or steam_id > 0xFFFFFFFFFFFFFFFF:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "error": "A valid Steam ID is required."},
            )
            return
        try:
            payload = self.server.service.get_steam_profile(steam_id)
        except (SteamworksError, ValueError) as error:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"status": "error", "error": str(error)},
            )
            return
        self._send_json(HTTPStatus.OK, payload)

    def _serve_join(self) -> None:
        self._serve_lobby_action(self.server.service.join_lobby, "join")

    def _serve_inspect(self) -> None:
        self._serve_lobby_action(self.server.service.inspect_lobby, "inspect")

    def _serve_game_config(self) -> None:
        body = self._read_json_body(4096)
        if body is None:
            return

        raw_app_id = body.get("app_id")
        if isinstance(raw_app_id, bool) or not isinstance(raw_app_id, (str, int)):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "error": "A numeric Steam AppID is required."},
            )
            return
        app_id_text = str(raw_app_id).strip()
        if not app_id_text.isascii() or not app_id_text.isdecimal():
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "error": "A numeric Steam AppID is required."},
            )
            return
        app_id = int(app_id_text)
        if not 0 < app_id <= 0xFFFFFFFF:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "status": "error",
                    "error": "Steam AppID must be a positive 32-bit integer.",
                },
            )
            return

        game_name = body.get("game_name")
        if (
            not isinstance(game_name, str)
            or not game_name.strip()
            or len(game_name.strip()) > 100
            or any(not character.isprintable() for character in game_name)
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "status": "error",
                    "error": "Game name must contain 1 to 100 printable characters.",
                },
            )
            return
        game_name = game_name.strip()

        try:
            self.server.service.save_game_config(app_id, game_name)
        except (OSError, SteamworksError, ValueError) as error:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"status": "error", "error": str(error)},
            )
            return
        self._send_json(
            HTTPStatus.OK,
            {
                "status": "ok",
                "app_id": app_id,
                "game_name": game_name,
                "restart_required": (
                    app_id != self.server.service.app_id
                    or game_name != self.server.service.game_name
                ),
            },
        )
        if (
            app_id != self.server.service.app_id
            or game_name != self.server.service.game_name
        ):
            self.server.request_restart(
                launch_game=app_id != self.server.service.app_id
            )

    def _serve_lobby_action(
        self,
        action: Callable[[int], dict[str, Any]],
        action_name: str,
    ) -> None:
        if not ipaddress.ip_address(self.client_address[0]).is_loopback:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {
                    "status": "error",
                    "message": "Lobby actions are only allowed from this PC.",
                },
            )
            return
        origin = self.headers.get("Origin")
        if origin:
            origin_host = urlparse(origin).hostname
            try:
                local_origin = (
                    origin_host is not None
                    and ipaddress.ip_address(origin_host).is_loopback
                )
            except ValueError:
                local_origin = origin_host == "localhost"
            if not local_origin:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {
                        "status": "error",
                        "message": "Lobby actions are only allowed from this PC.",
                    },
                )
                return

        content_length = self.headers.get("Content-Length", "")
        if not content_length.isascii() or not content_length.isdecimal():
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "message": "A valid JSON request body is required."},
            )
            return
        if len(content_length) > 10 or int(content_length) > 4096:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"status": "error", "message": "Lobby action request body is too large."},
            )
            return
        try:
            body = json.loads(self.rfile.read(int(content_length)))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "status": "error",
                    "message": "Lobby action request body must be valid JSON.",
                },
            )
            return
        raw_lobby_id = body.get("lobby_id") if isinstance(body, dict) else None
        if not isinstance(raw_lobby_id, (str, int)) or isinstance(raw_lobby_id, bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "message": "A numeric lobby_id is required."},
            )
            return
        try:
            lobby_id_text = str(raw_lobby_id)
            if not lobby_id_text.isascii() or not lobby_id_text.isdecimal():
                raise ValueError
            lobby_id = int(lobby_id_text)
            if not 0 < lobby_id <= 0xFFFFFFFFFFFFFFFF:
                raise ValueError
        except ValueError:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"status": "error", "message": "Lobby ID must be a positive 64-bit integer."},
            )
            return

        try:
            result = action(lobby_id)
        except SteamRequestTimeout as error:
            self._send_json(
                HTTPStatus.GATEWAY_TIMEOUT,
                {"status": "timeout", "message": str(error)},
            )
            return
        except SteamworksError as error:
            self._send_json(
                HTTPStatus.BAD_GATEWAY,
                {"status": "error", "message": str(error)},
            )
            return

        if action_name == "inspect":
            http_status = (
                HTTPStatus.OK if result.get("status") == "ok" else HTTPStatus.CONFLICT
            )
        else:
            http_status = HTTPStatus.OK if result.get("joined") else HTTPStatus.CONFLICT
        self._send_json(http_status, result)

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
