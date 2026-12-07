"""Validate version 1 deterministic Android scenarios before touching a device."""

import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from .smoke import PACKAGE

MAX_SCENARIO_BYTES = 65536
IDENTIFIER = r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}"
RESOURCE = rf"{PACKAGE}:id/[a-zA-Z0-9_]{{1,80}}"
ACTIONS = {
    "tap", "long_press", "swipe", "scroll", "input_text", "back", "home",
    "wait", "assert_exists", "assert_text", "assert_transition",
    "assert_foreground", "launch", "terminate", "capture",
}
SELECTOR_ACTIONS = {"tap", "long_press", "assert_exists", "assert_text", "assert_transition"}


class ScenarioError(ValueError):
    """A fixed validation error that never embeds scenario content."""


@dataclass(frozen=True)
class Selector:
    attribute: str
    value: str


@dataclass(frozen=True)
class Step:
    id: str
    action: str
    timeout_ms: int
    selector: Selector | None
    point: tuple[int, ...] | None
    end: tuple[int, ...] | None
    text: str | None
    duration_ms: int | None
    direction: str | None


@dataclass(frozen=True)
class Scenario:
    id: str
    package: str
    version_code: int
    min_api: int
    max_api: int
    timeout_ms: int
    evidence: str
    steps: tuple[Step, ...]


def fields(value, required, optional=()):
    if type(value) is not dict or not required <= value.keys() or value.keys() - required - set(optional):
        raise ScenarioError("invalid_fields")


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ScenarioError("integer_out_of_range")
    return value


def string(value, pattern):
    if type(value) is not str or not re.fullmatch(pattern, value):
        raise ScenarioError("invalid_string")
    return value


def point(value):
    if type(value) is not list or len(value) != 2:
        raise ScenarioError("invalid_point")
    return tuple(integer(item, 0, 4095) for item in value)


def selector(value):
    if type(value) is not dict or len(value) != 1:
        raise ScenarioError("invalid_selector")
    attribute, text = next(iter(value.items()))
    patterns = {"resource-id": RESOURCE, "content-desc": r"[^\x00-\x1f]{1,160}", "text": r"[^\x00-\x1f]{1,160}"}
    if attribute not in patterns:
        raise ScenarioError("invalid_selector")
    return Selector(attribute, string(text, patterns[attribute]))


def parse_step(value):
    fields(value, {"id", "action", "timeout_ms"}, {"selector", "point", "end", "text", "duration_ms", "direction"})
    action = value["action"]
    if type(action) is not str or action not in ACTIONS:
        raise ScenarioError("unsupported_action")

    required = {"id", "action", "timeout_ms"}
    if action in SELECTOR_ACTIONS:
        if action in {"tap", "long_press"} and "point" in value:
            required.add("point")
        else:
            required.add("selector")
    if action == "swipe":
        required.update({"point", "end"})
    if action == "scroll":
        required.add("direction")
    if action in {"long_press", "swipe", "scroll", "wait"}:
        required.add("duration_ms")
    if action in {"assert_text", "input_text"}:
        required.add("text")
    fields(value, required)

    timeout = integer(value["timeout_ms"], 100, 60000)
    duration = None
    if "duration_ms" in value:
        duration = integer(value["duration_ms"], 1 if action == "wait" else 100, min(30000, timeout))
    text = None
    if "text" in value:
        # Android's input command treats %s specially. Restrict the guest shell
        # argument to safe ASCII and encode spaces ourselves.
        pattern = r"[A-Za-z0-9 .,_@+-]{1,120}" if action == "input_text" else r"[^\x00-\x1f]{1,160}"
        text = string(value["text"], pattern)
    return Step(
        string(value["id"], IDENTIFIER), action, timeout,
        selector(value["selector"]) if "selector" in value else None,
        point(value["point"]) if "point" in value else None,
        point(value["end"]) if "end" in value else None,
        text, duration,
        string(value["direction"], r"up|down|left|right") if "direction" in value else None,
    )


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ScenarioError("duplicate_field")
    return result


def read_scenario(path: Path):
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise ScenarioError("scenario_is_not_regular")
            data = file.read(MAX_SCENARIO_BYTES + 1)
        if len(data) > MAX_SCENARIO_BYTES:
            raise ScenarioError("scenario_size_limit")
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    except ScenarioError:
        raise
    except (OSError, ValueError, RecursionError) as error:
        raise ScenarioError("unreadable_scenario") from error

    fields(value, {"schema", "id", "application", "device", "preconditions", "steps", "timeout_ms", "evidence", "cleanup"})
    integer(value["schema"], 1, 1)
    fields(value["application"], {"package", "version_code"})
    fields(value["device"], {"min_api", "max_api"})
    if value["preconditions"] != ["fresh_install", "launcher_foreground"] or value["cleanup"] != ["uninstall"]:
        raise ScenarioError("unsupported_preconditions_or_cleanup")
    raw_steps = value["steps"]
    if type(raw_steps) is not list or not 1 <= len(raw_steps) <= 32:
        raise ScenarioError("step_count_out_of_range")
    steps = tuple(map(parse_step, raw_steps))
    if len({step.id for step in steps}) != len(steps):
        raise ScenarioError("duplicate_step_id")
    minimum = integer(value["device"]["min_api"], 28, 99)
    return Scenario(
        string(value["id"], IDENTIFIER),
        string(value["application"]["package"], PACKAGE),
        integer(value["application"]["version_code"], 1, 2147483647),
        minimum, integer(value["device"]["max_api"], minimum, 99),
        integer(value["timeout_ms"], 500, 300000),
        string(value["evidence"], r"assertions|every_step"),
        steps,
    ), data
