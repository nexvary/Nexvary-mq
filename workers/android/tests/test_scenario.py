import argparse
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from workers.android import run_scenario, scenario, smoke

FIXTURE = Path(__file__).resolve().parents[1] / "fixture" / "scenarios" / "review.json"
PACKAGE = "inc.nexvary.mq.smoke"


class ScenarioValidationTests(unittest.TestCase):
    def test_fixture_parses_with_stable_selector_and_exact_identity(self):
        spec, source = scenario.read_scenario(FIXTURE)
        self.assertEqual(spec.package, PACKAGE)
        self.assertEqual(spec.version_code, 2)
        self.assertEqual(spec.steps[1].selector, scenario.Selector("content-desc", "test-name"))
        self.assertEqual(source, FIXTURE.read_bytes())

    def test_rejects_extraneous_fields_unsafe_actions_and_shell_metacharacters(self):
        step = {"id": "test", "timeout_ms": 3000}
        for value in (
            {"action": "shell", "text": "id"},
            {"action": "input_text", "text": "a; id"},
            {"action": "input_text", "text": "a%sb"},
            {"action": "tap", "point": [-1, 5]},
            {"action": "tap", "point": [False, 5]},
            {"action": "tap", "point": [1, 5], "selector": {"text": "Settings"}},
            {"action": "home", "package": "other.package"},
        ):
            with self.subTest(value=value), self.assertRaises(scenario.ScenarioError):
                scenario.parse_step({**step, **value})

    def test_rejects_duplicate_json_fields_and_step_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scenario.json"
            path.write_text('{"schema":1,"schema":1}')
            with self.assertRaisesRegex(scenario.ScenarioError, "duplicate_field"):
                scenario.read_scenario(path)
            value = json.loads(FIXTURE.read_bytes())
            value["steps"].append(value["steps"][0])
            path.write_text(json.dumps(value))
            with self.assertRaisesRegex(scenario.ScenarioError, "duplicate_step_id"):
                scenario.read_scenario(path)


class AndroidObservationTests(unittest.TestCase):
    def test_hierarchy_filters_guest_system_nodes_and_keeps_only_app_matches(self):
        xml = (
            b'<hierarchy><node package="com.android.settings" text="Tap" />'
            b'<node package="inc.nexvary.mq.smoke" text="Tap" enabled="true" bounds="[2,4][18,20]" /></hierarchy>'
        )
        nodes = run_scenario.parse_hierarchy(xml, PACKAGE)
        self.assertEqual(len(run_scenario.matches(nodes, scenario.Selector("text", "Tap"))), 1)
        self.assertEqual(run_scenario.element_point(nodes[0], (20, 30)), (10, 12))
        with self.assertRaisesRegex(smoke.SmokeError, "point_out_of_bounds"):
            run_scenario.element_point(nodes[0], (17, 30))

    def test_hierarchy_retries_idle_failure_without_reading_stale_guest_file(self):
        args = SimpleNamespace(package=PACKAGE, activity=PACKAGE + ".MainActivity", hierarchy_timeout_s=35)
        control = Mock()
        runner = run_scenario.AndroidScenario(args, None, {}, control)
        runner.adb = Mock(side_effect=[
            b"ERROR: could not get idle state",
            f"UI hierchary dumped to: {runner.ui_file}\n".encode(),
            b'<hierarchy/>',
            b'',
        ])
        self.assertEqual(runner.hierarchy(), [])
        self.assertEqual(
            [call.args[0] for call in runner.adb.call_args_list],
            ["uiautomator_dump", "uiautomator_dump", "uiautomator_read", "uiautomator_remove"],
        )
        self.assertEqual([call.kwargs["timeout"] for call in runner.adb.call_args_list[:2]], [35, 35])

    def test_rejects_xml_entities_and_non_utf8_encodings(self):
        for xml in (b'<!DOCTYPE hierarchy [<!ENTITY other SYSTEM "file:///tmp/test">]><hierarchy/>',
                    '<hierarchy/>'.encode("utf-16")):
            with self.subTest(xml=xml), self.assertRaisesRegex(smoke.SmokeError, "invalid_ui_hierarchy"):
                run_scenario.parse_hierarchy(xml, PACKAGE)


class RunControlTests(unittest.TestCase):
    def test_deadline_interrupts_wait(self):
        control = run_scenario.RunControl(30)
        with self.assertRaisesRegex(run_scenario.Interrupted, "^timed_out$"):
            control.wait(1)

    def test_cancel_interrupts_running_subprocess(self):
        control = run_scenario.RunControl(5000)
        with tempfile.TemporaryDirectory() as home, self.assertRaisesRegex(
            run_scenario.Interrupted, "^cancelled$"
        ):
            report = {"commands": []}
            commands = smoke.Commands(home, report, control.check)
            timer = threading.Timer(0.1, control.cancel)
            timer.start()
            try:
                commands.run("test", ["/bin/sleep", "5"])
            finally:
                timer.cancel()
                timer.join()
        self.assertEqual(report["commands"][0]["status"], "failed")


