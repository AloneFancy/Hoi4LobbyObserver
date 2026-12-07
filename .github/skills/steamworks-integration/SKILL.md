---
name: steamworks-integration
description: Use when changing Steamworks ctypes bindings, callback handling, lobby operations, friend presence, or Steam client lifecycle in this project.
---

# Steamworks integration workflow

## Non-negotiable boundary

For the web application, Steamworks is owned by `SteamClient` and called through
`LobbyService`'s single dedicated worker. Do not call Steamworks from an HTTP
handler, UI code, or a concurrent worker. The standalone companion is a separate
process and owns its own local `SteamClient`.

## Workflow

1. Identify the exact Steamworks API/export and SDK versions this code supports.
   Inspect the existing export fallbacks, function signatures, ctypes structures,
   callback IDs, and buffer sizes before editing.
2. Preserve initialization, callback pumping, timeout, and shutdown behavior.
   Keep native ABI types/signatures exact; do not guess an export signature.
3. Keep Steam-specific reads in `steam_client.py`; convert lobby data through
   `parser.py` and return application-level values rather than native handles.
4. Handle unavailable Steam, failed calls, timeouts, missing metadata, and
   denied joins explicitly. Do not turn native failures into success-shaped
   empty results.
5. Prefer fake data sources or injected client factories for focused tests.
   Avoid tests that require the proprietary DLL or a signed-in Steam client.
6. Verify 64-bit ID serialization and packaging/configuration lookup when a
   change affects IDs, startup, or frozen executables.

## Release handoff

Before tagging a standalone release that includes feature work merged into
`main`, add concise, user-facing highlights of those changes to the `body` in
`.github/workflows/release-standalone.yml`. Keep the existing ZIP and Steamworks
DLL/setup details.

Never commit or redistribute `steam_api64.dll`. Do not bypass Steam access
controls or imply that lobby inspection joins are invisible to other members.
