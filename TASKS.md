# Shared task ledger

Claim a Ready task before implementation. Update its assignee, branch, acceptance and evidence as work progresses. Sync linked GitHub issues when authorized. Supported states are Planned, Ready, In Progress, Blocked, Under Review, Verified and Completed.

| ID | Priority | Depends on | Assignee | Status | Acceptance | Tests | Commit / PR | Blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MQ-001 | P0 | — | Codex | Completed | Inspect both repositories, verify licensing and write baseline, validate and publish governance | Documentation checks passed; upstream 285 passed and 3 skipped | c8491888fe4588369ca539f62f77e1c555ed9323 | Default branch setting needs Administration write access. Draft PR targets main. |
| MQ-002 | P0 | MQ-001 | Codex | Verified | Same-origin React and FastAPI, bilingual pages, theme preferences, protected operator runtime and browser evidence | 8 backend and 12 browser checks passed, including axe across 32 page combinations | [Draft PR #1](https://github.com/nexvary/Nexvary-mq/pull/1) | Owner review before merge |
| MQ-003 | P0 | MQ-002 | Codex | Verified | Fresh APK install, foreground launch, screenshot and scoped crash check on one AVD | 9 worker, 8 backend, 12 browser checks passed; Android 9 acceptance passed with [device evidence](docs/testing/evidence/mq-003/report.json) | [Draft PR #2](https://github.com/nexvary/Nexvary-mq/pull/2) | Owner review before merge |
| MQ-004 | P1 | MQ-002, MQ-003 | Codex | Verified | Android isolation controls and provider budget design | 14 worker, 8 backend and 12 Chromium checks passed. Live AVD selection and install verified. | [Draft PR #3](https://github.com/nexvary/Nexvary-mq/pull/3) | Owner review before merge. Runtime budget enforcement is a separate implementation gate. |
| MQ-005 | P1 | MQ-004 | Codex | Verified | Enforce durable project and QA session budgets through local provider dispatch | 17 budget, 8 existing API, 14 Android worker and 12 Chromium checks passed. Loopback HTTP and restart passed. | [Draft PR #4](https://github.com/nexvary/Nexvary-mq/pull/4) | Owner review before merge. Real provider enablement remains gated. |
| MQ-006 | P1 | MQ-005 | Codex | Verified | Verify the MQ-005 reservation and dispatch path across a loopback HTTP boundary | 40 backend checks, including 15 MQ-006 checks, 14 Android worker checks and 12 Chromium checks passed. See [acceptance evidence](docs/handover/2026-12-06-mq-006.md). | [8687817](https://github.com/nexvary/Nexvary-mq/commit/86878171beb19bb48df7acfb91a1a1014a094298), [Draft PR #5](https://github.com/nexvary/Nexvary-mq/pull/5) | Owner review and first-provider deployment gates |
| MQ-007 | P1 | MQ-006 | Codex | Verified | Rehearse offline gateway isolation and consistent SQLite recovery, and document first-provider deployment gates | Both Docker rehearsal phases passed. 45 backend, 14 worker and 12 Chromium checks passed. See [redacted results](docs/handover/2026-12-06-mq-007.md). | [3076f78](https://github.com/nexvary/Nexvary-mq/commit/3076f788c56acb395e003e246061e1481ad0a251), [Draft PR #6](https://github.com/nexvary/Nexvary-mq/pull/6) | Intended deployment acceptance, multi-scope authorization and explicit owner approval |
| MQ-008 | P1 | MQ-007 | Codex | Verified | Require durable project membership and QA session grants before gateway admission or receipt access | 53 backend, 14 Android worker and 12 Chromium checks passed. All 8 scoped checks passed again without networking. See [handover](docs/handover/2026-12-07-mq-008.md). | [47d9749](https://github.com/nexvary/Nexvary-mq/commit/47d97495770f299bc037cce0490db39e17eefda1), [Draft PR #7](https://github.com/nexvary/Nexvary-mq/pull/7) | Intended deployment verification and explicit owner approval |

## Product requirement checkpoints

Planned checkpoints are unassigned and have no branch, verification commands,
results or commit until claimed. Record those fields in the claim.

| ID | Priority | Depends on | State | Checkpoint |
| --- | --- | --- | --- | --- |
| MQ-MODE-01 | P0 | MQ-004, MQ-008 stack | Verified (Android CLI slice) | Run versioned scenarios with assertions, evidence, replay and zero inference. Web execution remains planned. |
| MQ-MODE-02 | P1 | MQ-MODE-01, MQ-SRV-02 | Planned | Verify each authorized local adapter independently, including cancellation and unavailable models. |
| MQ-MODE-03 | P1 | MQ-008, MQ-MODE-04, first-provider approval | Planned | Verify each BYOK adapter's isolated credential lifecycle, tariff and usage. |
| MQ-MODE-04 | P1 | MQ-MODE-01, MQ-SRV-02 | Planned | Persist authorized mode selection and verify deterministic defaults and failure behavior. |
| MQ-MODE-05 | P1 | MQ-MODE-01, verified authorized AI adapter | Planned | Verify typed assistive outputs against known defects and evidence. |
| MQ-SRV-01 | P1 | MQ-SRV-02, MQ-SRV-03 | Planned | Rehearse secure installation and preflight on Ubuntu 24.04. |
| MQ-SRV-02 | P0 | MQ-MODE-01 Android slice | Verified (local single-worker slice) | Wire the bilingual dashboard to real project, worker and run state. |
| MQ-SRV-03 | P1 | MQ-SRV-02 core workflow | Planned | Verify worker leases, reconnect, cancellation and evidence isolation. |
| MQ-SRV-04 | P1 | MQ-SRV-01 | Planned | Rehearse versioned upgrade and recovery on a disposable server. |
| MQ-SRV-05 | P1 | MQ-SRV-01, MQ-SRV-03 | Planned | Exercise resource caps and restore the deployment's accounting and audit records. |
| MQ-SRV-06 | P1 | MQ-SRV-01 through MQ-SRV-05 | Planned | Publish acceptance results and measured hardware requirements. |

### MQ-MODE-01 Android claim

- Priority P0. Depends on MQ-004 worker isolation and uses the MQ-008 stack head.
- Assigned to Codex on `feat/mq-mode-01-android-scenarios`, based on
  `3dadfda472dd1eff2a2c3d8efbd8b7e6dbed47da` (draft PR #7).
- Scope is a typed, bounded deterministic Android worker and a known-defect
  Nexvary fixture. Acceptance requires real passed and failed assertions,
  replay, evidence integrity, cancellation, timeout and zero inference.
- Run `python3 -m unittest discover -s workers/android/tests -v` and perform
  live verification on a disposable authorized AVD.
- Verified Android 9 review, controlled defect and replay, timeout,
  cancellation, successful cleanup, 13 screenshot checksums and zero
  inference requests. The local suites passed 53 backend, 22 worker and 12
  Chromium checks. [Commands and evidence](docs/handover/2026-12-07-mq-mode-01-android.md).
- Implementation [dde56a1](https://github.com/nexvary/Nexvary-mq/commit/dde56a1),
  fixture scenario [64881da](https://github.com/nexvary/Nexvary-mq/commit/64881da).
- Android 15 compatibility and the separate deterministic web worker remain
  unverified. Next task is MQ-SRV-02 authenticated web execution.

### MQ-SRV-02 single-worker claim

- Priority P0. Assigned to Codex on `feat/mq-srv-02-android-workflow`.
  Depends on the MQ-MODE-01 branch at `7f5ecc4` and existing MQ-008 grants.
- Scope is an authenticated local workflow for a pre-provisioned project,
  authorized APK, scenario and worker. Acceptance requires browser start,
  status, cancellation, failed result, screenshot and report download.
- Verified a browser-started Android 9 defect and cancellation, scoped
  denials, checksums, restart, localized exports and eight visual/accessibility
  variants. 55 backend, 23 worker and 12 Chromium tests passed.
  [Commands and evidence](docs/handover/2026-12-07-mq-srv-02-android.md).
- Implementation [a4f25b3](https://github.com/nexvary/Nexvary-mq/commit/a4f25b3dd5ce063705c981d416a93a3c00fd41e1).
  Base [Draft PR #8](https://github.com/nexvary/Nexvary-mq/pull/8).
- Next extend MQ-SRV-02 with authorized project, app version and scenario
  administration and bounded uploads. Production identities and multi-device
  allocation and monitoring await their applicable checkpoints.

### MQ-SRV-02 approved Android catalog claim

- Assigned to Codex on `feat/mq-srv-02-android-catalog`, based on draft PR #9 at `60dccdf`.
- Scope is operator-only, bounded ingestion of approved APK versions and typed scenarios, with immutable releases bound to the existing project and QA session. Web upload remains a separate checkpoint.
- Verified with a controlled metadata executable and actual Unix socket. Passed
  30 Android worker, 55 backend and 12 Chromium tests. See the
  [catalog handover](docs/handover/2026-12-09-mq-srv-02-catalog.md) and
  [draft PR #10](https://github.com/nexvary/Nexvary-mq/pull/10).
- Live signed APK intake and browser upload approval remain open.

### MQ-SRV-02 browser APK intake claim

- Assigned to Codex on `feat/mq-srv-02-browser-apk-upload`, stacked on PR #10 at `b8dd93a`.
- Rehearse the signed fixture import on the authorized AVD and add bounded, project/session-authorized browser intake into private staging for worker-owner approval.
- Verified actual Chromium staging, scoped denials, worker-owner import and
  signed APK installation on the authorized Android 9 AVD. The worker's
  automated run hit the 60-second install limit under TCG. Direct verified
  installation took 91 seconds and launched the fixture. Passed 58 backend,
  30 worker and 20 browser tests. See [handover](docs/handover/2026-12-09-mq-srv-02-browser-upload.md)
  and [draft PR #11](https://github.com/nexvary/Nexvary-mq/pull/11).

### MQ-SRV-02 bounded Android review timing claim

- Assigned to Codex on `feat/mq-srv-02-android-review-timing`, stacked on PR #11 at `1c389d6`.
- Diagnose install and cleanup timing and run the signed browser-sourced catalog's `review` scenario on the authorized Android 9 AVD using the real worker.
- Verified all seven `review` steps through the real worker on the authorized
  Android 9 AVD. Uninstall and package-absence checks passed, the worker
  returned to ready, and inference requests were zero. See
  [handover and measured evidence](docs/handover/2026-12-09-mq-srv-02-review-timing.md)
  and [draft PR #12](https://github.com/nexvary/Nexvary-mq/pull/12).

### MQ-SRV-03 local Android device monitoring claim

- Assigned to Codex on `feat/mq-srv-03-android-device-monitor`, stacked on PR #12 at `e514123`.
- Refresh observations for the assigned AVD while idle and show connection changes in the scoped dashboard. Refuse admission if the worker cannot establish fresh readiness.
- Keep registration, allocation, leases and remote workers for subsequent checkpoints.
