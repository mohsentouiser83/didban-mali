"""Claim and dispatch due outbox messages."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import text

from didban.jobs.outbox import MAX_ATTEMPTS, retry_delay_seconds
from didban.jobs.registry import HANDLERS, PermanentJobError
from didban.persistence.database import transaction

logger = logging.getLogger("didban.worker")
LEASE_SECONDS = 300


def claim(batch_size: int) -> list[tuple[uuid.UUID, uuid.UUID | None]]:
    with transaction() as session:
        rows = session.execute(
            text("SELECT id, company_id FROM didban_claim_outbox(:batch, :lease)"),
            {"batch": batch_size, "lease": LEASE_SECONDS},
        ).all()
    return [(row.id, row.company_id) for row in rows]


def process(message_id: uuid.UUID, company_id: uuid.UUID | None) -> str:
    """Run one claimed message inside its company scope. Returns the final status."""
    with transaction(company_id) as session:
        row = session.execute(
            text(
                "SELECT topic, payload, attempts FROM outbox_messages"
                " WHERE id = :id AND status = 'processing' FOR UPDATE"
            ),
            {"id": message_id},
        ).one_or_none()
        if row is None:
            return "skipped"
        handler = HANDLERS.get(row.topic)
        error: str | None = None
        permanent = False
        if handler is None:
            error, permanent = f"no handler for topic {row.topic}", True
        else:
            try:
                with session.begin_nested():
                    handler(session, dict(row.payload))
            except PermanentJobError as exc:
                error, permanent = str(exc) or type(exc).__name__, True
            except Exception as exc:
                logger.exception("job %s failed", message_id)
                error = type(exc).__name__
        if error is None:
            status = "succeeded"
            session.execute(
                text(
                    "UPDATE outbox_messages SET status = 'succeeded', completed_at = now(),"
                    " locked_until = NULL, last_error = NULL WHERE id = :id"
                ),
                {"id": message_id},
            )
        elif permanent or row.attempts >= MAX_ATTEMPTS:
            status = "failed"
            session.execute(
                text(
                    "UPDATE outbox_messages SET status = 'failed', locked_until = NULL,"
                    " last_error = :error WHERE id = :id"
                ),
                {"id": message_id, "error": error},
            )
        else:
            status = "pending"
            session.execute(
                text(
                    "UPDATE outbox_messages SET status = 'pending', locked_until = NULL,"
                    " last_error = :error,"
                    " available_at = now() + make_interval(secs => :delay) WHERE id = :id"
                ),
                {"id": message_id, "error": error, "delay": retry_delay_seconds(row.attempts)},
            )
    return status


def run_once(batch_size: int) -> int:
    claimed = claim(batch_size)
    for message_id, company_id in claimed:
        process(message_id, company_id)
    return len(claimed)
