# Troubleshooting

- **Missing Steamworks runtime:** place the official platform runtime beside
  `main.py` or the standalone monitor: `steam_api64.dll` on Windows or
  `libsteam_api.dylib` on macOS. See
  [Installation](installation.md#prepare-steamworks).
- **`"An error has occured"` or startup hangs:** the runtime may be modified,
  corrupted, or built for a different architecture. Replace it with the
  matching unmodified file from the official Steamworks SDK. Never use proxy or
  third-party runtime downloads.
- **Steam client is not running:** start Steam, sign in, and make sure it is not
  in Offline Mode, then restart the monitor.
- **`SteamAPI_InitFlat` / `SteamAPI_Init` failed:** confirm the signed-in
  account has access to AppID `394360`, `steam_appid.txt` contains `394360`, and
  Steam is running and signed in.
- **Port 8000 is occupied:** the app selects an available port and prints the
  URL to use. You can also choose a port with `--port`; `--port 0` asks the OS
  for an ephemeral port.
- **Query timeout:** check Steam connectivity. The app reports the timeout and
  keeps the last cached snapshot when available.
- **No lobbies found:** zero results may mean no matching public lobbies are
  currently available; it does not necessarily mean the monitor failed.
- **No host address or ping shown:** Steam matchmaking does not guarantee
  publishing network measurements. The UI distinguishes unavailable data from
  an address it could not parse.

For the complete setup sequence, see [Installation](installation.md).

[← Back to README](../README.md)
