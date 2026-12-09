"""Run one deterministic scenario on the worker's assigned disposable AVD."""

import argparse
import hashlib
import json
import re
import signal
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from . import smoke
from .scenario import ScenarioError, read_scenario

MAX_EVIDENCE_BYTES = 64 * 1024 * 1024
MAX_XML_BYTES = 1024 * 1024
BOUNDS = r"\[(-?\d{1,5}),(-?\d{1,5})\]\[(-?\d{1,5}),(-?\d{1,5})\]"
ASSERTIONS = {"assert_exists", "assert_text", "assert_transition", "assert_foreground"}


class Interrupted(smoke.SmokeError):
    pass


class AssertionFailed(smoke.SmokeError):
    pass


class RunControl:
    def __init__(self, timeout_ms):
        self.deadline = time.monotonic() + timeout_ms / 1000
        self.step_deadline = float("inf")
        self.cancelled = False

    def cancel(self, *_):
        self.cancelled = True

    def check(self):
        if self.cancelled:
            raise Interrupted("cancelled")
        now = time.monotonic()
        if now >= self.deadline or now >= self.step_deadline:
            raise Interrupted("timed_out")

    def wait(self, seconds):
        end = time.monotonic() + seconds
        while True:
            self.check()
            remaining = end - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.05, remaining))


def parse_hierarchy(data, package):
    # UI Automator emits UTF-8. Reject declarations before parsing guest XML.
    try:
        source = data.decode("utf-8")
        if "<!" in source or "\0" in source:
            raise ValueError
        root = ET.fromstring(source)
    except (ValueError, ET.ParseError) as error:
        raise smoke.SmokeError("invalid_ui_hierarchy") from error
    if root.tag != "hierarchy":
        raise smoke.SmokeError("invalid_ui_hierarchy")
    return [node.attrib for node in root.iter("node") if node.get("package") == package]


def matches(nodes, selector):
    return [node for node in nodes if node.get(selector.attribute) == selector.value]


def validate_point(point, size):
    x, y = point
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        raise smoke.SmokeError("point_out_of_bounds")
    return x, y


def element_point(node, size):
    match = re.fullmatch(BOUNDS, node.get("bounds", ""))
    if not match or node.get("enabled") != "true":
        raise smoke.SmokeError("element_not_interactable")
    left, top, right, bottom = map(int, match.groups())
    if not (0 <= left < right <= size[0] and 0 <= top < bottom <= size[1]):
        raise smoke.SmokeError("point_out_of_bounds")
    return (left + right) // 2, (top + bottom) // 2


