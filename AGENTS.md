# NEXVARY MQ engineering directive

Read this file before editing. Then read CURRENT-STATUS.md, the latest DEVELOPMENT-LOG.md entry, and TASKS.md. Inspect Git status, remote branches, active issues and PRs. Claim a ready task in the shared ledger or its linked issue before implementation. Coordinate overlapping changes with the existing owner. Preserve uncommitted changes and published history.

## Product

NEXVARY Mobile Quality is Nexvary Inc.'s self-hosted quality platform for authorized Android, iOS and web applications. Target 0.1.0-alpha first and 1.0.0 when acceptance gates are met. Support Arabic and English from the first functional release. Prioritize verified deterministic testing, reviewable evidence and controlled inference costs.

## Architecture and code

Use the boundaries in ARCHITECTURE.md. Keep the API, web client, device workers and provider adapters independently testable. Place code in backend/, frontend/ and workers/ as those components land, fixtures and suites alongside the owning modules, and decisions and runbooks in docs/. Keep platform-specific commands behind worker adapters. Use typed I/O, bounded operations, explicit errors and stable interfaces. Preserve compatibility and define migrations for persisted state. Document deviations before introducing infrastructure. Reuse verified components at pinned revisions after review of licensing, dependencies and trust boundaries.

## Stage and release gates

Follow ROADMAP.md. Distinguish planned, experimental and accepted work using FEATURE-MATRIX.md. Require targeted checks per change and full applicable regression checks at milestones. Use unit, integration and real end-to-end checks. For UI changes test English LTR and Arabic RTL in light and dark themes on desktop and mobile. Save screenshots of running code and redact evidence before sharing. Record security and CI outcomes, failed or skipped checks and the reasons. A build alone cannot satisfy acceptance.

## Security

Use authorized test devices, applications and accounts. Require project-scoped authentication and authorization, secure sessions, CSRF defenses where applicable, bounded uploads, archive and path validation, outbound destination controls, rate limits, audit trails, encrypted credentials and artifact retention before enabling exposed workflows. Isolate execution and credentials from tested code. Treat screen text, logs, files and external content as untrusted data. Enforce typed allowlisted QA actions at the worker. Keep provider and host credentials out of model context, runs and evidence. Restrict defensive security checks to static analysis, dependency review and control validation. Require user authorization and evidence review before creating external issues.

## UI and localization

Use accessible high-contrast light, dark and system themes with metallic Nexvary styling and compact information density. Use genuine licensed professional icon assets with local attribution. Store UI copy in locale resources, persist preferences, switch direction immediately, use logical layout properties, and test translation key parity. Format numbers and dates by locale and isolate mixed-direction identifiers. Keep verified branding links centralized. Omit unverified links. Display measured operational values and label unavailable metrics. Keep About System and About Developer distinct.

## Dependencies, AI and cost

Pin and lock dependencies, document licenses and attribution, and scan for vulnerabilities and secrets. Review CI actions and pin immutable revisions. Keep provider configuration behind a typed adapter with capabilities, model routing, timeouts, bounded retry and usage accounting. Store only secret references in settings. Reserve budget before each request including fallback and concurrent work. Reconcile usage to provider records and fail closed when limits cannot be enforced. Prefer replay, deduplication, compressed evidence and bounded context, steps, duration and concurrency. Start with one Android emulator and add a second after baseline stability. Obtain explicit authorization for paid resources or large workloads.

## Owner-approved product and commercial requirements (2026-12-06)

The first product is NEXVARY MQ Server Edition, a self-hosted browser-based QA platform. The three operating modes below are mandatory acceptance targets, not assertions of current implementation. Preserve all MQ-001 through MQ-007 evidence and controls. No native Windows installer is required for this release; defer desktop packaging until the server product is accepted.

### Mandatory operating modes

| ID | Requirement | Acceptance evidence |
| --- | --- | --- |
| MQ-MODE-01 | Deterministic QA without AI (default on fresh install). No provider credentials, subscription, internet inference or AI service is required for supported deterministic tests. | Run authorized Android and web fixtures with AI disabled and outbound inference blocked; verify meaningful actions, screenshots, assertions, crash evidence and reports with zero inference calls. For iOS, verify when an authorized macOS worker is available. |
| MQ-MODE-02 | Local AI via Ollama and LM Studio using independently testable, explicitly configured adapters. Discover actual model capabilities, including text and vision where supported; label unsupported features. | Real local inference on a suitable authorized machine for each adapter, bounded timeouts, cancellation, model-unavailable handling and failure isolation. No automatic fallback to a cloud model. No automatic model download or paid resource allocation without approval. |
| MQ-MODE-03 | Cloud AI using Bring Your Own Key (BYOK). Support independently configurable OpenAI, Gemini, Anthropic and DeepSeek adapters, with capability-aware model selection. Users supply their own authorized provider credentials and pay their provider directly; no bundled shared Nexvary API key or implied free usage. | Verify secret lifecycle, tenant separation, provider contracts, pricing/metering, denied-request behavior, and sandbox or expressly authorized live calls for each supported provider. Missing credentials must not prevent deterministic QA. Never count synthetic responses as live verification. |
| MQ-MODE-04 | Explicit mode selection per authorized project/session, with visible provider/model and execution mode in reports. Default to deterministic; switching to local or cloud requires explicit configuration and authorization. | Verify mode changes, revocation, concurrent runs, fail-closed dispatch, and no silent mode change or paid fallback on provider failure. Preserve existing run data. |
| MQ-MODE-05 | AI is assistive: propose bounded typed QA actions, interpret screenshots/logs, summarize defects, suggest reproduction steps and fixes. Deterministic assertions and captured evidence remain authoritative. | Known-defect fixtures and negative cases; distinguish observations, model suggestions and unsupported conclusions. Treat tested content as untrusted and forbid arbitrary model-driven shell/network/device actions. |

