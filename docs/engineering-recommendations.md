# HOI4 Lobby Monitor engineering review and development roadmap

**Overall assessment — 6.5/10**

The single-process design, dedicated Steamworks worker, and clear documentation give this desktop application a solid foundation. The biggest immediate risk is that a fresh checkout omits half the local tests and the Python package omits a required module. The largest ongoing maintenance cost is concentrated in three files that combine distinct responsibilities.

**Recommended order of work** — make builds and tests reproducible, split the dashboard, then extract backend services. Keep each change independently releasable and preserve existing launch commands.

## 1. Engineering scorecard

These scores reflect engineering judgment about the reviewed checkout. The overall score weighs the impact of each issue on future development.

| Area | Score | Assessment |
| --- | ---: | --- |
| Architecture | 8/10 | The single-process design suits the workload. |
| Repository organization | 5/10 | The flat layout makes feature ownership harder to see as the application grows. |
| Separation of concerns | 6/10 | The documented boundaries are clearer than the module boundaries. |
| Maintainability | 6/10 | Three files concentrate much of the change risk. |
| Documentation | 9/10 | The guides explain user workflows, runtime behavior, and deployment limits. |
| Testing | 6/10 | Local tests exercise important behaviors, but five modules are missing from Git. |
| CI/CD | 5/10 | Releases are automated without a test gate. |
| Dependency management | 8/10 | The Python runtime uses only the standard library. |
| Packaging | 5/10 | Python and standalone builds declare different resources. |
| Development scalability | 5/10 | Unrelated features compete for space in the same files. |
| Repository hygiene | 4/10 | Ignored tests, a tracked proprietary runtime, and unrelated guidance need attention. |

## 2. Current project organization

The main development files are arranged as follows. Generated outputs and machine-local files are omitted.

```text
hoi4lobby/
├── .github/
│   ├── workflows/
│   ├── skills/
│   └── prompts/
├── docs/
├── img/
├── static/
│   ├── assets/
│   └── index.html
├── tests/
├── main.py
├── steam_client.py
├── steam_game.py
├── parser.py
├── web_server.py
├── web_auth.py
├── companion.py
├── build_standalone.ps1
├── build_standalone.sh
├── companion.spec
├── hoi4lobby.spec
├── pyproject.toml
├── requirements.txt
└── README.md
```

This layout made sense for a small Python utility. Today, contributors must navigate native Steamworks integration, lobby collection and inspection, game switching, an HTTP API, authentication, companion synchronization, a browser dashboard, and cross-platform packaging. The directory structure gives few clues about where one subsystem ends and the next begins.

## 3. Strengths to preserve

### Runtime architecture

```mermaid
flowchart TD
    UI[Browser dashboard] --> HTTP[HTTP server]
    HTTP --> LS[LobbyService]
    HTTP --> AUTH[HostedFriendService]
    LS --> Q[Worker queue]
    Q --> SC[SteamClient]
    SC --> SDK[Steamworks runtime]
    SC --> P[Lobby parser]
    CP[Local companion] -->|Paired presence updates| AUTH
    MAIN[Application entry point] --> LS
    MAIN --> HTTP
    MAIN --> GAME[Game lifecycle]
```

