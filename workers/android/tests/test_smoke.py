import contextlib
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
        with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", {"MQ_SECRET": "private"}):
            runner = smoke.Commands(home, {"commands": []})
            self.assertEqual(runner.run("inspect", [
                sys.executable, "-c", "import os; print(os.getenv('MQ_SECRET', 'absent'))",
            ]), b"absent\n")
            with self.assertRaisesRegex(smoke.SmokeError, "inspect_output_limit"):
                runner.run("inspect", [sys.executable, "-c", "print('x' * 100)"], limit=20)
            with self.assertRaisesRegex(smoke.SmokeError, "inspect_timeout"):
                runner.run("inspect", [sys.executable, "-c", "import time; time.sleep(2)"], timeout=0.05)


class WorkerTests(unittest.TestCase):
    def run_worker(self, responses):
        defaults = {
            "inspect_apk": (
                f"package: name='{PACKAGE}' versionCode='1' versionName='1.0.0'\n"
                f"launchable-activity: name='{ACTIVITY}'\n"
            ).encode(),
            "device_state": b"device\n",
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
            apk.write_bytes(b"fixture")
            evidence = folder / "evidence"
            args = [
                "smoke", "--adb", sys.executable, "--aapt", sys.executable,
                "--adb-port", "5038", "--serial", "emulator-5554", "--apk", str(apk),
                "--package", PACKAGE, "--activity", ACTIVITY, "--evidence", str(evidence),
            ]
            with patch.object(sys, "argv", args), patch.object(smoke.Commands, "run", invoke):
                with patch.object(smoke.time, "sleep"):
                    result = smoke.main()
            report = json.loads((evidence / "report.json").read_text())
            captured = (evidence / "screen.png").is_file()
        for step, argv in calls:
            if step != "inspect_apk":
                self.assertEqual(argv[1:5], ["-P", "5038", "-s", "emulator-5554"])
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

    def test_cli_rejects_physical_device(self):
        with patch.object(sys, "argv", [
            "smoke", "--adb", "adb", "--aapt", "aapt", "--adb-port", "5038",
            "--serial", "physical-device", "--apk", "app.apk", "--package", PACKAGE,
            "--activity", ACTIVITY, "--evidence", "artifacts",
        ]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "2"):
                smoke.main()
