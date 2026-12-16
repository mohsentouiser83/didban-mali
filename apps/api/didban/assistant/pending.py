"""Private finance work assigned to the assistant's current user."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.reporting import work_queue


@dataclass(frozen=True)
class PendingWork:
    id: uuid.UUID
    status: str
    due_on: date
    amount_irr: str | None
    reason: str
    review_path: str
    source_path: str


def list_pending(
    session: Session,
    access: CompanyAccess,
    *,
    offset: int = 0,
    limit: int = 50,
) -> list[PendingWork]:
    base = f"/api/companies/{access.company_id}/finance-work"
    return [
        PendingWork(
            id=case.id,
            status=case.current.status,
            due_on=case.current.due_on,
            amount_irr=case.evidence.expected_irr,
            reason=case.current.note,
            review_path=f"{base}/{case.id}/history",
            source_path=case.evidence.source_path,
        )
        for case in work_queue.list_cases(
            session,
            access,
            limit=limit,
            offset=offset,
            pending_for_member=True,
        )
    ]
