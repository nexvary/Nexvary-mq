"""Run a bounded Android launch smoke test against one disposable AVD."""

import argparse
import hashlib
import json
import os
import re
import selectors
import struct
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

PACKAGE = r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+"
ACTIVITY = r"\.?[a-zA-Z_][a-zA-Z0-9_$]*(?:\.[a-zA-Z_][a-zA-Z0-9_$]*)*"
MAX_APK_BYTES = 128 * 1024 * 1024
MAX_PNG_BYTES = 24 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class SmokeError(Exception):
    """An evidence-safe failure."""


def matches_activity(actual, expected):
    package, activity = actual.split("/", 1)
    if activity.startswith("."):
        activity = package + activity
    return f"{package}/{activity}" == expected


def foreground_activity(output, component):
    for label in ("topResumedActivity", "mResumedActivity", "ResumedActivity"):
        records = re.findall(
            rf"^[ \t]*{label}[ \t]*[:=][ \t]*(.*)$", output, re.MULTILINE
        )
        if records:
            # Require a single active display and the exact component.
            if len(records) != 1:
                return False
            match = re.search(rf"\bu0\s+({PACKAGE}/{ACTIVITY})(?=[\s}}])", records[0])
            return bool(match and matches_activity(match[1], component))
    return False


def crash_events(output, since_ns, package):
    """Project ActivityManager events onto a fixed, message-free schema."""
    events = []
    for match in re.finditer(
        r"^(\d+)\.(\d{1,9})[^\n]*?\b(am_crash|am_anr)\s*:\s*"
        r"\[0\s*,\s*\d+\s*,\s*([^,\]\s]+)\s*,",
        output,
        re.MULTILINE,
    ):
        seconds, fraction, kind, process = match.groups()
        timestamp = int(seconds) * 1_000_000_000 + int(fraction.ljust(9, "0"))
        if timestamp >= since_ns and (process == package or process.startswith(package + ":")):
            events.append({"kind": kind, "process": "app" if process == package else "app_subprocess"})
    return events


def png_size(data):
    if not data.startswith(PNG_SIGNATURE) or len(data) < 45:
        raise SmokeError("invalid_screenshot")
    width, height = struct.unpack_from(">II", data, 16)
    if not (1 <= width <= 4096 and 1 <= height <= 4096):
        raise SmokeError("invalid_screenshot_dimensions")
    offset = len(PNG_SIGNATURE)
    has_pixels = False
    while offset + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + size + 12
        if end > len(data) or zlib.crc32(data[offset + 4:end - 4]) != struct.unpack_from(">I", data, end - 4)[0]:
            break
        if offset == len(PNG_SIGNATURE) and (kind != b"IHDR" or size != 13):
            break
        if kind == b"IDAT" and size:
            has_pixels = True
        if kind == b"IEND" and size == 0 and end == len(data) and has_pixels:
            return [width, height]
        offset = end
    raise SmokeError("invalid_screenshot")


