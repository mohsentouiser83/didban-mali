"""Shared helpers for Compose backup and restore. Commands never pass through a shell."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import IO

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PROJECT = "didban-mali"
OWNER_ROLE = "didban_owner"
DATABASE = "didban"
PRIVATE_DIR = "/data/private"

# Listing used to compare private files between source and restored volumes.
LIST_PRIVATE_FILES = (
    f"cd {PRIVATE_DIR} && find . -type f -print0 | sort -z | xargs -0 -r sha256sum"
)


def compose(project: str, *args: str) -> list[str]:
    return ["docker", "compose", "-p", project, *args]


def run(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    stdin: IO[bytes] | None = None,
    stdout: IO[bytes] | None = None,
) -> str:
    merged = {**os.environ, **(env or {})}
    result = subprocess.run(  # noqa: S603
        command,
        cwd=REPO_ROOT,
        env=merged,
        stdin=stdin,
        stdout=stdout if stdout is not None else subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"command failed ({result.returncode}): {' '.join(command)}\n{detail}")
    return "" if stdout is not None else result.stdout.decode("utf-8")


def psql(project: str, sql: str, env: dict[str, str] | None = None) -> str:
    return run(
        compose(project, "exec", "-T", "db", "psql", "-v", "ON_ERROR_STOP=1", "-At",
                "-U", OWNER_ROLE, "-d", DATABASE, "-c", sql),
        env=env,
    ).strip()


def schema_version(project: str, env: dict[str, str] | None = None) -> str:
    return psql(project, "SELECT max(version) FROM schema_migrations", env)


def table_counts(project: str, env: dict[str, str] | None = None) -> dict[str, int]:
    tables = psql(
        project,
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename",
        env,
    ).splitlines()
    for table in tables:
        if not table.replace("_", "").isalnum():
            raise SystemExit(f"unexpected table name: {table!r}")
    if not tables:
        return {}
    # Keep exact counts and one result per statement, without starting a new
    # Compose process and PostgreSQL connection for every table.
    sql = "\n".join(f'SELECT count(*) FROM public."{table}";' for table in tables)
    rows = psql(project, sql, env).splitlines()
    return {table: int(count) for table, count in zip(tables, rows, strict=True)}


def private_listing(project: str, env: dict[str, str] | None = None) -> list[str]:
    output = run(
        compose(project, "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "api",
                "-c", LIST_PRIVATE_FILES),
        env=env,
    )
    return [line for line in output.splitlines() if line.strip()]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_outside_repo(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise SystemExit("backups must be stored outside the repository")
    return resolved
