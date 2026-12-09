"""Run the operator-approved Android catalog behind a private Unix socket."""

import argparse
import base64
import fcntl
import hashlib
import json
import os
import shutil
import signal
import socketserver
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4

from . import smoke
from .catalog import load_release
from .device_monitor import DeviceMonitor, PROBE_DEADLINE_S
from .scenario import read_scenario

RUN_STATES = {0: "passed", 1: "failed", 124: "timed_out", 130: "cancelled"}
MAX_HISTORY = 100
MAX_SCREEN_BYTES = 4 * 1024 * 1024
MAX_REPORT_BYTES = 256 * 1024


class Rejected(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


class Worker:
    def __init__(self, args):
        self.args = args
        self.active = None
        self.catalog = dict(getattr(args, "approved_scenarios", {}))
        for path in args.scenario or ():
            scenario, payload = read_scenario(path)
            if scenario.id in self.catalog or scenario.package != args.package:
                raise ValueError("invalid_catalog")
            self.catalog[scenario.id] = (scenario, payload)
        if len(self.catalog) > 16 or len({spec.version_code for spec, _ in self.catalog.values()}) != 1:
            raise ValueError("invalid_catalog")
        if not args.evidence.exists():
            args.evidence.mkdir(mode=0o700)
        info = args.evidence.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("private_store_required")
        self.lock = (args.evidence / "worker.lock").open("ab")
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.db = sqlite3.connect(args.evidence / "runs.sqlite3")
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS binding (scope TEXT PRIMARY KEY)")
            binding = json.dumps([args.project, args.session])
            existing = self.db.execute("SELECT scope FROM binding").fetchone()
            if existing is None:
                self.db.execute("INSERT INTO binding VALUES (?)", (binding,))
            elif existing["scope"] != binding:
                raise ValueError("store_scope_mismatch")
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, scenario TEXT NOT NULL, status TEXT NOT NULL,
                    created INTEGER NOT NULL, report TEXT
                )
            """)
        self.needs_recovery = bool(self.db.execute(
            "SELECT 1 FROM runs WHERE status IN ('running','cancelling','recovery_required')"
        ).fetchone())
        self.monitor = DeviceMonitor(self.check_device)

    def check_device(self):
        report = smoke.worker_report(self.args)
        deadline = time.monotonic() + PROBE_DEADLINE_S

        def check_deadline():
            if time.monotonic() >= deadline:
                raise smoke.SmokeError("device_probe_timeout")

        try:
            with tempfile.TemporaryDirectory(prefix="mq-device-check-", dir="/tmp") as home:
                commands = smoke.Commands(home, report, check_deadline)
                adb, _ = smoke.prepare_device(self.args, commands, report)
                smoke.device_properties(adb, report)
                check_deadline()
        except (smoke.SmokeError, OSError):
            return None
        return {key: report["device"][key] for key in ("model", "android_release", "api_level", "avd_name")}

    def current(self, identifier):
        try:
            identifier = str(UUID(identifier))
        except (ValueError, TypeError, AttributeError):
            raise Rejected(404, "run_unknown") from None
        row = self.db.execute("SELECT * FROM runs WHERE id = ?", (identifier,)).fetchone()
        if row is None:
            raise Rejected(404, "run_unknown")
        return row

    def start(self, scenario_id):
        if self.active or self.needs_recovery:
            raise Rejected(409, "worker_busy")
        if scenario_id not in self.catalog:
            raise Rejected(404, "scenario_unknown")
        if self.db.execute("SELECT count(*) FROM runs").fetchone()[0] >= MAX_HISTORY:
            raise Rejected(409, "retention_limit")
        stored = sum(path.stat().st_size for path in self.args.evidence.glob("*/step-*.png"))
        if stored > 192 * 1024 * 1024 or shutil.disk_usage(self.args.evidence).free < 96 * 1024 * 1024:
            raise Rejected(409, "evidence_storage_limit")
        if self.monitor.observation().status != "online":
            raise Rejected(503, "device_unavailable")
        args = self.args
        run_id = str(uuid4())
        evidence = args.evidence / run_id
        path = args.evidence / f"{run_id}.json"
        with path.open("xb") as file:
            file.write(self.catalog[scenario_id][1])
        with self.db:
            self.db.execute(
                "INSERT INTO runs(id, scenario, status, created) VALUES (?, ?, 'running', ?)",
                (run_id, scenario_id, int(time.time())),
            )
        try:
            runner = subprocess.Popen([
                sys.executable, "-m", "workers.android.run_scenario",
                "--adb", str(args.adb), "--aapt", str(args.aapt),
                "--adb-port", str(args.adb_port), "--serial", args.serial,
                "--avd-name", args.avd_name, "--apk", str(args.apk),
                "--apk-sha256", args.apk_sha256, "--package", args.package,
                "--activity", args.activity, "--scenario", str(path),
                "--evidence", str(evidence),
                "--install-timeout-s", str(args.install_timeout_s),
                "--uninstall-timeout-s", str(args.uninstall_timeout_s),
                "--hierarchy-timeout-s", str(args.hierarchy_timeout_s),
            ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env={"HOME": str(args.evidence), "PATH": os.defpath, "LANG": "C"})
        except OSError:
            with self.db:
                self.db.execute("UPDATE runs SET status = 'error' WHERE id = ?", (run_id,))
            raise Rejected(503, "worker_unavailable") from None
        self.active = run_id, runner
        return {"id": run_id}

    def finish(self):
        if not self.active:
            return
        run_id, runner = self.active
        code = runner.poll()
        if code is None:
            return
        status = RUN_STATES.get(code, "error")
        payload = None
        try:
            with (self.args.evidence / run_id / "report.json").open("rb") as file:
                payload = file.read(MAX_REPORT_BYTES + 1)
            if len(payload) > MAX_REPORT_BYTES:
                raise ValueError
            report = json.loads(payload)
            if report["status"] != status:
                raise ValueError
            if report["cleanup"]["status"] == "failed":
                self.needs_recovery = True
        except (OSError, ValueError, KeyError, TypeError):
            self.needs_recovery = True
            payload, status = None, "error"
        with self.db:
            persisted = "recovery_required" if self.needs_recovery else status
            self.db.execute("UPDATE runs SET status = ?, report = ? WHERE id = ?", (persisted, payload, run_id))
        self.active = None

    def overview(self, offset):
        version = next(iter(self.catalog.values()))[0].version_code
        rows = self.db.execute(
            "SELECT id, scenario, status, created FROM runs ORDER BY created DESC, rowid DESC LIMIT 21 OFFSET ?",
            (offset,),
        ).fetchall()
        observation = self.monitor.observation()
        return {
            "application": {"package": self.args.package, "version_code": version},
            "device": observation.device,
            "device_status": observation.status,
            "device_checked_at": observation.checked_at,
            "worker": "recovery_required" if self.needs_recovery else ("busy" if self.active else "ready"),
            "scenarios": sorted(self.catalog),
            "runs": [dict(row) for row in rows[:20]],
            "next_offset": offset + 20 if len(rows) > 20 else None,
        }

    def report(self, row):
        if row["report"] is None:
            raise Rejected(404, "report_unavailable")
        report = json.loads(row["report"])
        report.pop("commands", None)
        report["device"].pop("serial", None)
        report["device"].pop("transport_id", None)
        return report

    def evidence(self, row, filename):
        report = self.report(row)
        for step in report["steps"]:
            screenshot = step.get("screenshot")
            if screenshot and screenshot["path"] == filename:
                try:
                    with (self.args.evidence / row["id"] / filename).open("rb") as file:
                        image = file.read(MAX_SCREEN_BYTES + 1)
                except OSError:
                    raise Rejected(404, "evidence_unavailable") from None
                if len(image) > MAX_SCREEN_BYTES or hashlib.sha256(image).hexdigest() != screenshot["sha256"]:
                    raise Rejected(409, "evidence_integrity")
                return {"png": base64.b64encode(image).decode("ascii")}
        raise Rejected(404, "evidence_unavailable")

    def dispatch(self, message):
        if not isinstance(message, dict) or message.get("scope") != [self.args.project, self.args.session]:
            raise Rejected(403, "scope_denied")
        action = message.get("action")
        if action == "overview":
            offset = message.get("offset", 0)
            if type(offset) is not int or not 0 <= offset < MAX_HISTORY:
                raise Rejected(400, "invalid_offset")
            return self.overview(offset)
        if action == "start" and isinstance(message.get("scenario"), str):
            return self.start(message["scenario"])
        row = self.current(message.get("run"))
        if action == "report":
            return self.report(row)
        if action == "evidence":
            return self.evidence(row, message.get("filename"))
        if action == "cancel":
            if row["status"] == "cancelling":
                return {"status": "cancelling"}
            if not self.active or self.active[0] != row["id"] or row["status"] != "running":
                raise Rejected(409, "run_not_active")
            self.active[1].terminate()
            with self.db:
                self.db.execute("UPDATE runs SET status = 'cancelling' WHERE id = ?", (row["id"],))
            return {"status": "cancelling"}
        raise Rejected(400, "unsupported_operation")


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(4)
        try:
            data = self.rfile.readline(4097)
            if len(data) > 4096:
                raise Rejected(400, "request_limit")
            result = self.server.worker.dispatch(json.loads(data))
            reply = {"status": 200, "result": result}
        except Rejected as error:
            reply = {"status": error.status, "result": {"code": error.code}}
        except (ValueError, RecursionError):
            reply = {"status": 400, "result": {"code": "invalid_request"}}
        except (OSError, sqlite3.Error):
            reply = {"status": 503, "result": {"code": "worker_unavailable"}}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass


class Server(socketserver.UnixStreamServer):
    def service_actions(self):
        self.worker.finish()
        self.worker.monitor.refresh(idle=self.worker.active is None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    smoke.add_worker_arguments(parser, require_apk=False, scenario_cleanup=True)
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--scenario", type=Path, action="append")
    parser.add_argument("--catalog-release", type=Path)
    args = parser.parse_args()
    explicit = ("apk", "apk_sha256", "package", "activity")
    if args.catalog_release is not None:
        if args.scenario or any(getattr(args, name) is not None for name in explicit):
            parser.error("choose a catalog release or supply all explicit APK and scenario options")
        try:
            release = load_release(args.catalog_release, args.project, args.session)
        except (OSError, ValueError, RecursionError):
            parser.error("catalog release could not be verified for this scope")
        for name in explicit:
            setattr(args, name, getattr(release, name))
        args.approved_scenarios = release.scenarios
    elif not args.scenario or any(getattr(args, name) is None for name in explicit):
        parser.error("supply a catalog release or all explicit APK and scenario options")
    smoke.validate_worker_arguments(parser, args)
    os.umask(0o077)
    address = args.socket.absolute()
    parent = address.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
        parser.error("the socket directory must be worker-owned and protected against writes")
    worker = Worker(args)
    with Server(str(address), Handler) as server, closing(worker.db), worker.lock:
        server.worker = worker
        # Traversal of the operator-controlled socket directory limits peers.
        address.chmod(0o660)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        try:
            server.serve_forever(0.2)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                if worker.active:
                    runner = worker.active[1]
                    runner.terminate()
                    # Allow each bounded cleanup command and final report write.
                    runner.wait(timeout=args.uninstall_timeout_s + 17)
                    worker.finish()
            finally:
                worker.monitor.close()
                address.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
