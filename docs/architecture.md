# Architecture: HOI4 Lobby Monitor

## Purpose and current shape

This is a cross-platform, single-process Python application that queries
Steamworks matchmaking through the locally installed Steam client and serves a
static browser UI over HTTP. Its local collector supports Windows and macOS.
It also has an optional hosted Steam OpenID and local companion flow for
visitor-owned friend presence.

The application is intentionally small and dependency-free at runtime. It is
not currently a horizontally scaled web service: lobby snapshots, profile cache,
sign-in sessions, pairing codes, and companion snapshots live in process memory.

## Components and responsibilities

| Component | Responsibility |
| --- | --- |
| `src/hoi4lobby/app.py` | CLI entry point; reads arguments, creates services, starts HTTP serving, and closes resources. |
| `src/hoi4lobby/web_server.py` — `LobbyService` | Owns one `SteamClient`, serializes Steam operations through a dedicated worker queue, shares cached lobby snapshots, and retains short-lived profile results. |
| `src/hoi4lobby/web_server.py` — HTTP server/handler | Serves the API and static UI, validates HTTP inputs, applies local-request restrictions to local presence/profile lookups, and delegates operations to services. |
| `src/hoi4lobby/steam_client.py` — `SteamClient` | Windows/macOS `ctypes` boundary for the platform Steamworks runtime (`steam_api64.dll` or `libsteam_api.dylib`): initialization/shutdown, callback pumping, lobby and friend queries, profile data, joins, and inspection. |
| `src/hoi4lobby/steam_game.py` | Finds installed Steam libraries, requests graceful closure of supported Windows game processes, and asks Steam to launch the selected installed game during a game switch. On macOS, Steam launches through its `steam://run/` URL handler and running games remain open. |
| `src/hoi4lobby/parser.py` | Converts Steam lobby source data into immutable `LobbyInfo` values and serializable JSON-ready dictionaries. |
| `src/hoi4lobby/web_auth.py` — `HostedFriendService` | Optional OpenID verification, signed in-memory sessions, CSRF checks, expiring one-use pairing, and private companion snapshot relay/sanitization. |
| `src/hoi4lobby/companion.py` | Runs beside the visitor's Steam client; reads visible friend presence for the paired web session or, in explicit host mode, publishes a temporary Steam relay-location marker for friends. |
| `src/hoi4lobby/static/index.html`, `dashboard.css`, `dashboard.js` | Browser document, styling, and client behavior. The UI talks to the HTTP API and does not call Steamworks itself. |
| `steam_appid.txt`, `game_name.txt` | Runtime game configuration. `steam_client.py` reads these next to the selected application/config directory; the local-only game picker updates them and restarts the monitor. |
| `build_standalone.ps1`, `build_standalone.sh`, `*.spec` | Build and packaging configuration for the Windows and macOS standalone applications. |

## Main runtime flows

### Local lobby monitoring

1. `main.py` creates `LobbyService` and starts it.
2. The service worker constructs and initializes `SteamClient`; it clears an
   inherited `SteamAppId` so `steam_appid.txt` remains authoritative. Startup
   errors are propagated so the application exits with a clear failure. After
   initialization, the Steamworks-reported AppID is checked against the
   configured AppID; a mismatch shuts down the session instead of serving
   another game's lobby data.
3. HTTP requests for a snapshot enqueue work on that one worker. The worker
   pumps Steam callbacks and queries Steamworks, then the service returns a
   cached result to HTTP handlers.
4. The handler serializes the result as JSON. Lobby and Steam IDs are strings
   in browser-facing payloads to avoid JavaScript 64-bit integer precision loss.
5. `static/index.html` renders the data and requests refreshes/actions through
   the API.

The local UI can update the selected game's AppID and display name. The API
saves both configuration files and shuts down the current process; the entry
point waits for the Steam worker and old process to exit, gracefully closes
running supported game processes, and then relaunches. The new monitor asks
Steam to launch the selected game when it is installed. An uninstalled custom
AppID can still be monitored but cannot be launched. The browser reloads once
the new server is healthy and reports launch failures or a rollback. If
Steamworks startup fails for a non-default game, the entry point restores the
Hearts of Iron IV configuration and retries once. A failure on the default game
is reported without another restart. The configuration endpoint is restricted
to loopback requests.

