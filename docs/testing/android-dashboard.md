# Local authenticated Android dashboard

This alpha profile connects FastAPI to one separately launched Android worker
over a private Unix socket. The named browser identity must already have the
MQ-008 project membership and QA session grant. The worker exposes a trusted
catalog for that exact scope. Configure the approved APK and scenarios when
starting the worker. The dashboard selects and runs these catalog entries.
The API process has no ADB address or executable, APK path, shell parameter
or provider credential in this profile.

## Prepare the worker

Follow the [Android worker security prerequisites](../security/android-worker.md),
including the isolated identity, exclusive AVD and network boundary. Place the
socket in a worker-owned directory whose ancestry allows only the worker and
control-plane identities to reach it. Use mode 0750 and a dedicated group for
the socket directory when deploying separate identities. The socket uses
0660. Give the worker a separate 0700 directory for its SQLite state and raw
evidence. Run from the trusted repository checkout.

```sh
python3 -m workers.android.service \
  --adb "$SDK/platform-tools/adb" --aapt "$SDK/build-tools/35.0.0/aapt" \
  --adb-port 5038 --serial emulator-5554 --avd-name mq-scenario \
  --apk "$APK" --apk-sha256 "$APPROVED_SHA256" \
  --package inc.nexvary.mq.smoke --activity inc.nexvary.mq.smoke.MainActivity \
  --project fixture --session qa --socket "$SOCKET" --evidence "$PRIVATE_RUNS" \
  --scenario workers/android/fixture/scenarios/review.json \
  --scenario workers/android/fixture/scenarios/save-count.json
```

## Configure the control plane