The [request queue](../web_server.py#L275) and [dedicated worker](../web_server.py#L457) serialize Steam operations. One worker owns the native client, pumps callbacks, and handles shutdown. Preserve that ownership when extracting services. HTTP handlers should continue to request work through the service.

Demand-driven queries and cached snapshots fit a local monitor. Keeping sessions, pairing codes, and snapshots in memory also makes their lifetime easy to explain. A restart clears them, which matters for hosted deployments.

### Existing module boundaries

| Module | Current responsibility |
| --- | --- |
| [main.py](../main.py) | Startup, shutdown, and restart coordination |
| [parser.py](../parser.py) | Lobby data transformation and serialization |
| [steam_game.py](../steam_game.py) | Game discovery, shutdown, and launch |
| [web_auth.py](../web_auth.py) | Authentication, sessions, and companion pairing |
| [companion.py](../companion.py) | Local companion entry point and synchronization |
| [steam_client.py](../steam_client.py) | Steamworks integration |

These responsibilities provide a useful starting point for incremental extraction.

### Documentation and dependencies

The [architecture guide](architecture.md) explains ownership, failure handling, and deployment constraints. The [HTTP API](api.md), [installation guide](installation.md), [standalone build guide](standalone-build.md), [troubleshooting guide](troubleshooting.md), [hosted presence guide](hosted-friend-presence.md), and [game adaptation guide](adapting-to-another-game.md) give users and contributors clear entry points. Update these alongside changes to behavior or file locations.

The standard-library Python runtime keeps dependency maintenance and deployment simple. Steam collection still requires the platform-specific Steamworks runtime and a local Steam client.

## 4. Architectural findings

| Application file | Lines at review |
| --- | ---: |
| `static/index.html` | 3,942 |
| `steam_client.py` | 1,412 |
| `web_server.py` | 1,389 |
| `web_auth.py` | 658 |
| `main.py` | 313 |
| `steam_game.py` | 292 |
| `companion.py` | 266 |
| `parser.py` | 112 |

### 4.1. Separate dashboard features

[The dashboard](../static/index.html) accounts for about 47% of the lines above. It combines HTML, styling, HTTP calls, rendering, filtering, bookmarks, authentication, friend presence, game configuration, and shared UI state. A change to bookmark storage and a change to authentication both require editing the same file.

Start with CSS extraction. Then use native JavaScript modules to separate API access, shared state, and feature behavior.

```text
static/
├── index.html
├── assets/
├── css/
│   ├── base.css
│   ├── layout.css
│   ├── components.css
│   └── responsive.css
└── js/
    ├── main.js
    ├── api.js
    ├── state.js
    ├── lobbies.js
    ├── filters.js
    ├── bookmarks.js
    ├── friends.js
    ├── auth.js
    └── game-config.js
```

Update the [static asset routes](../web_server.py#L655), [PyInstaller resource list](../hoi4lobby.spec#L13), and wheel package data together. Check that styles and modules load from source, an installed wheel, and both standalone bundles. Verify existing browser bookmarks survive the migration.

### 4.2. Reduce the scope of web_server.py

[web_server.py](../web_server.py) combines HTTP transport, application services, persistent configuration, and external profile lookup.

| Current location | Responsibility |
| --- | --- |
| [Line 42](../web_server.py#L42) | Static resource discovery |
| [Line 69](../web_server.py#L69) | External HTTP redirect handling |
| [Line 93](../web_server.py#L93) | Steam profile HTML parsing |
| [Line 190](../web_server.py#L190) | External profile lookup |
| [Line 262](../web_server.py#L262) | Lobby service and caching |
| [Line 312](../web_server.py#L312) | Game configuration persistence |
| [Line 457](../web_server.py#L457) | Steam worker lifecycle |
| [Line 545](../web_server.py#L545) | HTTP server |
| [Line 583](../web_server.py#L583) | HTTP request handling |

First, extract `LobbyService` with its queue, worker lifecycle, and cache. Test it with a fake Steam client without starting an HTTP server. Then move game configuration persistence into a game service and isolate Steam Community requests and parsing behind a profile service.

Keep routing, request validation, local access checks, response formatting, and static resource delivery in the web layer. Preserve the existing origin and redirect checks during extraction.

### 4.3. Isolate Steamworks internals

[steam_client.py](../steam_client.py) combines native bindings, runtime management, and higher-level operations. Keep `SteamClient` as the stable public interface. Move bindings and callback handling first, then separate matchmaking, friends, and networking as their responsibilities become clear. Preserve worker ownership and test initialization failure, AppID mismatch, and orderly shutdown after each move.

### 4.4. Introduce an application package

Top-level names such as `main`, `parser`, and `web_server` make import ownership harder to follow. A `src/hoi4lobby/` package would group application code, clarify imports, improve editor navigation, and make installed-package tests more representative. Update console scripts, resource lookup, and standalone build definitions in the same migration. Retain compatibility launchers for documented source commands.

## 5. Repository and release findings

### 5.1. Restore the complete test suite

[.gitignore](../.gitignore#L11) ignores `tests/`. Git continues tracking the existing test module while silently excluding new ones.

| Local test module | Tests | Tracked at review |
| --- | ---: | --- |
| `test_lobby_network_metadata.py` | 26 | Yes |
| `test_web_auth.py` | 9 | No |
| `test_public_profile_join_game.py` | 7 | No |
| `test_friend_presence_api.py` | 4 | No |
| `test_static_assets.py` | 4 | No |
| `test_steam_game.py` | 3 | No |
| **Total** | **53** | **26 tests tracked** |

The local review run used `python -B -m unittest discover -s tests`. All 53 tests passed in 5.765 seconds. A fresh checkout lacks 27 of those tests, including coverage of authentication, privacy, static assets, and game lifecycle behavior.

Remove the directory ignore rule, review and commit the missing test sources, and continue ignoring generated bytecode. Confirm that a fresh checkout discovers and passes the same suite as the development workspace.

### 5.2. Align runtime tracking with the distribution policy

The [README](../README.md#L34) says the Steamworks runtime is excluded from the public repository. Both runtime filenames appear in [.gitignore](../.gitignore#L7), yet the Git index contains `libsteam_api.dylib` at 428,960 bytes.

Remove the library from Git tracking while preserving the developer's local copy. Review its presence in repository history and previous distributions. The [release workflow](../.github/workflows/release-standalone.yml) already removes runtimes at expected bundle locations. Add a final archive check for both runtime filenames at any depth.

### 5.3. Verify Python packaging independently

[pyproject.toml](../pyproject.toml) declares `main` and `companion` entry points, but its module list omits `steam_game`, which [main.py imports](../main.py#L16). It also lacks explicit dashboard resource inclusion. A clean wheel installation is therefore likely to fail on import or asset lookup. This finding comes from configuration inspection. The review did not build a wheel.

Include the missing module and package resources. Build and install a wheel in an isolated environment, change to a directory outside the checkout, and smoke-test both entry points and dashboard asset discovery. Check the standalone bundles separately.

### 5.4. Add continuous integration before release

The [release workflow](../.github/workflows/release-standalone.yml) builds Windows and macOS bundles on version tags. The reviewed workflows and build scripts contain no automated test gate.

Add `.github/workflows/ci.yml` for pull requests and run the same validation before publishing tagged releases. Include unit tests, Windows and macOS compatibility checks, linting, formatting checks, clean-install smoke tests, and package validation. Keep routine CI independent of live Steam accounts by using test doubles.

### 5.5. Repair contributor guidance

[AGENTS.md](../AGENTS.md) points to missing `OVERVIEW.md` and `scope-and-rules/scope.md` files and includes reverse-engineering instructions unrelated to the documented monitor. The root `COT.md` contains unrelated prompt-injection material.

Remove the unrelated material from contributor guidance. Link to the [architecture guide](architecture.md), supported Steamworks interfaces, [test instructions](../README.md#development), and [packaging conventions](standalone-build.md). Document the expected checks for changes affecting privacy, native bindings, and release artifacts.

## 6. Recommended target architecture

Keep a **modular monolith**. Introduce the following structure gradually. Create a module when it has a clear responsibility and a testable interface.

```text
hoi4lobby/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml
│   │   └── release-standalone.yml
│   └── copilot-instructions.md
├── src/
│   └── hoi4lobby/
│       ├── __init__.py
│       ├── __main__.py
│       ├── app.py
│       ├── config.py
│       ├── domain/
│       │   ├── lobby.py
│       │   ├── player.py
│       │   └── game.py
│       ├── services/
│       │   ├── lobby_service.py
│       │   ├── game_service.py
│       │   ├── profile_service.py
│       │   └── friend_service.py
│       ├── integrations/
│       │   └── steam_community.py
│       ├── steam/
│       │   ├── bindings.py
│       │   ├── client.py
│       │   ├── callbacks.py
│       │   ├── matchmaking.py
│       │   ├── friends.py
│       │   ├── networking.py
│       │   ├── runtime.py
│       │   └── game.py
│       ├── web/
│       │   ├── server.py
│       │   ├── handlers.py
│       │   ├── auth.py
│       │   ├── responses.py
│       │   ├── static_files.py
│       │   └── static/
│       │       ├── index.html
│       │       ├── css/
│       │       ├── js/
│       │       └── assets/
│       └── companion/
│           ├── __main__.py
│           └── client.py
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── packaging/
│   └── fixtures/
├── scripts/
│   ├── build_standalone.ps1
│   └── build_standalone.sh
├── packaging/
│   ├── hoi4lobby.spec
│   └── companion.spec
├── docs/
│   ├── architecture.md
│   ├── api.md
│   ├── installation.md
│   └── images/
├── pyproject.toml
├── README.md
├── CONTRIBUTING.md
├── AGENTS.md
├── LICENSE
└── .gitignore
```

### Dependency direction

```mermaid
flowchart TD
    APP[Application startup] --> WEB[HTTP and browser interface]
    APP --> SERVICES[Application services]
    APP --> STEAM[Steamworks integration]
    WEB --> SERVICES
    COMP[Companion] --> STEAM
    SERVICES --> DOMAIN[Domain models]
    SERVICES --> STEAM
    SERVICES --> COMMUNITY[Steam Community integration]
    STEAM --> DOMAIN
    STEAM --> NATIVE[Native runtime]
```

1. Domain models stay independent of HTTP and Steamworks.
2. HTTP handlers validate requests and delegate application operations.
3. Services own business behavior, caching, and coordination.
4. Native Steamworks bindings remain behind the Steam client interface.
5. Application startup coordinates resource creation and shutdown. The worker retains ownership of the native client.

## 7. Refactoring roadmap

Estimates assume one developer familiar with the codebase. P0 restores reproducibility, P1 reduces day-to-day change risk, and P2 improves longer-term maintainability.

| Priority | Work | Estimated effort | Completion check |
| --- | --- | ---: | --- |
| P0 | Fix test and runtime tracking | 1–2 hours | A fresh checkout contains all test sources and neither proprietary runtime. |
| P0 | Correct Python packaging | 2–4 hours | Both entry points and dashboard assets resolve outside the checkout. |
| P0 | Clean up repository guidance | 1 hour | Contributor references resolve and describe this application. |
| P1 | Add automated CI | 2–4 hours | Pull requests run checks on both platforms and failures block publishing. |
| P1 | Separate dashboard CSS and JavaScript | 1–2 days | Filters, bookmarks, authentication, and settings work from source and bundles. |
| P1 | Extract lobby and profile services | 1–2 days | Service tests run independently of the HTTP server and live Steam. |
| P2 | Introduce the Python package | 1–2 days | Existing launch commands, installed entry points, and standalone builds work. |
| P2 | Modularize Steamworks internals | 2–4 days | The public interface, worker ownership, and shutdown behavior remain stable. |
| P2 | Expand integration and packaging tests | 1–2 days | Automated checks cover clean installs, packaged assets, and release contents. |

Keep each phase independently releasable. Add regression tests before moving behavior and update documentation in the same change. Separate file moves from behavior changes where practical so reviewers can verify each change easily.

## 8. Complexity to defer

The current workload does not justify microservices, Kubernetes, Redis, or mandatory database infrastructure. Revisit persistence or shared storage if hosted sessions must survive restarts or span multiple processes.

Native browser modules and the existing worker model are enough for the proposed refactor. Defer a heavyweight frontend framework, a full asynchronous backend rewrite, complex dependency injection frameworks, and a plugin system until a concrete requirement justifies their maintenance cost.

## 9. Final assessment

| Development context | Rating |
| --- | ---: |
| Personal engineering project | 8/10 |
| Open-source project | 6.5/10 |
| Multi-developer codebase | 5/10 |
| Production-maintained application | 5.5/10 |

The runtime design is the strongest part of the project. The highest-value next milestone is a fresh checkout that reproduces the local test suite and produces a working installation. Once that baseline is reliable, dashboard and service extraction can proceed with much lower regression risk.

**Review scope** — the working tree, staged changes, Git tracking, documentation, source layout, packaging configuration, release workflow, and 53 local tests. The evaluation included no live Steamworks operations or release artifact builds. File sizes, locations, test counts, and tracking status describe the reviewed snapshot. The roadmap describes proposed work.
