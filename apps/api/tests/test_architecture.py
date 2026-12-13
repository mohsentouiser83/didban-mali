"""Dependency boundaries between the HTTP layer and the worker (D22)."""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "didban"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text("utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def _violations(package: str, forbidden: tuple[str, ...]) -> list[str]:
    found: list[str] = []
    for path in sorted((PACKAGE / package).rglob("*.py")):
        for name in _imports(path):
            if name.startswith(forbidden):
                found.append(f"{path.relative_to(PACKAGE.parent)} imports {name}")
    return found


def test_worker_does_not_import_http_layer() -> None:
    assert _violations("worker", ("didban.http", "didban.api", "fastapi")) == []


def test_http_layer_does_not_run_background_work_inline() -> None:
    assert _violations("http", ("didban.worker",)) == []


def test_domain_and_persistence_do_not_depend_on_delivery_layers() -> None:
    forbidden = ("didban.http", "didban.api", "didban.worker", "fastapi")
    assert _violations("persistence", forbidden) == []
    assert _violations("jobs", forbidden) == []
    assert _violations("access", forbidden) == []


def test_domains_import_shared_errors_from_the_errors_module() -> None:
    errors = {
        "AccessError",
        "ConflictError",
        "InvalidInputError",
        "NotFoundError",
        "PermissionDeniedError",
    }
    found: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        if path.is_relative_to(PACKAGE / "access"):
            continue
        tree = ast.parse(path.read_text("utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "didban.access.service":
                names = {alias.name for alias in node.names} & errors
                if names:
                    found.append(f"{path.relative_to(PACKAGE.parent)} imports {sorted(names)}")
    assert found == []


def test_orm_registry_matches_migrated_tables(owner_engine) -> None:
    from sqlalchemy import inspect

    from didban.persistence.models import Base

    migrated = set(inspect(owner_engine).get_table_names()) - {"schema_migrations"}
    assert set(Base.metadata.tables) == migrated
