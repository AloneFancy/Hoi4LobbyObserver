# Adapting the monitor to another game

The monitor may work with another Paradox game if it exposes compatible
Steamworks matchmaking lobbies. Compatibility is not guaranteed: games may use
different lobby metadata, filters, join protocols, or Steamworks behavior.
Changing the AppID alone may not be sufficient.

## 1. Confirm Steamworks compatibility

Before adapting the project, check that the target game:

- Has a Steam AppID and uses Steamworks matchmaking lobbies.
- Returns the desired lobbies through the worldwide
  `RequestLobbyList` / `LobbyMatchList_t` flow used here.
- Uses the Steamworks lobby ID and member-count APIs supported by this client.
- Can be initialized with the target AppID by a Steam client signed in to an
  account with access to that game.

Run the monitor and inspect **Raw Meta** on representative lobbies. Identify
the keys for lobby name, version, password/access, game phase, checksum/mods,
and any published host Steam ID. Do not assume another title uses HOI4 metadata
keys.

## 2. Change the Steam AppID

While the monitor is running, click the game name in the page title to select
Hearts of Iron IV, Europa Universalis IV or V, Victoria 3, or Northgard. Choose
**Other game** to enter the correct game name and Steam AppID; do not guess the
AppID.

Saving updates `steam_appid.txt` and `game_name.txt` in the active configuration
directory, gracefully closes supported running games, restarts the monitor, and
asks Steam to launch the selected installed game. The browser reloads after the
new monitor starts. An uninstalled custom AppID can still be monitored but
cannot be launched.

If Steamworks fails to start a selected non-HOI4 game, the monitor restores the
Hearts of Iron IV configuration and retries once. It reports an error instead
of retrying if Hearts of Iron IV also fails. If a running game does not close
gracefully, the switch is cancelled and the previous configuration is restored.

The files can also be edited manually: `steam_appid.txt` contains only the
numeric AppID, while `game_name.txt` contains the displayed name. The
[`steam_client.py`](../steam_client.py) module reads and validates both at
startup. Keep their filenames and existing lookup behavior unchanged. The
signed-in account must have access to the target game for Steamworks
initialization to succeed.

## 3. Map lobby metadata

The parser preserves lobby metadata as key/value pairs, so raw values can be
inspected. The webpage expects HOI4-style keys including `name`, `version`,
`checksum`, `desc`, `status`, `password`, `join_phase`, and `CSTEAMID`.

If the target game uses different keys, update the corresponding reads and
labels in [`static/index.html`](../static/index.html). Review the lobby name,
version, checksum, status/access filters, search fields, and host ID fallback.
If the game does not publish an equivalent value, make that field optional or
remove the game-specific display/filter rather than presenting unrelated
metadata as if it had the same meaning.

`GetLobbyOwner` is queried through Steamworks independently of metadata and is
preferred for the Host profile link. It may return `0` until the local Steam
client has joined or connected to a lobby; retain an appropriate fallback or
show that the owner is unavailable.

## 4. Verify joining separately

The **Fake Join** button calls Steamworks `JoinLobby` directly from the monitor.
Verify that the target game uses Steamworks matchmaking lobbies and that Steam
accepts a join request without the game running. The Lobby ID link separately
uses `steam://joinlobby/<AppID>/<LobbyID>/...` to ask Steam to open the game and
join. Verify that the target game supports that URI format. Lobby access rules
still apply, and a successful Steamworks join does not guarantee that the
game's own multiplayer protocol is available in this monitor.

## 5. Update setup text and validate

Set `steam_appid.txt` to the target AppID and `game_name.txt` to the displayed
game title. These values appear in Steamworks initialization errors, startup
output, the webpage title, and the Lobby ID link. Replace any remaining
HOI4-specific instructions and examples in this guide with the target game's
details.

If making a distributable build, consider updating package and executable names
in [`pyproject.toml`](../pyproject.toml), [`hoi4lobby.spec`](../hoi4lobby.spec),
and [`build_standalone.ps1`](../build_standalone.ps1); those names do not affect
lobby querying.

Verify the configuration files, start with Steam signed in to an account with
game access, refresh the lobby list, inspect raw metadata, check displayed
fields and owner behavior, and test both Fake Join and the Lobby ID link. A
successful HOI4 query alone does not establish compatibility with another game.

[← Back to README](../README.md) 