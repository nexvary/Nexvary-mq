"""Run a bounded Android launch smoke test against one disposable AVD."""

import argparse
import hashlib
import json
import os
import re
import selectors
import signal
import socket
import stat
import struct
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

PACKAGE = r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+"
ACTIVITY = r"\.?[a-zA-Z_][a-zA-Z0-9_$]*(?:\.[a-zA-Z_][a-zA-Z0-9_$]*)*"
ADB_HOST = "127.0.0.1"
ADB_SERVER_VERSION_REPLY = b"OKAY00040029"  # ADB protocol 41
INSTALL_TIMEOUT_S = 60
MAX_INSTALL_TIMEOUT_S = 150
UNINSTALL_TIMEOUT_S = 8
MAX_UNINSTALL_TIMEOUT_S = 60
HIERARCHY_TIMEOUT_S = 15
MAX_HIERARCHY_TIMEOUT_S = 35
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


def foreground_activity(output, component, *, package_only=False):
    for label in ("topResumedActivity", "mResumedActivity", "ResumedActivity"):
        records = re.findall(
            rf"^[ \t]*{label}[ \t]*[:=][ \t]*(.*)$", output, re.MULTILINE
        )
        if records:
            # Require a single active display and the exact component.
            if len(records) != 1:
                return False
            match = re.search(rf"\bu0\s+({PACKAGE}/{ACTIVITY})(?=[\s}}])", records[0])
            if match and package_only:
                return match[1].split("/", 1)[0] == component.split("/", 1)[0]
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
    def __init__(self, home, report, control=None):
        self.environment = {
            "HOME": str(home),
            "ANDROID_USER_HOME": str(home),
            "PATH": os.defpath,
            "LANG": "C",
            "ADB_MDNS_AUTO_CONNECT": "0",
        }
        self.report = report
        self.control = control

    def run(self, name, argv, *, timeout=15, limit=2 * 1024 * 1024, record=None):
        result = {"step": name, "argv": record if record is not None else argv, "status": "failed"}
        self.report["commands"].append(result)
        started = time.monotonic()
        deadline = started + timeout
        result["timeout_s"] = timeout
        output = bytearray()
        try:
            if self.control:
                self.control()
            with subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=self.environment, cwd=self.environment["HOME"],
                start_new_session=True,
            ) as process, selectors.DefaultSelector() as selector:
                try:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while True:
                        if self.control:
                            self.control()
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(argv, timeout)
                        if not selector.select(min(remaining, 0.1) if self.control else remaining):
                            continue
                        chunk = os.read(process.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        output.extend(chunk)
                        if len(output) > limit:
                            raise SmokeError(f"{name}_output_limit")
                    if self.control:
                        while process.poll() is None:
                            self.control()
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                raise subprocess.TimeoutExpired(argv, timeout)
                            time.sleep(min(remaining, 0.05))
                    result["exit_code"] = process.wait(timeout=max(0, deadline - time.monotonic()))
                except BaseException:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
            if result["exit_code"] != 0:
                raise SmokeError(f"{name}_command_failed")
        except subprocess.TimeoutExpired as error:
            raise SmokeError(f"{name}_timeout") from error
        except OSError as error:
            raise SmokeError(f"{name}_unavailable") from error
        finally:
            result["duration_ms"] = round((time.monotonic() - started) * 1000)
        result["status"] = "ok"
        return bytes(output)


def check_adb_server(port):
    # Read-only ADB host probe. An SDK client may replace an incompatible daemon.
    deadline = time.monotonic() + 2
    response = bytearray()
    try:
        with socket.create_connection((ADB_HOST, port), timeout=2) as server:
            server.sendall(b"000chost:version")
            while len(response) < len(ADB_SERVER_VERSION_REPLY):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                server.settimeout(remaining)
                chunk = server.recv(len(ADB_SERVER_VERSION_REPLY) - len(response))
                if not chunk:
                    break
                response.extend(chunk)
    except OSError as error:
        raise SmokeError("adb_server_unavailable") from error
    if response != ADB_SERVER_VERSION_REPLY:
        raise SmokeError("adb_server_incompatible")


def stage_apk(source_path, staged_path):
    digest = hashlib.sha256()
    copied = 0
    try:
        fd = os.open(source_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        raise SmokeError("apk_open_failed") from error
    with os.fdopen(fd, "rb") as source:
        before = os.fstat(source.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise SmokeError("apk_is_not_regular")
        if not 0 < before.st_size <= MAX_APK_BYTES:
            raise SmokeError("apk_size_out_of_range")
        with staged_path.open("xb") as destination:
            while chunk := source.read(1024 * 1024):
                copied += len(chunk)
                if copied > MAX_APK_BYTES:
                    raise SmokeError("apk_size_out_of_range")
                destination.write(chunk)
                digest.update(chunk)
        after = os.fstat(source.fileno())
    if copied != before.st_size or (before.st_mtime_ns, before.st_ctime_ns) != (
        after.st_mtime_ns, after.st_ctime_ns,
    ):
        raise SmokeError("apk_changed_during_staging")
    return digest.hexdigest()


def prepare_device(args, commands, report):
    staged_apk = Path(commands.environment["HOME"]) / "target.apk"
    endpoint = ["-H", ADB_HOST, "-P", str(args.adb_port)]

    def adb_host(step, *arguments):
        return commands.run(
            step, [str(args.adb), *endpoint, *arguments],
            record=["adb", *endpoint, *arguments], timeout=5,
        )

    version = commands.run(
        "adb_client_version", [str(args.adb), "version"], record=["adb", "version"], timeout=5,
    )
    if not version.startswith(b"Android Debug Bridge version 1.0.41\n"):
        raise SmokeError("adb_client_incompatible")
    check_adb_server(args.adb_port)
    report["device"]["adb_server_protocol"] = 41
    listing = adb_host("device_inventory", "devices", "-l").decode(errors="replace")
    rows = listing.strip().splitlines()
    if len(rows) != 2 or rows[0] != "List of devices attached":
        raise SmokeError("adb_server_requires_one_device")
    fields = rows[1].split()
    if fields[:2] != [args.serial, "device"]:
        raise SmokeError("adb_device_not_assigned")
    transport_ids = [field.removeprefix("transport_id:") for field in fields[2:]
                     if field.startswith("transport_id:")]
    if len(transport_ids) != 1 or not re.fullmatch(r"[1-9][0-9]{0,18}", transport_ids[0]):
        raise SmokeError("adb_transport_id_unavailable")
    target = [*endpoint, "-t", transport_ids[0]]
    report["device"]["transport_id"] = int(transport_ids[0])

    def adb(step, *arguments, record_arguments=None, **options):
        recorded = arguments if record_arguments is None else record_arguments
        return commands.run(
            step, [str(args.adb), *target, *arguments],
            record=["adb", *target, *("<apk>" if arg == str(staged_apk) else arg for arg in recorded)],
            **options,
        )

    if adb("target_serial", "get-serialno").strip() != args.serial.encode():
        raise SmokeError("adb_device_not_assigned")
    if adb("boot_state", "shell", "getprop", "sys.boot_completed").strip() != b"1":
        raise SmokeError("boot_incomplete")
    if adb("emulator_check", "shell", "getprop", "ro.kernel.qemu").strip() != b"1":
        raise SmokeError("target_is_not_an_emulator")
    avd = adb("avd_identity", "shell", "getprop", "ro.boot.qemu.avd_name").strip()
    if not avd:
        avd = adb("avd_kernel_identity", "shell", "getprop", "ro.kernel.qemu.avd_name").strip()
    if avd != args.avd_name.encode():
        raise SmokeError("avd_not_assigned")
    if adb("active_user", "shell", "am", "get-current-user").strip() != b"0":
        raise SmokeError("android_owner_user_required")
    if adb_host("forward_inventory", "forward", "--list").strip():
        raise SmokeError("adb_forward_present")
    if adb("reverse_inventory", "reverse", "--list").strip():
        raise SmokeError("adb_reverse_present")

    return adb, staged_apk


def inspect_apk(args, commands, report, staged_apk):
    digest = stage_apk(args.apk, staged_apk)
    if digest != args.apk_sha256:
        raise SmokeError("apk_digest_mismatch")
    report["app"]["sha256"] = digest

    report["app"].update(apk_metadata(args, commands, staged_apk))


def apk_metadata(args, commands, staged_apk):
    badging = commands.run(
        "inspect_apk", [str(args.aapt), "dump", "badging", str(staged_apk)],
        record=["aapt", "dump", "badging", "<apk>"],
    ).decode(errors="replace")
    package = re.search(r"^package: name='([^']+)' versionCode='([0-9]{1,10})' versionName='([^'\r\n]*)'", badging, re.M)
    launchable = re.search(r"^launchable-activity: name='([^']+)'", badging, re.M)
    if not package or package[1] != args.package or not launchable or launchable[1] != args.activity:
        raise SmokeError("apk_identity_mismatch")
    version = package[3] if re.fullmatch(r"[a-zA-Z0-9._+ -]{1,60}", package[3]) else "[redacted]"
    return {"version_code": int(package[2]), "version_name": version}



def device_properties(adb, report):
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



def is_installed(adb, package, *, step, timeout=15):
    output = adb(step, "shell", "cmd", "package", "list", "packages", "--user", "0", package, timeout=timeout)
    return f"package:{package}".encode() in output.splitlines()


def install_apk(args, adb, staged_apk, report, *, on_attempt=None):
    if is_installed(adb, args.package, step="existing_app"):
        raise SmokeError("app_already_installed")
    if on_attempt:
        on_attempt()
    installed = adb(
        "install", "install", "--no-streaming", "--user", "0", str(staged_apk),
        timeout=args.install_timeout_s,
    )
    if b"Success" not in installed.splitlines():
        raise SmokeError("install_not_confirmed")
    if b"package:" not in adb("installed_path", "shell", "pm", "path", "--user", "0", args.package):
        raise SmokeError("package_not_found_after_install")
    report["install"] = "passed"



def device_timestamp(adb):
    timestamp = adb("launch_timestamp", "shell", "date", "+%s.%N").strip()
    match = re.fullmatch(rb"(\d{10})\.(\d{9})", timestamp)
    if not match:
        raise SmokeError("invalid_device_clock")
    return int(match[1]) * 1_000_000_000 + int(match[2])


def collect_crashes(adb, since_ns, package):
    log = adb(
        "crash_events", "logcat", "-b", "events", "-d", "-v", "epoch",
        "-t", "1024", "am_crash:I", "am_anr:I", "*:S",
    )
    return crash_events(log.decode(errors="replace"), since_ns, package)


def smoke(args, commands, report):
    adb, staged_apk = prepare_device(args, commands, report)
    inspect_apk(args, commands, report, staged_apk)
    device_properties(adb, report)
    install_apk(args, adb, staged_apk, report)
    since_ns = device_timestamp(adb)
    component = f"{args.package}/{args.activity}"
    screenshot = None
    try:
        launched = adb("launch", "shell", "am", "start", "--user", "0", "-W", "-S", "-n", component, timeout=30)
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
            report["crash_events"] = {
                "status": "collected",
                "events": collect_crashes(adb, since_ns, args.package),
            }
        except SmokeError:
            report["crash_events"] = {"status": "unavailable", "events": []}

    if report["crash_events"]["events"]:
        raise SmokeError("activity_manager_reported_crash_or_anr")
    with (args.evidence / "screen.png").open("xb") as image:
        image.write(screenshot)
    report["screenshot"] = {
        "path": "screen.png", "size_px": dimensions, "sha256": hashlib.sha256(screenshot).hexdigest(),
    }


def add_worker_arguments(parser, *, require_apk=True, scenario_cleanup=False):
    parser.add_argument("--adb", type=Path, required=True)
    parser.add_argument("--aapt", type=Path, required=True)
    parser.add_argument("--adb-port", type=int, required=True, help="dedicated loopback ADB server port")
    parser.add_argument("--serial", required=True, help="local emulator serial, such as emulator-5554")
    parser.add_argument("--avd-name", required=True, help="name of the provisioned AVD")
    parser.add_argument("--apk", type=Path, required=require_apk, help="authorized, single installable APK")
    parser.add_argument("--apk-sha256", required=require_apk, type=str.lower, help="approved APK digest")
    parser.add_argument("--package", required=require_apk)
    parser.add_argument("--activity", required=require_apk, help="fully qualified launcher activity")
    parser.add_argument("--evidence", type=Path, required=True, help="new private directory")
    parser.add_argument(
        "--install-timeout-s", type=int, default=INSTALL_TIMEOUT_S,
        help=f"host-owned ADB install deadline ({INSTALL_TIMEOUT_S}–{MAX_INSTALL_TIMEOUT_S} seconds)",
    )
    if scenario_cleanup:
        parser.add_argument(
            "--uninstall-timeout-s", type=int, default=UNINSTALL_TIMEOUT_S,
            help=f"host-owned ADB uninstall deadline ({UNINSTALL_TIMEOUT_S}–{MAX_UNINSTALL_TIMEOUT_S} seconds)",
        )
        parser.add_argument(
            "--hierarchy-timeout-s", type=int, default=HIERARCHY_TIMEOUT_S,
            help=f"host-owned UI hierarchy read deadline ({HIERARCHY_TIMEOUT_S}–{MAX_HIERARCHY_TIMEOUT_S} seconds)",
        )


def validate_worker_arguments(parser, args):
    if not INSTALL_TIMEOUT_S <= args.install_timeout_s <= MAX_INSTALL_TIMEOUT_S:
        parser.error(f"install deadline must be between {INSTALL_TIMEOUT_S} and {MAX_INSTALL_TIMEOUT_S} seconds")
    if not UNINSTALL_TIMEOUT_S <= getattr(args, "uninstall_timeout_s", UNINSTALL_TIMEOUT_S) <= MAX_UNINSTALL_TIMEOUT_S:
        parser.error(f"uninstall deadline must be between {UNINSTALL_TIMEOUT_S} and {MAX_UNINSTALL_TIMEOUT_S} seconds")
    if not HIERARCHY_TIMEOUT_S <= getattr(args, "hierarchy_timeout_s", HIERARCHY_TIMEOUT_S) <= MAX_HIERARCHY_TIMEOUT_S:
        parser.error(f"hierarchy deadline must be between {HIERARCHY_TIMEOUT_S} and {MAX_HIERARCHY_TIMEOUT_S} seconds")
    if not re.fullmatch(r"emulator-[0-9]{4,5}", args.serial):
        parser.error("provide a local emulator serial")
    if not 1024 <= args.adb_port <= 65535 or args.adb_port == 5037:
        parser.error("provide a dedicated unprivileged ADB server port other than 5037")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", args.avd_name):
        parser.error("provide a valid AVD name")
    if not re.fullmatch(r"[0-9a-f]{64}", args.apk_sha256):
        parser.error("provide a SHA-256 digest for the authorized APK")
    if not re.fullmatch(PACKAGE, args.package) or not re.fullmatch(PACKAGE, args.activity.replace("$", "_")):
        parser.error("provide valid package and fully qualified activity names")
    for name in ("adb", "aapt"):
        path = getattr(args, name).resolve()
        if not path.is_file():
            parser.error(f"--{name} must point to a file")
        setattr(args, name, path)
    args.apk = args.apk.absolute()
    args.evidence = args.evidence.absolute()


def create_evidence_directory(parser, args):
    os.umask(0o077)
    try:
        parent = args.evidence.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
            parser.error("--evidence requires an operator-owned parent without group or other write access")
        args.evidence.mkdir(mode=0o700)
    except OSError:
        parser.error("--evidence must be a new directory under an existing writable directory")



def worker_report(args):
    return {
        "schema": 1,
        "status": "failed",
        "app": {"package": args.package, "activity": args.activity},
        "device": {"type": "android_emulator", "serial": args.serial, "avd_name": args.avd_name},
        "commands": [],
        "install": "pending",
        "launch": "pending",
        "crash_events": {"status": "not_attempted", "events": []},
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_worker_arguments(parser)
    args = parser.parse_args()
    validate_worker_arguments(parser, args)
    create_evidence_directory(parser, args)
    report = worker_report(args)
    try:
        with tempfile.TemporaryDirectory(prefix="mq-android-", dir="/tmp") as home:
            smoke(args, Commands(home, report), report)
        report["status"] = "passed"
    except SmokeError as error:
        report["failure"] = str(error)
    except OSError:
        report["failure"] = "local_io_error"
    with (args.evidence / "report.json").open("x", encoding="utf-8") as result:
        json.dump(report, result, indent=2)
        result.write("\n")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
