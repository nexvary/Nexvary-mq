"""Durable cost accounting for the provider dispatch gateway."""

import logging
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Literal

LOGGER = logging.getLogger(__name__)
LEGACY_SCHEMA = 1
SCOPED_SCHEMA = 2
SUPPORTED_SCHEMAS = (LEGACY_SCHEMA, SCOPED_SCHEMA)
IDENTIFIER_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,63}$"
MAX_AMOUNT = 10**12
SECONDS_PER_DAY = 86_400
CURRENCY = "USD"

SCHEMA = (
    f"""CREATE TABLE projects (
        id TEXT PRIMARY KEY, currency TEXT NOT NULL,
        daily_limit INTEGER NOT NULL CHECK (daily_limit BETWEEN 0 AND {MAX_AMOUNT}),
        suspended INTEGER NOT NULL DEFAULT 0 CHECK (suspended IN (0, 1))
    ) STRICT""",
    f"""CREATE TABLE qa_sessions (
        project_id TEXT NOT NULL REFERENCES projects(id), id TEXT NOT NULL,
        lifetime_limit INTEGER NOT NULL CHECK (lifetime_limit BETWEEN 0 AND {MAX_AMOUNT}),
        suspended INTEGER NOT NULL DEFAULT 0 CHECK (suspended IN (0, 1)),
        PRIMARY KEY (project_id, id)
    ) STRICT""",
    """CREATE TABLE suspended_routes (route TEXT PRIMARY KEY) STRICT""",
    f"""CREATE TABLE attempts (
        project_id TEXT NOT NULL, session_id TEXT NOT NULL, request_id TEXT NOT NULL,
        ordinal INTEGER NOT NULL CHECK (ordinal > 0), payload_id TEXT NOT NULL,
        route TEXT NOT NULL, tariff TEXT NOT NULL, currency TEXT NOT NULL,
        ceiling INTEGER NOT NULL CHECK (ceiling BETWEEN 0 AND {MAX_AMOUNT}),
        project_day INTEGER NOT NULL, reserved_at INTEGER NOT NULL,
        dispatched_at INTEGER, actual INTEGER CHECK (actual BETWEEN 0 AND {MAX_AMOUNT}),
        last_event TEXT,
        PRIMARY KEY (project_id, session_id, request_id, ordinal),
        FOREIGN KEY (project_id, session_id) REFERENCES qa_sessions(project_id, id),
        CHECK ((actual IS NULL) = (last_event IS NULL)),
        CHECK (actual IS NULL OR dispatched_at IS NOT NULL)
    ) STRICT""",
    """CREATE INDEX attempts_by_project_day ON attempts(project_id, project_day)""",
    f"""CREATE TABLE usage_events (
        route TEXT NOT NULL, event_id TEXT NOT NULL,
        project_id TEXT NOT NULL, session_id TEXT NOT NULL, request_id TEXT NOT NULL,
        ordinal INTEGER NOT NULL, actual INTEGER NOT NULL CHECK (actual BETWEEN 0 AND {MAX_AMOUNT}),
        source TEXT NOT NULL, supersedes TEXT, recorded_at INTEGER NOT NULL,
        PRIMARY KEY (route, event_id),
        FOREIGN KEY (project_id, session_id, request_id, ordinal)
            REFERENCES attempts(project_id, session_id, request_id, ordinal)
    ) STRICT""",
)

ACCESS_SCHEMA = (
    """CREATE TABLE project_memberships (
        project_id TEXT NOT NULL REFERENCES projects(id), principal TEXT NOT NULL,
        PRIMARY KEY (project_id, principal)
    ) STRICT""",
    """CREATE TABLE session_grants (
        project_id TEXT NOT NULL, session_id TEXT NOT NULL, principal TEXT NOT NULL,
        PRIMARY KEY (project_id, session_id, principal),
        FOREIGN KEY (project_id, principal) REFERENCES project_memberships(project_id, principal)
            ON DELETE CASCADE,
        FOREIGN KEY (project_id, session_id) REFERENCES qa_sessions(project_id, id)
    ) STRICT""",
    """CREATE TABLE access_audit (
        id INTEGER PRIMARY KEY, action TEXT NOT NULL, principal TEXT NOT NULL,
        project_id TEXT NOT NULL, session_id TEXT, admin_uid INTEGER NOT NULL,
        recorded_at INTEGER NOT NULL
    ) STRICT""",
)

