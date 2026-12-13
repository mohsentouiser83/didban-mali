"""Restore a Compose backup into a separate environment and verify it.

Usage: .venv/bin/python scripts/restore.py --mode compose --input /path/to/didban-backup \
         --project didban-day0-restore --db-port 55441

The target must be a different Compose project with its own volumes; the
source installation is never written. Verification compares artifact
checksums, the schema version, row counts, and private files with the manifest
and checks that the restricted application role reaches a current schema.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from compose_ops import (  # noqa: E402
    DATABASE,
    OWNER_ROLE,
    PRIVATE_DIR,
    SOURCE_PROJECT,
    compose,
    private_listing,
    run,
    schema_version,
    sha256_file,
    table_counts,
)

APP_CHECK = (
    "from didban.persistence.database import get_engine;"
    "from didban.persistence.migrator import current_version, latest_version;"
    "c = get_engine().connect();"
    "assert current_version(c) == latest_version(), 'schema not current';"
    "print('app role ok', current_version(c))"
)


def _wait_healthy(project: str, env: dict[str, str]) -> None:
    for _ in range(60):
        status = run(["docker", "inspect", "-f", "{{.State.Health.Status}}", f"{project}-db-1"],
                     env=env).strip()
        if status == "healthy":
            return
        time.sleep(2)
    raise SystemExit("restore database did not become healthy")


def restore(source: Path, project: str, db_port: int) -> list[str]:
    if project == SOURCE_PROJECT:
        raise SystemExit("restore rehearsal must target a separate Compose project")
    source = source.expanduser().resolve()
    manifest = json.loads((source / "manifest.json").read_text("utf-8"))
    for name, meta in manifest["artifacts"].items():
        if sha256_file(source / name) != meta["sha256"]:
            raise SystemExit(f"checksum mismatch: {name}")

    env = {"DIDBAN_DB_PORT": str(db_port), "DIDBAN_API_PORT": str(db_port + 1000),
           "DIDBAN_WEB_PORT": str(db_port + 2000)}
    existing = run(["docker", "volume", "ls", "-q", "--filter", f"name=^{project}_"], env=env)
    if existing.strip():
        raise SystemExit(f"target project already has volumes; remove them first: {project}")

    run(compose(project, "up", "-d", "db"), env=env)
    _wait_healthy(project, env)
    with (source / "database.dump").open("rb") as handle:
        run(compose(project, "exec", "-T", "db", "pg_restore", "-U", OWNER_ROLE, "-d", DATABASE,
                    "--exit-on-error"), env=env, stdin=handle)
    with (source / "private.tar").open("rb") as handle:
        run(compose(project, "run", "--rm", "--no-deps", "-T", "--entrypoint", "tar", "api",
                    "-C", PRIVATE_DIR, "-xf", "-"), env=env, stdin=handle)

    problems: list[str] = []
    if schema_version(project, env) != manifest["schema_version"]:
        problems.append("schema version differs")
    if table_counts(project, env) != manifest["table_counts"]:
        problems.append("table row counts differ")
    if private_listing(project, env) != manifest["private_files"]:
        problems.append("private files differ")
    print(run(compose(project, "run", "--rm", "--no-deps", "-T", "api", "python", "-c", APP_CHECK),
              env=env).strip())
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["compose"], required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--db-port", type=int, default=55441)
    args = parser.parse_args()
    problems = restore(args.input, args.project, args.db_port)
    if problems:
        print("restore verification FAILED: " + "; ".join(problems))
        return 1
    print("restore verification passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
