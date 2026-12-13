"""Coordinated backup of the Compose installation.

Usage: .venv/bin/python scripts/backup.py --mode compose --output /path/outside/repo/didban-backup

The API and worker are paused so the database dump and private files describe
the same moment. The output directory holds database.dump, private.tar, and
manifest.json with checksums, the schema version, row counts, and the private
file listing used by restore verification.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from compose_ops import (  # noqa: E402
    DATABASE,
    OWNER_ROLE,
    PRIVATE_DIR,
    SOURCE_PROJECT,
    compose,
    ensure_outside_repo,
    private_listing,
    run,
    schema_version,
    sha256_file,
    table_counts,
)


def backup(output: Path, project: str, pause: bool) -> dict[str, object]:
    output = ensure_outside_repo(output)
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"output directory is not empty: {output}")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    output.chmod(0o700)

    paused = False
    try:
        if pause:
            run(compose(project, "pause", "api", "worker"))
            paused = True
        dump_path = output / "database.dump"
        with dump_path.open("wb") as handle:
            run(compose(project, "exec", "-T", "db", "pg_dump", "-U", OWNER_ROLE, "-Fc", DATABASE),
                stdout=handle)
        files_path = output / "private.tar"
        with files_path.open("wb") as handle:
            run(compose(project, "run", "--rm", "--no-deps", "-T", "--entrypoint", "tar", "api",
                        "-C", PRIVATE_DIR, "-cf", "-", "."), stdout=handle)
        manifest: dict[str, object] = {
            "format": 1,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "source_project": project,
            "coordinated": pause,
            "schema_version": schema_version(project),
            "table_counts": table_counts(project),
            "private_files": private_listing(project),
            "artifacts": {
                path.name: {"sha256": sha256_file(path), "bytes": path.stat().st_size}
                for path in (dump_path, files_path)
            },
        }
    finally:
        if paused:
            run(compose(project, "unpause", "api", "worker"))
    for path in output.iterdir():
        path.chmod(0o600)
    manifest_path = output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf-8")
    manifest_path.chmod(0o600)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["compose"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--project", default=SOURCE_PROJECT)
    parser.add_argument("--no-pause", action="store_true",
                        help="skip pausing api and worker (not a coordinated backup)")
    args = parser.parse_args()
    manifest = backup(args.output, args.project, pause=not args.no_pause)
    print(f"backup written: schema {manifest['schema_version']}, "
          f"{len(manifest['private_files'])} private files, "  # type: ignore[arg-type]
          f"tables {manifest['table_counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
