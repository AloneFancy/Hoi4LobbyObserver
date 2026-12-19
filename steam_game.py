"""Locate and launch Steam games, with graceful process closing on Windows."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys


SUPPORTED_GAME_APP_IDS = frozenset({394360, 236850, 3450310, 529340, 466560})

_LIBRARY_PATH_PATTERN = re.compile(
    r'^\s*"(?:path|\d+)"\s+"([^"]+)"', re.MULTILINE
)
_INSTALL_DIRECTORY_PATTERN = re.compile(
    r'^\s*"installdir"\s+"([^"]+)"', re.MULTILINE
)

_CLOSE_PROCESSES_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$roots = @(ConvertFrom-Json -InputObject $env:HOI4LOBBY_GAME_DIRS)
$roots = @($roots | ForEach-Object {
    [System.IO.Path]::GetFullPath([string]$_).TrimEnd('\') + '\'
})
function Get-GameProcesses {
    $foundProcesses = @()
    foreach ($process in Get-CimInstance Win32_Process) {
        if (-not $process.ExecutablePath) {
            continue
        }
        $executablePath = [System.IO.Path]::GetFullPath($process.ExecutablePath)
        foreach ($root in $roots) {
            if ($executablePath.StartsWith(
                $root,
                [System.StringComparison]::OrdinalIgnoreCase
            )) {
                $foundProcesses += [pscustomobject]@{
                    ProcessId = [int]$process.ProcessId
                    ExecutablePath = $executablePath
                }
                break
            }
        }
    }
    return $foundProcesses
}
$targets = @(Get-GameProcesses)
foreach ($target in $targets) {
    $process = Get-Process -Id $target.ProcessId -ErrorAction SilentlyContinue
    if ($process) {
        $null = $process.CloseMainWindow()
    }
}
$deadline = (Get-Date).AddSeconds([int]$env:HOI4LOBBY_CLOSE_TIMEOUT)
do {
    $remaining = @(Get-GameProcesses)
    if ($remaining.Count -eq 0) {
        exit 0
    }
    Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $deadline)
$remaining | ConvertTo-Json -Compress
exit 2
"""


class SteamGameError(RuntimeError):
    """Raised when an installed Steam game cannot be switched safely."""


@dataclass(frozen=True)
class SteamGameInstallation:
    app_id: int
    steam_root: Path
    install_directory: Path

    @property
    def steam_executable(self) -> Path:
        return self.steam_root / "steam.exe"


def _steam_root() -> Path:
    if sys.platform == "darwin":
        steam_path = Path.home() / "Library" / "Application Support" / "Steam"
        if (steam_path / "steamapps").is_dir():
            return steam_path.resolve()
        raise SteamGameError(f"Could not locate the Steam installation at {steam_path}.")
    if sys.platform != "win32":
        raise SteamGameError(
            "Steam game launching is supported on Windows and macOS only."
        )
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"
        ) as key:
            steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
    except OSError as error:
        raise SteamGameError(f"Could not locate the Steam installation: {error}") from error
    return Path(steam_path).resolve()


def _steam_library_paths(steam_root: Path) -> list[Path]:
    libraries = [steam_root.resolve()]
    library_file = steam_root / "steamapps" / "libraryfolders.vdf"
    try:
        contents = library_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return libraries
    except (OSError, UnicodeError) as error:
        raise SteamGameError(f"Could not read Steam library folders: {error}") from error

    for raw_path in _LIBRARY_PATH_PATTERN.findall(contents):
        library_path = Path(raw_path.replace("\\\\", "\\"))
        if not library_path.is_absolute():
            library_path = steam_root / library_path
        resolved_path = library_path.resolve()
        if resolved_path not in libraries:
            libraries.append(resolved_path)
    return libraries


