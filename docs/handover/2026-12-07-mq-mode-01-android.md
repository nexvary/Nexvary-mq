# MQ-MODE-01 Android worker handover

The implementation is based on MQ-008 at
[`3dadfda`](https://github.com/nexvary/Nexvary-mq/commit/3dadfda472dd1eff2a2c3d8efbd8b7e6dbed47da)
and is stacked on [draft PR #7](https://github.com/nexvary/Nexvary-mq/pull/7).
The branch is `feat/mq-mode-01-android-scenarios`. See
[implementation `dde56a1`](https://github.com/nexvary/Nexvary-mq/commit/dde56a1)
and the [operator runbook](../testing/android-scenarios.md).

## Device and worker

One x86 AOSP Android 9 AVD (API 28), 480 × 800, Android Emulator
37.3.10.0 and platform-tools 37.0.3. The Cloud host exposed two CPU
cores of cgroup quota and no `/dev/kvm`. Emulator-reported boot time
with software emulation was 142.5 seconds. Initial AVD setup failed its
7,372.8 MB free-space check with 2,720 MB available. A freshly created sparse
ext4 userdata image let the emulator initialize without the first-run
preallocation. SDK archives were verified against Android repository
checksums. The fixture APK was signed with a disposable test signer,
built with Android 35 SDK/build-tools plus ECJ 3.40.0 on the installed Java
21 runtime because the environment did not include javac. The live target
was Android 9. Android 15 acceptance remains outstanding.

The first live run passed a foreground check and sent the fixture's text
input but encountered an empty UI Automator dump immediately after navigation.
The worker recorded an infrastructure error and cleaned up. The implementation
now recognizes Android's idle acquisition failure even when the command exits
zero and retries within the existing deadline. Guest Wi-Fi and cellular data
were disabled before the final tests. A production worker still requires host
egress controls, an isolated service identity, and an exclusive device lease.

## Observed Android results

| Run | Observation | Evidence |
| --- | --- | --- |
| Review | Exit 0 in 63.2 s. The fixture accepted typed text, opened Review and displayed the exact name. | [Report](../testing/evidence/mq-mode-01/review/report.json), [screenshot](../testing/evidence/mq-mode-01/review/step-05.png) |
| Known defect | Exit 1 in 89.6 s. Eight actions or assertions passed. One save displayed two and failed `one-save-counts-once` with `unexpected_text`. | [Report](../testing/evidence/mq-mode-01/defect/report.json), [screenshot](../testing/evidence/mq-mode-01/defect/step-09.png) |
| Replay | Exit 1 in 78.4 s. Identical APK and scenario SHA-256, device profile and ordered step outcomes. | [Report](../testing/evidence/mq-mode-01/replay/report.json), [screenshot](../testing/evidence/mq-mode-01/replay/step-09.png) |
| Deadline | Exit 124. The active wait reached its 500 ms step deadline. Uninstall succeeded. | [Report](../testing/evidence/mq-mode-01/timeout/report.json) |
| Cancellation | Exit 130 after SIGTERM during startup. Uninstall succeeded. | [Report](../testing/evidence/mq-mode-01/cancel/report.json) |

Every reported run records zero inference requests and successful cleanup. All 13 screenshot hashes matched the files. The known-defect
scenario ends at the failing assertion. An earlier draft continued into an
unrelated return-to-form assertion, where an unavailable UI hierarchy
caused the overall run to correctly report an execution error. The shortened
scenario isolates the count defect from that separate observation.

## Local regression and scans

| Check | Independent result |
| --- | --- |
| `.venv/bin/python -m unittest discover -s backend/tests -q` | 53 passed |
| `python3 -m unittest discover -s workers/android/tests -q` | 22 passed, including the 14 inherited worker cases |
| `npm --prefix frontend run build` | Type check and production build passed. Existing Fluent bundler warnings. |
| `MQ_CHROMIUM_PATH=/usr/bin/chromium npm --prefix frontend test` | 12 passed, including locale parity, Arabic/English, light/dark, desktop/mobile and axe checks on existing pages. The suite captured 11 baseline browser screenshots. |
| `npm --prefix frontend audit --audit-level=moderate` | No reported vulnerabilities |
| `uv export --locked --no-emit-project --no-hashes` and `pip-audit --no-deps --disable-pip -r <export>` | No known vulnerabilities reported |
| `python3 -m compileall -q workers` and `git diff --check` | Passed |

No paid provider requests or paid infrastructure provisioning occurred.
Cloud environment billing and electricity costs were unavailable.

## Next executable task

MQ-SRV-02 is the authenticated FastAPI and React workflow. Bind real
executions, results and evidence to project and QA session grants. Keep
ADB and SDK execution isolated from the control plane.
