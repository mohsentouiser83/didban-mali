"""Background jobs recheck the requester's current company authority."""

from __future__ import annotations

from sqlalchemy import text

from didban.access import service
from didban.jobs import registry
from didban.jobs.authority import require_job_authority
from didban.jobs.outbox import enqueue
from didban.persistence.database import transaction
from didban.worker.runner import run_once

PASSPHRASE = "correct horse battery staple"


def _status(owner_engine, message_id) -> tuple[str, str | None]:
    with owner_engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, last_error FROM outbox_messages WHERE id = :id"),
            {"id": message_id},
        ).one()
    return row.status, row.last_error


def test_job_rejects_revoked_membership(owner_engine, monkeypatch) -> None:
    executed: list[str] = []

    def export_journals(session, payload) -> None:
        require_job_authority(session, payload, module="journals", action="export")
        executed.append(payload["request"])

    monkeypatch.setitem(registry.HANDLERS, "test.export", export_journals)
    with transaction() as session:
        admin = service.bootstrap(
            session,
            organization_name="Didban Test",
            email="admin@example.com",
            display_name="Admin",
            passphrase=PASSPHRASE,
        )
    with transaction() as session:
        finance = service.create_user(
            session,
            admin,
            email="finance@example.com",
            display_name="Finance",
            passphrase=PASSPHRASE,
        )
    with transaction() as session:
        company = service.create_company(session, admin, name="Alpha", profile="commercial")
    with transaction() as session:
        access = service.load_access(session, admin, company.company_id)
        membership = service.add_member(
            session, access, email="finance@example.com", profile_ids=["finance_manager"]
        ).member.membership_id

    payload = {"requested_by": str(finance.user_id)}
    with transaction(company.company_id) as session:
        allowed = enqueue(
            session,
            topic="test.export",
            request_key="e-1",
            payload={**payload, "request": "e-1"},
            company_id=company.company_id,
        )
        revoked = enqueue(
            session,
            topic="test.export",
            request_key="e-2",
            payload={**payload, "request": "e-2"},
            company_id=company.company_id,
        )
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE outbox_messages SET available_at = now() + interval '1 hour' WHERE id = :id"
            ),
            {"id": revoked.id},
        )
    run_once(10)
    assert _status(owner_engine, allowed.id) == ("succeeded", None)

    with transaction() as session:
        access = service.load_access(session, admin, company.company_id)
        service.update_member(session, access, membership, version=1, is_active=False)
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE outbox_messages SET available_at = now() WHERE id = :id"),
            {"id": revoked.id},
        )
    run_once(10)
    assert _status(owner_engine, revoked.id) == ("failed", "access_revoked")
    assert executed == ["e-1"]