class ScenarioTimingTests(unittest.TestCase):
    def test_operator_deadlines_reject_values_above_the_caps(self):
        parser = argparse.ArgumentParser()
        smoke.add_worker_arguments(parser, scenario_cleanup=True)
        options = [
            "--adb", "/bin/true", "--aapt", "/bin/true", "--adb-port", "5038",
            "--serial", "emulator-5554", "--avd-name", "mq-scenario",
            "--apk", "/tmp/staged.apk", "--apk-sha256", "0" * 64,
            "--package", PACKAGE, "--activity", PACKAGE + ".MainActivity", "--evidence", "/tmp/evidence",
        ]
        defaults = parser.parse_args(options)
        self.assertEqual((defaults.install_timeout_s, defaults.uninstall_timeout_s, defaults.hierarchy_timeout_s), (60, 8, 15))
        for flag, value in (("--install-timeout-s", "151"), ("--uninstall-timeout-s", "61"), ("--hierarchy-timeout-s", "36")):
            with self.subTest(flag=flag), patch.object(parser, "error", side_effect=ValueError) as error:
                with self.assertRaises(ValueError):
                    smoke.validate_worker_arguments(parser, parser.parse_args(options + [flag, value]))
                self.assertIn("deadline", error.call_args.args[0])

    def test_install_deadline_preserves_preflight_confirmation_and_path_lookup(self):
        args = SimpleNamespace(package=PACKAGE, install_timeout_s=150)
        adb = Mock(side_effect=[b"", b"Success\n", b"package:/data/app/base.apk\n"])
        report = {}
        attempted = Mock()
        smoke.install_apk(args, adb, Path("/tmp/staged.apk"), report, on_attempt=attempted)
        attempted.assert_called_once_with()
        self.assertEqual([call.args[0] for call in adb.call_args_list], [
            "existing_app", "install", "installed_path",
        ])
        self.assertEqual(adb.call_args_list[1].kwargs["timeout"], 150)
        self.assertIn("--no-streaming", adb.call_args_list[1].args)
        self.assertEqual(report["install"], "passed")

    def test_cleanup_uses_separate_deadline_and_verifies_package_absence(self):
        args = SimpleNamespace(package=PACKAGE, activity=PACKAGE + ".MainActivity", uninstall_timeout_s=60)
        for packages, outcome in ((b"", "passed"), ((f"package:{PACKAGE}\n").encode(), "failed")):
            with self.subTest(outcome=outcome):
                report = {}
                run = run_scenario.AndroidScenario(args, None, report, None)
                run.adb = Mock(side_effect=[b"", b"", b"Success\n", packages])
                commands = SimpleNamespace(control=Mock())
                run.cleanup(commands)
                self.assertIsNone(commands.control)
                self.assertEqual(run.adb.call_args_list[2].kwargs["timeout"], 60)
                self.assertEqual(run.adb.call_args_list[3].args[0], "cleanup_verify_absent")
                self.assertEqual(report["cleanup"]["status"], outcome)

    def test_ambiguous_uninstall_keeps_cleanup_failed(self):
        args = SimpleNamespace(package=PACKAGE, activity=PACKAGE + ".MainActivity", uninstall_timeout_s=60)
        report = {}
        run = run_scenario.AndroidScenario(args, None, report, None)
        run.adb = Mock(side_effect=[b"", b"", smoke.SmokeError("cleanup_uninstall_timeout")])
        run.cleanup(SimpleNamespace(control=None))
        self.assertEqual(report["cleanup"], {"status": "failed", "errors": ["cleanup_uninstall_timeout"]})
        self.assertEqual(run.adb.call_count, 3)

    def test_command_report_records_deadline_and_duration_on_timeout(self):
        with tempfile.TemporaryDirectory() as home:
            report = {"commands": []}
            runner = smoke.Commands(home, report)
            with self.assertRaisesRegex(smoke.SmokeError, "^installation_timeout$"):
                runner.run("installation", ["/bin/sleep", "5"], timeout=0.03, record=["install"])
            command, = report["commands"]
            self.assertEqual(command["argv"], ["install"])
            self.assertEqual(command["timeout_s"], 0.03)
            self.assertGreaterEqual(command["duration_ms"], 25)
            self.assertEqual(command["status"], "failed")
