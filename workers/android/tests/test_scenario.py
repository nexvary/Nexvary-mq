import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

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
        args = SimpleNamespace(package=PACKAGE, activity=PACKAGE + ".MainActivity")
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
