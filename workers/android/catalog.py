"""Import an approved APK and typed scenarios into a private Android catalog."""

import argparse
import hashlib
import json
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import smoke
from .scenario import IDENTIFIER, Scenario, read_scenario, unique_fields

SCOPE_ID = r"[a-z0-9][a-z0-9_-]{0,63}"
DIGEST = r"[0-9a-f]{64}"
MAX_SCENARIOS = 16
MAX_MANIFEST_BYTES = 8192


@dataclass(frozen=True)
class CatalogRelease:
    apk: Path
    apk_sha256: str
    package: str
    activity: str
    scenarios: dict[str, tuple[Scenario, bytes]]


def matches(value: object, pattern: str) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def private_directory(path: Path) -> None:
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("private_catalog_required")


def import_release(root: Path, args: argparse.Namespace) -> None:
    private_directory(root)
    if not all(matches(item, SCOPE_ID) for item in (args.project, args.session, args.release)):
        raise ValueError("invalid_catalog_id")
    if not matches(args.apk_sha256, DIGEST) or not 1 <= len(args.scenario) <= MAX_SCENARIOS:
        raise ValueError("invalid_catalog_input")
    if not matches(args.package, smoke.PACKAGE) or not matches(args.activity.replace("$", "_"), smoke.PACKAGE):
        raise ValueError("invalid_apk_identity")

    target = root / args.release
    if target.exists() or target.is_symlink():
        raise ValueError("catalog_release_exists")
    with tempfile.TemporaryDirectory(prefix=".intake-", dir=root) as scratch:
        home = Path(scratch)
        stage = home / "release"
        stage.mkdir(mode=0o700)
        apk = stage / "app.apk"
        if smoke.stage_apk(args.apk, apk) != args.apk_sha256:
            raise ValueError("apk_digest_mismatch")

        commands = smoke.Commands(home, {"commands": []})
        metadata = smoke.apk_metadata(args, commands, apk)
        scenarios = {}
        scenario_dir = stage / "scenarios"
        scenario_dir.mkdir(mode=0o700)
        for path in args.scenario:
            scenario, data = read_scenario(path)
            if (
                scenario.id in scenarios or scenario.package != args.package
                or scenario.version_code != metadata["version_code"]
            ):
                raise ValueError("scenario_catalog_mismatch")
            scenarios[scenario.id] = hashlib.sha256(data).hexdigest()
            scenario_file = scenario_dir / f"{scenario.id}.json"
            scenario_file.write_bytes(data)
            scenario_file.chmod(0o400)

        manifest = {
            "schema": 1, "project": args.project, "session": args.session,
            "package": args.package, "activity": args.activity, "version_code": metadata["version_code"],
            "apk_sha256": args.apk_sha256, "scenarios": scenarios,
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
        apk.chmod(0o400)
        (stage / "manifest.json").chmod(0o400)
        # The completed directory is nonempty, so rename cannot replace another
        # successfully published release even if two administrators race.
        stage.rename(target)


def load_release(path: Path, project: str, session: str) -> CatalogRelease:
    private_directory(path)
    fd = os.open(path / "manifest.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise ValueError("invalid_catalog_manifest")
        data = file.read(MAX_MANIFEST_BYTES + 1)
    if len(data) > MAX_MANIFEST_BYTES:
        raise ValueError("invalid_catalog_manifest")
    manifest = json.loads(data, object_pairs_hook=unique_fields)
    required = {"schema", "project", "session", "package", "activity", "version_code", "apk_sha256", "scenarios"}
    if (
        not isinstance(manifest, dict) or manifest.keys() != required
        or type(manifest["schema"]) is not int or manifest["schema"] != 1
        or (manifest["project"], manifest["session"]) != (project, session)
        or not matches(manifest["apk_sha256"], DIGEST)
        or not isinstance(manifest["scenarios"], dict)
        or not 1 <= len(manifest["scenarios"]) <= MAX_SCENARIOS
        or not all(matches(key, IDENTIFIER) and matches(value, DIGEST)
                   for key, value in manifest["scenarios"].items())
        or type(manifest["version_code"]) is not int
        or not 1 <= manifest["version_code"] <= 2147483647
        or not matches(manifest["package"], smoke.PACKAGE)
        or not matches(manifest["activity"], r"[A-Za-z0-9_.$]+")
    ):
        raise ValueError("invalid_catalog_manifest")

    scenarios = {}
    scenario_dir = path / "scenarios"
    private_directory(scenario_dir)
    for identifier, digest in manifest["scenarios"].items():
        scenario, payload = read_scenario(scenario_dir / f"{identifier}.json")
        if (
            scenario.id != identifier
            or scenario.package != manifest["package"]
            or scenario.version_code != manifest["version_code"]
            or hashlib.sha256(payload).hexdigest() != digest
        ):
            raise ValueError("scenario_catalog_mismatch")
        scenarios[identifier] = scenario, payload

    return CatalogRelease(
        apk=path / "app.apk", apk_sha256=manifest["apk_sha256"],
        package=manifest["package"], activity=manifest["activity"], scenarios=scenarios,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--apk", type=Path, required=True)
    parser.add_argument("--apk-sha256", required=True)
    parser.add_argument("--aapt", type=Path, required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--activity", required=True)
    parser.add_argument("--scenario", type=Path, action="append", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        args.aapt = args.aapt.resolve(strict=True)
        import_release(args.root, args)
    except (OSError, ValueError, smoke.SmokeError):
        parser.exit(1, "Catalog intake failed. Check the scope, approved APK and scenario inputs.\n")


if __name__ == "__main__":
    main()
