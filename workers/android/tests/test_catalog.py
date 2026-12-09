import hashlib
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch

from workers.android import smoke
from workers.android.catalog import import_release, load_release

FIXTURE = Path(__file__).resolve().parents[1] / "fixture" / "scenarios" / "review.json"


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.catalog = self.root / "catalog"
        self.catalog.mkdir(mode=0o700)
        self.apk = self.root / "sample.apk"
        self.apk.write_bytes(b"controlled fixture bytes")
        self.digest = hashlib.sha256(self.apk.read_bytes()).hexdigest()
        self.scenario = self.root / "input.json"
        self.scenario.write_bytes(FIXTURE.read_bytes())
        self.tool = self.root / "aapt"
        self.tool.write_text(
            "#!/bin/sh\n"
            "printf \"package: name='inc.nexvary.mq.smoke' versionCode='2' versionName='fixture'\\n"
            "launchable-activity: name='inc.nexvary.mq.smoke.MainActivity'\\n\"\n"
        )
        self.tool.chmod(0o700)
        self.args = [
            "--root", str(self.catalog), "--project", "fixture", "--session", "qa", "--release", "v1",
            "--apk", str(self.apk), "--apk-sha256", self.digest, "--aapt", str(self.tool),
            "--package", "inc.nexvary.mq.smoke", "--activity", "inc.nexvary.mq.smoke.MainActivity",
            "--scenario", str(self.scenario),
        ]

    def call(self, *extra):
        return subprocess.run(
            [sys.executable, "-m", "workers.android.catalog", *self.args, *extra],
            capture_output=True, text=True, timeout=10,
        )

    def assert_rejected(self):
        result = self.call()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(list(self.catalog.iterdir()), [])

    def test_cli_publishes_private_release_and_never_replaces_it(self):
        result = self.call()
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.catalog / "v1"
        release = load_release(path, "fixture", "qa")
        self.assertEqual(release.apk.read_bytes(), self.apk.read_bytes())
        self.assertEqual(release.apk.stat().st_mode & 0o777, 0o400)
        self.assertEqual(release.scenarios["review"][1], FIXTURE.read_bytes())
        self.assertEqual(self.call().returncode, 1)
        with self.assertRaisesRegex(ValueError, "invalid_catalog_manifest"):
            load_release(path, "other", "qa")

    def test_rejects_changed_apk_before_calling_aapt(self):
        self.apk.write_bytes(b"different bytes")
        self.tool.unlink()
        # Using a valid executable whose output would fail metadata parsing
        # also verifies the public CLI leaves no partial release.
        self.tool.write_text("#!/bin/sh\nexit 1\n")
        self.tool.chmod(0o700)
        args = Namespace(
            project="fixture", session="qa", release="v1", apk=self.apk, apk_sha256=self.digest,
            aapt=self.tool, package="inc.nexvary.mq.smoke", activity="inc.nexvary.mq.smoke.MainActivity",
            scenario=[self.scenario],
        )
        with patch("workers.android.catalog.smoke.apk_metadata") as inspect:
            with self.assertRaisesRegex(ValueError, "apk_digest_mismatch"):
                import_release(self.catalog, args)
            inspect.assert_not_called()
        self.assert_rejected()

    def test_rejects_oversize_and_symlinked_apk(self):
        with self.apk.open("wb") as file:
            file.truncate(smoke.MAX_APK_BYTES + 1)
        self.assert_rejected()
        self.apk.unlink()
        self.apk.symlink_to(self.scenario)
        self.assert_rejected()

    def test_rejects_oversize_duplicate_or_mismatched_scenarios(self):
        self.scenario.write_bytes(b" " * 65537)
        self.assert_rejected()
        self.scenario.write_bytes(FIXTURE.read_bytes())
        self.assertEqual(self.call("--scenario", str(self.scenario)).returncode, 1)
        self.assertEqual(list(self.catalog.iterdir()), [])
        data = json.loads(self.scenario.read_bytes())
        data["application"]["version_code"] = 3
        self.scenario.write_text(json.dumps(data))
        self.assert_rejected()

    def test_worker_rejects_changed_scenario_and_cross_scope_manifest(self):
        result = self.call()
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.catalog / "v1"
        with self.assertRaisesRegex(ValueError, "invalid_catalog_manifest"):
            load_release(path, "fixture", "other")
        scenario = path / "scenarios" / "review.json"
        scenario.chmod(0o600)
        scenario.write_bytes(scenario.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "scenario_catalog_mismatch"):
            load_release(path, "fixture", "qa")

    def test_rejects_catalog_root_writable_by_other_users(self):
        self.catalog.chmod(0o770)
        self.assert_rejected()

    def test_service_lists_imported_release_only_for_its_bound_scope(self):
        result = self.call()
        self.assertEqual(result.returncode, 0, result.stderr)
        address = self.root / "worker.sock"
        command = [
            sys.executable, "-m", "workers.android.service",
            "--adb", "/bin/false", "--aapt", str(self.tool), "--adb-port", "25071",
            "--serial", "emulator-5554", "--avd-name", "fixture",
            "--evidence", str(self.root / "runs"), "--socket", str(address),
            "--project", "fixture", "--session", "qa", "--catalog-release", str(self.catalog / "v1"),
        ]
        with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                deadline = monotonic() + 5
                while not address.exists() and process.poll() is None and monotonic() < deadline:
                    sleep(0.01)
                self.assertTrue(address.exists())
                for project, status in (("fixture", 200), ("other", 403)):
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                        connection.settimeout(2)
                        connection.connect(str(address))
                        payload = {"action": "overview", "scope": [project, "qa"]}
                        connection.sendall(json.dumps(payload).encode() + b"\n")
                        with connection.makefile("rb") as stream:
                            response = json.loads(stream.readline())
                    self.assertEqual(response["status"], status)
                    if status == 200:
                        self.assertEqual(response["result"]["scenarios"], ["review"])
                        self.assertEqual(response["result"]["application"]["version_code"], 2)
            finally:
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=5)