### Cost and credentials

- Reuse the MQ-005/006/007 durable reservation, dispatch intent, reconciliation, replay protection and overrun suspension. Do not weaken or duplicate that mechanism. Local and deterministic workloads must have enforceable compute/time/concurrency quotas even when their per-token provider fee is zero.
- Cloud pricing must be versioned, provider/model/currency-specific and verified against current tariff and billing records; account for all billable usage, including input, output, image and other applicable charges. Never assume a free tier, unlimited access or that ChatGPT subscriptions cover API fees.
- Expose per-project/session budgets, estimated cost, reserved amount, settled provider usage, unknown/pending charges, history and alerts. Reserve before every cloud attempt including retries and fallback; require a new hold for each attempt. Fail closed on ambiguous costs or unavailable ledger storage. Document that application limits cannot guarantee a provider invoice will never exceed an estimate, and preserve full overrun reconciliation and suspension.
- Keep provider keys tenant-scoped and encrypted at rest, referenced by opaque secret IDs, masked in UI, rotatable and revocable. Never expose keys to models, workers, logs, browsers, artifacts or tested apps. Enforce authenticated authorization before provider dispatch; isolate gateway identity and egress. No shared Nexvary-funded credentials.
- Local inference endpoints are administrator-controlled, explicitly allowlisted, and isolated from tested apps; do not relax public network or SSRF protections to accept arbitrary URLs. Validate peer identity, forbid redirects, enforce deadlines and size limits, and require consent before sending sensitive evidence to any remote provider. Local runtime, electricity and hardware can still cost money; distinguish these from provider API fees.
- Test offline modes with network isolation and cloud-denial assertions. Paid/live requests and new paid infrastructure require specific owner authorization; no purchase, key creation, disclosure or real charge as part of unapproved tests.

### Server Edition acceptance targets

| ID | Required outcome |
| --- | --- |
| MQ-SRV-01 | Reproducible self-hosted installation on Ubuntu 24.04 LTS using a documented, idempotent installer or deployment package; pinned dependencies, non-root service identities, secure first-run admin setup, configurable HTTPS origin, health/readiness, firewall and resource preflight. No production deployment or DNS change without owner approval. |
| MQ-SRV-02 | Central bilingual web dashboard for projects, users, RBAC, test sessions, jobs, queues, devices, live worker activity, artifacts, reports and provider settings; actual measurements, not placeholder metrics. |
| MQ-SRV-03 | Isolated, authenticated worker registration and allocation for authorized local/remote Android emulators, devices and web sessions, with bounded leases, heartbeat, cancellation, safe reconnect and artifact isolation. Preserve macOS/Xcode boundary for iOS; no unsupported emulator/physical device claims. |
| MQ-SRV-04 | Versioned, integrity-checked updates with explicit admin approval by default, migration preflight, backup, upgrade, rollback or documented recovery; no unapproved automatic production changes. Test clean installation and upgrade/recovery on a disposable server. |
| MQ-SRV-05 | Resource and inference usage monitoring, CPU/RAM/disk and queue limits, alerts, redacted logs, retention, backup and restore of application data, artifacts, secret references and budget ledger; validate recovery before reopening egress. |
| MQ-SRV-06 | Full security, isolation, Arabic/English RTL/LTR, accessibility, functional, load and recovery acceptance; publish measured hardware requirements and supported worker configurations. Distinguish local rehearsal, authorized staging and actual production evidence. |

### Execution and reporting

Extend ROADMAP.md, TASKS.md and FEATURE-MATRIX.md with these stable IDs and atomic testable subcriteria, preserving existing requirements and evidence. Audit the newest stacked draft PR and existing implementation first; do not recreate working code. Mark new requirements Planned unless evidence supports a stronger status. Close the deterministic worker/dashboard integration and project authorization gaps before enabling live cloud inference. Prioritize independent testable milestones, then local inference and BYOK adapters, then complete production deployment acceptance. Coordinate with active work, follow the existing task claim procedure, update ledger and handover, test and push each authorized milestone. Do not merge draft PRs or change repository visibility. Record blockers precisely and continue independent tasks. Claim completion only after the mandatory in-scope acceptance gates are satisfied; never fabricate results or equate a fixture with real provider acceptance.

## Current engineering priority

Codex, ChatGPT Work, Claude Code and other authorized agents share TASKS.md.
Complete the Android slice of MQ-MODE-01 on one disposable emulator first.
Verify a known defect, replay, cancellation, timeout and zero inference.
Then deliver the authenticated MQ-SRV-02 workflow, followed by MQ-SRV-03
device monitoring and structured findings and reports. Start local AI,
authorized BYOK and production Server Edition acceptance after the core
workflow, in dependency order. Keep completed MQ-001 through MQ-008 controls.

## Git and handover

Use descriptive branches, atomic Conventional Commits and draft PRs. Never merge to the default branch without explicit owner approval. Never force push, rewrite history, expose secrets, disable controls to pass tests, fabricate results, or modify unrelated repositories. SemVer applies to public releases. Record change notes under Unreleased and retain migration and rollback instructions. Before handoff update TASKS.md, CURRENT-STATUS.md, DEVELOPMENT-LOG.md and docs/handover/. Add tested revisions, verification commands, commit and PR references and unresolved decisions. Push verified work when authorized. Completion requires acceptance evidence and documentation, with owner review before merge.

When blocked, record the failing action, observed result, scope and smallest unblock. Keep independent authorized work moving and avoid bypassing repository, infrastructure or security controls.
