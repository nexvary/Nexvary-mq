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

## Git and handover

Use descriptive branches, atomic Conventional Commits and draft PRs. Never merge to the default branch without explicit owner approval. Never force push, rewrite history, expose secrets, disable controls to pass tests, fabricate results, or modify unrelated repositories. SemVer applies to public releases. Record change notes under Unreleased and retain migration and rollback instructions. Before handoff update TASKS.md, CURRENT-STATUS.md, DEVELOPMENT-LOG.md and docs/handover/. Add tested revisions, verification commands, commit and PR references and unresolved decisions. Push verified work when authorized. Completion requires acceptance evidence and documentation, with owner review before merge.

When blocked, record the failing action, observed result, scope and smallest unblock. Keep independent authorized work moving and avoid bypassing repository, infrastructure or security controls.
