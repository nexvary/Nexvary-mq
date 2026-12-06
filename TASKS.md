# Shared task ledger

Claim a Ready task before implementation. Update its assignee, branch, acceptance and evidence as work progresses. Sync linked GitHub issues when authorized. Supported states are Planned, Ready, In Progress, Blocked, Under Review, Verified and Completed.

| ID | Priority | Depends on | Assignee | Status | Acceptance | Tests | Commit / PR | Blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MQ-001 | P0 | — | Codex | Completed | Inspect both repositories, verify licensing and write baseline, validate and publish governance | Documentation checks passed; upstream 285 passed and 3 skipped | c8491888fe4588369ca539f62f77e1c555ed9323 | Default branch setting needs Administration write access. Draft PR targets main. |
| MQ-002 | P0 | MQ-001 | Codex | Verified | Same-origin React and FastAPI, bilingual pages, theme preferences, protected operator runtime and browser evidence | 8 backend and 12 browser checks passed, including axe across 32 page combinations | [Draft PR #1](https://github.com/nexvary/Nexvary-mq/pull/1) | Owner review before merge |
| MQ-003 | P0 | MQ-002 | Codex | Verified | Fresh APK install, foreground launch, screenshot and scoped crash check on one AVD | 9 worker, 8 backend, 12 browser checks passed; Android 9 acceptance passed with [device evidence](docs/testing/evidence/mq-003/report.json) | [Draft PR #2](https://github.com/nexvary/Nexvary-mq/pull/2) | Owner review before merge |
| MQ-004 | P1 | MQ-002, MQ-003 | Codex | Verified | Android isolation controls and provider budget design | 14 worker, 8 backend and 12 Chromium checks passed. Live AVD selection and install verified. | [Draft PR #3](https://github.com/nexvary/Nexvary-mq/pull/3) | Owner review before merge. Runtime budget enforcement is a separate implementation gate. |
| MQ-005 | P1 | MQ-004 | Codex | Verified | Enforce durable project and QA session budgets through local provider dispatch | 17 budget, 8 existing API, 14 Android worker and 12 Chromium checks passed. Loopback HTTP and restart passed. | [Draft PR #4](https://github.com/nexvary/Nexvary-mq/pull/4) | Owner review before merge. Real provider enablement remains gated. |
