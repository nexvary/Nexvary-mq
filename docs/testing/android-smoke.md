# Android install and launch smoke test

MQ-003 is a Linux command-line worker for one authorized APK on one local
disposable Android Virtual Device (AVD). It verifies that a fresh install
succeeds and the APK's launcher activity reaches and stays in the foreground
through capture. The worker runs outside FastAPI and needs Python 3.12 and
official Android SDK tools (tested with platform-tools 37.0.3, protocol 41).
It imports no upstream code and adds no Python
dependencies. See the [platform boundaries](../../ARCHITECTURE.md).

## Prepare the emulator and fixture

Apply the [host isolation prerequisites](../security/android-worker.md).
Use a dedicated worker with no API/provider credentials, host data mounts,
shared folders, host API access, or personal accounts. Give the emulator and
its private loopback ADB server disposable state directories and a minimal
environment. Use a clean AOSP image with one Android owner profile, no
personal data, no ADB forwards/reverses and no snapshots. Restrict guest
network access at the worker boundary before testing other authorized apps.
The bundled fixture declares no permissions and displays fixed test text.

Install the official Android Emulator, platform-tools, Android 35 SDK
platform, build-tools 35.0.0 and an AOSP system image, such as
`system-images;android-28;default;x86` on a compatible x86 host. The pinned
build-tools version is used by the fixture build. The build requires JDK 21
and `zip`. Define `SDK` as the absolute path to the SDK and use a new private
directory for the build and device.

```sh
umask 077
RUN=$(mktemp -d)
mkdir "$RUN/device-home" "$RUN/avd"
bash workers/android/fixture/build.sh "$SDK" "$RUN/build"
ADB="$SDK/platform-tools/adb"
SERIAL=emulator-5554
ADB_PORT=5038
env -i HOME="$RUN/device-home" PATH=/usr/bin:/bin LANG=C \
  ANDROID_SDK_ROOT="$SDK" ANDROID_AVD_HOME="$RUN/avd" \
  "$SDK/cmdline-tools/latest/bin/avdmanager" create avd \
  --name mq-smoke --package 'system-images;android-28;default;x86'
env -i HOME="$RUN/device-home" PATH=/usr/bin:/bin LANG=C \
  ADB_MDNS_AUTO_CONNECT=0 "$ADB" -P "$ADB_PORT" start-server
```

Check acceleration with `"$SDK/emulator/emulator" -accel-check`. In a separate
terminal with the variables above available, start the sole AVD on unused
loopback ports. Use `-wipe-data` only for this disposable AVD.

```sh
env -i HOME="$RUN/device-home" PATH=/usr/bin:/bin LANG=C \
  ANDROID_SDK_ROOT="$SDK" ANDROID_AVD_HOME="$RUN/avd" \
  ANDROID_ADB_SERVER_PORT="$ADB_PORT" ADB_SERVER_SOCKET="tcp:127.0.0.1:$ADB_PORT" \
  "$SDK/emulator/emulator" -avd mq-smoke -port 5554 -wipe-data \
  -no-window -no-audio -no-snapshot -no-boot-anim -no-metrics -gpu swiftshader_indirect
```

On the verified emulator build 37.3.10.0 an x86 host without usable KVM can
use software emulation. Add `ANDROID_I_WANT_MY_TCG=yes` to the emulator
environment and `-accel off` to its arguments. Allow more time for boot. With
the targeted device booted and unlocked, disable guest Wi-Fi and cellular data
for the fixture and run the worker from the repository root. For this
locally built fixture, record the digest from the trusted build output before
passing the APK to the worker. For an external APK, obtain the expected digest
from the authorized build record.

```sh
"$ADB" -P "$ADB_PORT" -s "$SERIAL" shell getprop sys.boot_completed # expect 1
"$ADB" -P "$ADB_PORT" -s "$SERIAL" shell svc wifi disable
"$ADB" -P "$ADB_PORT" -s "$SERIAL" shell svc data disable
"$ADB" -P "$ADB_PORT" -s "$SERIAL" shell wm dismiss-keyguard
APK_SHA256=$(sha256sum "$RUN/build/mq-smoke.apk" | cut -d ' ' -f 1)
python3 workers/android/smoke.py \
  --adb "$ADB" --aapt "$SDK/build-tools/35.0.0/aapt" \
  --adb-port "$ADB_PORT" --serial "$SERIAL" --avd-name mq-smoke \
  --apk "$RUN/build/mq-smoke.apk" --apk-sha256 "$APK_SHA256" \
  --package inc.nexvary.mq.smoke \
  --activity inc.nexvary.mq.smoke.MainActivity --evidence "$RUN/evidence"
```

The serial, AVD name, approved APK digest, package and full launcher activity
are explicit. Use a dedicated non-default ADB port, and keep its one assigned
device and server stable throughout the run. Use a new evidence directory
under an operator-owned parent without group or other write permission. The worker refuses a package that's already installed. For a
repeat, start from a clean disposable AVD with a fresh output directory. After
collection, stop the foreground emulator with Ctrl+C in its terminal and
then stop the dedicated ADB server with `"$ADB" -P "$ADB_PORT" kill-server`.

## Results and sharing

- `report.json` records command outcomes, APK hash, package, version, emulator
  type, Android release and API level, and the evidence paths. A nonzero exit
  means the smoke test failed. A pass requires a fresh install, exact foreground
  activity before and after capture, a valid PNG, and no detected app crash/ANR
  within the observed launch window.
- `screen.png` comes from `adb exec-out screencap -p`. Inspect the image for
  notifications, account data and other sensitive content before sharing. For
  private apps, publish a reviewed redacted copy only and keep raw evidence
  private. The fixture contains fixed public text.
- Crash evidence uses recent ActivityManager `am_crash` and `am_anr` events for
  the package in Android user 0 since the launch timestamp. The report retains
  event kind and whether the event names the main process or a subprocess. It
  discards crash messages, unrelated events and paths. A failed log query is
  recorded as unavailable. This bounded startup sample cannot establish
  stability beyond the captured run.

Run the SDK-independent checks with
`python3 -m unittest discover -s workers/android/tests -v`. They use controlled
responses and cover device selection, scoped crash extraction, screenshot
validation, command limits, and the install/launch control flow.
