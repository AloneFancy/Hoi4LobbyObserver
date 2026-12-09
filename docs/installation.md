# Installation and local setup

The local lobby collector currently supports **Windows 64-bit**.

## Requirements

- Windows 64-bit and 64-bit Python 3.11 or newer, if running from source.
- The Steam desktop client, running and signed in to an account with access to
  Hearts of Iron IV (AppID `394360`).
- The official 64-bit Steamworks runtime, `steam_api64.dll`.

The application runtime uses Python's standard library; it does not require a
third-party Python Steamworks wrapper.

## Prepare Steamworks

Download the [Steamworks SDK](https://partner.steamgames.com/doc/sdk/api) from
Valve's official site. Access may require a Steamworks partner account. In the
SDK, locate:

```text
steamworks_sdk_<version>\sdk\redistributable_bin\win64\steam_api64.dll
```

Place `steam_api64.dll` beside `main.py` when running from source. Use only the
unmodified 64-bit runtime from the official SDK or a Steam-verified game
installation. Do not use third-party or modified DLLs. The DLL is proprietary
to Valve; do not commit or redistribute it without permission.

The Steam client must be running and signed in. The account must have access to
AppID `394360`; the runtime communicates with the local Steam client and does
not authenticate to Steam independently. The project has been tested with
Steamworks SDK 1.65 and retains fallbacks for older API exports.

To check the DLL's signature in PowerShell:

```powershell
Get-AuthenticodeSignature .\steam_api64.dll | Format-List Status, SignerCertificate
```

`steam_api64.dll` is 64-bit and must match the architecture of Python.

## Run from source

Open PowerShell in the project directory. Verify the app configuration:

```powershell
Get-Content steam_appid.txt
Get-Content game_name.txt
```

For the default HOI4 configuration, these files should contain `394360` and
`Hearts of Iron IV`, respectively. Keep their filenames and place them beside
the application configuration directory.

Start the monitor:

```powershell
python main.py --open
```

Without `--open`, open the printed URL in a browser. The default address is
`http://127.0.0.1:8000`. If port 8000 is occupied, the app selects an
OS-assigned available port and prints the URL to use.

Available options:

- `--host 127.0.0.1` — interface to bind.
- `--port 8000` — port to listen on. Use `0` to request an ephemeral port.
- `--open` — open the monitor in the default browser on startup.
- `--no-open` — suppress automatic browser opening in the standalone app.

Press **Ctrl+C** in the terminal to stop the server. See [Using the monitor](using-the-monitor.md)
for the browser workflow and [Troubleshooting](troubleshooting.md) for common
startup issues.

[← Back to README](../README.md) 