# Standalone builds

Releases provide standalone folder bundles for **Windows x64** and **macOS
universal2**. The macOS build runs natively on Intel and Apple silicon Macs.
Both bundles include the monitor and companion, but intentionally exclude
Valve's proprietary Steamworks runtime.

## Download a release

Download the `hoi4lobby-windows-x64.zip` or
`hoi4lobby-macos-universal2.zip` asset from
[GitHub Releases](https://github.com/AloneFancy/Hoi4LobbyObserver/releases).
Extract the archive and obtain the official runtime for your platform from the
[Steamworks SDK](https://partner.steamgames.com/doc/sdk/api):

- Windows: put `steam_api64.dll` beside `hoi4lobby.exe`.
- macOS: put `libsteam_api.dylib` beside the `hoi4lobby` executable. The SDK's
  `redistributable_bin/osx/libsteam_api.dylib` is universal for x64 and arm64.

The release ZIP intentionally omits Valve's proprietary runtime, but the
executable requires it to run. For a private deployment, provision the file
separately from an authorized source and place or mount it beside the
executable; do not add it to a public repository, image, or artifact. Follow
the Steamworks SDK license terms.

On Windows, run the monitor from PowerShell:

```powershell
.\hoi4lobby.exe --open
```

On macOS, run it from Terminal:

```sh
./hoi4lobby --open
```

The macOS release bundle is not code-signed or notarized. Gatekeeper may ask
you to approve it on first launch; see Apple's guide to
[safely opening apps on Mac](https://support.apple.com/en-us/102445).

The bundle includes `steam_appid.txt` and `game_name.txt`. The included
`hoi4lobby-companion` executable can be used for hosted friend presence; see
[Hosted Steam sign-in with a local companion](hosted-friend-presence.md).

## Build locally

On Windows, with Python 3.11+ installed, run from the project directory:

```powershell
.\build_standalone.ps1
```

On macOS, with Python 3.11+ installed, run:

```sh
bash ./build_standalone.sh
```

Each script builds the monitor and companion into a local standalone bundle.
The local macOS build targets the architecture of its Python interpreter; the
release workflow explicitly builds a universal2 bundle.
When the matching runtime is present in the project root, the script copies it
into the local build output for convenience. Release packaging removes it. Do
not publish local build outputs containing either runtime. Private deployment
must provision the runtime separately and comply with Valve's Steamworks SDK
terms.

The release workflow builds the Windows and macOS ZIPs on their respective
GitHub Actions runners, removes any local Steamworks runtime from the bundle,
and publishes both assets when a `v*` tag is pushed. See [TODO.md](../TODO.md)
for the online deployment roadmap.

In VS Code Copilot Chat, run `/deploy` to prepare a release locally. The command
checks the current branch and worktree, summarizes changes since the latest
release tag into the workflow's release description, creates the next local
tag, and asks for confirmation before pushing `main` and the tag to GitHub.

[← Back to README](../README.md)
