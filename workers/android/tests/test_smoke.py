import contextlib
import hashlib
import os
import socket
import threading
import time
import io
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from workers.android import smoke


PACKAGE = "inc.nexvary.mq.smoke"
ACTIVITY = PACKAGE + ".MainActivity"
COMPONENT = f"{PACKAGE}/{ACTIVITY}"
APK_BYTES = b"fixture"
APK_DIGEST = hashlib.sha256(APK_BYTES).hexdigest()
FOREGROUND = f"  topResumedActivity=ActivityRecord{{a0 u0 {PACKAGE}/.MainActivity t42}}"


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def screenshot():
    return (
        smoke.PNG_SIGNATURE
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes([0, 0, 0, 0])))
        + chunk(b"IEND", b"")
    )


class EvidenceTests(unittest.TestCase):
    def test_requires_expected_foreground_and_owner_user(self):
        self.assertTrue(smoke.foreground_activity(FOREGROUND, COMPONENT))
        self.assertTrue(smoke.foreground_activity(FOREGROUND.replace(
            "topResumedActivity=", "mResumedActivity:"
        ), COMPONENT))
        self.assertFalse(smoke.foreground_activity(FOREGROUND.replace("u0 ", "u10 "), COMPONENT))
        self.assertFalse(smoke.foreground_activity(FOREGROUND.replace("MainActivity", "Other"), COMPONENT))
        self.assertFalse(smoke.foreground_activity(FOREGROUND + "\n" + FOREGROUND, COMPONENT))

    def test_crash_events_are_time_and_app_scoped_without_messages(self):
        log = (
            f"1765000000.123 999 999 I am_crash: [0,12,{PACKAGE},0,secret]\n"
            f"1765000000.124 999 999 I am_crash: [0,12,{PACKAGE}.other,0,secret]\n"
            f"1765000000.124 999 999 I am_crash: [10,12,{PACKAGE},0,secret]\n"
            f"1765000000.124 999 999 I am_crash: [0,12,{PACKAGE},0,secret]\n"
            f"1765000000.125 999 999 I am_anr  : [0,13,{PACKAGE}:worker,0,secret]\n"
        )
        self.assertEqual(
            smoke.crash_events(log, 1765000000123500000, PACKAGE),
            [{"kind": "am_crash", "process": "app"}, {"kind": "am_anr", "process": "app_subprocess"}],
        )

    def test_png_requires_complete_crc_valid_image(self):
        image = screenshot()
        self.assertEqual(smoke.png_size(image), [1, 1])
        for invalid in (b"", image[:-1], image + b"extra", image[:-1] + b"\x00"):
            with self.subTest(image=invalid), self.assertRaises(smoke.SmokeError):
                smoke.png_size(invalid)

    def test_subprocess_drops_inherited_environment_and_bounds_output(self):
        inherited = {
            "MQ_SECRET": "private", "ADB_SERVER_SOCKET": "unassigned",
            "ANDROID_SERIAL": "unassigned", "TMPDIR": "/unassigned",
        }
        with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", inherited):
            runner = smoke.Commands(home, {"commands": []})
            self.assertEqual(runner.run("inspect", [
                sys.executable, "-c",
                "import os, sys; print(any(key in os.environ for key in sys.argv[1:]))",
                *inherited,
            ]), b"False\n")
            with self.assertRaisesRegex(smoke.SmokeError, "inspect_output_limit"):
                runner.run("inspect", [sys.executable, "-c", "print('x' * 100)"], limit=20)
            with self.assertRaisesRegex(smoke.SmokeError, "inspect_timeout"):
                runner.run("inspect", [sys.executable, "-c", "import time; time.sleep(2)"], timeout=0.05)