In the [scoped gateway runbook](../deployment/runbook.md#scoped-loopback-gateway),
use the local-only configuration, named digest setup, schema-2 ledger and
project/session grants. Use a dedicated zero-budget scope for this fixture.
The Android service needs no local provider or provider-ledger environment
option. Supply the following settings to FastAPI.

| Setting | Value |
| --- | --- |
| `NEXVARY_ORIGIN` | The exact browser loopback origin, for example `http://127.0.0.1:3882` |
| `NEXVARY_LOCAL_HTTP` | `1` |
| `NEXVARY_GATEWAY_IDENTITY_DIGESTS` | JSON mapping of named identities to credential digests |
| `NEXVARY_ANDROID_ACCESS_LEDGER` | Private MQ-008 SQLite ledger |
| `NEXVARY_ANDROID_PROJECT`, `NEXVARY_ANDROID_SESSION` | Scope matching the worker parameters |
| `NEXVARY_ANDROID_SOCKET` | Absolute worker Unix socket path |

Build the frontend and bind Uvicorn to the configured loopback endpoint.
Sign in in Settings with a named credential authorized for the scope.
The Dashboard displays the approved app version, last verified AVD,
scenario picker, actual run states and results. Start a run, cancel it
while active, or open a finished run to inspect step images and export
JSON, HTML or Markdown. The human-readable exports support Arabic and English. Arabic and English share the same API. Raw worker command
traces stay in private storage.

## API and storage

All scoped routes use the named browser cookie, and mutations require the
configured same-origin header. Lookup and evidence access both consult current
membership and session grants. An authorization storage problem fails closed.
The request that has already passed the grant check can finish. Revocation
blocks subsequent requests, and a worker deadline still bounds an admitted run.

| Route | Operation |
| --- | --- |
| `GET /api/v1/android/scopes` | Discover the one authorized project and QA session |
| `GET /api/v1/projects/{project}/qa-sessions/{session}/android` | Catalog, last verified device and 20 statuses at the optional bounded `offset` |
| `POST {scope}/runs` | Begin an approved scenario by stable identifier using `{"scenario":"save-count"}` |
| `POST {scope}/runs/{run}/cancel` | Signal the active run by UUID |
| `GET {scope}/runs/{run}` | Read the filtered terminal report |
| `GET {scope}/runs/{run}/report.{json,html,md}` | Download a report with optional `locale=en\|ar` |
| `GET {scope}/runs/{run}/evidence/{filename}` | Read an authorized screenshot after SHA-256 verification |

The worker creates `runs.sqlite3` in the private run directory. It binds that
directory to one scope, limits history to 100 retained runs, enforces an
evidence storage cap, and holds one exclusive process lock. It refuses another
run while one is active. Interrupted daemon ownership or failed cleanup
requires recovery before further testing. Stop the worker, dispose of the
affected AVD, archive the private run directory under the project's retention
policy, and start with a fresh private directory and device. To roll back,
stop the worker, remove the Android settings from the API, and restore the
previous API/client revision. The MQ-008 authorization schema is unchanged
by this feature.

The profile supports a pre-provisioned catalog. Public project editing,
arbitrary APK upload, multiple devices, continuous monitoring and production
identity/worker deployment need separate acceptance checks.

## Browser verification

Use the Nexvary fixture with `review` and `save-count` configured.
Give the synthetic `tester` identity both project and session grants. Create
a separate synthetic `other` identity without grants. Provide the local
credentials in a private JSON file with those two keys. The verification
starts real tests on the worker.

```sh
MQ_ANDROID_BROWSER_ORIGIN=http://127.0.0.1:3882 \
MQ_ANDROID_CREDENTIALS_FILE="$PRIVATE_BROWSER_CREDENTIALS" \
MQ_ANDROID_BROWSER_EVIDENCE="$PRIVATE_BROWSER_EVIDENCE" \
MQ_CHROMIUM_PATH=/usr/bin/chromium \
node frontend/tests/android-live.mjs
```

The script checks anonymous and cross-scope denials, starts the known-defect
scenario from the signed-in browser, verifies its downloaded report and
evidence, checks eight locale/theme/viewport combinations with axe, and
cancels a separate fixture run from the dashboard.

## Import an approved catalog release

The worker owner can stage an APK and its scenarios as a named release
before starting the service. Obtain the expected SHA-256 from the trusted
approval record. Run intake on the isolated worker host with its pinned
Android build tools. Keep the parent directory private and service-owned.

```sh
install -d -m 700 "$PRIVATE_CATALOG"
python3 -m workers.android.catalog \
  --root "$PRIVATE_CATALOG" --release fixture-v2 --project fixture --session qa \
  --apk "$APK" --apk-sha256 "$APPROVED_SHA256" --aapt "$SDK/build-tools/35.0.0/aapt" \
  --package inc.nexvary.mq.smoke --activity inc.nexvary.mq.smoke.MainActivity \
  --scenario workers/android/fixture/scenarios/review.json \
  --scenario workers/android/fixture/scenarios/save-count.json
```

Intake accepts a regular APK of up to 128 MiB and up to 16 typed scenarios
of 64 KiB each. It stages and hashes the APK before inspecting its package,
launcher activity and version. Each scenario must target that package and
version and have a unique ID. The process publishes a full release only
after validation and refuses to replace an existing release.

In the service command above, replace the APK, digest, package, activity
and scenario arguments with `--catalog-release "$PRIVATE_CATALOG/fixture-v2"`.
Keep the worker's project and QA session arguments. The worker checks the
release's scope and scenario hashes on startup and checks the APK digest
again before installation. The existing dashboard can display and run the
loaded scenarios using its current project and session grant checks.
To roll back, stop the worker and restart it with the preceding approved
release. Keep old releases and run evidence under the applicable retention
policy. Browser uploads and general project administration remain separate
acceptance checkpoints.

## Stage an APK from the dashboard

Create an empty, private directory owned by the API service for this exact
Android project and QA session. Use a distinct directory for each deployment
scope and keep it separate from the worker catalog and run evidence. Set
`NEXVARY_ANDROID_UPLOAD_INBOX` to its absolute path and restart FastAPI.
The dashboard then displays APK intake for a named user with current project
membership and QA session access. Removing the setting disables intake.

The scoped `POST {scope}/apk-candidates` route accepts raw bytes with
`Content-Type: application/vnd.android.package-archive` and the existing
same-origin cookie and Origin checks. The API streams to disk and enforces
128 MiB, a 90-second upload deadline, one active upload per inbox and four
pending candidates, plus at most one partial transfer. Unauthorized,
oversized, incomplete and interrupted requests do not publish a candidate.
The API rechecks project and session authorization before staging. The
receipt returns SHA-256, byte count and status. The browser filename has
no effect on storage.

The API only checks the container prefix at intake. Have the authorized
worker owner verify the signer and obtain the approved digest from the
trusted approval record. The owner may then move or copy the candidate
through the private administration channel and use
[approved catalog intake](#import-an-approved-catalog-release). The
Android worker will install only the selected approved catalog release.
Clear reviewed or rejected candidates under the applicable retention
policy. Keep the inbox and raw candidates outside hosted static paths and
backup exports intended for testers.

## Rehearse on a slow authorized emulator

Defaults are 60 seconds for ADB installation and 8 seconds for ADB
uninstallation, and 15 seconds for a UI Automator hierarchy dump. If the
identified disposable AVD is known to exceed
these deadlines, the worker owner can set bounded process-level values
at startup. For the Android 9 TCG rehearsal, add:

```sh
--install-timeout-s 150 --uninstall-timeout-s 60 --hierarchy-timeout-s 35
```

The worker accepts install deadlines from 60 through 150 seconds and
uninstall deadlines from 8 through 60 seconds, and hierarchy read
deadlines from 15 through 35 seconds. The existing scenario
and step budgets still apply, and browser requests cannot specify these
options. The options do not change APK approval, AVD and transport binding
or the requirement for a fresh installation. The worker records elapsed
time and the per-command deadline in its private report without command
output. Cleanup keeps a separate bounded budget and checks package
absence on Android user 0 after uninstall. A timeout or a missing
cleanup confirmation still goes through the existing recovery procedure.
