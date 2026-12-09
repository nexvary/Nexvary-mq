# Development log

## 2026-12-06 — MQ-001

- Verified Nexvary repository identity, write access, absent remote refs, and no open issues or PRs.
- Reviewed upstream revision `e21de04d4cc66a8e936309dc2a034dab7c5d4d75`, MIT license and notice, workflow, worker scripts and reuse candidates.
- Upstream `python3 -m unittest discover -s tests` ran 288 cases with 5 loopback permission errors and 3 skips in the ordinary sandbox. The approved loopback-capable rerun finished with 285 passes and 3 skips. Test output includes a mocked provider cost. No paid requests or runners were started.
- Validated the required documentation inventory, relative Markdown links and Git whitespace. Device and platform security acceptance remain future work.
- Pushed the governance branch at `c8491888fe4588369ca539f62f77e1c555ed9323`. GitHub selected it as the initial default branch.

## 2026-12-06 — MQ-002

- Opened the Stage 1 API foundation branch from the published governance baseline.
- Added the locked Python service, its liveness and OpenAPI contract tests, and a backend workflow.
- Locked install, Python compilation, both ASGI tests and a real Uvicorn loopback liveness check passed. Browser, device and production security checks remain pending.
- Published `4d91ba6c41bcb6af1f1f49020e90a204dcd08f6c` and opened [draft PR #1](https://github.com/nexvary/Nexvary-mq/pull/1) against the governance baseline. Limited subsequent CI to pull requests to avoid duplicate runs for published PR branches.
- Audited the 13 locked runtime distributions with pip-audit and the PyPI advisory service. No known vulnerabilities were reported. Development tooling, infrastructure and application security controls are outside that check.
- With owner approval, initialized `main` at the Stage 0 commit and verified draft PR #1 targets `main`. The repository settings API rejected the default-branch update with HTTP 403, Resource not accessible by integration. GitHub still lists the original governance branch as default.
- [Backend CI passed](https://github.com/nexvary/Nexvary-mq/actions/runs/47610789323) at `8b607c1`. Updated the two pinned actions to their verified Node 24 revisions after the runner reported a Node 20 deprecation.

### MQ-002 web and security verification

- Added React and TypeScript Dashboard, Settings, About Developer and About System on the existing API origin. Preferences persist in the browser, and the dashboard renders actual API and configuration status.
- Added a bounded single-operator session with secure HTTPS cookies, origin checks, expiry, revocation, login throttling and protected runtime metadata. Preserved the upstream audit and left device work under MQ-003.
- Locked installation, TypeScript checking, production build and all eight backend tests passed. Chromium passed 12 tests, including four pages across eight locale, theme and viewport combinations, with no axe WCAG A/AA findings in the scanned views. Captured 11 screenshots. The dependency scans reported no known vulnerabilities.
- Fluent headless SVG components use the upstream CSS file and pass the existing Content Security Policy. Vite reports that the package's React Server Component directives are discarded in the client-only bundle.

## 2026-12-06 — MQ-003

- Claimed MQ-003 on `feat/mq-003-android-smoke` from
  `271e3e6433bb29c1037d74c75364ce71f205e449` on the MQ-002 branch.
- Added a standalone Android worker and Nexvary-owned fixture. SDK subprocesses
  use an allowlisted environment, a dedicated ADB server port and an explicit
  local emulator serial. The worker bounds execution and output, checks the
  exact foreground activity around capture, and retains scoped crash/ANR
  event types without raw log contents. Used the official SDK with no upstream
  component imports.
- The host lacks KVM. Android Emulator 37.3.10.0 booted one clean Android 9
  (API 28, x86) AVD with TCG. The signed fixture `inc.nexvary.mq.smoke`
  version 1.0.0 installed and launched. Foreground checks and real PNG capture
  passed. The event query found no matching crash or ANR in the observed
  launch window. A repeat install on the same AVD passed after fixture removal.
  Reviewed the [device report](docs/testing/evidence/mq-003/report.json)
  and [screenshot](docs/testing/evidence/mq-003/screen.png) before publication.
- The worker suite passed 9 checks, the backend passed 8 and Chromium passed
  12. Locked installs, the frontend production build and the npm audit passed.
  See the [handover](docs/handover/2026-12-06-mq-003.md) and
  [Android runbook](docs/testing/android-smoke.md) for reproducible commands.
- Published [draft PR #2](https://github.com/nexvary/Nexvary-mq/pull/2)
  against `feat/stage-1-api-foundation` for Android-only review.

## 2026-12-06 — MQ-004

- Branched from MQ-003 at `44cdbf061c531a9884a33bd50da602dd45075195`. Reviewed
  the PR diff and stored evidence, checked the MQ-003 screenshot hash and
  verified successful backend and browser CI for that revision.
- Bound Android execution to one assigned serial, exact AVD and pinned ADB
  transport on a dedicated loopback daemon. Added the protocol, Android user
  and route preflight, approved APK digest and bounded regular-file staging,
  subprocess group cleanup and exclusive evidence writes.
- On one Android 9 AVD, the wrong AVD name failed before installation.
  The valid assignment installed version 1.0.0 of the authorized fixture
  and passed launch, PNG capture and the event query. Reviewed the
  [rejection](docs/testing/evidence/mq-004/rejected-avd.json), [run report](docs/testing/evidence/mq-004/report.json)
  and [screenshot](docs/testing/evidence/mq-004/screen.png) for publication.
- Local verification passed 14 worker checks, 8 backend tests and 12 Chromium
  tests. The locked backend environment, production frontend build and npm
  audit passed.
- Confirmed the tree has no provider dispatch or usage ledger. Documented
  the [provider budget design](docs/providers/budget-contract.md), including
  atomic project/session reservations, retry and fallback, reconciliation and
  failure without dispatch. Runtime enforcement is pending implementation.
- Published [draft PR #3](https://github.com/nexvary/Nexvary-mq/pull/3) against
  the MQ-003 branch.

## 2026-12-06 — MQ-005

- Claimed MQ-005 on `feat/mq-005-provider-budget` from
  `49abe49eb795ba925c854bb49f524f104048887a`. PR #3 was still an open
  draft and GitHub reported no open repository issues.
- Added a versioned SQLite ledger and the opt-in local operator dispatch route.
  Each fixture call follows a committed two-scope reservation and a committed
  intent. The fixture can report zero, leave usage unresolved or trigger
  fallback or overrun, with no network calls.
- Verified 17 new budget checks with 8 existing backend tests, including
  independent connections contending on either cap, idempotency, rollover,
  abrupt process exit, failed storage, and one committed hold per adapter
  invocation. Each contention check admitted 3 of 12 attempts for 30 cents.
- A separate Uvicorn loopback check settled 6 fixture cents, held 10 cents
  after simulated disconnect, returned HTTP 429 for a new attempt before and
  after restart, and returned HTTP 503 for an absent ledger.
- Passed 14 Android worker checks, 12 Chromium checks, the locked installs,
  frontend production build, npm audit and Python compilation. The existing
  Android evidence applies to MQ-004. No emulator was run for this change.
  See the [MQ-005 handover](docs/handover/2026-12-06-mq-005.md).
- Published [implementation 206ee91](https://github.com/nexvary/Nexvary-mq/commit/206ee91d6d72c2090ca68708cd5de83eadfbe252)
  and opened [draft PR #4](https://github.com/nexvary/Nexvary-mq/pull/4)
  against the MQ-004 branch. See the [PR checks](https://github.com/nexvary/Nexvary-mq/pull/4/checks).

## 2026-12-06 — MQ-006

- Verified the default branch, the four existing draft PRs, the absence of
  repository issues and the remote MQ-005 head
  `e819b40c67038cc1e8a7236f34dc244461b8d741`. Checked all published branches
  for overlapping work and claimed MQ-006 on
  `feat/mq-006-provider-gateway-readiness`.
- Added an opt-in fixture transport to the existing operator dispatch path.
  Each admitted attempt sends one HTTP request to a fixed loopback listener.
  The fixture receive log and a separate SQLite connection verify pre-send
  reservation and intent, zero sends on denial, one settlement per attempt,
  retained holds after ambiguous responses and restart, separate retry and
  fallback reservations, and overrun suspension.
- Verified 40 backend tests, 14 Android worker checks and 12 Chromium
  checks. Locked installs, Python compilation, the frontend build, npm audit
  and Git whitespace checks passed. The
  [MQ-006 handover](docs/handover/2026-12-06-mq-006.md) records the commands
  and deployment-only acceptance gates.
- Published [implementation 8687817](https://github.com/nexvary/Nexvary-mq/commit/86878171beb19bb48df7acfb91a1a1014a094298)
  and opened [draft PR #5](https://github.com/nexvary/Nexvary-mq/pull/5)
  against the MQ-005 branch. See the [PR checks](https://github.com/nexvary/Nexvary-mq/pull/5/checks).

## 2026-12-06 — MQ-007

- Verified the published MQ-006 head
  `8c3658b491a17024e4e2466bd981e1bf486e816f`, draft PR #5, the default
  branch and the absence of overlapping branches or repository issues.
  Claimed MQ-007 on `feat/mq-007-deployment-acceptance`.
- Added an offline Linux container rehearsal with a private synthetic
  fixture credential and separate gateway and worker UIDs. The existing
  single operator kept its server-owned scope. Alternate project and
  session inputs, unauthenticated requests and a redirect produced zero
  gateway sends to unauthorized listeners. The deployed membership and
  session grant model remains a first-provider gate.
- Captured a live WAL-backed SQLite ledger using the backup API. The
  restore container verified 6 cents settled and 10 cents held at both
  scopes and replayed the settled UUID without sending or charging again.
  Verified deduplication, tariff matching, a late correction and hold
  release on later evidence. The isolated source and restore phases
  passed alongside 45 backend, 14 worker and 12 browser checks.
- Published [implementation 3076f78](https://github.com/nexvary/Nexvary-mq/commit/3076f788c56acb395e003e246061e1481ad0a251)
  and opened [draft PR #6](https://github.com/nexvary/Nexvary-mq/pull/6)
  against MQ-006. See the [redacted results and commands](docs/handover/2026-12-06-mq-007.md)
  and [PR checks](https://github.com/nexvary/Nexvary-mq/pull/6/checks).

## 2026-12-07 — MQ-008

- Verified the remote MQ-007 head
  `1062a610e75d851f4ab3fe21c49f49b850f17664` and open draft PR #6.
  Confirmed there were no repository issues or overlapping branch work.
  Claimed MQ-008 on `feat/mq-008-project-session-authorization`.
- Added named gateway sessions and schema-2 project memberships, QA
  session grants and access change auditing. Authorization precedes
  receipt lookup and shares a transaction with budget reservation and
  dispatch intent. Revocation blocks later admissions and receipt reads
  while preserving accounting for already authorized sends.
- Used real loopback HTTP to verify two principals and two scopes,
  zero attempts and sends on denial, durable revocation, a concurrent
  in-flight send, storage failure and snapshot recovery. Passed 53
  backend, 14 worker and 12 Chromium checks. All eight scoped checks
  passed again in the network-disabled Docker rehearsal.
- Published [implementation 47d9749](https://github.com/nexvary/Nexvary-mq/commit/47d97495770f299bc037cce0490db39e17eefda1)
  and opened [draft PR #7](https://github.com/nexvary/Nexvary-mq/pull/7)
  against MQ-007. See the [handover](docs/handover/2026-12-07-mq-008.md)
  and [PR checks](https://github.com/nexvary/Nexvary-mq/pull/7/checks).

## 2026-12-07 — MQ-MODE-01 Android scenario runner

- Inspected the MQ-008 branch at the reviewed SHA and verified seven open,
  stacked draft PRs. Claimed the Android slice of MQ-MODE-01 on
  `feat/mq-mode-01-android-scenarios`. GitHub still defaults to
  `docs/stage-0-governance`. A repository administrator can set `main`
  under the repository's default branch settings.
- Reviewed the pinned upstream Android screen and replay scripts. Added a
  Nexvary-owned typed scenario engine sharing the smoke worker's SDK
  isolation, identity and digest controls. No upstream source was imported.
- On one Android 9 AVD, verified fixture data entry, navigation, exact
  assertions, a failed save-count assertion and matching deterministic replay.
  Verified cancellation, timeout, cleanup and zero inference requests.
  The [handover](docs/handover/2026-12-07-mq-mode-01-android.md) links the
  downloaded worker reports and screenshots.
- Passed 53 backend, 22 worker and 12 Chromium checks, and frontend type
  checking, production build, and dependency scans. The next product task
  is MQ-SRV-02 authenticated Android execution and results.

## 2026-12-07 — MQ-SRV-02 local Android dashboard

- Added scoped Android job control through a private Unix socket and
  separate worker process. This local profile uses an approved single-AVD
  catalog and retains real results in private SQLite storage.
- An authenticated Chromium session reproduced the fixture defect on the
  actual Android 9 AVD, reviewed evidence, downloaded the result and
  cancelled a separate run. Restart preserved the stored result. Verified
  evidence checksums, localized exports and scoped denials.
- Passed 55 backend, 23 worker and 12 baseline Chromium checks plus eight
  live dashboard locale, theme, viewport and accessibility combinations.
  The [handover](docs/handover/2026-12-07-mq-srv-02-android.md) records
  artifacts, commands, limitations and remaining scope.

## 2026-12-09 — MQ-SRV-02 approved Android catalog

- Verified the stacked workflow branch at `60dccdf` and claimed the approved
  catalog intake checkpoint. Added private, scoped releases and optional
  worker loading by release path while preserving explicit configuration.
- Exercised bounded intake, APK digest verification before metadata access,
  scenario and scope denial, and catalog discovery through a real Unix
  socket. All 30 worker, 55 backend and 12 Chromium tests passed. The
  [handover](docs/handover/2026-12-09-mq-srv-02-catalog.md) records the
  controlled SDK responses and remaining live intake evidence.
- Published [169569f](https://github.com/nexvary/Nexvary-mq/commit/169569f2f294f18f9e9d41415e17d71763cdbded)
  in [draft PR #10](https://github.com/nexvary/Nexvary-mq/pull/10).

## 2026-12-09 — MQ-SRV-02 browser APK staging

- Stacked on PR #10 at `b8dd93a`. Added same-origin APK streaming with
  project and QA session checks, a deadline and inbox limits. The dashboard
  confirms the digest and places the file in private staging for approval.
- Verified a signed fixture uploaded in actual Chromium, then approved and
  imported the staged bytes through the existing catalog. Verified direct
  installation, byte-identical readback and foreground launch on the
  authorized Android 9 AVD. Both TCG worker runs exceeded existing time
  limits. Kept their recovery state and documented the distinction.
- Passed 58 backend, 30 worker and 20 Chromium checks. Published
  [a7a54e5](https://github.com/nexvary/Nexvary-mq/commit/a7a54e5bb5a6194874a90baaa807609ee0f64bf1)
  in [draft PR #11](https://github.com/nexvary/Nexvary-mq/pull/11).
  See the [handover](docs/handover/2026-12-09-mq-srv-02-browser-upload.md)
  for exact evidence and the remaining acceptance limit.

## 2026-12-09 — MQ-SRV-02 worker review on the approved AVD

- Stacked on PR #11 at `1c389d6`. Measured 119.442 seconds in install on
  the Android 9 software emulator against the previous 60-second command
  deadline. Added bounded worker-owned deadline options, private command
  timings and explicit package-absence verification after cleanup.
- The first instrumented run exposed a hierarchy read timeout. The second
  showed a System UI ANR obscuring the fixture. After guest recovery and
  disabling Wi-Fi and mobile data, all seven review steps passed through
  the real worker in 131.426 seconds. Verified cleanup and three evidence
  checksums. The worker returned to ready and recorded zero inference.
- Passed 35 Android worker, 58 backend and 20 Chromium regressions.
  Published [draft PR #12](https://github.com/nexvary/Nexvary-mq/pull/12).
  See the [handover](docs/handover/2026-12-09-mq-srv-02-review-timing.md)
  and [redacted report](docs/testing/evidence/mq-srv-02-review-timing/review.json).
