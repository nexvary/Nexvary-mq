from contextlib import closing
from pathlib import Path
from sqlite3 import OperationalError, connect
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from nexvary_mq.budget import Ledger, Receipt
from nexvary_mq.http_fixture_provider import read_fixture_token
from nexvary_mq.ledger_snapshot import copy_ledger
from nexvary_mq.local_provider import LOCAL_SCOPE
from test_budget import make_attempt


class SnapshotTests(TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.directory / "ledger"
        self.target = self.directory / "snapshot"
        self.ledger = Ledger(self.source)
        self.ledger.initialize(LOCAL_SCOPE, daily_limit=10, lifetime_limit=10)

    def test_backup_copies_committed_wal_and_excludes_uncommitted_writes(self):
        with closing(connect(self.source)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("SELECT COUNT(*) FROM projects").fetchone()
            attempt = make_attempt()
            self.ledger.reserve(attempt)
            self.ledger.claim(attempt)
            self.assertGreater(self.source.with_name("ledger-wal").stat().st_size, 0)
            writer.execute("UPDATE projects SET daily_limit = 1")
            copy_ledger(self.source, self.target)
            self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
            with closing(connect(self.target)) as restored:
                self.assertEqual(restored.execute("SELECT daily_limit FROM projects").fetchone(), (10,))
                self.assertEqual(restored.execute("PRAGMA journal_mode").fetchone(), ("delete",))
                self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(Ledger(self.target).reserve(attempt), Receipt("pending_usage"))

    def test_invalid_source_does_not_publish_and_existing_destination_is_preserved(self):
        invalid = self.directory / "invalid"
        with closing(connect(invalid)) as db:
            db.execute("CREATE TABLE unrelated (value INTEGER)")
        with self.assertRaises(ValueError):
            copy_ledger(invalid, self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.directory.glob(".ledger-*")))
        self.target.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            copy_ledger(self.source, self.target)
        self.assertEqual(self.target.read_bytes(), b"existing")

    def test_missing_source_creates_neither_file(self):
        missing = self.directory / "missing"
        with self.assertRaises(OperationalError):
            copy_ledger(missing, self.target)
        self.assertFalse(missing.exists())
        self.assertFalse(self.target.exists())

    def test_symlink_target_is_refused(self):
        missing = self.directory / "missing"
        self.target.symlink_to(missing)
        with self.assertRaises(FileExistsError):
            copy_ledger(self.source, self.target)
        self.assertTrue(self.target.is_symlink())
        self.assertFalse(missing.exists())


class FixtureTokenTests(TestCase):
    def test_only_private_synthetic_tokens_are_read(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        path = directory / "fixture-token"
        path.touch(mode=0o600)
        token = "mq-fixture-" + uuid4().hex
        path.write_text(token + "\n")
        self.assertEqual(read_fixture_token(path), token)
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            read_fixture_token(path)
        path.chmod(0o600)
        path.write_text("ordinary credential")
        with self.assertRaises(ValueError):
            read_fixture_token(path)
