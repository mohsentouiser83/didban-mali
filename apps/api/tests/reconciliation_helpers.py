"""Exercise the reconciliation calculations used by fiscal close."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from didban.access import service
from didban.http.security import SESSION_COOKIE
from didban.persistence.database import transaction
from didban.reconciliation import counterparties, inventory


@contextmanager
def _scope(client: TestClient, base: str) -> Iterator[tuple[Session, service.CompanyAccess]]:
    with transaction() as session:
        actor = service.resolve_session(session, client.cookies.get(SESSION_COOKIE))
        assert actor is not None
        yield session, service.load_access(session, actor, UUID(base.rsplit("/", 1)[-1]))


def inventory_control(
    client: TestClient, base: str, day: str, *, branch_id: str | None = None
) -> dict:
    with _scope(client, base) as (session, access):
        report = inventory.inventory_reconciliation(
            session, access, through_date=date.fromisoformat(day),
            branch_id=UUID(branch_id) if branch_id else None,
        )
        return jsonable_encoder(report)


def trade_control(
    client: TestClient, base: str, day: str, direction: counterparties.Direction, party: str
) -> dict:
    with _scope(client, base) as (session, access):
        report = counterparties.counterparty_reconciliation(
            session, access, through_date=date.fromisoformat(day),
            direction=direction, counterparty_id=UUID(party),
        )
        return jsonable_encoder(report)
