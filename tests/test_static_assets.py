from __future__ import annotations

from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from typing import cast
import unittest
from urllib.request import urlopen

from web_server import LobbyHTTPServer, LobbyService


class StaticAssetEndpointTests(unittest.TestCase):
    def test_lobby_metadata_is_normalized_for_table_and_inspector(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        static_dir = project_root / "src" / "hoi4lobby" / "static"
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        dashboard = (static_dir / "dashboard.js").read_text(encoding="utf-8")

        self.assertIn("function getLobbyMetadataDisplay(meta)", dashboard)
        self.assertIn("status: statusParts[0]", dashboard)
        self.assertIn("getLobbyMetadataValue(meta, \"version\")", dashboard)
        self.assertIn("getLobbyMetadataValue(meta, \"tags\", \"tag\")", dashboard)
        self.assertIn('getLobbyMetadataValue(meta, "version") || statusParts[1]', dashboard)
        self.assertIn('version.match(/\\(([0-9a-f]{4})\\)\\s*$/i)', dashboard)
        self.assertIn("tag: cleanValue(getLobbyMetadataValue(meta, \"tags\", \"tag\"))", dashboard)
        self.assertNotIn("rawChecksum.split(\"|\")", dashboard)
        self.assertIn('if (display.mod && display.mod === display.description)', dashboard)
        self.assertIn('appendLobbyMetadataLine(nameTd, "Mod / description", display.mod)', dashboard)
        self.assertIn("line.title = value;", dashboard)
        self.assertIn("const display = getLobbyMetadataDisplay(metadata);", dashboard)
        self.assertIn('summary.textContent = "Raw metadata";', dashboard)
        self.assertIn('<th>Tag</th>', html)

    def test_lobby_actions_and_column_resizers_are_accessible(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        static_dir = project_root / "src" / "hoi4lobby" / "static"
        css = (static_dir / "dashboard.css").read_text(encoding="utf-8")
        dashboard = (static_dir / "dashboard.js").read_text(encoding="utf-8")

        self.assertIn(".actions .action-button-primary", css)
        self.assertIn(".column-resizer:focus-visible", css)
        self.assertIn('handle.setAttribute("role", "separator")', dashboard)
        self.assertIn('handle.addEventListener("pointerdown"', dashboard)
        self.assertIn('["ArrowLeft", "ArrowRight", "Home", "End"]', dashboard)
        self.assertIn("initializeColumnResizers();", dashboard)

    def test_inspection_ui_highlights_host_and_shows_connection_info(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        static_dir = project_root / "src" / "hoi4lobby" / "static"
        css = (static_dir / "dashboard.css").read_text(encoding="utf-8")
        dashboard = (static_dir / "dashboard.js").read_text(encoding="utf-8")

        self.assertIn(".room-inspect-member.is-host", css)
        self.assertIn("room-inspect-host-badge", css)
        self.assertIn("[\"IP address\"", dashboard)
        self.assertIn("[\"Direct ICMP ping\"", dashboard)
        self.assertIn("[\"Packet loss\"", dashboard)
        self.assertIn("data.host_steam_id", dashboard)

    def test_logo_and_favicon_are_served(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        service = SimpleNamespace(
            index_path=project_root / "src" / "hoi4lobby" / "static" / "index.html",
        )
        server = LobbyHTTPServer(
            ("127.0.0.1", 0), cast(LobbyService, service)
        )
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            for url_path, filename, content_type in (
                (
                    "/assets/dashboard.css",
                    "dashboard.css",
                    "text/css",
                ),
                (
                    "/assets/dashboard.js",
                    "dashboard.js",
                    "application/javascript",
                ),
                (
                    "/assets/undead_cowboy_favicon.ico",
                    "undead_cowboy_favicon.ico",
                    "image/x-icon",
                ),
                (
                    "/assets/undead_cowboy_logo.png",
                    "undead_cowboy_logo.png",
                    "image/png",
                ),
            ):
                with urlopen(
                    f"http://127.0.0.1:{server.server_port}{url_path}"
                ) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.headers.get_content_type(), content_type)
                    self.assertEqual(
                        response.read(),
                        (
                            (
                                project_root
                                / "src"
                                / "hoi4lobby"
                                / "static"
                                / "assets"
                                / filename
                            )
                            if filename.endswith(("ico", "png"))
                            else (
                                project_root
                                / "src"
                                / "hoi4lobby"
                                / "static"
                                / filename
                            )
                        ).read_bytes(),
                    )
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
