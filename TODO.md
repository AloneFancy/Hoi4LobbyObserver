# TODO: Online Web Deployment with Steam Sign-In

This document outlines what is needed to evolve **HOI4 Lobby Monitor** from a
local desktop tool (using `steam_api64.dll` + a local signed-in Steam client)
into a public online web application with **Sign in through Steam**.

---

## 1. Architectural Constraint: `steam_api64.dll` vs. Hosted Web Apps

- **Why the local `steam_api64.dll` flow cannot serve remote users directly:**
  `steam_api64.dll` requires an active, signed-in Steam desktop client on the
  *same host* as the Python server. Remote visitors opening a website cannot
  lend their local Steam client IPC to your cloud server.
- **What Steam OpenID 2.0 does (and does not) provide:**
  "Sign in through Steam" (`https://steamcommunity.com/openid`) verifies a
  visitor's 64-bit `SteamID` (`CSteamID`), **not** an OAuth token for calling
  `ISteamMatchmaking` on their behalf. Therefore, lobby querying on a public web
  server must be decoupled from visitor login.
- **Per-visitor friend presence:** the optional Steam OpenID and local
  companion flow is implemented. Each visitor's companion reads that visitor's
  local Steam client and relays the data to the matching web session; OpenID
  alone is not treated as permission to read private friends lists.

---

## 2. Backend Matchmaking Collector (Server-Side)

- [ ] **Decouple lobby polling from HTTP requests:**
  Run a background collector service that polls HOI4 (`AppID 394360`) lobbies
  on a fixed interval (e.g., every 15–20 seconds) and stores snapshots in shared
  cache (Redis or in-memory store) so all web visitors read cached results.
- [ ] **Choose a server-side Steam connectivity strategy:**
  - **Option A — Dedicated Steam CM Protocol Client (cross-platform Linux/Docker):**
    Use a Steam Connection Manager (CM) library (e.g., `SteamKit2` in .NET,
    `steam-user` in Node.js, or a Python CM client) authenticated with a
    dedicated service account (or anonymous/app-capable session if permitted for
    `394360` matchmaking) to send `ClientMMGetLobbyList` and fetch lobby
    metadata without needing the full Steam desktop GUI.
  - **Option B — Dedicated Windows Worker Host:**
    Run the existing `steam_api64.dll` collector on a private Windows VM/host
    with a dedicated service Steam account signed in, pushing JSON snapshots to
    the public web API over an authenticated internal endpoint.
- [ ] **Service account security:**
  - Never use a personal Steam account in production.
  - Store credentials, Steam Guard / TOTP shared secret, or refresh tokens in
    environment variables or a secrets manager (never in Git).
  - Add circuit breakers, backoff, and timeout handling for Steam CM
    disconnects or Valve maintenance windows (e.g., Tuesday Steam maintenance).
- [ ] **Respect query limits:**
  Steam matchmaking caps unfiltered lobby queries (50 lobbies per request).
  Add optional server-side filter shards (by distance/region or metadata keys) if
  broader global coverage is needed.

---

## 3. Online User Authentication ("Sign in through Steam")

- [x] **Implement optional Steam OpenID 2.0 endpoints:**
  - `GET /auth/steam/login` — redirect users to
    `https://steamcommunity.com/openid/login` with `openid.ns`,
    `openid.mode=checkid_setup`, `openid.return_to`, and `openid.realm`.
  - `GET /auth/steam/callback` — validate the signed OpenID response server-side
    by posting `openid.mode=check_authentication` back to Steam's OpenID endpoint
    and parsing the verified 64-bit `SteamID` from `openid.claimed_id`.
  - `POST /api/auth/logout` — clear the in-memory visitor session.
- [x] **Session & CSRF protection:**
  - Use signed `HttpOnly`, `SameSite=Lax` cookies; `Secure` is enabled for HTTPS.
  - Enforce session-bound CSRF tokens and same-origin checks on browser actions.
  - Session data is intentionally in memory only; process restart requires users
    to sign in and pair again.
- [x] **Visitor-owned friend presence via companion:**
  - Pair with a short-lived, single-use code and verify that the companion's
    SteamID matches the signed-in web account.
  - Relay only allowlisted friend presence and Steam-published lobby metadata in
    memory; no Steam password, Steam Guard code, or Web API key is requested.
  - Run `companion.py` beside the user's signed-in Steam client; the companion
    sends updates over HTTPS and can be stopped from its terminal.
- [ ] **Deploy hosted sign-in:** configure `PUBLIC_BASE_URL` and a random
  `SESSION_SECRET`, publish the Steam OpenID callback over HTTPS, and validate
  the flow on the production domain.
- [ ] **Steam Web API enrichment (server-side only):**
  - Register a **Steam Web API Key** (`STEAM_WEB_API_KEY` env var — never expose
    it to the frontend).
  - Fetch user avatar and persona name via
    `ISteamUser/GetPlayerSummaries/v2` and cache profiles briefly.
  - Optional: check HOI4 ownership via `IPlayerService/GetOwnedGames/v1` or
    highlight lobbies hosted/joined by Steam friends via
    `ISteamUser/GetFriendList/v1` (when the user's profile/friends list is public).

---

## 4. Web App & UI Features for Signed-In Users

- [ ] **User profile header:** Display signed-in Steam persona name, avatar,
  and Sign Out button (following Valve's "Sign in through Steam" button
  branding guidelines).
- [ ] **Direct Steam join link:** Add a **Join Lobby** action using
  `steam://joinlobby/394360/<lobby_id>/<owner_steam_id>` (when owner metadata is
  available) or `steam://joinlobby/394360/<lobby_id>`.
- [ ] **Saved checksum / mod presets:** Let signed-in users save preferred HOI4
  checksums/versions or favorite mods in a database (PostgreSQL / SQLite) and
  one-click filter matching lobbies.
- [ ] **Push / live updates:** Optional Server-Sent Events (`GET /api/stream`) or
  WebSockets so connected browsers update automatically when the collector
  publishes a new snapshot.

---

## 5. Production Infrastructure & Hardening

- [ ] **Upgrade web server stack:** Move from stdlib `ThreadingHTTPServer` to
  ASGI/WSGI (e.g., `FastAPI` + `Uvicorn` or `Gunicorn`) behind a reverse proxy
  (`Nginx`, `Caddy`, or `Cloudflare`) with HTTPS/TLS termination.
- [ ] **Rate limiting & abuse protection:**
  - Restrict public `/api/lobbies` reads to cached snapshots only (do **not**
    allow anonymous web users to trigger unthrottled live Steam queries).
  - Add per-IP rate limiting on `/auth/steam/*` and `/api/*`.
- [ ] **Observability:** Structured JSON logging, `/api/health` + `/api/ready`
  probes, metrics for Steam query latency, active lobby counts, and error rates.
- [ ] **Deployment & packaging:**
  - Containerize the web tier (`Dockerfile` + `docker-compose.yml`).
  - Keep Valve's runtime out of public repositories, images, and artifacts.
    Privately provision the required runtime to a supported Windows/macOS
    collector host (with Steam running there) in accordance with the SDK
    license; a Linux container cannot run the current collector.
  - Configure `.env.example` (`PUBLIC_BASE_URL`, `SESSION_SECRET`,
    `STEAM_WEB_API_KEY`, `REDIS_URL`, `POLL_INTERVAL_SECONDS`).
