from __future__ import annotations

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import steam_game


class SteamGameTests(unittest.TestCase):
    def test_finds_game_in_a_secondary_steam_library(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            steam_root = Path(temporary_directory) / "Steam"
            library = Path(temporary_directory) / "Games"
            manifest_directory = library / "steamapps"
            install_directory = (
                manifest_directory / "common" / "Europa Universalis IV"
            )
            manifest_directory.mkdir(parents=True)
            install_directory.mkdir(parents=True)
            steamapps_directory = steam_root / "steamapps"
            steamapps_directory.mkdir(parents=True)
            escaped_library = str(library).replace("\\", "\\\\")
            (steamapps_directory / "libraryfolders.vdf").write_text(
                '"libraryfolders"\n{\n'
                '  "1"\n  {\n'
                f'    "path" "{escaped_library}"\n'
                "  }\n}\n",
                encoding="utf-8",
            )
            (manifest_directory / "appmanifest_236850.acf").write_text(
                '"AppState"\n{\n'
                '  "appid" "236850"\n'
                '  "installdir" "Europa Universalis IV"\n'
                "}\n",
                encoding="utf-8",
            )

            installation = steam_game.find_game_installation(
                236850, steam_root=steam_root
            )

        self.assertIsNotNone(installation)
        self.assertTrue(
            installation.install_directory.samefile(install_directory)
        )
        self.assertEqual(installation.steam_root, steam_root.resolve())

    def test_launch_requests_steam_applaunch_for_installed_game(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            steam_root = Path(temporary_directory)
            steam_executable = steam_root / "steam.exe"
            steam_executable.touch()
            installation = steam_game.SteamGameInstallation(
                app_id=236850,
                steam_root=steam_root,
                install_directory=steam_root / "steamapps" / "common" / "EU4",
            )
            with (
                patch(
                    "steam_game.find_game_installation",
                    return_value=installation,
                ),
                patch("steam_game.subprocess.Popen") as popen,
            ):
                launched = steam_game.launch_steam_game(236850)

        self.assertTrue(launched)
        popen.assert_called_once()
        self.assertEqual(
            popen.call_args.args[0],
            [str(steam_executable), "-applaunch", "236850"],
        )
        self.assertEqual(popen.call_args.kwargs["cwd"], str(steam_root))

    def test_close_timeout_reports_remaining_process_ids(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            installation = steam_game.SteamGameInstallation(
                app_id=394360,
                steam_root=root,
                install_directory=root / "steamapps" / "common" / "HOI4",
            )
            completed = subprocess.CompletedProcess(
                args=[],
                returncode=2,
                stdout='{"ProcessId":42}',
                stderr="",
            )

            def find_installation(
                app_id: int, *, steam_root: Path
            ) -> steam_game.SteamGameInstallation | None:
                return installation if app_id == 394360 else None

            with (
                patch("steam_game._steam_root", return_value=root),
                patch(
                    "steam_game.find_game_installation",
                    side_effect=find_installation,
                ),
                patch("steam_game._run_powershell", return_value=completed),
                self.assertRaisesRegex(
                    steam_game.SteamGameError,
                    "did not close gracefully.*42",
                ),
            ):
                steam_game.close_supported_games(394360)


if __name__ == "__main__":
    unittest.main()
