"""Create or restore a new ledger file from a consistent SQLite snapshot."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

from .budget import SUPPORTED_SCHEMAS

COPY_TIMEOUT = 10


def copy_ledger(source: Path, destination: Path) -> None:
    """Copy committed state and publish the validated copy without overwriting."""
    parent = destination.parent.resolve(strict=True)
    directory = parent.stat()
    if not parent.is_dir() or directory.st_uid != os.geteuid() or directory.st_mode & 0o077:
        raise ValueError("Snapshot destination must be in a private service-owned directory.")
    destination = parent / destination.name
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Snapshot destination already exists.")
    deadline = monotonic() + COPY_TIMEOUT

    def check_time(_status: int, _remaining: int, _total: int) -> None:
        if monotonic() >= deadline:
            raise TimeoutError("SQLite snapshot timed out.")

    with NamedTemporaryFile(dir=parent, prefix=".ledger-", delete_on_close=False) as temporary:
        with (
            closing(sqlite3.connect(f"{source.absolute().as_uri()}?mode=ro", uri=True)) as original,
            closing(sqlite3.connect(temporary.name)) as copy,
        ):
            original.backup(copy, pages=128, progress=check_time, sleep=0.05)
            if copy.execute("PRAGMA user_version").fetchone()[0] not in SUPPORTED_SCHEMAS:
                raise ValueError("Unsupported ledger schema version.")
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Ledger integrity check failed.")
            if copy.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("Ledger foreign key check failed.")
            if copy.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise ValueError("Could not finalize a standalone ledger file.")
        os.fsync(temporary.fileno())
        # An exclusive link publishes the complete file even if another writer
        # creates the target while backup is running.
        os.link(temporary.name, destination)
        directory_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        copy_ledger(args.source, args.destination)
    except FileExistsError:
        parser.exit(1, "Ledger snapshot failed: destination already exists.\n")
    except (OSError, sqlite3.Error, ValueError):
        parser.exit(1, "Ledger snapshot failed: check paths, permissions and database integrity.\n")


if __name__ == "__main__":
    main()
