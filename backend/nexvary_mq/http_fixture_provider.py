"""Single-send HTTP transport for the loopback-only provider fixture."""

import json
import re
from contextlib import closing
from http.client import HTTPConnection, HTTPException

from pydantic import BaseModel, ConfigDict, Field

from .budget import MAX_AMOUNT, Attempt, Usage
from .local_provider import PRIMARY, SECONDARY, LocalResult, Scenario

MAX_RESPONSE_BYTES = 4096
IO_TIMEOUT_SECONDS = 2


class MeterResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    attempt_id: str
    actual_cents: int | None = Field(ge=0, le=MAX_AMOUNT)
    retryable: bool = False


def fixture_port(value: str | None) -> int:
    if value is None or not re.fullmatch(r"[1-9][0-9]{0,4}", value) or int(value) > 65535:
        raise ValueError("Both fixture HTTP ports must be integers between 1 and 65535.")
    return int(value)


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate meter fields.")
    return fields


class LoopbackFixtureProvider:
    def __init__(self, primary_port: str | None, fallback_port: str | None):
        primary = fixture_port(primary_port)
        fallback = fixture_port(fallback_port)
        if primary == fallback:
            raise ValueError("The primary and fallback fixtures require distinct ports.")
        self.ports = {PRIMARY.name: primary, SECONDARY.name: fallback}

    def send(self, attempt: Attempt, scenario: Scenario) -> LocalResult:
        attempt_id = "/".join(map(str, attempt.key))
        body = json.dumps({"attempt_id": attempt_id, "route": attempt.route, "scenario": scenario})
        # A fresh direct connection has no proxy configuration, pooling, redirect
        # handling or retry policy. Only server-selected fixture data crosses it.
        connection = HTTPConnection("127.0.0.1", self.ports[attempt.route], timeout=IO_TIMEOUT_SECONDS)
        try:
            with closing(connection):
                connection.request("POST", "/dispatch", body, {"Content-Type": "application/json"})
                with connection.getresponse() as response:
                    length = response.length
                    if (
                        response.status != 200 or response.chunked or length is None
                        or not 0 < length <= MAX_RESPONSE_BYTES
                        or len(response.headers.get_all("Content-Length", [])) != 1
                    ):
                        return LocalResult(None)
                    data = response.read(length)
                    if len(data) != length:
                        return LocalResult(None)
        except (OSError, HTTPException):
            return LocalResult(None)

        try:
            fields = json.loads(data, object_pairs_hook=unique_fields)
            meter = MeterResponse.model_validate(fields)
        except (ValueError, RecursionError):
            return LocalResult(None)
        if meter.attempt_id != attempt_id:
            return LocalResult(None)

        actual = meter.actual_cents
        usage = Usage(attempt_id, actual, "loopback-fixture-meter") if actual is not None else None
        retryable = meter.retryable and (
            (scenario == "retry" and actual == 0) or (scenario == "fallback" and actual is None)
        )
        return LocalResult(usage, retryable)
