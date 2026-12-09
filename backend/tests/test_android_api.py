import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from nexvary_mq.android_api import AndroidGateway
from nexvary_mq.api import create_app
from nexvary_mq.budget import Ledger, Scope
from nexvary_mq.security import SecurityConfig

BASE = "http://127.0.0.1:3882"
ROUTE = "/api/v1/projects/fixture/qa-sessions/qa/android"
RUN = "b086f1a9-beea-4970-b000-c2d4a4847219"


class AndroidAccessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ledger = Ledger(Path(folder.name) / "ledger.sqlite3")
        self.ledger = ledger
        scope = Scope("fixture", "qa")
        ledger.initialize(scope, daily_limit=0, lifetime_limit=0)
        ledger.upgrade_access()
        ledger.change_access("grant-project", "tester", "fixture", admin_uid=1000)
        ledger.change_access("grant-session", "tester", "fixture", "qa", admin_uid=1000)
        self.inbox = Path(folder.name) / "inbox"
        self.inbox.mkdir(mode=0o700)
        self.tokens = {"tester": "t" * 43, "other": "o" * 43}
        digest = lambda value: hashlib.sha256(value.encode()).hexdigest()
        config = SecurityConfig(
            origin=BASE, local_http=True, token_digest=digest("a" * 43),
            gateway_digests=tuple((name, digest(token)) for name, token in self.tokens.items()),
        )
        gateway = AndroidGateway(Path(folder.name) / "worker.sock", ledger, scope, self.inbox)
        client = TestClient(create_app(config, android_gateway=gateway), base_url=BASE)
        self.addCleanup(client.close)
        self.client = client

    def sign_in(self, principal):
        response = self.client.post("/api/session", headers={
            "Origin": BASE, "Authorization": f"Bearer {self.tokens[principal]}",
        })
        self.assertEqual(response.status_code, 204)

    def test_requires_named_session_and_both_existing_grants_before_worker_calls(self):
        with patch.object(AndroidGateway, "call") as call:
            self.assertEqual(self.client.get(ROUTE).status_code, 401)
            self.sign_in("other")
            self.assertEqual(self.client.get(ROUTE).status_code, 403)
            self.assertEqual(self.client.get(f"{ROUTE}/runs/{RUN}/report.json").status_code, 403)
            self.assertEqual(self.client.get(f"{ROUTE}/runs/{RUN}/evidence/step-01.png").status_code, 403)
            self.sign_in("tester")
            self.assertEqual(self.client.get("/api/session").json(), {"role": "android"})
            self.assertEqual(self.client.get("/api/operator/runtime").status_code, 401)
            self.assertEqual(self.client.get(ROUTE.replace("/fixture/", "/other/")).status_code, 403)
            self.ledger.change_access("revoke-session", "tester", "fixture", "qa", admin_uid=1000)
            self.assertEqual(self.client.get(ROUTE).status_code, 403)
            call.assert_not_called()

    def test_start_enforces_origin_size_and_typed_request(self):
        self.sign_in("tester")
        with patch.object(AndroidGateway, "call", return_value={"id": RUN}) as call:
            payload = {"scenario": "save-count"}
            self.assertEqual(self.client.post(ROUTE + "/runs", json=payload).status_code, 403)
            self.assertEqual(self.client.post(
                ROUTE + "/runs", headers={"Origin": BASE}, json={"scenario": "../escape"}
            ).status_code, 422)
            self.assertEqual(self.client.post(
                ROUTE + "/runs", headers={"Origin": BASE}, content=b"x" * 1025
            ).status_code, 413)
            call.assert_not_called()
            response = self.client.post(ROUTE + "/runs", headers={"Origin": BASE}, json=payload)
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json(), {"id": RUN})
            call.assert_called_once_with("start", scenario="save-count")

    def upload(self, data=b"PK\x03\x04fixture", *, route=ROUTE, origin=BASE, media="application/vnd.android.package-archive"):
        return self.client.post(route + "/apk-candidates", content=data, headers={
            "Origin": origin, "Content-Type": media,
        })

    def test_apk_upload_requires_origin_and_scope_and_checks_revocation_before_publish(self):
        self.assertEqual(self.upload().status_code, 401)
        self.sign_in("other")
        self.assertEqual(self.upload().status_code, 403)
        self.sign_in("tester")
        self.assertEqual(self.upload(origin="http://127.0.0.1:9999").status_code, 403)
        self.assertEqual(self.upload(route=ROUTE.replace("/fixture/", "/other/")).status_code, 403)
        self.assertEqual(self.upload(route=ROUTE.replace("/qa/", "/other/")).status_code, 403)
        self.assertFalse(list(self.inbox.iterdir()))

        def stream():
            yield b"PK\x03\x04"
            self.ledger.change_access("revoke-session", "tester", "fixture", "qa", admin_uid=1000)
            yield b"fixture"

        self.assertEqual(self.upload(stream()).status_code, 403)
        self.assertFalse(list(self.inbox.glob("*.apk")))
        self.assertFalse((self.inbox / ".upload").exists())

    def test_apk_upload_bounds_bytes_and_checks_container_prefix(self):
        self.sign_in("tester")
        self.assertEqual(self.upload(media="multipart/form-data").status_code, 415)
        self.assertEqual(self.upload(b"").status_code, 422)
        self.assertEqual(self.upload(b"not a ZIP container").status_code, 422)
        with patch("nexvary_mq.android_upload.MAX_APK_BYTES", 8):
            self.assertEqual(self.upload().status_code, 413)
            self.assertEqual(self.upload(iter([b"PK", b"\x03\x04", b"12345"])).status_code, 413)
        self.assertFalse(list(self.inbox.glob("*.apk")))
        self.assertFalse((self.inbox / ".upload").exists())

    def test_apk_inbox_stages_by_digest_without_touching_worker_or_exceeding_count(self):
        self.sign_in("tester")
        data = b"PK\x03\x04one"
        sha = hashlib.sha256(data).hexdigest()
        with patch.object(AndroidGateway, "call") as worker, patch("nexvary_mq.android_upload.MAX_PENDING_APKS", 1):
            result = self.upload(iter([data[:2], data[2:]]))
            self.assertEqual(result.status_code, 201)
            self.assertEqual(result.json(), {"status": "staged", "sha256": sha, "size_bytes": len(data)})
            self.assertEqual(self.upload(data).json(), result.json())
            self.assertEqual(self.upload(b"PK\x03\x04two").status_code, 507)
            worker.assert_not_called()
        file = self.inbox / f"{sha}.apk"
        self.assertEqual(file.read_bytes(), data)
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.inbox.glob("*.apk")), [file])
