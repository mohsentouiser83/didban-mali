"""PostgreSQL engine and transaction helpers.

Company-scoped work sets ``didban.company_id`` for the current transaction so
PostgreSQL row-level security enforces isolation in addition to service checks.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from didban.settings import get_settings


def build_engine(url: str) -> Engine:
    if not url.startswith("postgresql"):
        raise ValueError("Didban Mali supports PostgreSQL only (D21)")
    return create_engine(url, pool_pre_ping=True, future=True)


@lru_cache
def get_engine() -> Engine:
    return build_engine(get_settings().database_url.get_secret_value())


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


@contextmanager
def transaction(
    company_id: uuid.UUID | None = None, *, consistent_snapshot: bool = False
) -> Iterator[Session]:
    """Open one database transaction, optionally scoped to one company."""
    session = _session_factory()()
    try:
        with session.begin():
            if consistent_snapshot:
                session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            if company_id is not None:
                set_company_scope(session, company_id)
            yield session
    finally:
        session.close()


def set_company_scope(session: Session, company_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT set_config('didban.company_id', :company_id, true)"),
        {"company_id": str(company_id)},
    )
