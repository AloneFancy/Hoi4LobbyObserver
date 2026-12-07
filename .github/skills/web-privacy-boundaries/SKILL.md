---
name: web-privacy-boundaries
description: Use when changing Steam OpenID, HTTP authentication, CSRF/origin checks, companion pairing, friend data, or hosted-mode behavior.
---

# Hosted web and privacy workflow

## Threat and data boundaries

- Steam OpenID establishes an identity; it does not provide authorization to
  private friend data or a Steam Web API token.
- Friend presence originates on the signed-in user's machine and is relayed by
  the paired companion. Keep it allowlisted, bound to the matching Steam ID and
  web session, private to that session, and in memory unless persistence is
  explicitly designed.
- Pairing codes are short-lived and one-use; show them only to the requesting
  signed-in browser as required by the pairing flow. Companion access tokens are
  separate from browser sessions and must never be exposed to the browser.
- Never ask for Steam passwords, Steam Guard codes, or credentials.

## Workflow

1. Trace the full browser → HTTP handler → auth service → companion flow (and
   the response path back to the intended session).
2. Check authentication, authorization, CSRF token, expected origin, input
   bounds, token handling, expiry, replay, and error responses at the boundary
   that owns each check.
3. Minimize data before it crosses the companion/server boundary; retain
   existing sanitization and account matching.
4. Preserve local-only behavior when hosted auth is not configured. Treat
   hosted mode as opt-in and do not claim the standard-library server is
   production-hardened.
5. Add focused tests for denied, mismatched, expired, replayed, and
   cross-session cases as applicable. Keep network identity verification
   injectable for deterministic tests.

## Release handoff

Before tagging a standalone release that includes feature work merged into
`main`, add concise, user-facing highlights of those changes to the `body` in
`.github/workflows/release-standalone.yml`. Keep the existing ZIP and Steamworks
DLL/setup details.

Explain any change to collected data, retention, visibility, or deployment
assumptions in the documentation.
