"""Durable outbox identity, company isolation, and worker dispatch."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from didban.jobs import registry
from didban.jobs.outbox import MAX_ATTEMPTS, enqueue
from didban.persistence.database import transaction
from didban.worker.runner import run_once

COMPANY_A = uuid.UUID("00000000-0000-4000-8000-00000000000a")
COMPANY_B = uuid.UUID("00000000-0000-4000-8000-00000000000b")


def _status(owner_engine, message_id: uuid.UUID) -> tuple[str, int, str | None]:
    with owner_engine.connect() as conn:
        row = conn.execute(
            text("SELECT status, attempts, last_error FROM outbox_messages WHERE id = :id"),
            {"id": message_id},
        ).one()
    return row.status, row.attempts, row.last_error


def test_repeated_request_creates_one_message() -> None:
    with transaction(COMPANY_A) as session:
        first = enqueue(session, topic="system.ping", request_key="r-1", payload={},
                        company_id=COMPANY_A)
    with transaction(COMPANY_A) as session:
        second = enqueue(session, topic="system.ping", request_key="r-1", payload={"x": 1},
                         company_id=COMPANY_A)
    assert first.created is True
    assert second.created is False
    assert second.id == first.id


def test_same_request_key_is_independent_per_company() -> None:
    with transaction(COMPANY_A) as session:
        a = enqueue(session, topic="system.ping", request_key="r-1", payload={},
                    company_id=COMPANY_A)
    with transaction(COMPANY_B) as session:
        b = enqueue(session, topic="system.ping", request_key="r-1", payload={},
                    company_id=COMPANY_B)
    assert a.id != b.id


def test_company_scope_hides_other_company_rows() -> None:
    with transaction(COMPANY_A) as session:
        enqueue(session, topic="system.ping", request_key="a", payload={}, company_id=COMPANY_A)
    with transaction(COMPANY_B) as session:
        visible = session.execute(text("SELECT count(*) FROM outbox_messages")).scalar_one()
    with transaction() as session:
        unscoped = session.execute(text("SELECT count(*) FROM outbox_messages")).scalar_one()
    assert visible == 0
    assert unscoped == 0


def test_cannot_write_into_another_company_scope() -> None:
    with pytest.raises(ProgrammingError), transaction(COMPANY_A) as session:
        enqueue(session, topic="system.ping", request_key="x", payload={}, company_id=COMPANY_B)


def test_worker_processes_company_and_installation_messages(owner_engine) -> None:
    with transaction(COMPANY_A) as session:
        scoped = enqueue(session, topic="system.ping", request_key="w-1", payload={},
                         company_id=COMPANY_A)
    with transaction() as session:
        installation = enqueue(session, topic="system.ping", request_key="w-2", payload={})
    assert run_once(10) == 2
    assert _status(owner_engine, scoped.id)[:2] == ("succeeded", 1)
    assert _status(owner_engine, installation.id)[:2] == ("succeeded", 1)
    assert run_once(10) == 0


def test_unknown_topic_fails_permanently(owner_engine) -> None:
    with transaction() as session:
        message = enqueue(session, topic="unknown.topic", request_key="u-1", payload={})
    run_once(10)
    status, attempts, error = _status(owner_engine, message.id)
    assert (status, attempts) == ("failed", 1)
    assert error is not None and "no handler" in error


def test_transient_failure_is_retried_then_failed(owner_engine, monkeypatch) -> None:
    calls: list[int] = []

    def flaky(_session, _payload) -> None:
        calls.append(1)
        raise RuntimeError("provider unavailable")

    monkeypatch.setitem(registry.HANDLERS, "test.flaky", flaky)
    with transaction() as session:
        message = enqueue(session, topic="test.flaky", request_key="f-1", payload={})
    for _ in range(MAX_ATTEMPTS):
        with owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE outbox_messages SET available_at = now() WHERE id = :id"),
                {"id": message.id},
            )
        run_once(10)
    status, attempts, error = _status(owner_engine, message.id)
    assert (status, attempts, error) == ("failed", MAX_ATTEMPTS, "RuntimeError")
    assert len(calls) == MAX_ATTEMPTS


def test_handler_effects_roll_back_on_failure(owner_engine, monkeypatch) -> None:
    def writes_then_fails(session, _payload) -> None:
        session.execute(text("UPDATE outbox_messages SET last_error = 'partial'"))
        raise registry.PermanentJobError("rejected")

    monkeypatch.setitem(registry.HANDLERS, "test.partial", writes_then_fails)
    with transaction() as session:
        message = enqueue(session, topic="test.partial", request_key="p-1", payload={})
    run_once(10)
    assert _status(owner_engine, message.id) == ("failed", 1, "rejected")
