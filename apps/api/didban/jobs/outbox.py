"""Transactional outbox application service.

Enqueue in the same transaction as the business change. A repeated request
with the same identity returns the existing message and creates no new work.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

MAX_ATTEMPTS = 5
_NIL = "00000000-0000-0000-0000-000000000000"


@dataclass(frozen=True)
class Enqueued:
    id: uuid.UUID
    created: bool


def enqueue(
    session: Session,
    *,
    topic: str,
    request_key: str,
    payload: dict[str, Any],
    company_id: uuid.UUID | None = None,
    available_at: datetime | None = None,
) -> Enqueued:
    if not topic or not request_key:
        raise ValueError("topic and request_key are required")
    new_id = uuid.uuid4()
    inserted = session.execute(
        text(
            "INSERT INTO outbox_messages"
            " (id, company_id, topic, request_key, payload, available_at)"
            " VALUES (:id, :company_id, :topic, :request_key, CAST(:payload AS jsonb), "
            " COALESCE(CAST(:available_at AS timestamptz), now()))"
            " ON CONFLICT (COALESCE(company_id, CAST(:nil AS uuid)), topic, request_key)"
            " DO NOTHING RETURNING id"
        ),
        {
            "id": new_id,
            "company_id": company_id,
            "topic": topic,
            "request_key": request_key,
            "payload": json.dumps(payload, ensure_ascii=False),
            "nil": _NIL,
            "available_at": available_at,
        },
    ).scalar()
    if inserted is not None:
        return Enqueued(inserted, created=True)
    existing = session.execute(
        text(
            "SELECT id FROM outbox_messages"
            " WHERE COALESCE(company_id, CAST(:nil AS uuid))"
            " = COALESCE(:company_id, CAST(:nil AS uuid))"
            " AND topic = :topic AND request_key = :request_key"
        ),
        {"company_id": company_id, "topic": topic, "request_key": request_key, "nil": _NIL},
    ).scalar_one()
    return Enqueued(existing, created=False)


def retry_delay_seconds(attempts: int) -> int:
    return min(300, 5 * 2 ** max(0, attempts - 1))
