[![CI/CD](https://github.com/AloneFancy/Hoi4LobbyObserver/actions/workflows/release-standalone.yml/badge.svg)](https://github.com/AloneFancy/Hoi4LobbyObserver/actions/workflows/release-standalone.yml)
[![Latest Release](https://img.shields.io/github/v/release/AloneFancy/Hoi4LobbyObserver?label=latest%20release)](https://github.com/AloneFancy/Hoi4LobbyObserver/releases/latest) 
[![License](https://img.shields.io/github/license/AloneFancy/Hoi4LobbyObserver)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
![GitHub Repo size](https://img.shields.io/github/repo-size/AloneFancy/Hoi4LobbyObserver?style=flat-square)


# HOI4 Lobby Monitor

Query and monitor worldwide Hearts of Iron IV (Steam AppID `394360`) multiplayer
lobbies using Steamworks matchmaking.

For guidance on adapting this monitor to another compatible Paradox game, see
[Adapting this project to another game](#adapting-this-project-to-another-game)
near the end of this document.

## Requirements

- Windows 64-bit
- Python 3.11+
- The Steam desktop client, signed in
- Steamworks SDK runtime file `steam_api64.dll`

## End-to-end setup and usage

### 1. Prepare Steam

Install the Steam desktop client, **sign in** to an active Steam account, and
make sure that account owns or has access to Hearts of Iron IV (AppID `394360`).
Keep Steam running and online (not in Offline Mode) while using the monitor.

### 2. Install Python

Install **64-bit** Python 3.11 or newer. In PowerShell, check that Python is
64-bit (`True`):

```powershell
python --version
python -c "import sys; print(sys.maxsize > 2**32)"
```

### 3. Obtain and verify `steam_api64.dll`

Download the [Steamworks SDK](https://partner.steamgames.com/doc/sdk/api) from the official Steamworks partner site (access
may require a Steamworks partner account). In the extracted SDK, locate the
64-bit redistributable:

```text
steamworks_sdk_<version>\sdk\redistributable_bin\win64\steam_api64.dll
```

Copy `steam_api64.dll` into this project folder, beside `main.py` (or beside
`hoi4lobby.exe` when using the standalone build).

Important requirements for `steam_api64.dll`:

- **Steam must be signed in and running locally:** `steam_api64.dll` does not
  connect directly to Steam servers by itself — it communicates over local IPC
  with the running Steam desktop client on your PC. If Steam is closed, signed
  out, or still logging in, initialization fails.
- **Account access to AppID `394360`:** The signed-in Steam account must have
  permission to access Hearts of Iron IV (AppID `394360`); otherwise
  `SteamAPI_InitFlat` / `SteamAPI_Init` will fail.
- **Must be an unmodified, Valve-signed 64-bit DLL:** Always use the official
  64-bit `win64\steam_api64.dll` from the Steamworks SDK (or an unmodified,
  Steam-verified game install). Never use 32-bit `steam_api.dll`, random
  third-party DLL downloads, or modified/proxy DLLs (which can fail digital
  signature checks with `HashMismatch`, hang on load, or pop up
  `"An error has occured"`). Verify the signature in PowerShell:

  ```powershell
  Get-AuthenticodeSignature .\steam_api64.dll | Format-List Status, SignerCertificate
  ```

  `Status` must **not** be `HashMismatch`.
- **Architecture must match Python:** `steam_api64.dll` is 64-bit (`x64`), so
  it only loads in 64-bit Python / 64-bit Windows builds.
- **`steam_appid.txt` must sit alongside the app:** `steam_appid.txt` must
  contain only `394360` so Steamworks binds the process to HOI4 when launched
  outside Steam.
- **`game_name.txt` must sit alongside `steam_appid.txt`:** it contains the
  displayed game title used in the webpage, startup output, and errors.
- **SDK version compatibility:** Tested with Steamworks SDK `1.65`
  (`SteamAPI_InitFlat`, `SteamAPI_SteamUtils_v011`,
  `SteamAPI_ISteamMatchmaking_GetNumLobbyMembers`) and includes fallbacks for
  older SDKs (`SteamAPI_Init`, `SteamAPI_SteamUtils_v010`).
- **Query limits & distribution:** Steam matchmaking returns up to 50 lobbies
  per unfiltered worldwide request. `steam_api64.dll` is proprietary to Valve —
  do not commit or redistribute it without following Valve's Steamworks SDK
  terms.

### 4. Check the project files

Open PowerShell in the folder containing `main.py` and confirm the required
files are present:

```powershell
Get-ChildItem main.py, web_server.py, steam_client.py, parser.py, static/index.html, steam_appid.txt, game_name.txt, steam_api64.dll
Get-Content steam_appid.txt
Get-Content game_name.txt
```

`steam_appid.txt` must contain only `394360` for the HOI4 configuration. It is
already included with the project; do not rename it or put it in a different
folder.
`game_name.txt` contains `Hearts of Iron IV` and is used in the webpage title,
startup output, and errors so the monitored game is clear. Both files are read
from the same configuration directory.

### 5. Install project requirements

From the project folder, run:

```powershell
py -3.11 -m pip install -r requirements.txt
```

The monitor uses only Python's standard library, so this step does not install
a Python Steamworks wrapper.

### 6. Start the web monitor

Make sure Steam is running and signed in, then run:

```powershell
python main.py
```

By default, the server listens on `http://127.0.0.1:8000`. Open that URL in your browser (or pass `--open` to launch it automatically):

```powershell
python main.py --open
```

If port 8000 is already in use, the app automatically selects an available port
and prints the URL to use.

Optional flags:

- `--host 127.0.0.1` — host interface to bind
- `--port 8000` — port to listen on (use `0` for an ephemeral port)
- `--open` — open the webpage automatically on startup

Press **Ctrl+C** in the terminal to stop the server.

### 7. Refresh and inspect lobbies

- Click **Refresh Now** (or reload the page) to query Steamworks immediately, or choose an **Auto-refresh** interval (`Off`, `10s`, `20s`, `30s`, `60s`).
- Filter lobbies by name, mod, description, version, checksum, `CSteamID`, join phase (including excluding a phase), access (open/password/unknown), or open slots.
- Bookmark players manually with their 17-digit SteamID64, or categorize members
  from **Inspect a lobby by room ID**. Categories include **Newcomer**,
  **Developing**, **Repeat Mistakes**, **Average**, **Skilled**, and **Expert**.
  Existing **Repeat Mistakes** bookmarks receive a prominent, smoothly pulsing
  red highlight and **Expert** bookmarks a green highlight during inspection.
  These are your saved labels, not automatic judgments of unbookmarked players.
  Categories can
  be changed or removed in the collapsible sidebar. Bookmarks are saved in this
  browser profile only; they are not sent to the server or synchronized to
  other devices.
- Click **Check friends** to show Steam friends who currently share HOI4 game presence, including published country/year Rich Presence. If Steam shares a lobby ID, the monitor also requests that lobby's public metadata without joining it. This uses the Steam account already signed in to the local Steam client; it does not ask for Steam credentials.
- Open the host's Steam profile from Steamworks `GetLobbyOwner`; `CSTEAMID` metadata is used as a fallback.
- Click a **Lobby ID** to open Hearts of Iron IV through Steam and attempt to
  join that lobby.
- Click **Fake Join** to call Steamworks `JoinLobby` directly from the monitor.
  This does not launch Hearts of Iron IV; Steam may reject the request if the
  lobby is full, password-protected, unavailable, or otherwise inaccessible.
  Other lobby members, including the host, may see your signed-in Steam account
  join. You may appear as a Steam lobby member without appearing in HOI4's
  in-game player list, and the host or game may remove you.
- To inspect a room that is not listed, enter its lobby ID under **Inspect a
  lobby by room ID**. This performs a real temporary join, reads the lobby
  metadata and member profiles, then leaves. The host is listed first in a
  distinct highlighted card with its Steam ID and, when Steam or lobby metadata
  provides it, server IP, port, ping, packet-loss percentage, and server Steam ID.
  Ping and packet-loss values are shown only when the lobby publishes compatible
  metadata; otherwise the UI says they were not published. If Steam provides
  only a server identity, the UI explains that no direct address was advertised.
  Steam matchmaking does not guarantee these measurements. Inspection does not
  bypass Steam's access rules, and other members may briefly see your account join.
  For a host-opt-in Steam relay-route RTT estimate, the host can run this on
  their signed-in PC while the lobby is active:

  ```powershell
  python companion.py --share-relay-estimate --lobby-id "<lobby-id>"
  ```

  This publishes a temporary Steam networking location marker through
  app-specific Rich Presence to the host's Steam friends. It does not publish an
  IP address. Friends inspecting that exact lobby may see a relay-route RTT
  estimate, which is not the game's actual session ping and does not measure
  packet loss. The marker expires after three minutes and Ctrl+C deactivates it.
  This command runs only the relay-location sharing mode; it does not also send
  hosted friend-presence snapshots.
- Click **Raw Meta** on any lobby row to inspect every raw key/value metadata pair returned by Steamworks.

## Hosted Steam sign-in with a local companion

The hosted friend viewer is opt-in. Without the environment variables below,
the app keeps its existing local-only Steam account behavior.

The web server signs visitors in with Steam OpenID, which identifies the visitor
but does not grant access to private friends lists. A paired companion on the
visitor's PC uses their already signed-in Steam desktop client to query visible
HOI4 friend presence. The SteamID reported by the companion must match the
SteamID signed into the website. Steam passwords and Steam Guard codes are
never requested or sent to the server.

Configure the hosted server with its public HTTPS origin and a random session
secret (at least 32 bytes):

```powershell
$env:PUBLIC_BASE_URL = "https://lobbies.example.com"
$env:SESSION_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
python main.py --host 127.0.0.1 --port 8000
```

Place an HTTPS reverse proxy in front of the server and set
`PUBLIC_BASE_URL` to the exact public origin, without a path. Steam OpenID must
be able to redirect to that origin. The local app still requires a Windows host
with Steam and `steam_api64.dll` for its worldwide lobby collector; that
hosting account is not used to read a visitor's friends. No Steam Web API key
is used for friend data.

After signing in on the website, click **Pair this PC** and run the displayed
command on the PC where that same Steam account is signed in:

```powershell
python companion.py --server "https://lobbies.example.com" --pair-code "<one-time-code>"
```

The standalone bundle also includes `hoi4lobby-companion.exe`; keep
`steam_api64.dll`, `steam_appid.txt`, and `game_name.txt` beside it, then use:

```powershell
.\hoi4lobby-companion.exe --server "https://lobbies.example.com" --pair-code "<one-time-code>"
```

The pairing code expires after five minutes. Keep the companion running while
viewing friends; press **Ctrl+C** to stop it. It sends snapshots in memory to
the hosted service, which exposes them only to the matching signed-in session.
The application does not write friend snapshots or sessions to a database;
sessions and live snapshots are discarded when they expire or the server
restarts. The hosting provider or reverse proxy may still keep its own
connection logs.

Only friends whose HOI4 game presence is shared by Steam appear. Lobby IDs and
allowlisted metadata are shown only when Steam shares them; this does not
bypass a friend's privacy settings. The companion does not join any lobby.

## Troubleshooting

- **Missing `steam_api64.dll`:** copy the SDK's 64-bit redistributable into the
  same folder as `main.py` (or `hoi4lobby.exe`).
- **`"An error has occured"` or hang on startup:** your `steam_api64.dll` is
  likely modified or corrupted (`HashMismatch` in `Get-AuthenticodeSignature`).
  Replace it with a genuine `win64\steam_api64.dll` from the Steamworks SDK.
- **Steam client is not running:** start Steam, sign in, and make sure it is not
  in Offline Mode, then restart the monitor.
- **`SteamAPI_InitFlat` / `SteamAPI_Init` failed:** verify the signed-in account
  can access AppID `394360`, `steam_appid.txt` contains `394360`, and the Steam
  client is running and signed in.
- **Query timeout:** check Steam connectivity. The monitor reports the timeout
  and surfaces it in the web banner while keeping the last cached snapshot.
- **No lobbies found:** zero results may mean no matching public lobbies are
  available at that time; it does not necessarily mean the monitor failed.

## Standalone Packaging

This project can be packaged as a standalone Python package (`pyproject.toml`)
or built into a standalone Windows folder (`dist\hoi4lobby\hoi4lobby.exe`) using
`build_standalone.ps1`:

```powershell
.\build_standalone.ps1
```

Place `steam_api64.dll`, `steam_appid.txt`, and `game_name.txt` alongside
`hoi4lobby.exe` (the build script copies the two configuration files) and run
`hoi4lobby.exe --open`.

Pushing a version tag matching `v*` (for example, `v1.2.0`) runs the GitHub
Actions standalone release workflow. It publishes
`hoi4lobby-windows-x64.zip` to a GitHub Release. The ZIP intentionally excludes
the proprietary `steam_api64.dll`; obtain it from the official Steamworks SDK
and add it beside `hoi4lobby.exe` before running the application.
See [TODO.md](TODO.md) for the roadmap to deploy this online with Steam web sign-in.

## Behavior

The local HTTP server initializes Steamworks on a dedicated worker thread,
requests worldwide lobbies using `k_ELobbyDistanceFilterWorldwide` (value `3`),
and pumps Steam callbacks while waiting up to 30 seconds for `LobbyMatchList_t`.

### Lobby owner visibility

The Host column is populated from Steamworks `GetLobbyOwner`. It can only resolve
the lobby owner after Steam has joined or connected to that lobby locally. Rooms
that the signed-in user has not joined or connected to may return owner ID `0`,
even though they are valid in the worldwide lobby list. In that case, the app
uses `CSTEAMID` metadata as a fallback when HOI4 provides it and otherwise shows
`-` in the Host column. Currently Steam just needs to try to connect to the lobby; no matter the mod or even password rooms, it still returns the lobby owner's profile ID.

![](img/Host_steamprofile.png)

Endpoints:

- `GET /` — serves the refreshable lobby monitor webpage (`static/index.html`)
- `GET /api/lobbies` — returns the cached lobby snapshot as JSON (or queries Steamworks if none is cached yet); pass `?refresh=1` to force a live Steamworks query
- `POST /api/refresh` — forces a live Steamworks query and returns JSON
- `POST /api/join` — joins the requested lobby through Steamworks; send
  `{"lobby_id":"<Steam lobby ID>"}` as JSON. This does not launch the game.
- `POST /api/inspect` — temporarily joins the requested lobby, returns its
  metadata and member profiles, then leaves; send
  `{"lobby_id":"<Steam lobby ID>"}` as JSON. Steam access rules still apply.
- `GET /api/health` — reports the active AppID, game name, and game launch
  status along with `{"status": "ok"}`.
- `GET /api/steam/friends/lobbies` — checks the signed-in Steam account's visible friends list for friends currently playing the configured game; returns only published country/year presence and, when Steam provides a lobby ID, safe lobby metadata. This endpoint is restricted to loopback requests and does not join any lobby.
- `GET /api/auth/status` — reports local mode or the current hosted Steam sign-in session
- `GET /auth/steam/login` and `GET /auth/steam/callback` — start and validate Steam OpenID sign-in when hosted auth is configured
- `POST /api/auth/logout` — ends the current in-memory web session
- `POST /api/companion/pair` — creates a short-lived pairing code for the signed-in visitor
- `POST /api/companion/claim` and `POST /api/companion/update` — companion-only pairing and in-memory friend snapshot relay
- `GET /api/companion/data` — returns the live snapshot only to its matching signed-in web session

Timeouts and Steam errors are returned cleanly in the JSON response and shown in
the webpage banner while keeping the last cached lobby snapshot if available. If
Steam is not running or Steamworks initialization fails on startup, the server
reports the error and exits with a non-zero code.

## Adapting this project to another game

The monitor can be adapted for another Paradox game if that game exposes its
lobbies through compatible Steamworks matchmaking APIs. Compatibility is not
guaranteed: games may use different lobby metadata, filters, join protocols, or
Steamworks behavior. Treat this as a porting guide, not a promise that changing
the AppID alone will work.

### 1. Confirm Steamworks lobby compatibility

Before changing the project, check that the target game:

- Has a Steam AppID and uses Steamworks matchmaking lobbies.
- Returns the lobbies you want through the worldwide
  `RequestLobbyList`/`LobbyMatchList_t` flow used here.
- Uses the Steamworks lobby ID and member-count APIs supported by this client.
- Can be initialized with the target AppID by a Steam client signed in to an
  account with access to that game.

Run the monitor and inspect **Raw Meta** on representative lobbies. Confirm that
the results contain useful lobby data and determine which keys identify the
lobby name, version, password/access, game phase, checksum/mods, and any
published host Steam ID. Do not assume another title uses HOI4's metadata keys.

### 2. Change the Steam AppID

While the monitor is running, click the game name in the page title to select
Hearts of Iron IV, Europa Universalis IV or V, Victoria 3, or Northgard. Choose
**Other game** to enter a game name and its actual Steam AppID; do not guess the
AppID. Saving updates `steam_appid.txt` and `game_name.txt` in the active
configuration directory, gracefully closes running supported games, restarts
the monitor, and asks Steam to launch the selected installed game. The browser
reloads after the new monitor starts. An uninstalled custom AppID can still be
monitored but cannot be launched. If Steamworks fails to start a selected
non-HOI4 game, the monitor restores the Hearts of Iron IV configuration and
restarts once; it reports an error rather than retrying if Hearts of Iron IV
also fails. If a running game does not close gracefully, the switch is cancelled
and the previous configuration is restored.

The files can also be edited manually: `steam_appid.txt` contains only the
numeric AppID, while `game_name.txt` contains the displayed game name.
`steam_client.py` reads and validates both at startup. Keep their filenames and
existing lookup behavior unchanged.

The signed-in account must own or otherwise have access to the target game for
Steamworks initialization to succeed. The initialization error reports the
configured AppID, so it does not need game-specific edits.

### 3. Map the target game's lobby metadata

The parser preserves lobby metadata as key/value pairs, so the raw values can
already be inspected. The webpage, however, expects HOI4-style keys including
`name`, `version`, `checksum`, `desc`, `status`, `password`, `join_phase`, and
`CSTEAMID`.

If the target game uses different keys, update the corresponding reads and
labels in `static/index.html`. In particular, review the lobby name, version,
checksum, status/access filters, search fields, and host ID fallback. If the
game does not publish an equivalent value, make that field optional or remove
that game-specific display/filter rather than presenting unrelated metadata as
if it had the same meaning.

`GetLobbyOwner` is queried through Steamworks independently of the metadata and
is preferred for the Host profile link. It may return `0` until the local Steam
client has joined or connected to a lobby; retain an appropriate fallback or
show that the owner is unavailable.

### 4. Verify joining separately

The **Fake Join** button calls Steamworks `JoinLobby` directly from the monitor.
Verify that the target game uses Steamworks matchmaking lobbies and that Steam
accepts a join request without the game running. The Lobby ID link separately
uses `steam://joinlobby/<AppID>/<LobbyID>/...` to ask Steam to open the target
game and join. Verify that the target game supports that URI format. Lobby
access rules still apply, and a successful Steamworks join does not guarantee
that the target game's own multiplayer protocol is available in this monitor.

### 5. Update setup text and validate

Set `steam_appid.txt` to the target AppID and `game_name.txt` to the displayed
game title. The monitor uses these values in Steamworks initialization errors,
startup output, the webpage title, and the Lobby ID link. Replace any remaining
HOI4-specific instructions and examples in this README with the target game's
details. If making a distributable build, also consider updating package and
executable names in `pyproject.toml`, `hoi4lobby.spec`, and
`build_standalone.ps1`; those names do not affect lobby querying.

Then verify the port in stages: confirm both configuration files contain the
target AppID and game title, start with Steam signed in to an account with game
access, refresh the lobby list, inspect raw metadata, check the displayed fields
and owner behavior, and test both the Fake Join action and the Lobby ID link. A
successful HOI4 query alone does not establish compatibility with another game.

## License

This project's source code and web UI are licensed under the [MIT License](LICENSE).

- **Third-party proprietary runtime:** `steam_api64.dll` is proprietary to
  Valve Corporation and is governed by the Steamworks SDK License Agreement; it
  is not covered by the MIT License and must not be redistributed without
  Valve's permission.
- **Disclaimer:** This is an unofficial community tool and is not affiliated
  with or endorsed by Paradox Interactive or Valve Corporation.
