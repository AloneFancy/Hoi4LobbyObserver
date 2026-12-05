"""Local HTTP server and serialized Steamworks worker for the configured game."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime, timezone
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

from steam_client import (
    SteamClient,
    SteamRequestTimeout,
    SteamworksError,
)


def _resolve_static_dir() -> Path:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "static")
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "static")
    candidates.append(Path(__file__).resolve().parent / "static")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return candidates[-1]


STATIC_DIR = _resolve_static_dir()
INDEX_PATH = STATIC_DIR / "index.html"


class LobbyService:
    """Runs SteamClient on a single dedicated thread and caches lobby snapshots."""

    def __init__(
        self,
        client_factory: Callable[[], SteamClient] = SteamClient,
        static_index_path: Path = INDEX_PATH,
    ) -> None:
        self._client_factory = client_factory
        self._static_index_path = static_index_path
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
        if self._startup_error is not None:
            raise self._startup_error

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            inflight = self._inflight
        self._requests.put(None)
        self._worker.join(timeout=5.0)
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
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: LobbyService,
    ) -> None:
        self.service = service
        super().__init__(server_address, LobbyRequestHandler)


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
            self._send_json(HTTPStatus.OK, {"status": "ok"})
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
        if parsed.path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/api/refresh", "/api/lobbies/refresh"):
            self._serve_lobbies(force_refresh=True)
            return
        if parsed.path == "/api/join":
            self._serve_join()
            return
        if parsed.path == "/api/inspect":
            self._serve_inspect()
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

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
            .encode("utf-8")
        )
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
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
