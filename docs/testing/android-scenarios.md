# Deterministic Android scenarios

Use the [Android worker security baseline](../security/android-worker.md) and
[smoke setup](android-smoke.md) to provision a dedicated local ADB server and
one disposable AVD. Use an authorized APK with an independently approved
SHA-256. The engine runs as a local operator CLI outside the API process.
The scenario cannot choose the APK path, digest, worker endpoint or activity.

Build the repository fixture with `workers/android/fixture/build.sh`. Version
2 covers data entry, a review screen, and a save that deliberately displays
a count of two instead of one. The app declares no permissions. The fixtures
[review.json](../../workers/android/fixture/scenarios/review.json) and
[save-count.json](../../workers/android/fixture/scenarios/save-count.json)
exercise the passing workflow and known defect respectively.

```sh
python3 -m workers.android.run_scenario \
  --adb "$SDK/platform-tools/adb" --aapt "$SDK/build-tools/35.0.0/aapt" \
  --adb-port 5038 --serial emulator-5554 --avd-name mq-scenario \
  --apk "$APK" --apk-sha256 "$APPROVED_SHA256" \
  --package inc.nexvary.mq.smoke --activity inc.nexvary.mq.smoke.MainActivity \
  --scenario workers/android/fixture/scenarios/save-count.json \
  --evidence "$RUN/save-count"
```

## Version 1 format

The parser rejects unknown and duplicate keys and unsupported actions before
device access. The root requires the following fields.

| Field | Contract |
| --- | --- |
| `schema`, `id` | Schema version 1 and a stable scenario identifier |
| `application` | Exact `package` and numeric `version_code` |
| `device` | Inclusive `min_api` and `max_api` |
| `preconditions` | `["fresh_install", "launcher_foreground"]` |
| `cleanup` | `["uninstall"]` |
| `timeout_ms` | Run deadline between 500 and 300000 ms |
| `evidence` | `assertions` or `every_step` |
| `steps` | 1–32 ordered actions with unique `id`, `action` and `timeout_ms` between 100 and 60000 ms |

| Action | Additional fields or behavior |
| --- | --- |
| `tap`, `long_press` | One `selector` or pixel `point`. Long press also requires `duration_ms`. |
| `swipe` | Pixel `point` and `end`, plus `duration_ms` |
| `scroll` | `direction` of up, down, left or right, plus `duration_ms` |
| `input_text` | `text` using ASCII letters, digits, spaces and limited punctuation. Focus an approved field first. |
| `back`, `home`, `launch`, `terminate` | Back and Home require the target app in the foreground. Launch and terminate address its approved component or package. |
| `wait` | Bounded `duration_ms`, up to 30000 ms |
| `assert_exists`, `assert_text` | Exact `selector`. The text assertion also requires expected `text` and a unique match. |
| `assert_transition` | Exact `selector` absent immediately before the preceding action and present after it. Place directly after the action. |
| `assert_foreground`, `capture` | Check the target package or save its visible screen. |

A selector uses one exact `resource-id`, `content-desc` or `text` from
the target app's UI Automator hierarchy. Prefer resource IDs and accessibility
descriptions. A tap requires a single enabled match with fully visible bounds.
Explicit coordinates are checked against the captured screen size, recorded
in the result, and sent only while the target package is in the foreground.
Guest XML is size-bounded and parsed without document type declarations.
Neither a selector nor app text can supply an ADB command.

## Results, replay and cancellation

Review the private `report.json`. It records the APK and scenario hashes,
device profile, step durations, status, matching element counts, scoped crash
and ANR observations, screenshot dimensions and SHA-256 hashes. Snapshots
depend on foreground availability. The worker omits raw UI XML, typed input
arguments and raw log messages from the report. Screenshots can still contain
sensitive data and require review before sharing.

Exit 0 indicates a pass, 1 a functional failure, 2 a configuration or
infrastructure error, 124 a timeout, and 130 cancellation. Send SIGINT or
SIGTERM to the worker process to cancel. The worker stops active SDK command
groups and then gives cleanup its own bounded window. If cleanup fails, discard
the disposable AVD before running another scenario. Replay by running the
same scenario and APK hashes against the same device profile with a new evidence
directory. Compare action and assertion outcomes. System UI and clocks can
change screenshot hashes across runs.

The engine has no AI provider or inference path. The existing deployment
controls for exclusive AVD use, guest egress and artifact retention apply.
The pinned upstream MIT implementation was reviewed for its ADB screenshot,
UI Automator and replay patterns. The worker uses Nexvary-owned code and
imports no upstream source.

For fixture control checks, copy `review.json` to private storage. Replace
`steps` with a single `wait` action whose step ID is `bounded-wait`.
Use equal `duration_ms` and `timeout_ms` values of 500 to exercise the
deadline. For cancellation, use 30000 for both values, wait for the fixture
activity to reach the foreground, and signal the running worker PID with
`kill -TERM`. Check the expected exit status, report step status, successful
cleanup and absence of the fixture package on the AVD. Use a fresh evidence
directory for each check.
