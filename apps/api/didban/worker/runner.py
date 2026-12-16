"""Claim and dispatch due outbox messages."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import text

from didban.integrations.contracts import ModelProvider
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


def _external_job(
    message_id: uuid.UUID,
    company_id: uuid.UUID,
    attempts: int,
    topic: str,
    payload: dict,
    model_provider: ModelProvider | None,
) -> str:
    from didban.assistant import intake, voice  # noqa: PLC0415
    from didban.reporting import delivery  # noqa: PLC0415
    from didban.workbooks import model_mapping  # noqa: PLC0415
    from didban.workbooks.service import PROCESS_TOPIC  # noqa: PLC0415

    try:
        if topic == intake.TOPIC:
            outcome = intake.process(
                company_id,
                payload,
                provider=model_provider,
                final_attempt=attempts >= MAX_ATTEMPTS,
            )
        elif topic == voice.TOPIC:
            outcome = voice.process(
                company_id,
                payload,
                provider=model_provider,
                final_attempt=attempts >= MAX_ATTEMPTS,
            )
        elif topic == PROCESS_TOPIC and model_provider is not None:
            outcome = model_mapping.process(company_id, payload, model_provider)
        else:
            outcome = delivery.dispatch(company_id, payload)
    except PermanentJobError as exc:
        outcome, retry = str(exc) or type(exc).__name__, False
    except Exception as exc:
        outcome = type(exc).__name__
        logger.error("provider job %s failed with %s", message_id, outcome)
        retry = attempts < MAX_ATTEMPTS
    else:
        retry = outcome == "retryable" and attempts < MAX_ATTEMPTS
    status = "pending" if retry else ("succeeded" if outcome == "accepted" else "failed")
    with transaction(company_id) as session:
        session.execute(
            text(
                "UPDATE outbox_messages SET status = :status, locked_until = NULL,"
                " last_error = :error, completed_at = CASE WHEN :success THEN now() END,"
                " available_at = CASE WHEN :retry THEN now() + make_interval(secs => :delay)"
                " ELSE available_at END WHERE id = :id AND attempts = :attempts"
                " AND status = 'processing'"
            ),
            {
                "id": message_id,
                "status": status,
                "attempts": attempts,
                "success": status == "succeeded",
                "error": None if status == "succeeded" else outcome,
                "retry": retry,
                "delay": retry_delay_seconds(attempts),
            },
        )
    return status


def _provider_job(message_id: uuid.UUID, company_id: uuid.UUID | None, *, model_available: bool):
    if company_id is None:
        return None
    with transaction(company_id) as session:
        return session.execute(
            text(
                "SELECT payload, attempts, topic FROM outbox_messages"
                " WHERE id = :id AND status = 'processing'"
                " AND (topic IN ('reports.deliver', 'assistant.invoice_extract',"
                " 'assistant.voice_transcribe')"
                " OR (:model_available AND topic = 'workbook.prepare'))"
            ),
            {"id": message_id, "model_available": model_available},
        ).one_or_none()


def process(
    message_id: uuid.UUID,
    company_id: uuid.UUID | None,
    *,
    model_provider: ModelProvider | None = None,
) -> str:
    """Run one claimed message, releasing transactions before any provider I/O."""
    if (
        company_id is not None
        and (
            delivery := _provider_job(
                message_id, company_id, model_available=model_provider is not None
            )
        )
        is not None
    ):
        return _external_job(
            message_id,
            company_id,
            delivery.attempts,
            delivery.topic,
            dict(delivery.payload),
            model_provider,
        )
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


def run_once(batch_size: int, *, model_provider: ModelProvider | None = None) -> int:
    claimed = claim(batch_size)
    for message_id, company_id in claimed:
        process(message_id, company_id, model_provider=model_provider)
    return len(claimed)
