import os
import sqlite3
import subprocess
import sys
from asyncio import gather
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import IsolatedAsyncioTestCase, TestCase
from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from nexvary_mq.api import create_app
from nexvary_mq.budget import SECONDS_PER_DAY, Attempt, BudgetError, Ledger, Receipt, Scope, Usage
from nexvary_mq.local_provider import LOCAL_SCOPE, PRIMARY, LocalGateway, LocalProvider
from nexvary_mq.security import SecurityConfig
from test_security import DIGEST, TOKEN

ORIGIN = "http://127.0.0.1:3819"
DISPATCH = "/api/operator/local-provider/dispatch"


def make_attempt(scope=LOCAL_SCOPE):
    return Attempt(scope, str(uuid4()), 1, "success", PRIMARY.name, PRIMARY.tariff, PRIMARY.ceiling)


def rows(path, sql, values=()):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql, values).fetchall()


class ObservedProvider(LocalProvider):
    def __init__(self, path):
        self.path = path
        self.calls = []

    def send(self, attempt, scenario):
        # An independent connection can see the hold and dispatch intent before any send.
        committed = rows(
            self.path,
            """SELECT ceiling, dispatched_at IS NOT NULL, actual FROM attempts
               WHERE project_id = ? AND session_id = ? AND request_id = ? AND ordinal = ?""",
            attempt.key,
        )
        if committed != [(attempt.ceiling, 1, None)]:
            raise AssertionError(f"Provider received an unclaimed attempt: {committed!r}")
        self.calls.append((attempt.ordinal, attempt.route, attempt.ceiling))
        return super().send(attempt, scenario)


class DispatchTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.config = SecurityConfig(ORIGIN, DIGEST, local_http=True)

    async def client(self, name, caps=None, *, authenticate=True):
        path = self.directory / name
        ledger = Ledger(path)
        if caps is not None:
            ledger.initialize(LOCAL_SCOPE, daily_limit=caps[0], lifetime_limit=caps[1])
        provider = ObservedProvider(path)
        app = create_app(self.config, local_gateway=LocalGateway(ledger, provider))
        client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url=ORIGIN,
        ))
        if authenticate:
            response = await client.post(
                "/api/session", headers={"Origin": ORIGIN, "Authorization": f"Bearer {TOKEN}"},
            )
            self.assertEqual(response.status_code, 204)
        return client, provider, path

    async def send(self, client, scenario="success", request_id=None):
        return await client.post(
            DISPATCH, headers={"Origin": ORIGIN},
            json={"request_id": str(request_id or uuid4()), "scenario": scenario},
        )

    def assert_denial(self, response, status, reason, limit_scope=None):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.json(), {"detail": {"reason": reason, "limit_scope": limit_scope}})

    async def test_admits_exact_limit_then_rejects_without_sending(self):
        for caps, scope in [((10, 100), "project"), ((100, 10), "session"), ((10, 10), "project")]:
            with self.subTest(caps=caps):
                client, provider, path = await self.client(scope + str(caps), caps)
                accepted = await self.send(client)
                self.assertEqual(accepted.status_code, 200)
                self.assertEqual(accepted.json(), {"attempt": 1, "state": "settled", "actual_cents": 6})
                self.assert_denial(await self.send(client), 429, "budget_exceeded", scope)
                self.assertEqual(provider.calls, [(1, "local-primary", 10)])
                self.assertEqual(rows(path, "SELECT ceiling, actual FROM attempts"), [(10, 6)])

    async def test_requires_operator_origin_and_server_owned_budget_inputs(self):
        client, provider, _ = await self.client("auth", (10, 10), authenticate=False)
        self.assertEqual((await self.send(client)).status_code, 401)
        await client.post("/api/session", headers={"Origin": ORIGIN, "Authorization": f"Bearer {TOKEN}"})
        body = {"request_id": str(uuid4())}
        self.assertEqual((await client.post(DISPATCH, json=body)).status_code, 403)
        self.assertEqual((await client.post(
            DISPATCH, json={**body, "ceiling": 0}, headers={"Origin": ORIGIN},
        )).status_code, 422)
        self.assertEqual(provider.calls, [])

    async def test_route_is_absent_without_explicit_loopback_configuration(self):
        gateway = LocalGateway(Ledger(self.directory / "absent"), LocalProvider())
        for app in (create_app(self.config), create_app(SecurityConfig(), local_gateway=gateway)):
            async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client:
                self.assertEqual((await self.send(client)).status_code, 404)

    async def test_retry_reserves_a_new_attempt_after_verified_zero(self):
        client, provider, path = await self.client("retry", (10, 10))
        response = await self.send(client, "retry")
        self.assertEqual(response.json(), {"attempt": 2, "state": "settled", "actual_cents": 6})
        self.assertEqual(provider.calls, [(1, "local-primary", 10), (2, "local-primary", 10)])
        self.assertEqual(rows(path, "SELECT ordinal, actual FROM attempts ORDER BY ordinal"), [(1, 0), (2, 6)])

    async def test_fallback_keeps_the_first_hold_and_reserves_its_own_ceiling(self):
        client, provider, path = await self.client("fallback", (17, 17))
        response = await self.send(client, "fallback")
        self.assertEqual(response.json(), {"attempt": 2, "state": "settled", "actual_cents": 6})
        self.assertEqual(provider.calls, [(1, "local-primary", 10), (2, "local-secondary", 7)])
        self.assertEqual(rows(path, "SELECT ceiling, actual FROM attempts ORDER BY ordinal"), [(10, None), (7, 6)])

    async def test_denied_fallback_does_not_send_secondary(self):
        client, provider, path = await self.client("denied-fallback", (17, 16))
        self.assert_denial(await self.send(client, "fallback"), 429, "budget_exceeded", "session")
        self.assertEqual(provider.calls, [(1, "local-primary", 10)])
        self.assertEqual(rows(path, "SELECT ceiling, actual FROM attempts"), [(10, None)])

    async def test_primary_denial_never_bypasses_budget_via_cheaper_fallback(self):
        client, provider, path = await self.client("denied-primary", (7, 7))
        self.assert_denial(await self.send(client, "fallback"), 429, "budget_exceeded", "project")
        self.assertEqual(provider.calls, [])
        self.assertEqual(rows(path, "SELECT ceiling FROM attempts"), [])

    async def test_missing_usage_and_disconnect_keep_full_hold_across_app_restart(self):
        for scenario in ("missing_usage", "disconnect"):
            with self.subTest(scenario=scenario):
                client, provider, _ = await self.client(scenario, (10, 10))
                request_id = uuid4()
                pending = {"attempt": 1, "state": "pending_usage", "actual_cents": None}
                self.assertEqual((await self.send(client, scenario, request_id)).json(), pending)
                self.assertEqual(len(provider.calls), 1)
                restarted, new_provider, path = await self.client(scenario)
                self.assertEqual((await self.send(restarted, scenario, request_id)).json(), pending)
                self.assert_denial(await self.send(restarted), 429, "budget_exceeded", "project")
                self.assertEqual(new_provider.calls, [])
                self.assertEqual(rows(path, "SELECT ceiling, actual FROM attempts"), [(10, None)])

    async def test_competing_replays_only_dispatch_once_and_reject_divergent_payload(self):
        client, provider, path = await self.client("duplicate", (10, 10))
        request_id = uuid4()
        results = await gather(*(self.send(client, request_id=request_id) for _ in range(8)))
        self.assertTrue(all(response.status_code == 200 for response in results))
        replay = await self.send(client, request_id=request_id)
        self.assertEqual(replay.json(), {"attempt": 1, "state": "settled", "actual_cents": 6})
        self.assert_denial(await self.send(client, "fallback", request_id), 409, "attempt_conflict")
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(rows(path, "SELECT COUNT(*) FROM attempts"), [(1,)])
        self.assertEqual(rows(path, "SELECT COUNT(*) FROM usage_events"), [(1,)])

    async def test_missing_uninitialized_and_locked_storage_never_send(self):
        missing, missing_provider, missing_path = await self.client("missing")
        self.assert_denial(await self.send(missing), 503, "budget_unverifiable")
        self.assertEqual(missing_provider.calls, [])
        self.assertFalse(missing_path.exists())
        missing_path.touch()
        self.assert_denial(await self.send(missing), 503, "budget_unverifiable")
        self.assertEqual(missing_provider.calls, [])

        locked, locked_provider, locked_path = await self.client("locked", (10, 10))
        with closing(sqlite3.connect(locked_path)) as db:
            db.execute("BEGIN IMMEDIATE")
            self.assert_denial(await self.send(locked), 503, "budget_unverifiable")
        self.assertEqual(locked_provider.calls, [])
        self.assertEqual(rows(locked_path, "SELECT COUNT(*) FROM attempts"), [(0,)])

    async def test_overrun_accounts_full_usage_and_blocks_even_with_balance(self):
        client, provider, path = await self.client("overrun", (100, 100))
        response = await self.send(client, "overrun")
        self.assertEqual(response.json(), {"attempt": 1, "state": "settled", "actual_cents": 13})
        self.assert_denial(await self.send(client), 423, "budget_suspended")
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(rows(path, "SELECT ceiling, actual FROM attempts"), [(10, 13)])
        self.assertEqual(rows(path, "SELECT suspended FROM projects"), [(1,)])
        self.assertEqual(rows(path, "SELECT suspended FROM qa_sessions"), [(1,)])
        self.assertEqual(rows(path, "SELECT route FROM suspended_routes"), [("local-primary",)])