AccessAction = Literal["grant-project", "revoke-project", "grant-session", "revoke-session"]
ACCESS_CHANGES: dict[AccessAction, str] = {
    "grant-project": "INSERT INTO project_memberships(project_id, principal) VALUES (?, ?) "
                     "ON CONFLICT DO NOTHING",
    "revoke-project": "DELETE FROM project_memberships WHERE project_id = ? AND principal = ?",
    "grant-session": "INSERT INTO session_grants(project_id, session_id, principal) VALUES (?, ?, ?) "
                     "ON CONFLICT DO NOTHING",
    "revoke-session": "DELETE FROM session_grants WHERE project_id = ? AND session_id = ? AND principal = ?",
}

Reason = Literal[
    "budget_exceeded", "budget_unverifiable", "budget_suspended",
    "scope_invalid", "attempt_conflict", "usage_conflict", "access_denied", "receipt_not_found",
]
State = Literal["reserved", "pending_usage", "settled"]
BudgetScope = Literal["project", "session"]


class BudgetError(Exception):
    def __init__(self, reason: Reason, limit_scope: BudgetScope | None = None):
        super().__init__(reason)
        self.reason = reason
        self.limit_scope = limit_scope


@dataclass(frozen=True)
class Scope:
    project_id: str
    session_id: str


@dataclass(frozen=True)
class GatewayAccess:
    principal: str
    scope: Scope


@dataclass(frozen=True)
class Attempt:
    scope: Scope
    request_id: str
    ordinal: int
    payload_id: str
    route: str
    tariff: str
    ceiling: int
    currency: str = CURRENCY

    @property
    def key(self) -> tuple[str, str, str, int]:
        return self.scope.project_id, self.scope.session_id, self.request_id, self.ordinal

    @property
    def identity(self) -> tuple[str, str, str, int, str]:
        return self.payload_id, self.route, self.tariff, self.ceiling, self.currency


@dataclass(frozen=True)
class Usage:
    event_id: str
    actual: int
    source: str
    supersedes: str | None = None


@dataclass(frozen=True)
class Receipt:
    state: State
    actual: int | None = None


def valid_amount(value: int) -> bool:
    return type(value) is int and 0 <= value <= MAX_AMOUNT


