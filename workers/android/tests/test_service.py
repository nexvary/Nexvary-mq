import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from workers.android.service import Rejected, Worker


class EvidenceIntegrityTests(unittest.TestCase):
    def test_worker_rejects_modified_or_unlisted_screenshot(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "run").mkdir()
            image = root / "run" / "step-01.png"
            original = b"fixture-png"
            image.write_bytes(original)
            worker = object.__new__(Worker)
            worker.args = SimpleNamespace(evidence=root)
            worker.report = Mock(return_value={"steps": [{
                "screenshot": {
                    "path": image.name,
                    "sha256": hashlib.sha256(original).hexdigest(),
                },
            }]})
            self.assertEqual(worker.evidence({"id": "run"}, image.name), {"png": "Zml4dHVyZS1wbmc="})
            with self.assertRaises(Rejected) as unlisted:
                worker.evidence({"id": "run"}, "step-02.png")
            self.assertEqual(unlisted.exception.code, "evidence_unavailable")
            image.write_bytes(b"changed")
            with self.assertRaises(Rejected) as invalid:
                worker.evidence({"id": "run"}, image.name)
            self.assertEqual(invalid.exception.code, "evidence_integrity")


class DeviceMonitorTests(unittest.TestCase):
    def test_pending_success_expiry_and_recovery_without_parallel_probes(self):
        from concurrent.futures import Future
        from unittest.mock import patch

        from workers.android import device_monitor

        future1, future2, future3 = Future(), Future(), Future()
        executor = Mock()
        executor.submit.side_effect = [future1, future2, future3]
        clock = Mock(return_value=100.0)
        with (
            patch.object(device_monitor, "ThreadPoolExecutor", return_value=executor),
            patch.object(device_monitor.time, "monotonic", clock),
        ):
            probe = Mock()
            monitor = device_monitor.DeviceMonitor(probe)
            self.assertEqual(monitor.observation().status, "checking")
            monitor.refresh(idle=True)
            monitor.refresh(idle=True)
            executor.submit.assert_called_once_with(probe)
            future1.set_result(None)
            monitor.refresh(idle=True)
            self.assertEqual(monitor.observation().status, "unavailable")
            self.assertIsNotNone(monitor.observation().checked_at)

            clock.return_value += device_monitor.PROBE_INTERVAL_S
            monitor.refresh(idle=False)
            executor.submit.assert_called_once()
            monitor.refresh(idle=True)
            observed = {"avd_name": "mq-scenario"}
            future2.set_result(observed)
            monitor.refresh(idle=True)
            self.assertEqual(monitor.observation().status, "online")
            self.assertEqual(monitor.observation().device, observed)

            clock.return_value += device_monitor.OBSERVATION_MAX_AGE_S
            monitor.refresh(idle=False)
            self.assertEqual(executor.submit.call_count, 2)
            self.assertEqual(monitor.observation().status, "stale")
            self.assertIsNone(monitor.observation().device)
            monitor.refresh(idle=True)
            self.assertEqual(monitor.observation().status, "checking")
            future3.set_result(observed)
            monitor.refresh(idle=True)
            self.assertEqual(monitor.observation().status, "online")
            monitor.close()
            executor.shutdown.assert_called_once_with(cancel_futures=True)

    def test_start_denies_checking_unavailable_and_stale_before_writing_run(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = object.__new__(Worker)
            worker.active = None
            worker.needs_recovery = False
            worker.catalog = {"review": (None, b"")}
            worker.db = Mock()
            worker.db.execute.return_value.fetchone.return_value = (0,)
            worker.args = SimpleNamespace(evidence=Path(folder))
            worker.monitor = Mock()
            for status in ("checking", "unavailable", "stale"):
                with self.subTest(status=status):
                    worker.monitor.observation.return_value = SimpleNamespace(status=status)
                    with self.assertRaises(Rejected) as denied:
                        worker.start("review")
                    self.assertEqual((denied.exception.status, denied.exception.code), (503, "device_unavailable"))
                    self.assertEqual(list(Path(folder).iterdir()), [])
            self.assertTrue(all(call.args[0].startswith("SELECT") for call in worker.db.execute.call_args_list))
