"""Published repayments withheld from approved salaries."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from didban.persistence.payroll_models import EmployeeLoanEvent

WORKFLOW = "employee_loan"


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)


def salary_offsets(
    session: Session, company_id: uuid.UUID, *,
    slip_id: uuid.UUID | None = None, through: date | None = None,
) -> Decimal:
    event = EmployeeLoanEvent
    query = select(func.coalesce(func.sum(event.amount_irr), 0)).where(
        event.company_id == company_id, event.payroll_slip_id.is_not(None),
    )
    if slip_id is not None:
        query = query.where(event.payroll_slip_id == slip_id)
    if through is not None:
        query = query.where(event.document_date <= through)
    return Decimal(session.scalar(query) or 0)
