# HTTP API

The local server serves the webpage and JSON API. Steamworks operations are
delegated through the `LobbyService` worker; HTTP handlers do not call
Steamworks directly.

## Local and lobby endpoints

- `GET /` — serves the monitor webpage.
- `GET /api/lobbies` — returns the cached lobby snapshot, or queries Steamworks
  if none is cached. Add `?refresh=1` to force a live query.
- `POST /api/refresh` — forces a live Steamworks query and returns JSON.
- `POST /api/join` — requests a Steamworks lobby join. Send
  `{"lobby_id":"<Steam lobby ID>"}` as JSON. This does not launch the game.
- `POST /api/inspect` — temporarily joins a lobby, returns metadata and member
  profiles, then leaves. Send `{"lobby_id":"<Steam lobby ID>"}` as JSON. Steam
  access rules still apply.
- `GET /api/health` — reports the active AppID, game name, and game launch
  status along with `{"status":"ok"}`.
- `GET /api/steam/friends/lobbies` — checks the local signed-in Steam account's
  visible friends for the configured game's presence. It returns only published
  country/year presence and safe lobby metadata when Steam provides a lobby ID.
  This endpoint is restricted to loopback requests and does not join a lobby.

## Hosted authentication and companion endpoints

These are enabled only when hosted authentication is configured:

- `GET /api/auth/status` — reports local mode or the current hosted sign-in
  session.
- `GET /auth/steam/login` and `GET /auth/steam/callback` — start and validate
  Steam OpenID sign-in.
- `POST /api/auth/logout` — ends the current in-memory web session.
- `POST /api/companion/pair` — creates a short-lived pairing code for a signed-in
  visitor.
- `POST /api/companion/claim` and `POST /api/companion/update` — companion-only
  pairing and in-memory friend snapshot relay.
- `GET /api/companion/data` — returns a live snapshot only to its matching
  signed-in web session.

Timeouts and Steam errors are returned explicitly and shown in the webpage
banner. When a previous lobby snapshot exists, it may be retained while the
error is reported. Hosted sessions and companion snapshots are ephemeral; see
[Hosted Steam sign-in and friend presence](hosted-friend-presence.md).

[← Back to README](../README.md) 