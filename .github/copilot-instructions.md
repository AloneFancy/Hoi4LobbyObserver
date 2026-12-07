# Hoi4LobbyObserver project guidance

Read [docs/architecture.md](../docs/architecture.md) before changing system
boundaries or request/data flows.

## Project constraints

- This is a Windows-first Python 3.11+ application. Runtime code currently uses
  only the Python standard library; do not add dependencies without a concrete
  need and an explicit dependency-manifest update.
- Keep the local desktop workflow working: Steam must be running and signed in,
  and the configured game's `steam_api64.dll` must be available.
- Treat `steam_client.py` as the native Steamworks boundary. Its lifetime and
  calls are serialized on `LobbyService`'s dedicated worker thread. Never call
  Steamworks directly from an HTTP handler or a second thread.
- Keep HTTP and browser code independent of Steamworks details; route operations
  through `LobbyService` and keep lobby parsing in `parser.py`.
- Preserve Steam IDs as decimal strings in JSON sent to browsers; JavaScript
  numbers cannot exactly represent all 64-bit IDs.
- Hosted Steam OpenID identifies a visitor; it does not authorize reading their
  private friends list. Friend presence comes only from the user's paired local
  companion and is allowlisted, session-bound, in-memory data.
- Do not request or transmit Steam passwords, Steam Guard codes, or private
  credentials. Do not commit or redistribute Valve's proprietary
  `steam_api64.dll`.
- Hosted sessions and companion snapshots are intentionally ephemeral. Do not
  add persistence or make hosted deployment production-ready by implication;
  document operational and security implications for any such change.

## Change and verification workflow

- Trace the relevant request/data flow before editing, and prefer the smallest
  compatible change over introducing layers or frameworks.
- Preserve existing API payloads and local behavior unless the task explicitly
  changes them. Surface failures instead of silently substituting success-shaped
  defaults.
- Add focused tests for new behavior, especially around HTTP boundaries,
  session privacy, validation, and Steamworks-independent logic.
- Run the narrowest relevant tests. The current suite uses `unittest`; run it
  with `python -m unittest discover -s tests -v`.
- Update the README or architecture docs when user-facing behavior, setup, or
  system boundaries change.
- Before tagging a standalone release that includes feature work merged into
  `main`, update the `body` in `.github/workflows/release-standalone.yml` with
  concise, user-facing highlights of those changes. Preserve the ZIP and
  Steamworks DLL/setup details; don't leave the release description generic.

For focused workflows, use the skills in `.github/skills/`:

- `hoi4lobby-architecture` for design and change-impact work.
- `steamworks-integration` for the native Steamworks boundary.
- `web-privacy-boundaries` for hosted authentication and friend-data flows.