class Commands:
    def __init__(self, home, report):
        self.environment = {
            "HOME": str(home),
            "ANDROID_USER_HOME": str(home),
            "PATH": os.defpath,
            "LANG": "C",
            "ADB_MDNS_AUTO_CONNECT": "0",
        }
        self.report = report

    def run(self, name, argv, *, timeout=15, limit=2 * 1024 * 1024, record=None):
        result = {"step": name, "argv": record if record is not None else argv, "status": "failed"}
        self.report["commands"].append(result)
        deadline = time.monotonic() + timeout
        output = bytearray()
        try:
            with subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=self.environment, cwd=self.environment["HOME"],
            ) as process, selectors.DefaultSelector() as selector:
                try:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while selector.select(max(0, deadline - time.monotonic())):
                        if time.monotonic() >= deadline:
                            raise subprocess.TimeoutExpired(argv, timeout)
                        chunk = os.read(process.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        output.extend(chunk)
                        if len(output) > limit:
                            raise SmokeError(f"{name}_output_limit")
                    else:
                        raise subprocess.TimeoutExpired(argv, timeout)
                    result["exit_code"] = process.wait(timeout=max(0, deadline - time.monotonic()))
                finally:
                    if process.poll() is None:
                        process.kill()
            if result["exit_code"] != 0:
                raise SmokeError(f"{name}_command_failed")
        except subprocess.TimeoutExpired as error:
            raise SmokeError(f"{name}_timeout") from error
        except OSError as error:
            raise SmokeError(f"{name}_unavailable") from error
        result["status"] = "ok"
        return bytes(output)


def smoke(args, commands, report):
    staged_apk = Path(commands.environment["HOME"]) / "target.apk"

    def adb(step, *arguments, **options):
        target = ["-P", str(args.adb_port), "-s", args.serial]
        return commands.run(
            step, [str(args.adb), *target, *arguments],
            record=["adb", *target, *("<apk>" if arg == str(staged_apk) else arg for arg in arguments)],
            **options,
        )

    apk_size = args.apk.stat().st_size
    if not 0 < apk_size <= MAX_APK_BYTES:
        raise SmokeError("apk_size_out_of_range")
    digest = hashlib.sha256()
    copied = 0
    with args.apk.open("rb") as source, staged_apk.open("xb") as destination:
        while chunk := source.read(1024 * 1024):
            copied += len(chunk)
            if copied > MAX_APK_BYTES:
                raise SmokeError("apk_size_out_of_range")
            destination.write(chunk)
            digest.update(chunk)
    if copied != apk_size:
        raise SmokeError("apk_size_changed")
    report["app"]["sha256"] = digest.hexdigest()

    badging = commands.run(
        "inspect_apk", [str(args.aapt), "dump", "badging", str(staged_apk)],
        record=["aapt", "dump", "badging", "<apk>"],
    ).decode(errors="replace")
    package = re.search(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^'\r\n]*)'", badging, re.M)
    launchable = re.search(r"^launchable-activity: name='([^']+)'", badging, re.M)
    if not package or package[1] != args.package or not launchable or launchable[1] != args.activity:
        raise SmokeError("apk_identity_mismatch")
    version = package[3] if re.fullmatch(r"[a-zA-Z0-9._+ -]{1,60}", package[3]) else "[redacted]"
    report["app"].update(version_code=int(package[2]), version_name=version)

    if adb("device_state", "get-state").strip() != b"device":
        raise SmokeError("device_not_ready")
    if adb("boot_state", "shell", "getprop", "sys.boot_completed").strip() != b"1":
        raise SmokeError("boot_incomplete")
    if adb("emulator_check", "shell", "getprop", "ro.kernel.qemu").strip() != b"1":
        raise SmokeError("target_is_not_an_emulator")
    properties = {
        "model": "ro.product.model",
        "android_release": "ro.build.version.release",
        "api_level": "ro.build.version.sdk",
        "abi": "ro.product.cpu.abi",
    }
    for key, prop in properties.items():
        value = adb("device_property", "shell", "getprop", prop).decode(errors="replace").strip()
        if not re.fullmatch(r"[a-zA-Z0-9._+ -]{1,80}", value):
            raise SmokeError(f"invalid_device_{key}")
        report["device"][key] = value

    existing = adb("existing_app", "shell", "cmd", "package", "list", "packages", args.package)
    if f"package:{args.package}".encode() in existing.splitlines():
        raise SmokeError("app_already_installed")
    installed = adb("install", "install", "--no-streaming", str(staged_apk), timeout=60)
    if b"Success" not in installed.splitlines():
        raise SmokeError("install_not_confirmed")
    if b"package:" not in adb("installed_path", "shell", "pm", "path", args.package):
        raise SmokeError("package_not_found_after_install")
    report["install"] = "passed"

    timestamp = adb("launch_timestamp", "shell", "date", "+%s.%N").strip()
    match = re.fullmatch(rb"(\d{10})\.(\d{9})", timestamp)
    if not match:
        raise SmokeError("invalid_device_clock")
    since_ns = int(match[1]) * 1_000_000_000 + int(match[2])
    component = f"{args.package}/{args.activity}"
    screenshot = None
    try:
        launched = adb("launch", "shell", "am", "start", "-W", "-S", "-n", component, timeout=30)
        if b"Status: ok" not in launched.splitlines():
            raise SmokeError("launch_not_confirmed")
        for attempt in range(5):
            if attempt:
                time.sleep(0.5)
            state = adb("foreground", "shell", "dumpsys", "activity", "activities", timeout=5)
            if foreground_activity(state.decode(errors="replace"), component):
                break
        else:
            raise SmokeError("activity_not_in_foreground")
        time.sleep(1)
        screenshot = adb("capture", "exec-out", "screencap", "-p", limit=MAX_PNG_BYTES)
        dimensions = png_size(screenshot)
        state = adb("foreground_after_capture", "shell", "dumpsys", "activity", "activities", timeout=5)
        if not foreground_activity(state.decode(errors="replace"), component):
            raise SmokeError("activity_left_foreground")
        report["launch"] = "passed"
    finally:
        try:
            log = adb(
                "crash_events", "logcat", "-b", "events", "-d", "-v", "epoch",
                "-t", "1024", "am_crash:I", "am_anr:I", "*:S",
            )
            report["crash_events"] = {
                "status": "collected",
                "events": crash_events(log.decode(errors="replace"), since_ns, args.package),
            }
        except SmokeError:
            report["crash_events"] = {"status": "unavailable", "events": []}

    if report["crash_events"]["events"]:
        raise SmokeError("activity_manager_reported_crash_or_anr")
    (args.evidence / "screen.png").write_bytes(screenshot)
    report["screenshot"] = {
        "path": "screen.png", "size_px": dimensions, "sha256": hashlib.sha256(screenshot).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", type=Path, required=True)
    parser.add_argument("--aapt", type=Path, required=True)
    parser.add_argument("--adb-port", type=int, required=True, help="dedicated loopback ADB server port")
    parser.add_argument("--serial", required=True, help="local emulator serial, such as emulator-5554")
    parser.add_argument("--apk", type=Path, required=True, help="authorized, single installable APK")
    parser.add_argument("--package", required=True)
    parser.add_argument("--activity", required=True, help="fully qualified launcher activity")
    parser.add_argument("--evidence", type=Path, required=True, help="new private directory")
    args = parser.parse_args()
    if not re.fullmatch(r"emulator-\d{4,5}", args.serial) or not 1024 <= args.adb_port <= 65535:
        parser.error("provide a local emulator serial and an unprivileged ADB server port")
    if not re.fullmatch(PACKAGE, args.package) or not re.fullmatch(PACKAGE, args.activity.replace("$", "_")):
        parser.error("provide valid package and fully qualified activity names")
    for name in ("adb", "aapt", "apk"):
        path = getattr(args, name).resolve()
        if not path.is_file():
            parser.error(f"--{name} must point to a file")
        setattr(args, name, path)
    args.evidence = args.evidence.absolute()
    os.umask(0o077)
    try:
        args.evidence.mkdir(mode=0o700)
    except OSError:
        parser.error("--evidence must be a new directory under an existing writable directory")

    report = {
        "schema": 1,
        "status": "failed",
        "app": {"package": args.package, "activity": args.activity},
        "device": {"type": "android_emulator", "serial": args.serial},
        "commands": [],
        "install": "pending",
        "launch": "pending",
        "crash_events": {"status": "not_attempted", "events": []},
    }
    try:
        with tempfile.TemporaryDirectory(prefix="mq-android-") as home:
            smoke(args, Commands(home, report), report)
        report["status"] = "passed"
    except SmokeError as error:
        report["failure"] = str(error)
    except OSError:
        report["failure"] = "local_io_error"
    (args.evidence / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