Lobby queries are demand-driven, not a periodic background poller. A query
timeout or Steamworks error is represented explicitly while retaining a
previous lobby snapshot when one is available.

### Public profile join link lookup

The local UI can look up a numeric SteamID64 on Steam Community and extract a
public `JOIN GAME` link for the currently selected AppID. The lookup is served
only to loopback requests, fetches only the canonical Steam Community profile
host over HTTPS, and returns a validated `steam://joinlobby` URI and lobby ID.
It does not use a Steam login, scrape friend presence, retain profile HTML, or
join the lobby unless the user chooses one of the explicit join actions. A
missing public link, a link for another AppID, or a Steam Community request
failure is reported rather than inferred.

Lobby inspection temporarily joins through `SteamClient`, returns the owner and
member profiles, and then leaves. Host network details are optional: the client
reads advertised lobby game-server IP/port and server Steam ID through
matchmaking when available, plus compatible ping/loss values from lobby
metadata. Steam matchmaking does not guarantee live ping or packet-loss
measurements, so the browser reports that they were not published rather than
inventing values. When Steam supplies only a server identity and no address, the
browser distinguishes that from a parser failure and reports that no direct
address was advertised.

After leaving the lobby, inspection sends one ICMP echo to the advertised IPv4
address when available. The result is returned as `direct_ping_ms` and
`direct_ping_status`; it is a reachability check, not HOI4 session latency or a
probe of the advertised server port. ICMP may be blocked independently of the
game connection.

The room-ID panel also offers **Connect in HOI4**, which opens Steam's
`steam://joinlobby/<AppID>/<LobbyID>` handoff. Steam can deliver the join request
to an already-running game or launch it with the lobby ID. This is a separate
user action from inspection and does not use the monitor's Steamworks lobby
worker. Active HOI4 transport RTT is not yet returned by the dashboard; it needs
a validated observer for the game session after connection.

An opted-in host can run `companion.py --share-relay-estimate --lobby-id ...`.
The companion publishes a serialized Steam ping-location marker in
app-specific Rich Presence, associated with that lobby ID and refreshed while
the companion is running. This marker is visible to the host's Steam friends;
it contains no IP address, but does reveal an approximate relay-network
location. A viewer who is a Steam friend can compare the marker with their own
Steam ping location to display a Steam relay-route RTT estimate. The marker is
ignored if it is for another lobby or older than three minutes. Ctrl+C marks it
inactive. This is a route estimate, not a measurement of the game's active
connection, and does not measure packet loss. It requires compatible
Steamworks networking-utils exports; if unavailable, regular lobby inspection
continues without the estimate.

### Player bookmarks

Player bookmarks are browser-only user data. A user can enter a SteamID64
manually or assign a category to a member returned by lobby inspection. The UI
stores the SteamID64, optional display name, and category in that browser
origin's `localStorage`; it does not add a server endpoint, database, or
companion payload. Bookmarks are not shared across browsers or devices and can
be cleared with that browser's site data. During inspection, bookmarked
`Repeat Mistakes` players receive a prominent, smoothly pulsing red highlight;
`Expert` players receive a green highlight. The UI does not infer a player's
category or evaluate unbookmarked players.

### Optional hosted sign-in and friend presence

1. When both `PUBLIC_BASE_URL` and `SESSION_SECRET` are configured,
   `HostedFriendService` enables Steam OpenID sign-in. With neither configured,
   local-only behavior remains available.
2. OpenID validates the visitor's Steam identity; it is not a Steam Web API or
   matchmaking authorization token.
3. The signed-in browser requests a short-lived pairing code. The companion
   running on that visitor's PC verifies its Steam account through the local
   Steam client and claims the code. The server requires the Steam ID to match
   the signed-in session.
