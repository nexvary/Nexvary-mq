# MQ-SRV-02 bounded Android review timing

[Draft PR #12](https://github.com/nexvary/Nexvary-mq/pull/12) is stacked on
[draft PR #11 at 1c389d6](https://github.com/nexvary/Nexvary-mq/commit/1c389d68c5224778bf2bce5e670f7064be42ffc3).
See the [implementation](https://github.com/nexvary/Nexvary-mq/commit/524b5a2b1cd1ef2b8bfcd04ab407558722543547),
[hierarchy deadline follow-up](https://github.com/nexvary/Nexvary-mq/commit/a4067efc57f26c9aa352c2c1f228cf86be0f2554),
[CI](https://github.com/nexvary/Nexvary-mq/pull/12/checks) and
[slow-emulator runbook](../testing/android-dashboard.md#rehearse-on-a-slow-authorized-emulator).

## Diagnosis

Both PR #11 worker reports show successful APK inspection and the
fresh-install check, then `install_timeout` followed by
`cleanup_uninstall_timeout`. The failed runs lasted 105.902 and 90.095
seconds overall. On the same Android 9 software-emulated profile, the
independent signed APK install took 91.054 seconds. The measured mismatch
was between the existing 60-second worker install deadline and the guest
package-manager response time. The first instrumented worker run took 119.442 seconds in ADB install,
while APK metadata inspection took 2 ms and the installed package path
lookup took 3.338 seconds. Guest `dex2oat` messages for the fixture
during installation spanned at least 36 seconds on TCG. The evidence
isolates the slow command. A full split of the guest's verification,
compilation and package-manager costs is unavailable.

The install, uninstall and hierarchy dump defaults are 60, 8 and
15 seconds. The host operator can select at most 150, 60 and 35 seconds
respectively on the worker CLI. Defaults, scenario and step deadlines, host and device identity
checks, APK approval and isolated ADB access remain in effect. The worker
now records elapsed time and time limits in private command summaries,
and verifies that the package is absent on user 0 after uninstall
reports success. Failed cleanup still sets the service to recovery.

## Authorized AVD rehearsal

The signed browser-sourced catalog contained APK SHA-256
`a30ab6dfd8e6449ccab454c326cb9822c58e00fb26b2649bc1313ddad737b8f5`.
`apksigner verify` passed. The single approved AVD was `mq-scenario`,
Android 9 API 28, using Emulator 37.3.10.0 with TCG and a pinned
transport on the dedicated loopback ADB server at port 5038.
The job was submitted through the real service's private Unix socket
for project `fixture` and QA session `qa`.

The first instrumented run installed and launched the fixture and
passed the first foreground assertion. The first UI Automator hierarchy
dump hit its 15-second command deadline. Uninstall completed in 17.512
seconds and the package-absence check passed. The worker returned to
`ready`, allowing a retry on the same AVD and evidence store.

The second run used a 35-second hierarchy command deadline. The
worker acquired a hierarchy and rejected the missing app selector.
The captured screen showed Android's System UI ANR dialog over the
fixture. Cleanup again succeeded. Before retrying, the operator
disabled guest Wi-Fi and mobile data, dismissed the System UI dialog
using its Wait action, and confirmed the normal launcher screen.
The operator supplied no device input during the worker run. No app
assertion, package check or cleanup requirement was bypassed.

The third run completed all seven `review` steps through the worker
in 131.426 seconds, including the transition assertion and exact text
assertion. The app installed in 19.053 seconds in the recovered
environment. Hierarchy dumps took 3.116–7.428 seconds. These times
describe the recovered run. The earlier measurements justify the
optional deadlines when the emulator responds slowly.
Uninstall took 9.768 seconds. The user-0 package check confirmed
absence, the worker returned to `ready`, and an independent pinned ADB
query also found no fixture package. The test verified all three
screenshot SHA-256 values from the worker socket. The scoped app crash
and ANR observation returned no events. The report recorded zero
inference requests. Wi-Fi and mobile data were off on the guest during
the successful run, and no provider process or credentials were used.
See the [redacted device report](../testing/evidence/mq-srv-02-review-timing/review.json).

## Reproduction and regression commands

Start the [catalog-backed Android service](../testing/android-dashboard.md)
with the approved release, private socket, evidence store and AVD scope.
For this rehearsal the timeout arguments were:

```text
--install-timeout-s 150 --uninstall-timeout-s 60 --hierarchy-timeout-s 35
```

Submit `{"action":"start","scope":["fixture","qa"],"scenario":"review"}`
to the Unix socket as a newline-terminated JSON request. Use `overview`
to poll for the final state, `report` to inspect the result and
`evidence` to retrieve the recorded image names for the returned UUID.
The private run report contains the detailed command timings.
Confirm absence independently with
`adb -P 5038 -t 1 shell cmd package list packages --user 0 inc.nexvary.mq.smoke`
on the verified, pinned transport.

| Command | Observed result |
| --- | --- |
| `python3 -m compileall -q workers/android` | Passed |
| `python3 -m unittest discover -s workers/android/tests -q` | 35 passed, including five new timing and cleanup tests |
| `UV_CACHE_DIR=/tmp/nexvary-mq-uv uv run --locked python -m unittest discover -s backend/tests -q` | 58 passed |
| `npm --prefix frontend run build` | Passed |
| `UV_CACHE_DIR=/tmp/nexvary-mq-uv MQ_CHROMIUM_PATH=/usr/bin/chromium npm --prefix frontend test` | 20 passed |
| `git diff --check` | Passed |
