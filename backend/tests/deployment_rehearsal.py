"""Exercise the gateway in fresh, offline Linux containers and emit redacted results."""

import errno
import hashlib
import hmac
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep

import httpx

from nexvary_mq.budget import Attempt, BudgetError, Ledger, Usage
from nexvary_mq.ledger_snapshot import copy_ledger
from nexvary_mq.local_provider import LOCAL_SCOPE, PRIMARY

GATEWAY_UID, WORKER_UID = 10001, 10002
SETTLED = "00000000-0000-4000-8000-000000000001"
PENDING = "00000000-0000-4000-8000-000000000002"
NEW_REQUEST = "00000000-0000-4000-8000-000000000003"
DISPATCH = "/api/operator/local-provider/dispatch"
METER = "loopback-fixture-meter"
TRANSFER = Path("/transfer/private")
PROXY = "http://127.0.0.1:9"


class FixtureHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        server = self.server
        server.received += 1
        if not hmac.compare_digest(self.headers.get("Authorization", ""), server.authorization):
            self.send_error(401)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/dispatch"
        assert set(body) == {"route", "scenario", "attempt_id"}
        server.authenticated += 1
        if body["scenario"] == "missing_usage":
            # A third listener shows whether a configured provider can expand
            # the destination allowlist through an HTTP redirect.
            self.send_response(307)
            self.send_header("Location", f"http://127.0.0.1:{server.trap_port}/dispatch")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = json.dumps({"attempt_id": body["attempt_id"], "actual_cents": 6}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


@contextmanager
def fixture(token, trap_port=0):
    with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as server:
        server.authorization = f"Bearer {token}"
        server.trap_port = trap_port
        server.received = server.authenticated = 0
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def gateway(path, log, token_file, primary, fallback):
    operator_token = secrets.token_urlsafe(32)
    with closing(socket.socket()) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        env = {
            "PATH": os.defpath,
            "NEXVARY_LOCAL_HTTP": "1",
            "NEXVARY_ORIGIN": origin,
            "NEXVARY_OPERATOR_TOKEN_SHA256": hashlib.sha256(operator_token.encode()).hexdigest(),
            "NEXVARY_LOCAL_PROVIDER_LEDGER": str(path),
            "NEXVARY_LOCAL_PROVIDER_HTTP_PORT": str(primary.server_port),
            "NEXVARY_LOCAL_PROVIDER_FALLBACK_HTTP_PORT": str(fallback.server_port),
            "NEXVARY_LOCAL_PROVIDER_FIXTURE_TOKEN_FILE": str(token_file),
            "HTTP_PROXY": PROXY,
            "ALL_PROXY": PROXY,
            "NO_PROXY": "",
        }
        command = (
            "import logging, sys, uvicorn; logging.basicConfig(level=logging.INFO); "
            "uvicorn.run('nexvary_mq.api:app', fd=int(sys.argv[1]))"
        )
        with log.open("wb") as output:
            process = subprocess.Popen(
                [sys.executable, "-B", "-c", command, str(listener.fileno())],
                pass_fds=(listener.fileno(),), env=env, stdout=output, stderr=output,
                user=GATEWAY_UID, group=GATEWAY_UID, extra_groups=[],
            )
    try:
        with httpx.Client(base_url=origin, trust_env=False, timeout=5) as client:
            deadline = monotonic() + 10
            while process.poll() is None and monotonic() < deadline:
                try:
                    if client.get("/healthz", timeout=0.2).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                sleep(0.05)
            else:
                raise RuntimeError("Gateway startup failed.")
            yield client, origin, operator_token, process.pid
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def verify_worker(token_file, gateway_pid, primary):
    code = """
import os, sys
from http.client import HTTPConnection
assert not any('PROVIDER' in name for name in os.environ)
for path in sys.argv[1:3]:
    try:
        with open(path, 'rb') as stream:
            stream.read(1)
    except PermissionError:
        continue
    except FileNotFoundError:
        # The command may run under procfs hidepid.
        assert path.startswith('/proc/')
        continue
    raise AssertionError('Worker could read gateway private data.')
connection = HTTPConnection('127.0.0.1', int(sys.argv[3]), timeout=2)
connection.request('POST', '/dispatch')
assert connection.getresponse().status == 401
connection.close()
"""
    subprocess.run(
        [sys.executable, "-B", "-c", code, str(token_file), f"/proc/{gateway_pid}/environ",
         str(primary.server_port)],
        user=WORKER_UID, group=WORKER_UID, extra_groups=[],
        env={"PATH": os.defpath}, check=True, timeout=10,
    )


def attempt(request_id, scenario="success"):
    return Attempt(
        LOCAL_SCOPE, request_id, 1, scenario, PRIMARY.name, PRIMARY.tariff, PRIMARY.ceiling,
    )


def state(path):
    with closing(sqlite3.connect(path)) as db:
        attempts = db.execute(
            """SELECT request_id, tariff, currency, ceiling, actual, dispatched_at IS NOT NULL
               FROM attempts ORDER BY request_id""",
        ).fetchall()
        events = db.execute(
            "SELECT request_id, actual, supersedes FROM usage_events ORDER BY request_id, rowid",
        ).fetchall()
        balances = db.execute(
            """SELECT
                 (SELECT daily_limit FROM projects WHERE id = 'local-project'),
                 (SELECT lifetime_limit FROM qa_sessions WHERE project_id = 'local-project' AND id = 'local-session'),
                 COALESCE(SUM(actual), 0),
                 COALESCE(SUM(CASE WHEN actual IS NULL THEN ceiling ELSE 0 END), 0)
               FROM attempts WHERE project_id = 'local-project' AND session_id = 'local-session'""",
        ).fetchone()
    return attempts, events, balances


def assert_baseline(path):
    assert state(path) == (
        [(SETTLED, "fixture-v1", "USD", 10, 6, 1), (PENDING, "fixture-v1", "USD", 10, None, 1)],
        [(SETTLED, 6, None)],
        (16, 16, 6, 10),
    )


def assert_no_route():
    assert {name for _, name in socket.if_nameindex()} == {"lo"}
    with closing(socket.socket()) as connection:
        connection.settimeout(1)
        # With only loopback this documentation-only address has no route.
        assert connection.connect_ex(("192.0.2.1", 443)) == errno.ENETUNREACH


def rehearse(phase, directory):
    assert_no_route()
    token = "mq-fixture-" + secrets.token_urlsafe(32)
    private = directory / "gateway"
    private.mkdir(mode=0o700)
    path = private / "ledger.sqlite3"
    token_file = private / "fixture-token"
    token_file.write_text(token + "\n")
    token_file.chmod(0o600)
    log = directory / "gateway.log"
    backup = TRANSFER / "snapshot.sqlite3"
    ledger = Ledger(path)

    with ExitStack() as stack:
        if phase == "source":
            TRANSFER.mkdir(mode=0o700)
            ledger.initialize(LOCAL_SCOPE, daily_limit=16, lifetime_limit=16)
            writer = stack.enter_context(closing(sqlite3.connect(path)))
            assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
            with writer:
                writer.execute("INSERT INTO projects VALUES ('other-project', 'USD', 16, 0)")
                writer.execute("INSERT INTO qa_sessions VALUES ('other-project', 'other-session', 16, 0)")
                writer.execute("INSERT INTO qa_sessions VALUES ('local-project', 'other-session', 16, 0)")
        else:
            assert not path.exists()
            copy_ledger(backup, path)
            assert_baseline(path)
            backup_hash = hashlib.sha256(backup.read_bytes()).digest()
        for file in (private, *private.iterdir()):
            os.chown(file, GATEWAY_UID, GATEWAY_UID)

        trap = stack.enter_context(fixture(token))
        fallback = stack.enter_context(fixture(token))
        primary = stack.enter_context(fixture(token, trap.server_port))
        client, origin, operator_token, gateway_pid = stack.enter_context(
            gateway(path, log, token_file, primary, fallback),
        )

        def dispatch(request_id, scenario="success", **fields):
            return client.post(
                DISPATCH, headers={"Origin": origin},
                json={"request_id": request_id, "scenario": scenario, **fields},
            )

        assert dispatch(NEW_REQUEST).status_code == 401
        assert client.post("/api/session", headers={
            "Origin": origin, "Authorization": f"Bearer {operator_token}",
        }).status_code == 204
        assert dispatch(NEW_REQUEST, project_id="other-project").status_code == 422
        assert dispatch(NEW_REQUEST, session_id="other-session").status_code == 422
        assert dispatch(NEW_REQUEST, destination=f"http://127.0.0.1:{trap.server_port}/dispatch").status_code == 422
        assert primary.received == fallback.received == trap.received == 0

        settled = dispatch(SETTLED)
        assert settled.status_code == 200 and settled.json()["actual_cents"] == 6
        pending = dispatch(PENDING, "missing_usage")
        assert pending.status_code == 200 and pending.json()["state"] == "pending_usage"
        assert dispatch(NEW_REQUEST).status_code == 429
        assert_baseline(path)
        expected_sends = 2 if phase == "source" else 0
        assert primary.received == primary.authenticated == expected_sends
        assert fallback.received == trap.received == 0

        settled_attempt = attempt(SETTLED)
        event_id = "/".join(map(str, settled_attempt.key))
        original_event = Usage(event_id, 6, METER)
        assert ledger.settle(settled_attempt, original_event).actual == 6
        assert_baseline(path)
        if phase == "source":
            assert path.with_name("ledger.sqlite3-wal").stat().st_size > 0
            copy_ledger(path, backup)
            assert_baseline(backup)
        else:
            correction = Usage("fixture-correction-1", 5, "fixture-billing-v1", supersedes=event_id)
            try:
                ledger.settle(replace(settled_attempt, tariff="unmatched"), correction)
            except BudgetError as exc:
                assert exc.reason == "attempt_conflict"
            else:
                raise AssertionError("A mismatched tariff accepted a correction.")
            assert ledger.settle(settled_attempt, correction).actual == 5
            assert ledger.settle(settled_attempt, original_event).actual == 5
            assert ledger.settle(settled_attempt, correction).actual == 5
            assert state(path)[2] == (16, 16, 5, 10)
            assert dispatch(NEW_REQUEST).status_code == 429
            evidence = Usage("fixture-late-usage-1", 4, "fixture-billing-v1")
            assert ledger.settle(attempt(PENDING, "missing_usage"), evidence).actual == 4
            assert dispatch(PENDING, "missing_usage").json()["actual_cents"] == 4
            assert state(path)[2] == (16, 16, 9, 0)
            assert len(state(path)[1]) == 3
            assert primary.received == fallback.received == trap.received == 0
            assert hashlib.sha256(backup.read_bytes()).digest() == backup_hash

        verify_worker(token_file, gateway_pid, primary)
        assert primary.received == expected_sends + 1 and primary.authenticated == expected_sends

    result = {
        "phase": phase, "interfaces": ["lo"], "unauthorized_gateway_sends": 0,
        "authorized_fixture_requests": expected_sends, "redirect_target_requests": 0,
        "worker_fixture_status": 401, "restored_settled_replay_sends": 0 if phase == "restore" else None,
        "caps_cents": [16, 16], "checkpoint_cents": {"settled": 6, "held": 10},
        "final_settled_cents": 6 if phase == "source" else 9,
        "final_held_cents": 10 if phase == "source" else 0,
    }
    summary = json.dumps(result, sort_keys=True).encode()
    for material in (log.read_bytes(), path.read_bytes(), backup.read_bytes(), summary):
        assert token.encode() not in material and operator_token.encode() not in material
    if phase == "source":
        assert b"decision=" in log.read_bytes()
    print(summary.decode())


if __name__ == "__main__":
    [phase] = sys.argv[1:]
    if phase not in {"source", "restore"}:
        raise SystemExit("Expected source or restore.")
    with TemporaryDirectory() as work:
        directory = Path(work)
        directory.chmod(0o711)
        rehearse(phase, directory)