def find_game_installation(
    app_id: int,
    *,
    steam_root: Path | None = None,
) -> SteamGameInstallation | None:
    if not isinstance(app_id, int) or isinstance(app_id, bool) or app_id <= 0:
        raise ValueError("Steam AppID must be a positive integer.")

    root = (steam_root or _steam_root()).resolve()
    for library in _steam_library_paths(root):
        manifest_path = library / "steamapps" / f"appmanifest_{app_id}.acf"
        if not manifest_path.is_file():
            continue
        try:
            manifest = manifest_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise SteamGameError(f"Could not read {manifest_path}: {error}") from error
        match = _INSTALL_DIRECTORY_PATTERN.search(manifest)
        if match is None:
            raise SteamGameError(f"{manifest_path} has no install directory.")
        install_name = match.group(1)
        if (
            not install_name
            or install_name in {".", ".."}
            or Path(install_name).name != install_name
        ):
            raise SteamGameError(f"{manifest_path} has an invalid install directory.")
        install_directory = (
            library / "steamapps" / "common" / install_name
        ).resolve()
        if install_directory.is_dir():
            return SteamGameInstallation(app_id, root, install_directory)
    return None


def _run_powershell(
    script: str,
    install_directories: list[Path],
    *,
    timeout_seconds: int,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["HOI4LOBBY_GAME_DIRS"] = json.dumps(
        [str(directory) for directory in install_directories]
    )
    environment["HOI4LOBBY_CLOSE_TIMEOUT"] = str(timeout_seconds)
    try:
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=environment,
            text=True,
            timeout=timeout_seconds + 10,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SteamGameError(f"Could not inspect Steam game processes: {error}") from error


def _read_process_results(output: str) -> list[dict[str, object]]:
    if not output.strip():
        return []
    try:
        result = json.loads(output)
    except json.JSONDecodeError as error:
        raise SteamGameError("PowerShell returned invalid game process data.") from error
    if result is None:
        return []
    return result if isinstance(result, list) else [result]


def close_supported_games(
    previous_app_id: int,
    *,
    timeout_seconds: int = 30,
    steam_root: Path | None = None,
) -> None:
    if sys.platform == "darwin":
        # macOS does not provide a safe equivalent to the Windows main-window
        # close flow used below. Leave running games alone during a game switch.
        return
    root = (steam_root or _steam_root()).resolve()
    app_ids = set(SUPPORTED_GAME_APP_IDS)
    app_ids.add(previous_app_id)
    installations = [
        installation
        for app_id in sorted(app_ids)
        if (
            installation := find_game_installation(app_id, steam_root=root)
        )
        is not None
    ]
    if not installations:
        return

    completed = _run_powershell(
        _CLOSE_PROCESSES_SCRIPT,
        [installation.install_directory for installation in installations],
        timeout_seconds=timeout_seconds,
    )
    if completed.returncode == 0:
        return
    if completed.returncode == 2:
        remaining = _read_process_results(completed.stdout)
        process_ids = ", ".join(
            str(process.get("ProcessId", "unknown")) for process in remaining
        )
        raise SteamGameError(
            "A running Steam game did not close gracefully"
            + (f" (processes: {process_ids})." if process_ids else ".")
        )
    detail = completed.stderr.strip() or completed.stdout.strip()
    raise SteamGameError(
        "Could not close running Steam games"
        + (f": {detail}" if detail else ".")
    )


def launch_steam_game(app_id: int) -> bool:
    installation = find_game_installation(app_id)
    if installation is None:
        return False
    if sys.platform == "darwin":
        try:
            subprocess.Popen(
                ["open", f"steam://run/{app_id}"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as error:
            raise SteamGameError(
                f"Could not ask Steam to launch AppID {app_id}: {error}"
            ) from error
        return True
    if not installation.steam_executable.is_file():
        raise SteamGameError(
            f"Steam executable is missing from {installation.steam_root}."
        )
    try:
        subprocess.Popen(
            [
                str(installation.steam_executable),
                "-applaunch",
                str(app_id),
            ],
            cwd=str(installation.steam_root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as error:
        raise SteamGameError(
            f"Could not ask Steam to launch AppID {app_id}: {error}"
        ) from error
    return True
