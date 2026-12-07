# Architecture

The approved design starts with a FastAPI and Pydantic control plane and a React/TypeScript/Vite client. Introduce SQLAlchemy, migrations and SQLite when persistence is needed, then verify PostgreSQL compatibility before production. Start with a bounded job worker and add SSE for one-way events once session state exists. Device execution stays outside the API process. Use Playwright for web and a macOS/Xcode worker for iOS. See [ADR 0001](docs/adr/0001-platform-boundaries.md).

## Upstream assessment

Reviewed [pierridotite/mobile-agent-testers at e21de04](https://github.com/pierridotite/mobile-agent-testers/tree/e21de04d4cc66a8e936309dc2a034dab7c5d4d75). This public GitHub template uses a workflow matrix and application build helpers. Android uses ADB and an emulator action, iOS uses Apple tooling and AXe on macOS, and web uses Playwright with a pinned version in the workflow. Agent execution depends on Claude Code and shell wrappers. Pillow supports image processing, and optional Android replay has additional Node/pnpm tooling. Job results are collected through encrypted artifacts. The Python dashboard reads collected runs. Source shows persona matrix generation, screenshot capture, report synthesis, run comparison, trace generation and Android replay orchestration. Runtime device coverage and advertised concurrency were outside the offline baseline.

The repository's LICENSE and NOTICE specify MIT and credit Pierre Raffalli. Preserve both files alongside redistributed source and check each component's dependencies separately. The offline persona matrix and trace parsing are candidates for narrow reuse during the Android stage. Their CLI and persisted formats need validation before integration. Avoid adopting the complete workflow in the control plane. Broad file access, build scripts, mutable dependency references and agent credentials require isolation and review before use with uploaded apps. Treat historical prices and concurrency demonstrations as upstream observations.

If a candidate cannot meet the trust boundary, use official Android SDK/Appium or Maestro interfaces for bounded deterministic tests with a Nexvary-owned adapter. Keep iOS and web on their own worker contracts.

## MQ-005 budget persistence

The opt-in local provider path uses Python's standard SQLite driver and a
versioned schema. There is no existing shared storage layer. A single ledger
file on one host supplies the required cross-connection write serialization
and restart durability without a new dependency or service. SQLAlchemy and a
PostgreSQL backend remain candidates when the platform needs shared
persistence beyond this boundary. See the
[budget contract](docs/providers/budget-contract.md) for schema setup,
operating limits and rollback.

## Deterministic Android worker

The Android scenario engine shares the smoke worker's device binding, SDK
command limits and APK verification. It validates a versioned action list
before device access, observes only the assigned application, and records
step results and evidence in a new private run directory. The worker has
no inference adapter. Running the same approved APK and scenario on a clean
device profile replays the test. See the [scenario contract](docs/testing/android-scenarios.md).
