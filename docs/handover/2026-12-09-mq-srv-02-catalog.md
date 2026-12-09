# MQ-SRV-02 approved Android catalog checkpoint

Review [draft PR #10](https://github.com/nexvary/Nexvary-mq/pull/10), its
[implementation commit](https://github.com/nexvary/Nexvary-mq/commit/169569f2f294f18f9e9d41415e17d71763cdbded)
and [CI checks](https://github.com/nexvary/Nexvary-mq/pull/10/checks).

Based on [draft PR #9](https://github.com/nexvary/Nexvary-mq/pull/9) at
[`60dccdf`](https://github.com/nexvary/Nexvary-mq/commit/60dccdfe4c46baa520dfa99f6f94d8faf9c5ee58).
The [operator runbook](../testing/android-dashboard.md#import-an-approved-catalog-release)
documents intake, service configuration and rollback.

The worker owner stages an operator-approved APK and a bounded set of typed
scenarios into a private release for one project and QA session. Intake
checks the pinned APK digest before invoking the bounded metadata command.
It also checks the launcher, application version and scenario schema. Failed
validation leaves no published release. Existing releases remain intact.
The worker validates the release scope and scenario hashes before serving
the existing dashboard catalog. The scenario runner still verifies the APK
digest before installation.

Seven new tests cover private publication, duplicate release and scenario
rejection, digest checking before APK inspection, input limits, symlink
rejection, scope and scenario tampering, and a real worker Unix socket
returning the imported catalog for its bound scope and HTTP-equivalent
status 403 for another scope. The workflow uses a controlled metadata
executable and synthetic APK bytes in this environment. No SDK installation,
live AVD run or new inference activity was part of this checkpoint. The
prior Android AVD evidence remains in [PR #9's handover](2026-12-07-mq-srv-02-android.md).

| Command | Observed result |
| --- | --- |
| `python3 -m unittest discover -s workers/android/tests -q` | 30 passed, including seven catalog checks |
| `UV_CACHE_DIR=/tmp/nexvary-mq-uv uv run --locked python -m unittest discover -s backend/tests -q` | 55 passed |
| `npm --prefix frontend run build` | Passed |
| `UV_CACHE_DIR=/tmp/nexvary-mq-uv MQ_CHROMIUM_PATH=/usr/bin/chromium npm --prefix frontend test` | 12 passed |
| `git diff --check` | Passed |

The next catalog acceptance uses the signed fixture APK and pinned SDK on
the authorized disposable worker, then adds a separately authorized browser
intake path. General project administration and multi-worker allocation
remain open. The provider settings and earlier evidence were preserved.
