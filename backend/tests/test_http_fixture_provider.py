"""Exercise the operator API, persistent ledger and fixture over real TCP sockets."""

import os
import socket
import subprocess
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from json import dumps, loads
from pathlib import Path
from sqlite3 import connect
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest import TestCase
from uuid import uuid4

import httpx

from nexvary_mq.budget import Ledger, Scope
from nexvary_mq.http_fixture_provider import LoopbackFixtureProvider, MAX_RESPONSE_BYTES
from nexvary_mq.local_provider import LOCAL_SCOPE, PRIMARY, SECONDARY
from test_budget import DISPATCH, rows
from test_security import DIGEST, TOKEN


class FixtureServer(ThreadingHTTPServer):
    def __init__(self, ledger):
        super().__init__(("127.0.0.1", 0), FixtureHandler)
        self.ledger = ledger
        self.requests = []
        self.reply = self.meter_reply

    @staticmethod
    def meter_reply(request):
        ordinal = request["attempt_id"].rsplit("/", 1)[1]
        scenario = request["scenario"]
        retryable = ordinal == "1" and scenario in {"retry", "fallback"}
        actual = {"fallback": None, "retry": 0}.get(scenario) if retryable else 6
        if scenario == "overrun":
            actual = 13
        return 200, dumps({
            "attempt_id": request["attempt_id"], "actual_cents": actual, "retryable": retryable,
        }).encode(), {}


class FixtureHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = loads(self.rfile.read(int(self.headers["Content-Length"])))
        project, session, request_id, ordinal = request["attempt_id"].split("/")
        # Read the durable state on a connection owned by the receiving server.
        hold = rows(
            self.server.ledger,
            """SELECT route, ceiling, dispatched_at IS NOT NULL, actual
               FROM attempts WHERE project_id = ? AND session_id = ? AND request_id = ? AND ordinal = ?""",
            (project, session, request_id, int(ordinal)),
        )
        balances = rows(
            self.server.ledger,
            """SELECT
                (SELECT SUM(COALESCE(actual, ceiling)) FROM attempts WHERE project_id = ?),
                (SELECT SUM(COALESCE(actual, ceiling)) FROM attempts WHERE project_id = ? AND session_id = ?)
            """,
            (project, project, session),
        )
        self.server.requests.append((request, self.path, dict(self.headers), hold, balances))
        reply = self.server.reply(request)
        if reply is None:
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        status, body, headers = reply
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


class GatewayHTTPHarness:
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "budget.sqlite3"
        self.primary = self.fixture()
        self.fallback = self.fixture()
        self.env = {
            **os.environ,
            "NEXVARY_LOCAL_HTTP": "1",
            "NEXVARY_OPERATOR_TOKEN_SHA256": DIGEST,
            "NEXVARY_LOCAL_PROVIDER_LEDGER": str(self.path),
            "NEXVARY_LOCAL_PROVIDER_HTTP_PORT": str(self.primary.server_port),
            "NEXVARY_LOCAL_PROVIDER_FALLBACK_HTTP_PORT": str(self.fallback.server_port),
        }
        self.env.pop("NEXVARY_GATEWAY_IDENTITY_DIGESTS", None)

    def fixture(self):
        server = self.enterContext(FixtureServer(self.path))
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server

    def start_api(self):
        log = self.enterContext((self.directory / "uvicorn.log").open("a+"))
        with closing(socket.socket()) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            self.origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            self.process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "nexvary_mq.api:app", "--fd", str(listener.fileno()),
                 "--no-access-log"],
                env={**self.env, "NEXVARY_ORIGIN": self.origin},
                pass_fds=(listener.fileno(),), stdout=log, stderr=log,
            )
        self.addCleanup(self.stop, self.process)
        self.client = self.enterContext(httpx.Client(base_url=self.origin, trust_env=False, timeout=5))
        deadline = monotonic() + 10
        while monotonic() < deadline and self.process.poll() is None:
            try:
                if self.client.get("/healthz", timeout=0.2).status_code == 200:
                    return
            except httpx.TransportError:
                pass
            sleep(0.03)
        log.seek(0)
        self.fail(f"Uvicorn did not become ready:\n{log.read()}")

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def initialize(self, project=10, session=10, scope=LOCAL_SCOPE):
        Ledger(self.path).initialize(scope, daily_limit=project, lifetime_limit=session)

    def login(self):
        response = self.client.post(
            "/api/session", headers={"Origin": self.origin, "Authorization": f"Bearer {TOKEN}"},
        )
        self.assertEqual(response.status_code, 204)

    def dispatch(self, request_id=None, scenario="success", *, origin=True, **fields):
        return self.client.post(
            DISPATCH, headers={"Origin": self.origin} if origin else {},
            json={"request_id": str(request_id or uuid4()), "scenario": scenario, **fields},
        )

    def assert_denial(self, response, status, reason, limit_scope=None):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.json(), {"detail": {"reason": reason, "limit_scope": limit_scope}})

    def assert_received(self, server, index, request_id, scenario, ordinal, route, balances):
        request, path, headers, hold, used = server.requests[index]
        self.assertEqual(request, {
            "attempt_id": f"local-project/local-session/{request_id}/{ordinal}",
            "route": route.name, "scenario": scenario,
        })
        self.assertEqual(path, "/dispatch")
        self.assertEqual(
            {name.lower() for name in headers},
            {"host", "accept-encoding", "content-length", "content-type"},
        )
        self.assertEqual(hold, [(route.name, route.ceiling, 1, None)])
        self.assertEqual(used, [balances])

    def assert_counts(self, primary, fallback=0):
        self.assertEqual((len(self.primary.requests), len(self.fallback.requests)), (primary, fallback))

    def assert_receipt(self, response, state, actual=None, ordinal=1):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"attempt": ordinal, "state": state, "actual_cents": actual})


