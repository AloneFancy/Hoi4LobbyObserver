# HOI4 Lobby Monitor

[![CI/CD](https://github.com/AloneFancy/Hoi4LobbyObserver/actions/workflows/release-standalone.yml/badge.svg)](https://github.com/AloneFancy/Hoi4LobbyObserver/actions/workflows/release-standalone.yml)
[![Latest Release](https://img.shields.io/github/v/release/AloneFancy/Hoi4LobbyObserver?label=latest%20release)](https://github.com/AloneFancy/Hoi4LobbyObserver/releases/latest)
[![License](https://img.shields.io/github/license/AloneFancy/Hoi4LobbyObserver)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
![GitHub Repo size](https://img.shields.io/github/repo-size/AloneFancy/Hoi4LobbyObserver?style=flat-square)


Monitor worldwide Hearts of Iron IV multiplayer lobbies using Steamworks.
Filter and inspect lobbies, view published host/network details, and use
Steamworks to join or open a lobby through Steam.

## Quick start

The local application currently supports **Windows 64-bit**. You need Python
3.11+ (64-bit), the Steam desktop client signed in to an account with access to
HOI4, and the official Steamworks `steam_api64.dll`.

Place the DLL beside `main.py`, then run:

```powershell
python main.py --open
```

By default, the monitor uses `http://127.0.0.1:8000`. If port 8000 is occupied,
it selects an available port and prints the URL. See the [installation guide](docs/installation.md)
for the full setup and configuration steps.

## What you can do

- Search and filter public lobbies, inspect lobby metadata and members, and
  bookmark players in your browser.
- Open a lobby through Steam or request a direct Steamworks lobby join.
- See friends' published HOI4 presence through an optional paired local
  companion; hosted sign-in is opt-in.

See [Using the monitor](docs/using-the-monitor.md) for the UI, join behavior,
inspection details, and privacy notes.

## Documentation

| Guide | What it covers |
| --- | --- |
| [Installation and local setup](docs/installation.md) | Requirements, Steamworks runtime setup, running from source, and command-line options |
| [Standalone builds](docs/standalone-build.md) | Windows bundle, release downloads, and build instructions |
| [Using the monitor](docs/using-the-monitor.md) | Filters, bookmarks, inspecting/joining lobbies, and relay estimates |
| [Hosted friend presence](docs/hosted-friend-presence.md) | Steam OpenID, companion pairing, deployment, and data boundaries |
| [Troubleshooting](docs/troubleshooting.md) | Common startup, Steamworks, and lobby-query issues |
| [HTTP API](docs/api.md) | Local and hosted endpoints |
| [Adapting to another game](docs/adapting-to-another-game.md) | Compatibility checks and game-specific changes |
| [Architecture](docs/architecture.md) | Components, data flows, and project boundaries |

## Development

The runtime uses only the Python standard library. Run the test suite with:

```powershell
python -m unittest discover -s tests -v
```

## License and disclaimer

The source code and web UI are under the [MIT License](LICENSE). Steamworks
runtime files are proprietary to Valve and are not included in releases; obtain
them from the official Steamworks SDK and follow its license terms. This is an
unofficial community tool, not affiliated with or endorsed by Paradox
Interactive or Valve.
