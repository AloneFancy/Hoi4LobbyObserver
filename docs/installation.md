# Installation and local setup

The local lobby collector supports **Windows 64-bit and macOS** on Intel and
Apple silicon.

## Requirements

- Windows 64-bit or macOS, with 64-bit Python 3.11 or newer when running from
  source.
- The Steam desktop client, running and signed in to an account with access to
  Hearts of Iron IV (AppID `394360`).
- The official Steamworks runtime for your platform: `steam_api64.dll` on
  Windows or `libsteam_api.dylib` on macOS.

The application runtime uses Python's standard library; it does not require a
third-party Python Steamworks wrapper.

## Prepare Steamworks

Download the [Steamworks SDK](https://partner.steamgames.com/doc/sdk/api) from
Valve's official site. Access may require a Steamworks partner account. In the
SDK, locate the runtime for your platform:

```text
steamworks_sdk_<version>\sdk\redistributable_bin\win64\steam_api64.dll
steamworks_sdk_<version>/sdk/redistributable_bin/osx/libsteam_api.dylib
```

Place the matching runtime beside `main.py` when running from source. On
macOS, `libsteam_api.dylib` supports both x64 and arm64. Use only the unmodified
runtime from the official SDK or a Steam-verified game installation. Do not use
third-party or modified files. The runtimes are proprietary to Valve: do not
commit them to a public repository or include them in public release artifacts.
The application still needs the matching runtime when deployed. Provision it
separately through an authorized private deployment process and place or mount
it beside the application (or in its working directory). Follow Valve's SDK
license terms; private provisioning does not grant permission to redistribute
the runtime.

The collector currently supports Windows and macOS only. The Steam desktop
client must also be running and signed in on the same host. A Linux container
is not supported; adding a Windows DLL or macOS dylib to a Linux image does not
make the Steamworks wrapper or client available there.

The Steam client must be running and signed in. The account must have access to
AppID `394360`; the runtime communicates with the local Steam client and does
not authenticate to Steam independently. The Windows runtime path has been
tested with Steamworks SDK 1.65 and retains fallbacks for older API exports.
The macOS path loads Valve's universal x64/arm64 dylib.

To check the Windows DLL's signature in PowerShell:

```powershell
Get-AuthenticodeSignature .\steam_api64.dll | Format-List Status, SignerCertificate
```

`steam_api64.dll` is 64-bit and must match the architecture of Python. The
official macOS `libsteam_api.dylib` supports both Intel and Apple silicon.

## Run from source

Open a terminal in the project directory. Verify the app configuration:

```sh
cat steam_appid.txt
cat game_name.txt
```

For the default HOI4 configuration, these files should contain `394360` and
`Hearts of Iron IV`, respectively. Keep their filenames and place them beside
the application configuration directory.

Start the monitor on Windows:

```powershell
python main.py --open
```

On macOS, run it from Terminal:

```sh
python3 main.py --open
```

Without `--open`, open the printed URL in a browser. The default address is
`http://127.0.0.1:8000`. If port 8000 is occupied, the app selects an
OS-assigned available port and prints the URL to use.

Available options:

- `--host 127.0.0.1` — interface to bind.
- `--port 8000` — port to listen on. Use `0` to request an ephemeral port.
- `--open` — open the monitor in the default browser on startup.
- `--no-open` — suppress automatic browser opening in the standalone app.

Press **Ctrl+C** in the terminal to stop the server. Game switching asks Steam
to launch the selected game on macOS, but it does not automatically close a
game that is already running. See [Using the monitor](using-the-monitor.md)
for the browser workflow and [Troubleshooting](troubleshooting.md) for common
startup issues.

[← Back to README](../README.md)