class AndroidScenario:
    def __init__(self, args, scenario, report, control):
        self.args = args
        self.scenario = scenario
        self.report = report
        self.control = control
        self.component = f"{args.package}/{args.activity}"
        self.ui_file = f"/data/local/tmp/mq-{uuid.uuid4().hex}.xml"
        self.evidence_bytes = 0
        self.install_attempted = False
        self.transition_from = None

    def mark_install_attempted(self):
        self.install_attempted = True

    def foreground(self, *, launcher=False):
        state = self.adb("foreground", "shell", "dumpsys", "activity", "activities", timeout=5)
        text = state.decode(errors="replace")
        if launcher:
            return smoke.foreground_activity(text, self.component)
        return smoke.foreground_activity(text, self.component, package_only=True)

    def launch(self):
        result = self.adb("launch", "shell", "am", "start", "--user", "0", "-W", "-n", self.component, timeout=30)
        if b"Status: ok" not in result.splitlines():
            raise smoke.SmokeError("launch_not_confirmed")
        for _ in range(5):
            if self.foreground(launcher=True):
                return
            self.control.wait(0.5)
        raise smoke.SmokeError("activity_not_in_foreground")

    def hierarchy(self):
        # Some Android releases print idle/root acquisition errors with exit 0.
        for attempt in range(6):
            output = self.adb(
                "uiautomator_dump", "shell", "uiautomator", "dump", self.ui_file,
                timeout=self.args.hierarchy_timeout_s,
            )
            marker = b"dumped to: " + self.ui_file.encode()
            if output.rstrip().endswith(marker):
                data = self.adb("uiautomator_read", "exec-out", "cat", self.ui_file, limit=MAX_XML_BYTES)
                self.adb("uiautomator_remove", "shell", "rm", "-f", self.ui_file, timeout=3)
                return parse_hierarchy(data, self.args.package)
            if attempt < 5:
                self.control.wait(0.75)
        raise smoke.SmokeError("ui_hierarchy_unavailable")

    def screenshot(self):
        data = self.adb("capture", "exec-out", "screencap", "-p", limit=smoke.MAX_PNG_BYTES)
        return data, smoke.png_size(data)

    def save_evidence(self, number, step_report):
        if not self.foreground():
            step_report["evidence_status"] = "app_not_foreground"
            return
        data, size = self.screenshot()
        if not self.foreground():
            step_report["evidence_status"] = "app_not_foreground"
            return
        self.evidence_bytes += len(data)
        if self.evidence_bytes > MAX_EVIDENCE_BYTES:
            raise smoke.SmokeError("evidence_size_limit")
        name = f"step-{number:02d}.png"
        with (self.args.evidence / name).open("xb") as file:
            file.write(data)
        step_report["screenshot"] = {
            "path": name, "size_px": size, "sha256": hashlib.sha256(data).hexdigest(),
        }

    def assert_step(self, step, result):
        if step.action == "assert_foreground":
            if not self.foreground():
                raise AssertionFailed("unexpected_foreground")
            return
        selected = matches(self.hierarchy(), step.selector)
        result["matched_elements"] = len(selected)
        if step.action == "assert_transition":
            before = self.transition_from
            if before is None:
                raise smoke.SmokeError("transition_requires_previous_action")
            if matches(before, step.selector):
                raise AssertionFailed("transition_target_already_present")
        if not selected:
            raise AssertionFailed("expected_element_missing")
        if step.action == "assert_text":
            if len(selected) != 1:
                raise smoke.SmokeError("ambiguous_selector")
            if selected[0].get("text") != step.text:
                raise AssertionFailed("unexpected_text")

    def gesture(self, step, result):
        _, size = self.screenshot()
        result["action_screen_px"] = size
        if step.selector:
            nodes = self.transition_from if self.transition_from is not None else self.hierarchy()
            selected = matches(nodes, step.selector)
            if not selected:
                raise AssertionFailed("expected_element_missing")
            if len(selected) != 1:
                raise smoke.SmokeError("ambiguous_selector")
            start = element_point(selected[0], size)
        elif step.action == "scroll":
            width, height = size
            paths = {
                "up": ((width // 2, height // 4), (width // 2, 3 * height // 4)),
                "down": ((width // 2, 3 * height // 4), (width // 2, height // 4)),
                "left": ((width // 4, height // 2), (3 * width // 4, height // 2)),
                "right": ((3 * width // 4, height // 2), (width // 4, height // 2)),
            }
            start, end = paths[step.direction]
        else:
            start = validate_point(step.point, size)
        if not self.foreground():
            raise AssertionFailed("unexpected_foreground")
        if step.action == "tap":
            self.adb("tap", "shell", "input", "tap", *map(str, start))
            return
        if step.action == "long_press":
            end = start
        elif step.action == "swipe":
            end = validate_point(step.end, size)
        self.adb("swipe", "shell", "input", "swipe", *map(str, (*start, *end, step.duration_ms)))

    def execute(self, step, result, *, track_transition):
        action = step.action
        if action in ASSERTIONS:
            self.assert_step(step, result)
            return
        if action == "wait":
            self.control.wait(step.duration_ms / 1000)
            return
        if action == "capture":
            if not self.foreground():
                raise AssertionFailed("unexpected_foreground")
            return
        self.transition_from = self.hierarchy() if track_transition else None
        if action == "launch":
            self.launch()
            return
        if action == "terminate":
            self.adb("terminate", "shell", "am", "force-stop", "--user", "0", self.args.package)
            if self.foreground():
                raise AssertionFailed("app_still_foreground")
            return
        if not self.foreground():
            raise AssertionFailed("unexpected_foreground")
        if action in {"tap", "long_press", "swipe", "scroll"}:
            self.gesture(step, result)
        elif action == "input_text":
            self.adb("input_text", "shell", "input", "text", step.text.replace(" ", "%s"),
                     record_arguments=["shell", "input", "text", "<redacted>"])
        else:
            key = {"back": "KEYCODE_BACK", "home": "KEYCODE_HOME"}[action]
            self.adb(action, "shell", "input", "keyevent", key)

    def observe_crashes(self, since):
        try:
            events = smoke.collect_crashes(self.adb, since, self.args.package)
        except smoke.SmokeError:
            self.report["crash_events"] = {"status": "unavailable", "events": []}
            raise
        self.report["crash_events"] = {"status": "collected", "events": events}
        return events

    def steps(self, since):
        failed = False
        for number, step in enumerate(self.scenario.steps, start=1):
            started = time.monotonic()
            self.control.step_deadline = started + step.timeout_ms / 1000
            result = {"id": step.id, "action": step.action, "status": "passed"}
            self.report["steps"].append(result)
            try:
                next_step = self.scenario.steps[number:number + 1]
                try:
                    self.execute(step, result, track_transition=bool(next_step and next_step[0].action == "assert_transition"))
                except AssertionFailed as error:
                    result.update(status="failed", failure=str(error))
                    failed = True
                events = self.observe_crashes(since)
                if events:
                    result.update(status="failed", failure="app_crash_or_anr")
                if self.scenario.evidence == "every_step" or step.action in ASSERTIONS | {"capture"} or result["status"] == "failed":
                    self.save_evidence(number, result)
                self.control.check()
                if events or (result["status"] == "failed" and step.action not in ASSERTIONS):
                    return "failed"
            except Interrupted as error:
                result.update(status=str(error), failure=str(error))
                raise
            except smoke.SmokeError as error:
                status = "timed_out" if str(error).endswith("_timeout") else "error"
                result.update(status=status, failure=str(error))
                raise
            finally:
                result["duration_ms"] = round((time.monotonic() - started) * 1000)
                self.control.step_deadline = float("inf")
        return "failed" if failed else "passed"

    def run(self, commands):
        args = self.args
        self.adb, staged = smoke.prepare_device(args, commands, self.report)
        smoke.inspect_apk(args, commands, self.report, staged)
        smoke.device_properties(self.adb, self.report)
        device_api = self.report["device"]["api_level"]
        if not re.fullmatch(r"[0-9]{1,2}", device_api) or not self.scenario.min_api <= int(device_api) <= self.scenario.max_api:
            raise smoke.SmokeError("incompatible_device_api")
        if self.report["app"]["version_code"] != self.scenario.version_code:
            raise smoke.SmokeError("scenario_apk_version_mismatch")
        try:
            smoke.install_apk(args, self.adb, staged, self.report, on_attempt=self.mark_install_attempted)
            since = smoke.device_timestamp(self.adb)
            try:
                self.launch()
            except Interrupted:
                raise
            except smoke.SmokeError:
                self.report["launch"] = "failed"
                if self.observe_crashes(since):
                    self.report["failure"] = "app_crash_or_anr"
                    return "failed"
                raise
            self.report["launch"] = "passed"
            return self.steps(since)
        finally:
            if self.install_attempted:
                self.cleanup(commands)

    def cleanup(self, commands):
        # Cleanup has separate command deadlines and runs even after a stop signal.
        commands.control = None
        problems = []
        operations = (
            ("cleanup_ui", ("shell", "rm", "-f", self.ui_file)),
            ("cleanup_stop", ("shell", "am", "force-stop", "--user", "0", self.args.package)),
        )
        for name, arguments in operations:
            try:
                self.adb(name, *arguments, timeout=4)
            except smoke.SmokeError as error:
                problems.append(str(error))
        try:
            removed = self.adb(
                "cleanup_uninstall", "shell", "pm", "uninstall", "--user", "0", self.args.package,
                timeout=self.args.uninstall_timeout_s,
            )
            if b"Success" not in removed.splitlines():
                problems.append("uninstall_not_confirmed")
            elif smoke.is_installed(self.adb, self.args.package, step="cleanup_verify_absent", timeout=5):
                problems.append("package_remains_after_uninstall")
        except smoke.SmokeError as error:
            problems.append(str(error))
        self.report["cleanup"] = {"status": "failed" if problems else "passed", "errors": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    smoke.add_worker_arguments(parser, scenario_cleanup=True)
    parser.add_argument("--scenario", type=Path, required=True)
    args = parser.parse_args()
    smoke.validate_worker_arguments(parser, args)
    try:
        scenario, payload = read_scenario(args.scenario)
    except ScenarioError as error:
        parser.error(str(error))
    if scenario.package != args.package:
        parser.error("scenario_package_mismatch")
    smoke.create_evidence_directory(parser, args)
    report = smoke.worker_report(args)
    report.update(
        schema=2, mode="deterministic", inference_requests=0,
        scenario={"id": scenario.id, "sha256": hashlib.sha256(payload).hexdigest()},
        steps=[], cleanup={"status": "not_attempted"},
    )
    control = RunControl(scenario.timeout_ms)
    started = time.monotonic()
    previous_handlers = {sig: signal.signal(sig, control.cancel) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        with tempfile.TemporaryDirectory(prefix="mq-android-", dir="/tmp") as home:
            run = AndroidScenario(args, scenario, report, control)
            report["status"] = run.run(smoke.Commands(home, report, control.check))
        if report["cleanup"]["status"] != "passed" and report["status"] == "passed":
            report.update(status="error", failure="cleanup_failed")
    except Interrupted as error:
        report.update(status=str(error), failure=str(error))
    except smoke.SmokeError as error:
        status = "timed_out" if str(error).endswith("_timeout") else "error"
        report.update(status=status, failure=str(error))
    except OSError:
        report.update(status="error", failure="local_io_error")
    finally:
        for sig, handler in previous_handlers.items():
            signal.signal(sig, handler)
    report["duration_ms"] = round((time.monotonic() - started) * 1000)
    with (args.evidence / "report.json").open("x", encoding="utf-8") as result:
        json.dump(report, result, indent=2)
        result.write("\n")
    return {"passed": 0, "failed": 1, "error": 2, "cancelled": 130, "timed_out": 124}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
