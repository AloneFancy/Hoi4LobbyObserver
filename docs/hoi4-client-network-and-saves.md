# Hearts of Iron IV Client Connections and Savegame Access

*Research note, 14 December 2026*

This document describes the public Steamworks APIs relevant to HOI4 lobbies,
what is known publicly about the game's multiplayer state, and the supported
ways to obtain a save file. It distinguishes Valve's general Steamworks
documentation from HOI4-specific behavior. Paradox does not document HOI4's
current network protocol as a public API, so this document does not assume that
HOI4 uses any particular Steam transport implementation.

## Summary

- A Steam lobby ID identifies a matchmaking lobby. It is not a host file path,
  a save identifier, or a credential that grants access to host data.
- Steamworks matchmaking exposes lobby discovery, published metadata,
  membership, invitations, and join operations. The game's multiplayer network
  session is a separate layer.
- A HOI4 save is available through a host's local save or an authorized sharing
  path. Steam Cloud APIs are app-scoped and require the relevant account
  authorization; they do not resolve a lobby ID into another player's save.
- This project reads lobby and friend-presence data through Steamworks. It does
  not read HOI4's process memory, gameplay traffic, or save files.

## Connection model

Steamworks describes matchmaking lobbies as a way for players to find one
another, exchange lobby metadata, and join. The lobby is a coordination object
on Steam's backend. Valve explicitly separates matchmaking and lobbies from
the networking features used to carry the game's session traffic. A game must
use a networking API, a game server, or its own networking layer for that
traffic. [Steam Matchmaking & Lobbies](https://partner.steamgames.com/doc/features/multiplayer/matchmaking),
[Steam multiplayer overview](https://partner.steamgames.com/doc/features/multiplayer)

```mermaid
sequenceDiagram
    participant Player as Player / Steam client
    participant Backend as Steam matchmaking backend
    participant Host as HOI4 host client
    participant Guest as HOI4 joining client
    Player->>Backend: RequestLobbyList or follow invite
    Backend-->>Player: Lobby ID and published metadata
    Player->>Backend: JoinLobby(lobby ID)
    Backend-->>Player: LobbyEnter callback / access result
    Player->>Host: HOI4 establishes its multiplayer session
    Host-->>Player: Game synchronization and session data
```

### Lobby discovery and join

The documented Steamworks flow is:

1. Initialize Steamworks for the game's AppID with the signed-in Steam client.
   Valve's initialization guidance says the active account should have a
   license for that AppID.
2. Call `ISteamMatchmaking::RequestLobbyList` and process its asynchronous
   result. Steam documents results as non-full, joinable public or invisible
   lobbies. Private and friends-only lobbies are not returned by ordinary
   search.
3. Read lobby metadata with `GetLobbyData` or `RequestLobbyData` when the
   client knows the lobby.
4. Call `JoinLobby` and wait for the `LobbyEnter_t` result. Steam can launch a
   game with `+connect_lobby <lobby ID>` when a user follows a join link; when
   the game is already running, it can deliver a join-request callback and the
   game decides how to handle it.

See Valve's [`SteamAPI_Init`](https://partner.steamgames.com/doc/api/steam_api)
and [`ISteamMatchmaking`](https://partner.steamgames.com/doc/api/ISteamMatchmaking)
references. These APIs describe lobby discovery and membership. They do not
define a generic API for reading another player's local files.

### The gameplay connection

Joining a Steam lobby does not by itself describe or expose HOI4's gameplay
connection. Steam's current networking documentation describes options such
as peer-to-peer messages, connection-oriented sockets, and relayed connections
through Steam Datagram Relay. That documentation explains Steamworks options;
it does not establish which transport a particular HOI4 release uses.
[Steam Networking](https://partner.steamgames.com/doc/features/multiplayer/networking)

HOI4 has its own multiplayer synchronization and resynchronization behavior.
Paradox has described parts of that behavior publicly; see the save-transfer
notes below. Those descriptions do not specify a third-party API or the exact
transport used by every current version.

### Future work: active HOI4 transport RTT

The monitor's **Direct ICMP ping** is only a reachability check. A Steam lobby
ID does not expose an active game connection. The room-ID panel can ask Steam
to deliver `steam://joinlobby/<AppID>/<LobbyID>` to a running HOI4 client or
launch the game with that lobby ID. To measure the room's game transport, HOI4
must finish connecting to that room on the same PC; the dashboard does not yet
return active-session RTT.

A promising prototype is a local, opt-in passive packet observer. An
[unofficial HOI4 traffic-analysis project](https://github.com/106-/hoi4-sigint)
reports a 25-byte reliable-stream header with a send byte offset and a
cumulative receive acknowledgement, and documents live capture on Windows
through Npcap. Treat those findings as reverse-engineering notes, not a Paradox
or Valve protocol guarantee. Review the project's current implementation and
license before considering code reuse.

Prototype the RTT estimate as follows:

1. Let the user explicitly send the selected lobby ID to HOI4 through Steam's
   join link. Start monitoring only after the client is connected to the target
   room. Associate any sample with the selected lobby ID and the discovered
   HOI4 session flow. Observe traffic passively; do not inject code or packets.
2. Passively capture the HOI4 flow. For each outgoing reliable payload, record
   its monotonic send time and ending byte offset. When an incoming packet's
   cumulative acknowledgement covers that offset, record elapsed time as an
   application-transport RTT sample. Ignore retransmissions and duplicate
   acknowledgements; report a rolling median and sample age, with packet loss
   kept as a separate metric.
3. Verify that the observed peer is the room host. The in-game transport may
   use direct peer traffic or a relay, and some paths may hide or wrap the
   stream so the offsets cannot be read. In that case, report the game RTT as
   unavailable; do not fall back silently to ICMP or the Steam route estimate.
4. Compare samples with controlled direct and relayed sessions and the value
   shown by HOI4, if any. Community reports describe very large HOI4 “ping”
   values that can track a client falling behind simulation, so validate what
   the game's displayed value means before labeling transport RTT as that same
   value. See this [HOI4 multiplayer report](https://steamcommunity.com/app/394360/discussions/2/597412823492378554/)
   as anecdotal evidence only.
5. If the product must reproduce HOI4's own displayed number exactly, find a
   supported client telemetry hook first. No public HOI4 API for that value has
   been identified. A local screen/OCR experiment can establish whether a
   stable readout exists, but should be a separate fallback because it depends
   on window visibility, resolution, localization, and UI layout.
6. Keep results local and opt-in. If later exposed through the API, use a
   separate field such as `game_transport_rtt_ms` with source, `observed_at`,
   lobby/session identity, and status. Do not overload `ping_ms` (lobby
   metadata), `direct_ping_ms` (ICMP), or `relay_estimate_ms` (Steam route
   estimate).

## What the public APIs expose

| Interface or feature | Data or action | Boundary |
| --- | --- | --- |
| `ISteamMatchmaking::RequestLobbyList` | Searchable lobby IDs and published lobby data | Only results Steam exposes under the lobby's type, joinability, capacity, filters, and account access. |
| `RequestLobbyData` / `GetLobbyData` | Host-published key/value metadata | Values the lobby owner chose to publish; not arbitrary host files. |
| `JoinLobby` / `GetLobbyMemberByIndex` | Join result and member IDs after joining | Steam applies the lobby's access rules. Membership APIs have member-only requirements. |
| `ISteamFriends::GetFriendGamePlayed` | A friend's visible game presence and, when supplied, lobby ID | Friend presence depends on Steam making it visible. It does not return a save file. |
| `GetLobbyGameServer` | Optional advertised game-server IP, port, or Steam ID | Only information set on the lobby; not necessarily the gameplay route or a direct host address. |
| `ISteamNetworking*` APIs | Messages or connections for a game that implements them | Transport APIs, not a general-purpose lobby-data or file-download API. |

Valve's matchmaking reference documents the lobby metadata and game-server
fields. Its networking overview explains that P2P traffic may use direct
connections or Valve relays, so an observer should not infer a host's direct IP
or transport from a lobby ID alone.
[Matchmaking API](https://partner.steamgames.com/doc/api/ISteamMatchmaking),
[Steam Networking](https://partner.steamgames.com/doc/features/multiplayer/networking)

## Savegame access

### Local save file

HOI4 saves are game files written on a participating computer when the game
saves. The commonly documented Windows save directory is:

```text
%USERPROFILE%\Documents\Paradox Interactive\Hearts of Iron IV\save games
```

The actual user-data directory can differ when the player has configured a
custom path or uses a different operating system. The game can expose a save to
another person through an intentional file share or an opt-in host-side
companion that uploads a completed file.
[HOI4 save-data location](https://www.pcgamingwiki.com/wiki/HOI4)

### Steam Cloud

HOI4's Steam store page lists Steam Cloud support. Valve documents two relevant
interfaces:

- `ISteamRemoteStorage` lets the running game enumerate and read files for its
  Steam Cloud integration.
- The `ICloudService` Web API supports cloud-file enumeration with `read_cloud`
  OAuth access. The API documentation describes the AppID as **your App ID**
  and the files as the user's Steam Cloud files for that game.

These are account- and app-scoped cloud-save interfaces. They do not take a
lobby ID and return an arbitrary host's save. Cloud synchronization also does
not guarantee that the latest active session state is already present as a
completed cloud file. A separate authorization for Steam Cloud is required;
Steam OpenID sign-in in this project only establishes the visitor's Steam
identity.
[HOI4 on Steam](https://store.steampowered.com/app/394360),
[Steam Cloud](https://partner.steamgames.com/doc/features/cloud),
[`ISteamRemoteStorage`](https://partner.steamgames.com/doc/api/ISteamRemoteStorage),
[`ICloudService`](https://partner.steamgames.com/doc/webapi/ICloudService)

### Multiplayer save transfer

A Steam Community answer reports that when the host loads a saved multiplayer
campaign in the lobby, HOI4 transfers that save to the other players before the
session starts. This is a host-initiated in-game flow, not a Steamworks
matchmaking endpoint. Treat the exact behavior as community-reported and verify
it against the current game version.
[Steam Community discussion](https://steamcommunity.com/app/394360/discussions/0/569290861948490548/)

Paradox's 2019 HOI4 developer diary also describes host-triggered resync as
sending the current host state to the session as a savegame for clients to
load. This is game-managed recovery inside an active session, not a public
third-party download API.
[HOI4 developer diary #42: Tech bugaloo II - Dragonslaying!](https://www.reddit.com/r/hoi4/comments/bzqbbq)

## How this project fits

The project uses the local Steamworks runtime. [`steam_client.py`](../steam_client.py)
initializes Steamworks, queries lobby lists, reads published metadata, joins
and inspects lobbies, and checks Steam-visible friend presence. Inspection
temporarily joins a known lobby ID to read metadata and members, then leaves.
The `GetLobbyGameServer` data is optional and can be absent.

The project has no API call for reading HOI4's save folder, enumerating another
account's Steam Cloud, querying the HOI4 gameplay session, or asking the host
for a save. Its existing [`companion.py`](../companion.py) sends a narrow,
sanitized friend-presence JSON snapshot through the paired web session; it is
not a file-transfer client. The hosted authentication flow uses Steam OpenID,
which does not grant private Steam data or cloud-file access.
[Project architecture](architecture.md),
[hosted friend-presence design](hosted-friend-presence.md)

## Supported extension for save sharing

For this project, a host-approved flow is the practical design:

1. The host signs in and pairs the companion on the host's own computer.
2. The host selects a `.hoi4` save or explicitly enables watching the save
   directory. The companion uploads only a completed save over HTTPS.
3. The host associates that upload with a lobby ID and selects its audience and
   expiry. Treat the lobby ID as an index, never as the access token.
4. A viewer enters the ID. The service returns a save summary or download only
   when the host's sharing settings authorize that viewer.
5. The service applies file-size limits, hashes the upload, deletes it at
   expiry, and lets the host revoke sharing.

This uses the host's normal save or autosave output and does not need to join,
instrument, or control the HOI4 process. It also works when the viewer is not
one of the lobby members.

## Source and confidence notes

- Valve's Steamworks API and Steam Cloud documents are the primary sources for
  documented API behavior and access scopes.
- The HOI4 resynchronization description above is from a 2019 developer diary
  archive. The normal multiplayer load transfer is from a Steam Community
  answer. Neither is a contract for a public third-party API or every current
  game version.
- The exact transport, packet formats, live-state serialization, and current
  save-transfer internals of HOI4 are not specified by the public API sources
  cited here. The project should rely on documented APIs and host-authorized
  file sharing instead of assuming undocumented game internals.

[← Back to README](../README.md)