class Ledger:
    def __init__(self, path: Path, *, clock: Callable[[], float] = time):
        self.uri = path.absolute().as_uri()
        self.clock = clock

    @contextmanager
    def _transaction(self, versions: tuple[int, ...] = SUPPORTED_SCHEMAS) -> Iterator[sqlite3.Connection]:
        # Every operation opens an independent connection. A RESERVED write lock
        # serializes the read/check/write cycle across processes on this host.
        mode = "rwc" if versions == (0,) else "rw"
        try:
            with closing(sqlite3.connect(f"{self.uri}?mode={mode}", uri=True,
                                         timeout=1.0, isolation_level=None)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("PRAGMA synchronous = FULL")
                db.execute("BEGIN IMMEDIATE")
                try:
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                    if version not in versions:
                        raise BudgetError("budget_unverifiable")
                    yield db
                    db.execute("COMMIT")
                finally:
                    if db.in_transaction:
                        db.execute("ROLLBACK")
        except sqlite3.Error as exc:
            raise BudgetError("budget_unverifiable") from exc

    def initialize(self, scope: Scope, *, daily_limit: int, lifetime_limit: int) -> None:
        if not valid_amount(daily_limit) or not valid_amount(lifetime_limit):
            raise ValueError(f"Limits must be integer cents between 0 and {MAX_AMOUNT}")
        with self._transaction((0,)) as db:
            for statement in SCHEMA:
                db.execute(statement)
            db.execute("INSERT INTO projects(id, currency, daily_limit) VALUES (?, ?, ?)",
                       (scope.project_id, CURRENCY, daily_limit))
            db.execute(
                "INSERT INTO qa_sessions(project_id, id, lifetime_limit) VALUES (?, ?, ?)",
                (scope.project_id, scope.session_id, lifetime_limit),
            )
            db.execute(f"PRAGMA user_version = {LEGACY_SCHEMA}")

    def upgrade_access(self) -> None:
        with self._transaction() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] == LEGACY_SCHEMA:
                for statement in ACCESS_SCHEMA:
                    db.execute(statement)
                db.execute(f"PRAGMA user_version = {SCOPED_SCHEMA}")

    def add_scope(self, scope: Scope, *, daily_limit: int, lifetime_limit: int) -> None:
        if not all(re.fullmatch(IDENTIFIER_PATTERN, name) for name in (scope.project_id, scope.session_id)):
            raise ValueError("Invalid scope identifier.")
        if not valid_amount(daily_limit) or not valid_amount(lifetime_limit):
            raise ValueError("Invalid budget limit.")
        with self._transaction((SCOPED_SCHEMA,)) as db:
            db.execute(
                "INSERT INTO projects(id, currency, daily_limit) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                (scope.project_id, CURRENCY, daily_limit),
            )
            existing = db.execute(
                "SELECT currency, daily_limit FROM projects WHERE id = ?", (scope.project_id,),
            ).fetchone()
            if tuple(existing) != (CURRENCY, daily_limit):
                raise ValueError("The project already has a different budget.")
            db.execute(
                "INSERT INTO qa_sessions(project_id, id, lifetime_limit) VALUES (?, ?, ?)",
                (scope.project_id, scope.session_id, lifetime_limit),
            )

    def change_access(
        self, action: AccessAction, principal: str, project_id: str,
        session_id: str | None = None, *, admin_uid: int,
    ) -> None:
        identifiers = [principal, project_id]
        if session_id is not None:
            identifiers.append(session_id)
        if not all(re.fullmatch(IDENTIFIER_PATTERN, name) for name in identifiers):
            raise ValueError("Invalid access identifier.")
        if action.endswith("-session") != (session_id is not None):
            raise ValueError("Only session actions require a session identifier.")
        params = (project_id, principal) if session_id is None else (project_id, session_id, principal)
        with self._transaction((SCOPED_SCHEMA,)) as db:
            db.execute(ACCESS_CHANGES[action], params)
            db.execute(
                """INSERT INTO access_audit(action, principal, project_id, session_id, admin_uid, recorded_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (action, principal, project_id, session_id, admin_uid, int(self.clock())),
            )

    @staticmethod
    def _require_access(db: sqlite3.Connection, access: GatewayAccess) -> None:
        granted = db.execute(
            """SELECT 1 FROM session_grants AS grant_row
               JOIN project_memberships AS member USING (project_id, principal)
               JOIN qa_sessions AS session ON session.project_id = grant_row.project_id
                                          AND session.id = grant_row.session_id
               WHERE grant_row.project_id = ? AND grant_row.session_id = ? AND grant_row.principal = ?""",
            (access.scope.project_id, access.scope.session_id, access.principal),
        ).fetchone()
        if granted is None:
            raise BudgetError("access_denied")

    def authorize_scope(self, access: GatewayAccess) -> None:
        """Admit an operation against the same project and QA session grants."""
        with self._transaction((SCOPED_SCHEMA,)) as db:
            self._require_access(db, access)

    def admit(self, attempt: Attempt, access: GatewayAccess) -> tuple[bool, Receipt]:
        """Order authorization, reservation and intent atomically with revocation."""
        if access.scope != attempt.scope:
            raise BudgetError("access_denied")
        with self._transaction((SCOPED_SCHEMA,)) as db:
            self._require_access(db, access)
            receipt = self._reserve(db, attempt)
            if receipt.state != "reserved":
                return False, receipt
            return self._claim(db, attempt)

    def receipt(self, access: GatewayAccess, request_id: str) -> Receipt:
        with self._transaction((SCOPED_SCHEMA,)) as db:
            self._require_access(db, access)
            row = db.execute(
                """SELECT * FROM attempts
                   WHERE project_id = ? AND session_id = ? AND request_id = ? AND ordinal = 1""",
                (access.scope.project_id, access.scope.session_id, request_id),
            ).fetchone()
            if row is None:
                raise BudgetError("receipt_not_found")
            return self._receipt(row)

    @staticmethod
    def _find(db: sqlite3.Connection, attempt: Attempt) -> sqlite3.Row | None:
        row = db.execute(
            """SELECT * FROM attempts
               WHERE project_id = ? AND session_id = ? AND request_id = ? AND ordinal = ?""",
            attempt.key,
        ).fetchone()
        if row is not None:
            stored = tuple(row[key] for key in ("payload_id", "route", "tariff", "ceiling", "currency"))
            if stored != attempt.identity:
                raise BudgetError("attempt_conflict")
        return row

    @staticmethod
    def _receipt(row: sqlite3.Row) -> Receipt:
        if row["actual"] is not None:
            return Receipt("settled", row["actual"])
        if row["dispatched_at"] is not None:
            return Receipt("pending_usage")
        return Receipt("reserved")

    @staticmethod
    def _check_balances(
        db: sqlite3.Connection, attempt: Attempt, day: int, additional: int,
    ) -> None:
        project_id, session_id = attempt.key[:2]
        limits = db.execute(
            """SELECT currency, daily_limit, lifetime_limit, projects.suspended AS project_suspended,
                      qa_sessions.suspended AS session_suspended
               FROM projects JOIN qa_sessions ON projects.id = qa_sessions.project_id
               WHERE projects.id = ? AND qa_sessions.id = ?""",
            (project_id, session_id),
        ).fetchone()
        if limits is None or limits["currency"] != attempt.currency:
            raise BudgetError("scope_invalid")
        if limits["project_suspended"] or limits["session_suspended"] or db.execute(
            "SELECT 1 FROM suspended_routes WHERE route = ?", (attempt.route,),
        ).fetchone():
            raise BudgetError("budget_suspended")

        project_used, session_used = db.execute(
            """SELECT COALESCE(SUM(CASE WHEN actual IS NULL THEN ceiling
                                       WHEN project_day = ? THEN actual ELSE 0 END), 0),
                      COALESCE(SUM(CASE WHEN session_id = ? THEN COALESCE(actual, ceiling)
                                       ELSE 0 END), 0)
               FROM attempts WHERE project_id = ?""",
            (day, session_id, project_id),
        ).fetchone()
        if project_used + additional > limits["daily_limit"]:
            raise BudgetError("budget_exceeded", "project")
        if session_used + additional > limits["lifetime_limit"]:
            raise BudgetError("budget_exceeded", "session")

    def reserve(self, attempt: Attempt) -> Receipt:
        with self._transaction((LEGACY_SCHEMA,)) as db:
            return self._reserve(db, attempt)

    def _reserve(self, db: sqlite3.Connection, attempt: Attempt) -> Receipt:
        if not valid_amount(attempt.ceiling):
            raise BudgetError("budget_unverifiable")
        existing = self._find(db, attempt)
        if existing is not None:
            return self._receipt(existing)
        now = int(self.clock())
        day = now // SECONDS_PER_DAY
        self._check_balances(db, attempt, day, attempt.ceiling)
        db.execute(
            """INSERT INTO attempts (
                   project_id, session_id, request_id, ordinal, payload_id, route, tariff,
                   ceiling, currency, project_day, reserved_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (*attempt.key, *attempt.identity, day, now),
        )
        return Receipt("reserved")

    def claim(self, attempt: Attempt) -> tuple[bool, Receipt]:
        """Return dispatch permission only to the transaction that records intent."""
        with self._transaction((LEGACY_SCHEMA,)) as db:
            return self._claim(db, attempt)

    def _claim(self, db: sqlite3.Connection, attempt: Attempt) -> tuple[bool, Receipt]:
        row = self._find(db, attempt)
        if row is None:
            raise BudgetError("budget_unverifiable")
        receipt = self._receipt(row)
        if receipt.state != "reserved":
            return False, receipt
        now = int(self.clock())
        self._check_balances(db, attempt, now // SECONDS_PER_DAY, 0)
        db.execute(
            """UPDATE attempts SET dispatched_at = ?
               WHERE project_id = ? AND session_id = ? AND request_id = ? AND ordinal = ?""",
            (now, *attempt.key),
        )
        return True, Receipt("pending_usage")

    def settle(self, attempt: Attempt, usage: Usage) -> Receipt:
        """Apply a trusted event or explicitly sequenced replacement of prior usage."""
        if not usage.event_id or not usage.source or not valid_amount(usage.actual):
            raise BudgetError("usage_conflict")
        with self._transaction() as db:
            row = self._find(db, attempt)
            if row is None or row["dispatched_at"] is None:
                raise BudgetError("usage_conflict")
            event = db.execute(
                """SELECT project_id, session_id, request_id, ordinal, actual, source, supersedes
                   FROM usage_events WHERE route = ? AND event_id = ?""",
                (attempt.route, usage.event_id),
            ).fetchone()
            data = (*attempt.key, usage.actual, usage.source, usage.supersedes)
            if event is not None:
                if tuple(event) != data:
                    raise BudgetError("usage_conflict")
                return self._receipt(row)
            if row["last_event"] != usage.supersedes:
                raise BudgetError("usage_conflict")
            db.execute(
                """INSERT INTO usage_events (
                       route, event_id, project_id, session_id, request_id, ordinal,
                       actual, source, supersedes, recorded_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (attempt.route, usage.event_id, *data, int(self.clock())),
            )
            db.execute(
                """UPDATE attempts SET actual = ?, last_event = ?
                   WHERE project_id = ? AND session_id = ? AND request_id = ? AND ordinal = ?""",
                (usage.actual, usage.event_id, *attempt.key),
            )
            if usage.actual > attempt.ceiling:
                db.execute("INSERT OR IGNORE INTO suspended_routes VALUES (?)", (attempt.route,))
                db.execute("UPDATE projects SET suspended = 1 WHERE id = ?", attempt.key[:1])
                db.execute(
                    "UPDATE qa_sessions SET suspended = 1 WHERE project_id = ? AND id = ?",
                    attempt.key[:2],
                )
        return Receipt("settled", usage.actual)


def audit(attempt: Attempt, decision: str, actual: int | None = None) -> None:
    LOGGER.info(
        "project=%s session=%s request=%s ordinal=%d route=%s decision=%s ceiling=%d actual=%s",
        *attempt.key, attempt.route, decision, attempt.ceiling, actual,
    )
