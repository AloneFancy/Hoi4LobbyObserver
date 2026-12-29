# Using the monitor

The local app queries Steamworks matchmaking on its dedicated worker thread.
Results are displayed in pages of 50. Steamworks limits each lobby-list search
to at most 50 results and provides no offset/cursor for fetching later batches,
so pagination cannot currently expose more than that one search returns.
Searchable Invisible-type lobbies are included in the unfiltered worldwide
search. Full lobbies are requested too; private or friends-only lobbies that
Steam does not expose to lobby-list search cannot be collected.

## Find and inspect lobbies

- **Refresh Now** (or reloading the page) requests a fresh lobby list. Choose
  an auto-refresh interval of Off, 10, 20, 30, or 60 seconds if desired.
- Filter by name, mod, description, version, status, tag, checksum, `CSteamID`,
  access, or open slots. The table separates the lobby status, tag, and game
  version instead of showing the compound Steam `status` value as one field.
  HOI4's four-character game checksum is read from the trailing parentheses in
  the version string; the separate raw `checksum` metadata remains available
  under **Raw Meta** and is not treated as that game checksum.
- Steam may publish identical long strings for `mod` and `desc`. The table and
  inspection summary show that value once as **Mod / description**; individual
  mod names are not inferred when Steam provides no delimiters.
- Lobby inspection shows normalized metadata fields separately; its **Raw
  metadata** disclosure and **Raw Meta** in the table show the original Steam
  key/value pairs.
- Drag a divider in the table header to resize neighboring columns. Keyboard
  users can focus a divider and use the arrow keys (or Home/End) to resize.
- The Host column uses Steamworks `GetLobbyOwner` when available and falls back
  to `CSTEAMID` metadata. Steam may not resolve an owner until the local client
  has joined or connected to the lobby.

Click a lobby ID to ask Steam to open Hearts of Iron IV and join. **Fake Join**
calls Steamworks `JoinLobby` directly and does not launch the game. Steam may
reject the request if the lobby is full, password-protected, unavailable, or
otherwise inaccessible. A successful Steam lobby join does not necessarily put
you in the game's in-game player list; other lobby members may see your Steam
account join.

To inspect an unlisted room, enter its lobby ID under **Inspect a lobby by room
ID**. Inspection temporarily joins the lobby, reads its metadata and member
profiles, then leaves. Other members may briefly see your account join; this
does not bypass Steam's access rules. The currently signed-in Steam account's
member card is hidden by default; use **Show my Steam profile** to reveal it.
The player count includes the signed-in account either way.

The same room ID field has a **Connect in HOI4** action. It sends the selected
lobby to Steam with the documented `steam://joinlobby/<AppID>/<LobbyID>` link,
which asks Steam to route the join request to a running HOI4 client or launch
the game with that lobby. Steam and HOI4 still decide whether the account can
join. This is the game connection path; **Join to inspect** only reads Steam
lobby data and leaves again. The Steam account may become visible to lobby
members when the game joins.

The host card separates three values: **Lobby ping (published)** and packet
loss are shown only when lobby metadata includes them; **Direct ICMP ping** is
one ping to the advertised IPv4 address after the monitor leaves the lobby; and
**Steam relay RTT estimate** is based on Steam networking locations when the
host opted in. The ICMP check measures neither the HOI4 game session nor its
server port, and some hosts or networks block ICMP. A missing ICMP reply does
not by itself mean the lobby or game connection is unavailable. If Steam
provides only a server identity, the UI reports that no direct address was
advertised.

The dashboard does not yet report RTT measured from the active HOI4 game
transport. That requires observing the client's network session after the game
connects; the lobby link above handles the join request but does not read game
process memory or inject code.

The Host profile link uses `GetLobbyOwner` when possible. Steam may return an
owner ID of zero until the local client connects; the UI then uses the game's
`CSTEAMID` metadata fallback when available.

## Browser-only player bookmarks

You can add a SteamID64 manually or categorize a member from a lobby inspection.
Categories include Newcomer, Developing, Repeat Mistakes, Average, Skilled, and
Expert. Repeat Mistakes and Expert bookmarks receive distinct red and green
highlights during inspection. These are your notes, not automatic judgments of
unbookmarked players. Bookmarks are saved in this browser profile's local
storage and are not sent to the server or synchronized to other devices.

## Check friends

**Check friends** uses the Steam account already signed in to the local client
to show friends whose HOI4 presence Steam makes visible, including published
country/year Rich Presence. If Steam shares a lobby ID, the monitor can request
that lobby's public metadata without joining it. This local feature does not
ask for Steam passwords or Steam Guard codes.

## Find a public profile's lobby

Enter a 17-digit SteamID64 under **Find a public lobby by Steam profile**. The
monitor requests that numeric profile's public Steam Community page and looks
for its `JOIN GAME` link to the currently selected game. If Steam does not
publish that button, the profile is unavailable, or the link is for another
game, no lobby ID is returned. The page is fetched without signing in; the
lookup is local-only and does not store the profile page.

When a lobby is found, you can copy its ID, use **Join through Steamworks**
without launching the game, or open the profile's Steam join link to launch the
game. Joining can expose your Steam account to lobby members, and Steam may
reject a full, private, or unavailable lobby.

## Optional host relay-route estimate

A host can run the following command on their signed-in PC while a lobby is
active:

```powershell
python companion.py --share-relay-estimate --lobby-id "<lobby-id>"
```

This publishes a temporary Steam networking-location marker through
app-specific Rich Presence to the host's Steam friends. It does not publish an
IP address. Friends inspecting that exact lobby may see a relay-route RTT
estimate; this is not the game's actual session ping and does not measure packet
loss. The marker expires after three minutes and Ctrl+C deactivates it. This
mode does not send hosted friend-presence snapshots.

For the hosted companion flow, see [Hosted Steam sign-in with a local companion](hosted-friend-presence.md).

[← Back to README](../README.md)