class GatewayHTTPTests(GatewayHTTPHarness, TestCase):
    def test_committed_hold_precedes_send_and_settles_once(self):
        self.initialize()
        proxy = f"http://127.0.0.1:{self.fallback.server_port}"
        self.env.update(http_proxy=proxy, HTTP_PROXY=proxy, ALL_PROXY=proxy, NO_PROXY="", no_proxy="")
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_receipt(self.dispatch(request_id), "settled", 6)
        self.assert_received(self.primary, 0, request_id, "success", 1, PRIMARY, (10, 10))
        self.assert_receipt(self.dispatch(request_id), "settled", 6)
        self.assert_denial(self.dispatch(request_id, "fallback"), 409, "attempt_conflict")
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT actual FROM usage_events"), [(6,)])

    def test_auth_origin_and_destination_override_denials_send_nothing(self):
        self.initialize()
        self.start_api()
        self.assertEqual(self.dispatch().status_code, 401)
        self.login()
        self.assertEqual(self.dispatch(origin=False).status_code, 403)
        self.assertEqual(self.dispatch(destination="http://127.0.0.1:1234").status_code, 422)
        self.assert_counts(0)

    def test_project_budget_denial_sends_nothing_even_with_cheaper_fallback(self):
        self.initialize(project=7, session=20)
        self.start_api()
        self.login()
        self.assert_denial(self.dispatch(scenario="fallback"), 429, "budget_exceeded", "project")
        self.assert_counts(0)

    def test_session_budget_denial_sends_nothing(self):
        self.initialize(project=20, session=9)
        self.start_api()
        self.login()
        self.assert_denial(self.dispatch(), 429, "budget_exceeded", "session")
        self.assert_counts(0)

    def test_unauthorized_scope_sends_nothing(self):
        self.initialize(scope=Scope("different-project", "different-session"))
        self.start_api()
        self.login()
        self.assert_denial(self.dispatch(), 403, "scope_invalid")
        self.assert_counts(0)

    def test_missing_and_locked_storage_send_nothing(self):
        self.start_api()
        self.login()
        self.assert_denial(self.dispatch(), 503, "budget_unverifiable")
        self.assertFalse(self.path.exists())
        self.initialize()
        with closing(connect(self.path)) as db:
            db.execute("BEGIN IMMEDIATE")
            self.assert_denial(self.dispatch(), 503, "budget_unverifiable")
        self.assert_counts(0)
        self.assertEqual(rows(self.path, "SELECT COUNT(*) FROM attempts"), [(0,)])

    def test_missing_or_corrupt_meter_data_never_settles(self):
        self.initialize(project=80, session=80)
        self.start_api()
        self.login()
        replies = (
            lambda key: dumps({"attempt_id": key}).encode(),
            lambda key: dumps({"attempt_id": key, "actual_cents": None}).encode(),
            lambda key: dumps({"attempt_id": key, "actual_cents": "6"}).encode(),
            lambda key: dumps({"attempt_id": key, "actual_cents": True}).encode(),
            lambda key: dumps({"attempt_id": key + "/wrong", "actual_cents": 6}).encode(),
            lambda key: b'{"actual_cents":',
            lambda key: dumps({"attempt_id": key, "actual_cents": 6}).encode() + b" " * MAX_RESPONSE_BYTES,
            lambda key: dumps({"attempt_id": key, "actual_cents": 6}).encode()[:-1] + b', "actual_cents": 0}',
        )
        for index, reply in enumerate(replies):
            with self.subTest(index=index):
                self.primary.reply = lambda request: (200, reply(request["attempt_id"]), {})
                request_id = uuid4()
                self.assert_receipt(self.dispatch(request_id), "pending_usage")
                self.assert_receipt(self.dispatch(request_id), "pending_usage")
                balance = (index + 1) * 10
                self.assert_received(self.primary, index, request_id, "success", 1, PRIMARY, (balance, balance))
        self.assert_counts(8)
        self.assertEqual(rows(self.path, "SELECT SUM(ceiling), SUM(actual) FROM attempts"), [(80, None)])
        self.assertEqual(rows(self.path, "SELECT COUNT(*) FROM usage_events"), [(0,)])

    def test_disconnect_after_receipt_keeps_hold_across_process_restart(self):
        self.initialize()
        self.primary.reply = lambda request: None
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_receipt(self.dispatch(request_id, "retry"), "pending_usage")
        self.assert_received(self.primary, 0, request_id, "retry", 1, PRIMARY, (10, 10))
        self.stop(self.process)
        self.start_api()
        self.login()
        self.assert_receipt(self.dispatch(request_id, "retry"), "pending_usage")
        self.assert_denial(self.dispatch(), 429, "budget_exceeded", "project")
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT ceiling, actual FROM attempts"), [(10, None)])
        self.assertEqual(rows(self.path, "SELECT COUNT(*) FROM usage_events"), [(0,)])

    def test_redirect_is_not_followed_or_treated_as_fallback(self):
        self.initialize(project=17, session=17)
        self.primary.reply = lambda request: (
            307, b"", {"Location": f"http://127.0.0.1:{self.fallback.server_port}/dispatch"},
        )
        self.start_api()
        self.login()
        self.assert_receipt(self.dispatch(scenario="fallback"), "pending_usage")
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT ceiling, actual FROM attempts"), [(10, None)])

    def test_explicit_retry_buys_a_new_attempt_after_verified_zero(self):
        self.initialize()
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_receipt(self.dispatch(request_id, "retry"), "settled", 6, ordinal=2)
        for ordinal in (1, 2):
            self.assert_received(self.primary, ordinal - 1, request_id, "retry", ordinal, PRIMARY, (10, 10))
        self.assert_receipt(self.dispatch(request_id, "retry"), "settled", 0)
        self.assert_counts(2)
        self.assertEqual(rows(self.path, "SELECT ordinal, actual FROM usage_events ORDER BY ordinal"), [(1, 0), (2, 6)])

    def test_retry_is_denied_if_the_new_attempt_no_longer_fits(self):
        self.initialize()

        def lower_cap(request):
            with closing(connect(self.path)) as db, db:
                db.execute("UPDATE projects SET daily_limit = 9")
            return self.primary.meter_reply(request)

        self.primary.reply = lower_cap
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_denial(self.dispatch(request_id, "retry"), 429, "budget_exceeded", "project")
        self.assert_received(self.primary, 0, request_id, "retry", 1, PRIMARY, (10, 10))
        self.assert_receipt(self.dispatch(request_id, "retry"), "settled", 0)
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT ordinal, actual FROM usage_events"), [(1, 0)])

    def test_fallback_reserves_at_its_own_listener_while_first_hold_remains(self):
        self.initialize(project=17, session=17)
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_receipt(self.dispatch(request_id, "fallback"), "settled", 6, ordinal=2)
        self.assert_received(self.primary, 0, request_id, "fallback", 1, PRIMARY, (10, 10))
        self.assert_received(self.fallback, 0, request_id, "fallback", 2, SECONDARY, (17, 17))
        self.assert_receipt(self.dispatch(request_id, "fallback"), "pending_usage")
        self.assert_counts(1, 1)
        self.assertEqual(rows(self.path, "SELECT ceiling, actual FROM attempts ORDER BY ordinal"), [(10, None), (7, 6)])

    def test_fallback_listener_receives_nothing_when_its_hold_is_denied(self):
        self.initialize(project=17, session=16)
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_denial(self.dispatch(request_id, "fallback"), 429, "budget_exceeded", "session")
        self.assert_received(self.primary, 0, request_id, "fallback", 1, PRIMARY, (10, 10))
        self.assert_receipt(self.dispatch(request_id, "fallback"), "pending_usage")
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT ceiling, actual FROM attempts"), [(10, None)])

    def test_overrun_suspends_route_and_both_budget_scopes(self):
        self.initialize(project=100, session=100)
        self.start_api()
        self.login()
        request_id = uuid4()
        self.assert_receipt(self.dispatch(request_id, "overrun"), "settled", 13)
        self.assert_denial(self.dispatch(scenario="fallback"), 423, "budget_suspended")
        self.assert_receipt(self.dispatch(request_id, "overrun"), "settled", 13)
        self.assert_counts(1)
        self.assertEqual(rows(self.path, "SELECT actual FROM usage_events"), [(13,)])
        self.assertEqual(rows(self.path, "SELECT suspended FROM projects"), [(1,)])
        self.assertEqual(rows(self.path, "SELECT suspended FROM qa_sessions"), [(1,)])
        self.assertEqual(rows(self.path, "SELECT route FROM suspended_routes"), [(PRIMARY.name,)])


class FixtureConfigurationTests(TestCase):
    def test_rejects_missing_ports_and_non_port_destinations(self):
        for invalid in (None, "", "0", "65536", "localhost", "127.0.0.1:1234", "https://example.invalid"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                LoopbackFixtureProvider(invalid, "1235")
        with self.assertRaises(ValueError):
            LoopbackFixtureProvider("1235", "1235")