class WorkerTests(unittest.TestCase):
    def run_worker(self, responses, digest=APK_DIGEST):
        defaults = {
            "inspect_apk": (
                f"package: name='{PACKAGE}' versionCode='1' versionName='1.0.0'\n"
                f"launchable-activity: name='{ACTIVITY}'\n"
            ).encode(),
            "adb_client_version": b"Android Debug Bridge version 1.0.41\n",
            "device_inventory": b"List of devices attached\nemulator-5554 device transport_id:7\n",
            "target_serial": b"emulator-5554\n",
            "avd_identity": b"",
            "avd_kernel_identity": b"mq-smoke\n",
            "active_user": b"0\n",
            "forward_inventory": b"",
            "reverse_inventory": b"",
            "boot_state": b"1\n",
            "emulator_check": b"1\n",
            "device_property": b"sdk 28\n",
            "existing_app": b"",
            "install": b"Success\n",
            "installed_path": b"package:/data/app/base.apk\n",
            "launch_timestamp": b"1765000000.123456789\n",
            "launch": b"Status: ok\n",
            "foreground": FOREGROUND.encode(),
            "foreground_after_capture": FOREGROUND.encode(),
            "capture": screenshot(),
            "crash_events": b"",
        }
        defaults.update(responses)
        calls = []

        def invoke(_self, step, argv, **options):
            calls.append((step, argv))
            response = defaults[step]
            if isinstance(response, Exception):
                raise response
            return response

        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            apk = folder / "fixture.apk"
            apk.write_bytes(APK_BYTES)
            evidence = folder / "evidence"
            args = [
                "smoke", "--adb", sys.executable, "--aapt", sys.executable,
                "--adb-port", "5038", "--serial", "emulator-5554", "--avd-name", "mq-smoke",
                "--apk", str(apk), "--apk-sha256", digest,
                "--package", PACKAGE, "--activity", ACTIVITY, "--evidence", str(evidence),
            ]
            with (
                patch.object(sys, "argv", args),
                patch.object(smoke.Commands, "run", invoke),
                patch.object(smoke, "check_adb_server") as check_server,
                patch.object(smoke.time, "sleep"),
            ):
                result = smoke.main()
            check_server.assert_called_once_with(5038)
            self.assertEqual(evidence.stat().st_mode & 0o777, 0o700)
            self.assertEqual((evidence / "report.json").stat().st_mode & 0o777, 0o600)
            report = json.loads((evidence / "report.json").read_text())
            captured = (evidence / "screen.png").is_file()
        for step, argv in calls:
            if step not in {"inspect_apk", "adb_client_version"}:
                self.assertEqual(argv[1:5], ["-H", "127.0.0.1", "-P", "5038"])
                if step not in {"device_inventory", "forward_inventory"}:
                    self.assertEqual(argv[5:7], ["-t", "7"])
            if step in {"existing_app", "install", "installed_path", "launch"}:
                user = argv.index("--user")
                self.assertEqual(argv[user+1], "0")
        return result, report, captured, [step for step, _ in calls]

    def test_success_requires_install_launch_and_capture(self):
        code, report, captured, _ = self.run_worker({})
        self.assertEqual((code, report["status"], captured), (0, "passed", True))
        self.assertEqual(report["screenshot"]["size_px"], [1, 1])

    def test_crash_evidence_survives_launch_failure_without_screenshot(self):
        code, report, captured, _ = self.run_worker({
            "launch": b"Error: activity failed\n",
            "crash_events": f"1765000000.124 999 999 I am_crash: [0,12,{PACKAGE},0,secret]\n".encode(),
        })
        self.assertEqual((code, report["failure"], captured), (1, "launch_not_confirmed", False))
        self.assertEqual(report["crash_events"]["events"], [{"kind": "am_crash", "process": "app"}])
        self.assertNotIn("secret", json.dumps(report))

    def test_crash_after_capture_fails_and_withholds_image(self):
        code, report, captured, _ = self.run_worker({
            "crash_events": f"1765000000.124 999 999 I am_crash: [0,12,{PACKAGE},0,message]\n".encode(),
        })
        self.assertEqual((code, report["failure"], captured), (1, "activity_manager_reported_crash_or_anr", False))

    def test_existing_install_is_preserved(self):
        code, report, captured, steps = self.run_worker({
            "existing_app": f"package:{PACKAGE}\n".encode(),
        })
        self.assertEqual((code, report["failure"], captured), (1, "app_already_installed", False))
        self.assertNotIn("install", steps)

    def test_target_preconditions_stop_before_install(self):
        cases = [
            ("device_inventory", b"List of devices attached\n", "adb_server_requires_one_device"),
            ("device_inventory", b"List of devices attached\nemulator-5554 device transport_id:7\n"
             b"emulator-5556 device transport_id:8\n", "adb_server_requires_one_device"),
            ("device_inventory", b"List of devices attached\nemulator-5556 device transport_id:7\n",
             "adb_device_not_assigned"),
            ("device_inventory", b"List of devices attached\nemulator-5554 device\n",
             "adb_transport_id_unavailable"),
            ("target_serial", b"emulator-5556\n", "adb_device_not_assigned"),
            ("emulator_check", b"0\n", "target_is_not_an_emulator"),
            ("avd_identity", b"other-avd\n", "avd_not_assigned"),
            ("active_user", b"10\n", "android_owner_user_required"),
            ("forward_inventory", b"forward present\n", "adb_forward_present"),
            ("reverse_inventory", b"reverse present\n", "adb_reverse_present"),
        ]
        for step, output, expected in cases:
            with self.subTest(step=step, expected=expected):
                code, report, captured, steps = self.run_worker({step: output})
                self.assertEqual((code, report["failure"], captured), (1, expected, False))
                self.assertNotIn("install", steps)

    def test_wrong_apk_digest_stops_before_parser_and_install(self):
        code, report, captured, steps = self.run_worker({}, digest="0" * 64)
        self.assertEqual((code, report["failure"], captured), (1, "apk_digest_mismatch", False))
        self.assertNotIn("inspect_apk", steps)
        self.assertNotIn("install", steps)

    def test_cli_rejects_physical_device(self):
        with patch.object(sys, "argv", [
            "smoke", "--adb", "adb", "--aapt", "aapt", "--adb-port", "5038",
            "--serial", "physical-device", "--avd-name", "mq-smoke", "--apk", "app.apk",
            "--apk-sha256", APK_DIGEST, "--package", PACKAGE,
            "--activity", ACTIVITY, "--evidence", "artifacts",
        ]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "2"):
                smoke.main()


