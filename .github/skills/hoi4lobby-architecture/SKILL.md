---
name: hoi4lobby-architecture
description: Use when planning or implementing a cross-component change in Hoi4LobbyObserver; map boundaries, compatibility, and the smallest safe design first.
---

# HOI4 Lobby Monitor architecture workflow

Use [docs/architecture.md](../../../docs/architecture.md) as the current
architecture source of truth. Confirm relevant details in code before relying
on it.

## Workflow

1. Clarify the user-visible behavior and which existing flow it changes.
2. Trace the data from entry point to output, naming the owning component and
   the callers/consumers that must remain compatible.
3. State the constraints that matter: Steam worker-thread ownership, in-memory
   lifecycle, browser JSON contracts, local versus hosted behavior, and
   packaging/configuration lookup.
4. Choose the smallest design that meets the requirement. Do not add a layer,
   dependency, persistence store, or service without a demonstrated need.
5. Implement in the owner component, update direct consumers and relevant
   documentation, and add focused tests for new behavior or boundary cases.
6. Run targeted tests and report what changed, what was verified, and any
   remaining design trade-off.

## Release handoff

Before tagging a standalone release that includes feature work merged into
`main`, add concise, user-facing highlights of those changes to the `body` in
`.github/workflows/release-standalone.yml`. Keep the existing ZIP and Steamworks
DLL/setup details.

## Deliverable

For non-trivial changes, briefly describe the affected flow, the boundary
decisions, compatibility implications, and tests. Do not create an ADR for a
routine local change; propose one when a decision changes deployment, data
ownership, persistence, or public contracts.