class LedgerTests(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "ledger.sqlite3"
        self.now = SECONDS_PER_DAY * 100
        self.ledger = Ledger(self.path, clock=lambda: self.now)

    def initialize(self, project=10, session=10):
        self.ledger.initialize(LOCAL_SCOPE, daily_limit=project, lifetime_limit=session)

    def test_independent_connections_serialize_project_and_session_competitors(self):
        for scope in ("project", "session"):
            with self.subTest(scope=scope):
                path = self.path.with_name(scope)
                cap = (30, 1000) if scope == "project" else (1000, 30)
                Ledger(path).initialize(LOCAL_SCOPE, daily_limit=cap[0], lifetime_limit=cap[1])
                if scope == "project":
                    with closing(sqlite3.connect(path)) as db, db:
                        db.execute("INSERT INTO qa_sessions VALUES (?, ?, 1000, 0)",
                                   (LOCAL_SCOPE.project_id, "second-session"))
                barrier = Barrier(12)

                def compete(index):
                    competitor = LOCAL_SCOPE
                    if scope == "project" and index % 2:
                        competitor = Scope(LOCAL_SCOPE.project_id, "second-session")
                    ledger = Ledger(path)
                    barrier.wait(timeout=5)
                    try:
                        ledger.reserve(make_attempt(competitor))
                    except BudgetError as exc:
                        return exc.reason, exc.limit_scope
                    return "accepted", None

                with ThreadPoolExecutor(max_workers=12) as pool:
                    outcomes = list(pool.map(compete, range(12)))
                self.assertEqual(outcomes.count(("accepted", None)), 3)
                self.assertEqual(outcomes.count(("budget_exceeded", scope)), 9)
                self.assertEqual(rows(path, "SELECT SUM(ceiling) FROM attempts"), [(30,)])

    def test_duplicate_holds_and_events_are_idempotent_and_corrections_replace(self):
        self.initialize()
        attempt = make_attempt()
        self.assertEqual(self.ledger.reserve(attempt), Receipt("reserved"))
        self.assertEqual(self.ledger.reserve(attempt), Receipt("reserved"))
        self.assertEqual(self.ledger.claim(attempt), (True, Receipt("pending_usage")))
        self.assertEqual(self.ledger.claim(attempt), (False, Receipt("pending_usage")))
        usage = Usage("first", 6, "meter")
        self.assertEqual(self.ledger.settle(attempt, usage), Receipt("settled", 6))
        self.assertEqual(self.ledger.settle(attempt, usage), Receipt("settled", 6))
        with self.assertRaisesRegex(BudgetError, "usage_conflict"):
            self.ledger.settle(attempt, Usage("first", 0, "meter"))
        correction = Usage("correction", 0, "billing", supersedes="first")
        self.assertEqual(self.ledger.settle(attempt, correction), Receipt("settled", 0))
        self.assertEqual(self.ledger.settle(attempt, correction), Receipt("settled", 0))
        self.assertEqual(self.ledger.settle(attempt, usage), Receipt("settled", 0))
        with self.assertRaisesRegex(BudgetError, "usage_conflict"):
            self.ledger.settle(attempt, Usage("stale", 1, "billing", supersedes="first"))
        self.assertEqual(rows(self.path, "SELECT COUNT(*) FROM usage_events"), [(2,)])
        self.assertEqual(self.ledger.reserve(make_attempt()), Receipt("reserved"))

    def test_rollover_carries_holds_and_late_usage_stays_in_original_window(self):
        self.initialize(project=10, session=15)
        first = make_attempt()
        self.ledger.reserve(first)
        self.ledger.claim(first)
        self.now += SECONDS_PER_DAY
        second = make_attempt()
        with self.assertRaises(BudgetError) as denied:
            self.ledger.reserve(second)
        self.assertEqual(denied.exception.limit_scope, "project")
        self.ledger.settle(first, Usage("late", 6, "billing"))
        with self.assertRaises(BudgetError) as denied:
            self.ledger.reserve(second)
        self.assertEqual(denied.exception.limit_scope, "session")
        self.ledger.settle(first, Usage("adjustment", 5, "billing", supersedes="late"))
        self.assertEqual(self.ledger.reserve(second), Receipt("reserved"))
        self.assertEqual(rows(self.path, "SELECT project_day, actual FROM attempts ORDER BY project_day"),
                         [(100, 5), (101, None)])

    def test_missing_scope_and_cap_reduction_deny_before_claim(self):
        self.initialize()
        with self.assertRaisesRegex(BudgetError, "scope_invalid"):
            self.ledger.reserve(make_attempt(Scope("other", LOCAL_SCOPE.session_id)))
        first = make_attempt()
        self.ledger.reserve(first)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE projects SET daily_limit = 9")
        with self.assertRaisesRegex(BudgetError, "budget_exceeded"):
            self.ledger.claim(first)
        self.assertEqual(rows(self.path, "SELECT dispatched_at FROM attempts"), [(None,)])

    def test_storage_loss_between_reserve_and_claim_never_sends(self):
        self.initialize()
        path = self.path

        class LostLedger(Ledger):
            def reserve(self, attempt):
                receipt = super().reserve(attempt)
                path.rename(path.with_suffix(".lost"))
                return receipt

        provider = ObservedProvider(path)
        with self.assertRaisesRegex(BudgetError, "budget_unverifiable"):
            LocalGateway(LostLedger(path), provider).dispatch(uuid4(), "success")
        self.assertEqual(provider.calls, [])
        self.assertEqual(rows(path.with_suffix(".lost"), "SELECT dispatched_at FROM attempts"), [(None,)])

    def test_abrupt_process_exit_on_either_side_of_dispatch_intent_commit(self):
        self.initialize(project=20, session=20)
        before, after = uuid4(), uuid4()
        template = """
import os
import sys
from pathlib import Path
from nexvary_mq.budget import Attempt, Ledger
from nexvary_mq.local_provider import LOCAL_SCOPE, PRIMARY

ledger = Ledger(Path(sys.argv[1]))
attempt = Attempt(LOCAL_SCOPE, sys.argv[2], 1, "success", PRIMARY.name, PRIMARY.tariff, PRIMARY.ceiling)
ledger.reserve(attempt)
if sys.argv[3] == "claim":
    assert ledger.claim(attempt)[0]
os._exit(42)
"""
        for request, stage in ((before, "reserve"), (after, "claim")):
            process = subprocess.run(
                [sys.executable, "-c", template, os.fspath(self.path), str(request), stage],
                timeout=10, check=False,
            )
            self.assertEqual(process.returncode, 42)

        provider = ObservedProvider(self.path)
        gateway = LocalGateway(Ledger(self.path), provider)
        self.assertEqual(gateway.dispatch(after, "success").receipt, Receipt("pending_usage"))
        self.assertEqual(provider.calls, [])
        self.assertEqual(gateway.dispatch(before, "success").receipt, Receipt("settled", 6))
        self.assertEqual(len(provider.calls), 1)