class IsolationTests(unittest.TestCase):
    def test_staging_rejects_symlink_and_fifo(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            source = root / "source.apk"
            source.write_bytes(APK_BYTES)
            link = root / "link.apk"
            link.symlink_to(source)
            fifo = root / "fifo.apk"
            os.mkfifo(fifo)
            for path, failure in ((link, "apk_open_failed"), (fifo, "apk_is_not_regular")):
                with self.subTest(path=path), self.assertRaisesRegex(smoke.SmokeError, failure):
                    smoke.stage_apk(path, root / "staged.apk")
            self.assertFalse((root / "staged.apk").exists())

    def test_adb_server_probe_accepts_only_matching_protocol(self):
        for response in (b"OKAY00040029", b"OKAY00040028"):
            with self.subTest(response=response), socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen()
                listener.settimeout(2)
                seen = []

                def reply():
                    with listener.accept()[0] as client, client.makefile("rb") as stream:
                        seen.append(stream.read(16))
                        client.sendall(response[:6])
                        client.sendall(response[6:])

                thread = threading.Thread(target=reply)
                thread.start()
                port = listener.getsockname()[1]
                try:
                    if response == b"OKAY00040029":
                        smoke.check_adb_server(port)
                    else:
                        with self.assertRaisesRegex(smoke.SmokeError, "adb_server_incompatible"):
                            smoke.check_adb_server(port)
                finally:
                    thread.join()
                self.assertEqual(seen, [b"000chost:version"])

    def test_timeout_stops_child_in_command_group(self):
        with tempfile.TemporaryDirectory() as home:
            started = str(Path(home) / "spawned")
            marker = str(Path(home) / "survived")
            child = "import pathlib, sys, time; time.sleep(0.8); pathlib.Path(sys.argv[1]).touch()"
            parent = (
                "import pathlib, subprocess, sys, time; "
                "subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]]); "
                "pathlib.Path(sys.argv[3]).touch(); time.sleep(4)"
            )
            runner = smoke.Commands(home, {"commands": []})
            with self.assertRaisesRegex(smoke.SmokeError, "inspect_timeout"):
                runner.run("inspect", [sys.executable, "-c", parent, child, marker, started], timeout=0.5)
            self.assertTrue(Path(started).is_file())
            time.sleep(0.45)
            self.assertFalse(Path(marker).exists())