4. The companion periodically sends a sanitized snapshot containing allowlisted
   friend presence and published lobby metadata using its pairing access token.
   The matching web session alone can read it.
5. Session, pairing, token, and snapshot state is in memory and expires or is
   lost when the service restarts. No friend snapshot persistence is provided.

## Important boundaries and invariants

- **Steamworks thread ownership:** all Steam operations for the web app go
  through the `LobbyService` queue and its one worker thread. Keep callbacks,
  client initialization, operations, and shutdown within that ownership
  boundary; do not add direct Steam calls to request threads.
- **Parsing boundary:** `parser.py` owns conversion of lobby data to
  `LobbyInfo`; keep Steam ABI details out of the parser and HTTP layer.
- **HTTP boundary:** validate external inputs before invoking service methods.
  Preserve existing status codes and JSON shapes unless a change explicitly
  requires otherwise.
- **Identity precision:** serialize Steam IDs and lobby IDs as strings wherever
  browser JavaScript consumes them.
- **Bookmark storage:** keep player bookmarks in browser-local storage unless a
  future requirement explicitly defines account ownership, synchronization,
  and server-side retention. Treat category labels as a user's subjective
  notes, not an objective player rating.
- **Privacy boundary:** only data shared by Steam and validated by the
  companion/server is relayed. Pairing binds that data to one verified Steam
  account and one web session. Do not imply that OpenID grants access to private
  data. Host relay diagnostics are a separate explicit opt-in and their
  app-specific Rich Presence is visible to Steam friends; never expose or
  derive a direct IP address from the relay marker.
- **Credential boundary:** the app must not collect Steam passwords or Steam
  Guard codes. Never expose a server-side secret to the browser or commit it.
- **Deployment boundary:** the standard-library HTTP server is suitable for the
  current local application and development. Hosted use requires HTTPS behind
  a correctly configured reverse proxy; do not expose the development server
  directly as a production service. Hosted mode does not change the local
  Steamworks requirement for the lobby collector.
- **Third-party runtime:** `steam_api64.dll` and `libsteam_api.dylib` are
  proprietary Valve software. Keep them out of public source repositories,
  images, and release artifacts. Each private Windows/macOS deployment must
  provision its matching runtime separately beside the executable/application
  or in its working directory, subject to Valve's SDK license terms. This does
  not make Linux containers supported; the collector also requires Steam on the
  same host.

## Testing and packaging

Tests use the standard-library `unittest` framework and exercise HTTP endpoints,
auth/session rules, and static assets without requiring a live Steam client.
Run them with:

```powershell
python -m unittest discover -s tests -v
```

The project targets Python 3.11+ and has no runtime package dependencies.
Standalone packaging is configured by `build_standalone.ps1`,
`build_standalone.sh`, and the PyInstaller spec files. Public release packaging
excludes the proprietary Steamworks runtime; each runtime host supplies the
official platform runtime through a separate, authorized provisioning step.

## Change-impact checklist

Before changing a flow, identify its owner and downstream consumers:

1. For lobby parsing/schema changes, inspect `parser.py`, `steam_client.py`,
   `web_server.py`, `static/index.html`, and the related tests.
2. For HTTP changes, preserve route behavior and validate request size, types,
   identity/origin requirements, response status, and JSON shape.
3. For auth or companion changes, maintain OpenID assertion verification,
   session/CSRF/origin checks, account-bound one-use pairing, expiry, snapshot
   sanitization, and private reads.
4. For Steamworks changes, verify ABI signatures and callback behavior, keep
   calls serialized on the worker, and test logic with fakes where possible.
5. For configuration or packaging changes, check source and frozen-app lookup
   behavior, monitor and companion builds, setup docs, and the Steamworks runtime
   redistribution boundary.

Keep the current architecture until a concrete requirement justifies a
migration. In particular, do not introduce a database, cache service, async web
framework, or polling daemon as incidental cleanup; each changes deployment,
failure, or lifecycle behavior and needs an explicit design decision.

[← Back to README](../README.md)
