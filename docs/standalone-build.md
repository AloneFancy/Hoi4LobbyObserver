# Standalone builds

The current standalone release is a **Windows x64** folder bundle. It includes
the monitor and companion executables, but releases intentionally exclude
Valve's proprietary `steam_api64.dll`.

## Download a release

Download the `hoi4lobby-windows-x64.zip` asset from
[GitHub Releases](https://github.com/AloneFancy/Hoi4LobbyObserver/releases).
Extract it, obtain the official 64-bit `steam_api64.dll` from [Steamworks SDK](https://partner.steamgames.com/doc/sdk/api),
and place the DLL beside `hoi4lobby.exe`. The bundle includes
`steam_appid.txt` and `game_name.txt`.

Run the monitor:

```powershell
.\hoi4lobby.exe --open
```

The included `hoi4lobby-companion.exe` can be used for hosted friend presence;
see [Hosted Steam sign-in with a local companion](hosted-friend-presence.md).

## Build locally

On Windows, with Python 3.11+ installed, run from the project directory:

```powershell
.\build_standalone.ps1
```

The script creates a local build environment, builds both PyInstaller
executables, and writes the bundle to `dist\hoi4lobby`. If a local
`steam_api64.dll` is present, the script copies it into the local build output
for convenience. Do not redistribute that DLL unless permitted by Valve's
Steamworks SDK terms.

The release workflow runs on a Windows GitHub Actions runner when a `v*` tag is
pushed. It removes any local DLL from the release folder before publishing the
ZIP. See [TODO.md](../TODO.md) for the online deployment roadmap.

In VS Code Copilot Chat, run `/deploy` to prepare a release locally. The command
checks the current branch and worktree, summarizes changes since the latest
release tag into the workflow's release description, creates the next local tag,
and asks for confirmation before pushing `main` and the tag to GitHub.

[← Back to README](../README.md) 