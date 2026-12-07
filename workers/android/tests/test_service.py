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
