"""Local HTTP server and serialized Steamworks worker for the configured game."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime, timezone
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

from steam_client import SteamClient, SteamRequestTimeout, SteamworksError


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
        self._requests: queue.Queue[Future[dict[str, Any]] | None] = queue.Queue()
        self._inflight: Future[dict[str, Any]] | None = None
        self._snapshot: dict[str, Any] | None = None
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
                self._requests.put(self._inflight)
            future = self._inflight
        return dict(future.result())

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
                future = self._requests.get()
                if future is None:
                    break
                payload = self._execute_query(client)
                with self._lock:
                    self._snapshot = payload
                    self._inflight = None
                if not future.done():
                    future.set_result(payload)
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

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
