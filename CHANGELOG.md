# Changelog

## Unreleased

- Established engineering governance, shared task tracking, release gates and source assessment for the 0.1.0-alpha target.
- Added an initial FastAPI service with a liveness route and generated OpenAPI.
- Added Dashboard, Settings, About System and About Developer with persistent English/Arabic and system/light/dark preferences.
- Added same-origin runtime checks and restricted operator sessions.
- Added Chromium coverage, automated accessibility checks, browser evidence and locked frontend CI.
- Added an operator-run Android install and launch smoke test with screenshot and scoped crash evidence.
- Hardened local Android target binding, APK staging and evidence handling, and documented the provider budget contract.
- Added durable project and QA session budget enforcement with an opt-in local provider fixture, retry and fallback reservations, and usage reconciliation.
- Verified the provider dispatch gateway against loopback HTTP fixtures using durable reservation, replay and failure-path checks.
- Added an offline gateway deployment rehearsal with isolated fixture credentials and a consistent SQLite backup and restore check.
- Added named loopback gateway identities, persistent project membership and QA session grants, transactional revocation, and protected receipt lookup.
- Added an isolated deterministic Android scenario runner with validated actions, assertions, cancellation, deadlines and evidence hashes.
- Connected authorized local Android test execution, cancellation, evidence and JSON/HTML/Markdown exports to the bilingual dashboard.
- Added private Android catalog intake for approved APK versions and typed, project-scoped scenario releases.
- Added project- and session-scoped browser APK staging with streaming limits and a separate worker approval step.
- Added bounded worker-owned Android install and uninstall deadlines, command timing and explicit package-absence checks after cleanup.
