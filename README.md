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

The local application supports **Windows 64-bit and macOS (Intel and Apple
silicon)**. You need Python 3.11+ (64-bit), the Steam desktop client signed in
to an account with access to HOI4, and the official Steamworks runtime for your
platform from [Steamworks SDK](https://partner.steamgames.com/doc/sdk/api):
`steam_api64.dll` on Windows or `libsteam_api.dylib` on macOS.

Place the runtime beside `main.py`, then run:

```powershell
python main.py --open
```

On macOS, run from Terminal:

```sh
python3 main.py --open
```

The Steamworks runtime is required at runtime but is not part of this public
repository or its release downloads. For a private deployment, provision it
separately from an authorized source and place or mount it beside the
application (or in its working directory); do not bake it into a public image
or publish it in an artifact. The collector currently supports Windows and
macOS only and requires the Steam desktop client running on the same host, so a
Linux container is not supported just by adding the DLL or dylib.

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

## First glance
<p align="center">
  <em>A quick look at lobby inspection, player bookmarks, and multi-game support.</em>
</p>

<table>
  <tr>
    <td align="center" valign="top" width="50%">
      <a href="img/ReconPrivatePwd.png">
        <img src="img/ReconPrivatePwd.png" alt="Lobby monitor showing a room found by lobby ID alongside the in-game lobby list." width="100%">
      </a>
      <br><br>
      <strong>Inspect rooms by lobby ID</strong>
      <br>
      <sub>Review published metadata and members, even when a room is missing from the in-game browser. Steam access rules still apply.</sub>
    </td>
    </tr>
  <tr>
    <td align="center" valign="top" width="50%">
      <a href="img/Bookmarks.png">
        <img src="img/Bookmarks.png" alt="Player bookmarks with personal categories shown beside lobby inspection results." width="100%">
      </a>
      <br><br>
      <strong>Keep personal player notes</strong>
      <br>
      <sub>Bookmark certain players in your browser and see them while inspecting lobby members.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" colspan="2">
      <a href="img/switchToEU4.png">
        <img src="img/switchToEU4.png" alt="Game selector set to Europa Universalis IV in the lobby monitor." width="780">
      </a>
      <br><br>
      <strong>Use one monitor with supported games</strong>
      <br>
      <sub>Switch the selected game from the UI and the monitor restarts with the new Steam AppID.</sub>
    </td>
  </tr>
</table>

## Documentation

| Guide | What it covers |
| --- | --- |
| [Installation and local setup](docs/installation.md) | Requirements, Steamworks runtime setup, running from source, and command-line options |
| [Standalone builds](docs/standalone-build.md) | Windows and macOS bundles, release downloads, and build instructions |
| [Using the monitor](docs/using-the-monitor.md) | Filters, bookmarks, inspecting/joining lobbies, and relay estimates |
| [Hosted friend presence](docs/hosted-friend-presence.md) | Steam OpenID, companion pairing, deployment, and data boundaries |
| [HOI4 client connections and savegame access](docs/hoi4-client-network-and-saves.md) | Steam lobby flow, multiplayer networking boundaries, Steam Cloud, and authorized save sharing |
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
runtime files are proprietary to Valve and are not included in public releases.
Obtain them from the official Steamworks SDK and follow its license terms.
Private deployment still needs to provide the appropriate runtime separately.
This is an unofficial community tool, not affiliated with or endorsed by
Paradox Interactive or Valve.

### Steam actions and lobby data

- **Joining and inspection are visible actions.** Fake Join requests a real
  Steamworks lobby join. Inspecting a lobby temporarily joins it to read its
  metadata and members, then leaves. Other lobby members may briefly see your
  Steam account. A successful Steam join does not guarantee that you will enter
  the game's in-game session; Steam and game access rules still apply.
- **Lobby details are not authoritative.** Names, versions, access flags,
  player counts, and other metadata come from Steamworks or the game. They may
  be missing, stale, incorrect, or supplied by a lobby host. Server addresses
  and ping or packet-loss values appear only when available and are not
  guaranteed to be current or accurate. Do not use them as security or safety
  guarantees.
- **Game compatibility varies.** Switching games changes the Steam AppID,
  restarts the monitor, attempts to close supported running games, and asks
  Steam to launch the selected installed game. Save game progress first. Steam,
  the selected game, or its compatibility with this monitor may prevent a
  switch or launch from succeeding.

### Privacy and optional features

- The monitor uses the Steam client already signed in on the computer. It does
  not collect Steam passwords or Steam Guard codes. Hosted sign-in uses Steam
  OpenID; it does not grant access to private Steam data by itself.
- The optional companion sends Steam-visible friend presence and published
  lobby metadata to the configured hosted service while it is paired and
  running. The app keeps sessions and snapshots in memory until they expire or
  the service restarts, but hosting providers and reverse proxies may retain
  their own connection logs.
- Player bookmarks and categories are personal notes stored in that browser's
  local storage. They are not sent to the server, synchronized, or objective
  assessments of players.
- The separate, host-opt-in relay estimate shares an approximate Steam network
  location with the host's Steam friends. It does not share an IP address, but
  it is not the game's live connection ping and does not measure packet loss.

The software is provided "as is"; see the [MIT License](LICENSE) for its
warranty and liability terms. Use Steam actions and game switching only when
you understand their effects.
