"""Observe the assigned AVD outside the worker's request loop."""

import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal

PROBE_INTERVAL_S = 10
PROBE_DEADLINE_S = 40
OBSERVATION_MAX_AGE_S = 60

Device = dict[str, str]
DeviceStatus = Literal["checking", "online", "unavailable", "stale"]


@dataclass(frozen=True)
class DeviceObservation:
    status: DeviceStatus
    checked_at: int | None
    device: Device | None


class DeviceMonitor:
    def __init__(self, probe: Callable[[], Device | None]):
        self.probe = probe
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mq-device")
        self.pending: Future[Device | None] | None = None
        self.device: Device | None = None
        self.checked_at: int | None = None
        self.next_probe = time.monotonic()
        self.expires = self.next_probe

    def refresh(self, *, idle: bool) -> None:
        now = time.monotonic()
        if self.pending is not None:
            if not self.pending.done():
                return
            self.device = self.pending.result()
            self.pending = None
            self.checked_at = int(time.time())
            self.expires = now + OBSERVATION_MAX_AGE_S
            self.next_probe = now + PROBE_INTERVAL_S
        if idle and now >= self.next_probe:
            self.pending = self.executor.submit(self.probe)

    def observation(self) -> DeviceObservation:
        fresh = self.checked_at is not None and time.monotonic() < self.expires
        if self.pending is not None or self.checked_at is None:
            status = "checking"
        elif not fresh:
            status = "stale"
        else:
            status = "online" if self.device is not None else "unavailable"
        return DeviceObservation(status, self.checked_at, self.device if fresh else None)

    def close(self) -> None:
        self.executor.shutdown(cancel_futures=True)
