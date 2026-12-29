# Hosted Steam sign-in and friend presence

Hosted friend presence is opt-in. The local-only monitor works without hosted
authentication. Steam OpenID identifies a website visitor; it does **not**
authorize access to that visitor's private friends list.

A companion running on the visitor's computer uses that person's already
signed-in Steam desktop client to read Steam-visible HOI4 friend presence. The
companion reports its SteamID, which must match the signed-in web session. Steam
passwords, Steam Guard codes, and Steam Web API keys are not requested or sent.

## Configure the hosted service

Set the public HTTPS origin and a random session secret of at least 32 bytes.
For example, in PowerShell:

```powershell
$env:PUBLIC_BASE_URL = "https://lobbies.example.com"
$env:SESSION_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
python main.py --host 127.0.0.1 --port 8000
```

Place a correctly configured HTTPS reverse proxy in front of the service.
`PUBLIC_BASE_URL` must be the exact public origin, without a path, and Steam
OpenID must be able to redirect to it. Do not expose the development HTTP
server directly as a production service.

The hosted lobby collector requires a Windows or macOS host with Steam
running, signed in, and the matching official Steamworks runtime available on
the same host. The runtime is not included in public source or release assets;
privately provision it from an authorized source beside the application or in
its working directory. Do not bake it into a public container image. This
collector does not support Linux containers, and adding the Windows/macOS
library to one does not provide the required platform support or Steam client.
That host account is not used to read visitors' friends.

## Pair a visitor's companion

After signing in on the website, click **Pair this PC** and run the displayed
command on the Windows or macOS computer where the same Steam account is signed
in:

```powershell
python companion.py --server "https://lobbies.example.com" --pair-code "<one-time-code>"
```

The one-time pairing code expires after five minutes. Keep the companion
running while viewing friends; press **Ctrl+C** to stop it. The standalone
bundle includes the platform companion executable. Keep the Steamworks runtime
and configuration files beside it, then run the Windows version with:

```powershell
.\hoi4lobby-companion.exe --server "https://lobbies.example.com" --pair-code "<one-time-code>"
```

On macOS, run the `hoi4lobby-companion` executable from Terminal:

```sh
./hoi4lobby-companion --server "https://lobbies.example.com" --pair-code "<one-time-code>"
```

## Data and privacy boundaries

Only friends whose HOI4 presence is shared by Steam appear. Lobby IDs and all
published lobby metadata fields are included when Steam provides them, within
the service's metadata size limits. The companion does not join lobbies.

Pairing, sessions, and snapshots are held in memory, are short-lived, and are
discarded when they expire or the service restarts. The app does not persist
friend snapshots or sessions to a database. Hosting providers and reverse
proxies may still keep their own connection logs.

Steam relay-route estimates are a separate, host-opt-in feature. They publish an
approximate Steam networking-location marker to the host's Steam friends, not
an IP address. See [Using the monitor](using-the-monitor.md#optional-host-relay-route-estimate).

[← Back to README](../README.md)
