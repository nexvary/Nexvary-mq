"""Manage local gateway authorization as the owner of the private ledger."""

import argparse
import os
import stat
from pathlib import Path

from .budget import ACCESS_CHANGES, BudgetError, Ledger, Scope


def private_ledger(path: Path) -> Path:
    path = path.resolve(strict=True)
    file_info, parent_info = path.stat(), path.parent.stat()
    if (
        not stat.S_ISREG(file_info.st_mode) or file_info.st_uid != os.geteuid()
        or parent_info.st_uid != os.geteuid() or file_info.st_mode & 0o077 or parent_info.st_mode & 0o077
    ):
        raise ValueError("The ledger and parent directory must be private and service-owned.")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("upgrade")
    scope = commands.add_parser("add-scope")
    scope.add_argument("project")
    scope.add_argument("session")
    scope.add_argument("--project-cents", type=int, required=True)
    scope.add_argument("--session-cents", type=int, required=True)
    for action in ACCESS_CHANGES:
        command = commands.add_parser(action)
        command.add_argument("principal")
        command.add_argument("project")
        if action.endswith("-session"):
            command.add_argument("session")

    args = parser.parse_args()
    try:
        ledger = Ledger(private_ledger(args.ledger))
        if args.command == "upgrade":
            ledger.upgrade_access()
        elif args.command == "add-scope":
            ledger.add_scope(
                Scope(args.project, args.session), daily_limit=args.project_cents,
                lifetime_limit=args.session_cents,
            )
        else:
            ledger.change_access(
                args.command, args.principal, args.project, getattr(args, "session", None),
                admin_uid=os.geteuid(),
            )
    except (BudgetError, OSError, ValueError):
        parser.exit(1, "Gateway access change rejected. Check ledger version, permissions and scope.\n")


if __name__ == "__main__":
    main()
