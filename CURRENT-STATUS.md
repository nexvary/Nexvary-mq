# Current status

Last updated 2026-12-09. Target version 0.1.0-alpha.

Stage 0 governance is in the owner-approved initial commit on `main`. GitHub
still defaults to `docs/stage-0-governance`. Updating the setting returned
HTTP 403 for the integration. Draft PR #1 targets `main`. The Stage 0 audit,
upstream revision and licensing decision remain in [Architecture](ARCHITECTURE.md).

MQ-002 delivers the same-origin React and FastAPI foundation on
[Draft PR #1](https://github.com/nexvary/Nexvary-mq/pull/1). Dashboard, Settings,
About Developer and About System support Arabic/English and light/dark/system
themes. The API exposes live runtime metadata and a token-gated operator
session. Dashboard device metrics and test result views await worker integration.

MQ-003 verified the first Android smoke run on one local Android 9 emulator.
The isolated CLI installed the Nexvary test APK, verified the launcher activity
in the foreground, captured a 480 × 800 screenshot and queried scoped crash
and ANR events. The recorded window contained zero matching events.
[Draft PR #2](https://github.com/nexvary/Nexvary-mq/pull/2) targets the MQ-002 branch.

See the [runbook](docs/testing/android-smoke.md), [device report](docs/testing/evidence/mq-003/report.json),
[screenshot](docs/testing/evidence/mq-003/screen.png), [development log](DEVELOPMENT-LOG.md)
and [MQ-003 handover](docs/handover/2026-12-06-mq-003.md). Production deployment
and shared account/project controls remain planned.

[Draft PR #3](https://github.com/nexvary/Nexvary-mq/pull/3) targets MQ-003.
MQ-004 verified the [Android worker isolation baseline](docs/security/android-worker.md)
against one authorized Android 9 AVD. The CLI checks the assigned target and APK
digest before install, pins the ADB transport and bounds command execution.
Dedicated host identity, storage and egress controls remain deployment
prerequisites. The [provider budget contract](docs/providers/budget-contract.md)
defined atomic reservation and reconciliation in MQ-004. See the
[MQ-004 handover](docs/handover/2026-12-06-mq-004.md).

[Draft PR #4](https://github.com/nexvary/Nexvary-mq/pull/4) targets MQ-004.
MQ-005 enforces the project and QA session budgets in a durable SQLite ledger
before the opt-in local provider dispatch path can send. Each retry and
fallback requires its own reservation and confirmed dispatch intent. Unknown
usage keeps the hold and a reported overrun suspends the route and scopes.
The local fixture performs no network I/O. Live provider enablement remains
gated on trusted metering, enforceable tariffs and deployment controls. See
the [MQ-005 handover](docs/handover/2026-12-06-mq-005.md).

[Draft PR #5](https://github.com/nexvary/Nexvary-mq/pull/5) targets MQ-005.
MQ-006 exercises the MQ-005 dispatch path against an opt-in HTTP fixture on
`127.0.0.1`. The receiver verifies both committed holds and the dispatch
intent from an independent SQLite connection. HTTP tests cover zero sends
on denial, settlement and replay, unresolved usage after restart, and
independent reservations for explicit retry and fallback. Deployment
authorization, credential and egress isolation, trusted metering, tariff
validation and recovery remain first-provider gates. See the
[MQ-006 handover](docs/handover/2026-12-06-mq-006.md).

[Draft PR #6](https://github.com/nexvary/Nexvary-mq/pull/6) targets MQ-006.
MQ-007 rehearses gateway deployment and SQLite recovery in isolated Linux
containers with synthetic credentials and charges. The restored checkpoint
preserves settled usage, pending reservations and replay protection.
The operator API still uses a server-selected scope. Production
project/session grants, secret and egress policy, trusted metering and
deployed-storage recovery remain first-provider gates. See the
[deployment runbook](docs/deployment/runbook.md) and
[MQ-007 handover](docs/handover/2026-12-06-mq-007.md).

[Draft PR #7](https://github.com/nexvary/Nexvary-mq/pull/7) targets MQ-007.
MQ-008 adds durable project membership and QA session grants to the
loopback gateway. Scoped dispatch and first-attempt receipt access check
both grants before reading or changing budget state. A revocation
that commits before admission prevents a hold and send, while previously
committed intents remain accountable. The legacy fixture can still use
schema 1. See the [deployment runbook](docs/deployment/runbook.md#scoped-loopback-gateway)
and [MQ-008 handover](docs/handover/2026-12-07-mq-008.md).

## MQ-MODE-01 Android scenario runner

The isolated worker now executes versioned deterministic Android scenarios
against an operator-approved APK digest, app identity and assigned AVD. It
records assertion outcomes, scoped crash observations and hashed screenshots,
and bounds cancellation, timeouts and cleanup. The
[operator runbook](docs/testing/android-scenarios.md) and
[engineering handover](docs/handover/2026-12-07-mq-mode-01-android.md)
detail operation and live evidence in [Draft PR #8](https://github.com/nexvary/Nexvary-mq/pull/8).

## MQ-SRV-02 local Android dashboard

A named session with project and QA session grants can start, monitor and
cancel a deterministic run on one configured Android AVD. React displays
real results and screenshots and exports JSON, HTML and Markdown.
[Live browser and Android evidence](docs/handover/2026-12-07-mq-srv-02-android.md)
covers the known defect, cancellation, data persistence, authorization and
the bilingual theme/viewport matrix. General catalog administration,
uploads and production deployment remain open.

The MQ-SRV-02 catalog checkpoint adds worker-owner intake for approved APK
versions and typed scenarios. The worker can start from a private release
bound to one project and QA session. Intake tests exercise the scope,
digest and size checks and the live Unix socket with controlled SDK
responses. Browser upload, general project editing and multi-worker
allocation remain planned.

The MQ-SRV-02 dashboard offers opt-in APK staging for a named project and
QA session. The backend streams bounded files into a private inbox and
returns the digest for worker-owner review. Approval and installation use
the existing catalog release workflow.

The authorized Android 9 AVD completed all seven `review` steps through the
catalog-backed worker. The signed browser-sourced APK passed cleanup and
the independent package-absence check. See the
[review timing handover](docs/handover/2026-12-09-mq-srv-02-review-timing.md)
for the earlier timeout, System UI recovery and bounded worker options.
