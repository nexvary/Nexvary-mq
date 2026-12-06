"""Exercise durable gateway grants with real API and receipt requests over loopback."""

import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from sqlite3 import connect
from threading import Event
from unittest import TestCase
from uuid import uuid4

import httpx

from nexvary_mq.budget import GatewayAccess, Ledger, Receipt, Scope
from nexvary_mq.ledger_snapshot import copy_ledger
from nexvary_mq.local_provider import LOCAL_SCOPE
from test_budget import DISPATCH, rows
from test_http_fixture_provider import GatewayHTTPHarness
from test_security import TOKEN

ALPHA = Scope("alpha", "alpha-run")
BETA = Scope("beta", "beta-run")
ALICE = "a" * 43
BOB = "b" * 43
IDENTITIES = json.dumps({
    "alice": hashlib.sha256(ALICE.encode()).hexdigest(),
    "bob": hashlib.sha256(BOB.encode()).hexdigest(),
})


class GatewayAccessTests(GatewayHTTPHarness, TestCase):
    def setUp(self):
        super().setUp()
        self.ledger = Ledger(self.path)
        self.ledger.initialize(ALPHA, daily_limit=100, lifetime_limit=100)
        self.path.chmod(0o600)
        self.admin("upgrade")
        self.admin("add-scope", "beta", "beta-run", "--project-cents", "100", "--session-cents", "100")
        self.env["NEXVARY_GATEWAY_IDENTITY_DIGESTS"] = IDENTITIES

    def admin(self, *args, expected=0):
        completed = subprocess.run(
            [sys.executable, "-m", "nexvary_mq.gateway_access", str(self.path), *args],
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(completed.returncode, expected, completed.stderr)
        return completed

    def grant(self, principal, scope):
        self.admin("grant-project", principal, scope.project_id)
        self.admin("grant-session", principal, scope.project_id, scope.session_id)

    def identity(self, token):
        client = self.enterContext(httpx.Client(base_url=self.origin, trust_env=False, timeout=5))
        self.assertEqual(client.post("/api/session", headers={
            "Origin": self.origin, "Authorization": f"Bearer {token}",
        }).status_code, 204)
        return client

    @staticmethod
    def prefix(scope):
        return f"/api/projects/{scope.project_id}/qa-sessions/{scope.session_id}/local-provider"

    def send(self, client, scope, request_id, scenario="success"):
        return client.post(
            self.prefix(scope) + "/dispatch", headers={"Origin": self.origin},
            json={"request_id": str(request_id), "scenario": scenario},
        )

    def read(self, client, scope, request_id):
        return client.get(self.prefix(scope) + f"/receipts/{request_id}")

    def assert_empty(self):
        self.assert_counts(0)
        self.assertEqual(rows(self.path, "SELECT count(*) FROM attempts"), [(0,)])

    def test_membership_session_pair_and_identity_are_required(self):
        self.grant("alice", ALPHA)
        self.grant("bob", BETA)
        self.admin("grant-project", "alice", "beta")
        self.start_api()
        alice = self.identity(ALICE)
        bob = self.identity(BOB)
        operator = self.identity(TOKEN)
        request_id = uuid4()
        self.assertEqual(self.send(self.client, ALPHA, request_id).status_code, 401)
        self.assertEqual(self.send(operator, ALPHA, request_id).status_code, 401)
        self.assertEqual(operator.post(
            DISPATCH, headers={"Origin": self.origin}, json={"request_id": str(request_id)},
        ).status_code, 404)
        self.assertEqual(alice.get("/api/operator/runtime").status_code, 401)
        for client, scope in ((bob, ALPHA), (alice, BETA), (alice, Scope("alpha", "beta-run"))):
            self.assert_denial(self.send(client, scope, request_id), 403, "access_denied")
            self.assert_denial(self.read(client, scope, request_id), 403, "access_denied")
        self.assert_empty()

        self.assert_denial(self.read(alice, ALPHA, request_id), 404, "receipt_not_found")
        self.assert_empty()
        self.assert_receipt(self.send(alice, ALPHA, request_id), "settled", 6)
        self.assert_receipt(self.send(bob, BETA, request_id), "settled", 6)
        self.assert_receipt(self.read(alice, ALPHA, request_id), "settled", 6)
        self.assert_denial(self.send(alice, BETA, request_id), 403, "access_denied")
        self.assert_denial(self.read(alice, BETA, request_id), 403, "access_denied")
        self.assert_counts(2)
        for index, scope in enumerate((ALPHA, BETA)):
            request, _, _, hold, balances = self.primary.requests[index]
            self.assertEqual(request["attempt_id"], f"{scope.project_id}/{scope.session_id}/{request_id}/1")
            self.assertEqual(hold, [("local-primary", 10, 1, None)])
            self.assertEqual(balances, [(10, 10)])
        self.assertEqual(rows(self.path, "SELECT count(*) FROM usage_events"), [(2,)])

    def test_revocation_blocks_fresh_dispatch_replay_and_receipt_across_restart(self):
        self.grant("alice", ALPHA)
        self.grant("bob", BETA)
        self.start_api()
        alice = self.identity(ALICE)
        request_id = uuid4()
        self.assert_receipt(self.send(alice, ALPHA, request_id), "settled", 6)
        self.admin("revoke-session", "alice", "alpha", "alpha-run")
        for after_restart in (False, True):
            if after_restart:
                self.stop(self.process)
                self.start_api()
                alice = self.identity(ALICE)
            self.assert_denial(self.send(alice, ALPHA, uuid4()), 403, "access_denied")
            self.assert_denial(self.send(alice, ALPHA, request_id), 403, "access_denied")
            self.assert_denial(self.read(alice, ALPHA, request_id), 403, "access_denied")
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT actual FROM attempts"), [(6,)])

        self.admin("grant-session", "alice", "alpha", "alpha-run")
        self.admin("revoke-project", "alice", "alpha")
        self.admin("grant-project", "alice", "alpha")
        self.assert_denial(self.read(alice, ALPHA, request_id), 403, "access_denied")
        self.assert_receipt(self.send(self.identity(BOB), BETA, uuid4()), "settled", 6)
        self.assert_counts(2)
        self.assertEqual(rows(
            self.path, "SELECT action, admin_uid FROM access_audit WHERE principal='alice' ORDER BY id",
        ), [(action, os.geteuid()) for action in (
            "grant-project", "grant-session", "revoke-session", "grant-session", "revoke-project",
            "grant-project",
        )])
        log = (self.directory / "uvicorn.log").read_text()
        self.assertIn("principal=alice project=alpha session=alpha-run reason=access_denied", log)
        self.assertNotIn(ALICE, log)
        self.assertNotIn(str(request_id), log)

    def test_unverifiable_authorization_fails_closed(self):
        self.grant("alice", ALPHA)
        self.start_api()
        alice = self.identity(ALICE)
        request_id = uuid4()
        with closing(connect(self.path)) as db:
            db.execute("BEGIN IMMEDIATE")
            self.assert_denial(self.send(alice, ALPHA, request_id), 503, "budget_unverifiable")
            self.assert_denial(self.read(alice, ALPHA, request_id), 503, "budget_unverifiable")
        with closing(connect(self.path)) as db, db:
            db.execute("DROP TABLE session_grants")
        self.assert_denial(self.send(alice, ALPHA, request_id), 503, "budget_unverifiable")
        self.assert_empty()

    def test_revocation_during_provider_call_preserves_settlement_and_stops_fallback(self):
        self.grant("alice", ALPHA)
        self.start_api()
        alice = self.identity(ALICE)
        for scenario, status, actual in (("success", 200, 6), ("fallback", 403, None)):
            with self.subTest(scenario=scenario):
                received, release = Event(), Event()

                def pause(request):
                    received.set()
                    if not release.wait(4):
                        return None
                    return self.primary.meter_reply(request)

                self.primary.reply = pause
                request_id = uuid4()
                with ThreadPoolExecutor(max_workers=1) as executor:
                    result = executor.submit(self.send, alice, ALPHA, request_id, scenario)
                    try:
                        self.assertTrue(received.wait(3))
                        self.admin("revoke-session", "alice", "alpha", "alpha-run")
                    finally:
                        release.set()
                    self.assertEqual(result.result(timeout=5).status_code, status)
                self.assert_denial(self.read(alice, ALPHA, request_id), 403, "access_denied")
                self.assertEqual(rows(
                    self.path, "SELECT ordinal, ceiling, actual FROM attempts WHERE request_id = ?",
                    (str(request_id),),
                ), [(1, 10, actual)])
                self.admin("grant-session", "alice", "alpha", "alpha-run")
        self.assert_counts(2)

    def test_snapshot_preserves_grants_revocation_and_usage(self):
        self.grant("alice", ALPHA)
        self.grant("bob", BETA)
        self.start_api()
        alice = self.identity(ALICE)
        request_id = uuid4()
        self.assert_receipt(self.send(alice, ALPHA, request_id), "settled", 6)
        self.admin("revoke-project", "bob", "beta")
        self.stop(self.process)
        restore = self.directory / "restored.sqlite3"
        copy_ledger(self.path, restore)
        self.env["NEXVARY_LOCAL_PROVIDER_LEDGER"] = str(restore)
        self.start_api()
        self.assert_receipt(self.read(self.identity(ALICE), ALPHA, request_id), "settled", 6)
        self.assert_denial(self.read(self.identity(BOB), BETA, request_id), 403, "access_denied")
        self.assert_counts(1)
        self.assertEqual(rows(restore, "SELECT actual FROM usage_events"), [(6,)])
        self.assertEqual(rows(restore, "SELECT count(*) FROM access_audit"), [(5,)])

    def test_cli_rejects_public_files_and_session_grant_without_membership(self):
        self.path.chmod(0o644)
        self.admin("grant-project", "alice", "alpha", expected=1)
        self.path.chmod(0o600)
        self.admin("grant-session", "alice", "alpha", "alpha-run", expected=1)
        self.assertEqual(rows(self.path, "SELECT count(*) FROM access_audit"), [(0,)])


class UpgradeCompatibilityTests(GatewayHTTPHarness, TestCase):
    def test_v1_receipt_survives_upgrade_and_legacy_mode_cannot_bypass_v2(self):
        self.initialize(project=20, session=20)
        ledger = Ledger(self.path)
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_receipt(self.dispatch(request_id), "settled", 6)
        ledger.upgrade_access()
        ledger.upgrade_access()
        self.assert_denial(self.dispatch(request_id), 503, "budget_unverifiable")
        self.assert_denial(self.dispatch(), 503, "budget_unverifiable")
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT actual FROM attempts"), [(6,)])
        ledger.change_access("grant-project", "alice", LOCAL_SCOPE.project_id, admin_uid=os.geteuid())
        ledger.change_access(
            "grant-session", "alice", LOCAL_SCOPE.project_id, LOCAL_SCOPE.session_id, admin_uid=os.geteuid(),
        )
        self.assertEqual(
            ledger.receipt(GatewayAccess("alice", LOCAL_SCOPE), str(request_id)), Receipt("settled", 6),
        )

    def test_scoped_mode_denies_unupgraded_ledger_without_creating_a_hold(self):
        self.initialize()
        self.env["NEXVARY_GATEWAY_IDENTITY_DIGESTS"] = IDENTITIES
        self.env.pop("NEXVARY_OPERATOR_TOKEN_SHA256")
        self.start_api()
        self.assertEqual(self.client.get("/api/runtime").json()["operator_access"], "unavailable")
        self.assertEqual(self.client.post("/api/session", headers={
            "Origin": self.origin, "Authorization": f"Bearer {ALICE}",
        }).status_code, 204)
        prefix = GatewayAccessTests.prefix(LOCAL_SCOPE)
        response = self.client.post(
            prefix + "/dispatch", headers={"Origin": self.origin}, json={"request_id": str(uuid4())},
        )
        self.assert_denial(response, 503, "budget_unverifiable")
        self.assert_counts(0)
        self.assertEqual(rows(self.path, "SELECT count(*) FROM attempts"), [(0,)])
