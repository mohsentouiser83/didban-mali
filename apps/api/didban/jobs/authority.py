"""Revalidate the requesting user's current authority when a job executes.

A job carries ``requested_by`` in its payload. The worker runs it inside the
message's company scope, so the check uses the same company as row-level
security. Revoked or missing authority fails the job permanently.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from didban.access import service
from didban.access.service import CompanyAccess
from didban.jobs.registry import PermanentJobError

REQUESTED_BY = "requested_by"


def require_job_authority(
    session: Session, payload: dict[str, Any], *, module: str, action: str
) -> CompanyAccess:
    company_id = session.scalar(text("SELECT didban_current_company()"))
    if company_id is None:
        raise PermanentJobError("job_requires_company_scope")
    try:
        user_id = uuid.UUID(str(payload[REQUESTED_BY]))
    except (KeyError, ValueError) as exc:
        raise PermanentJobError("job_requester_missing") from exc
    try:
        return service.authorize_user(
            session, user_id=user_id, company_id=company_id, module=module, action=action
        )
    except (service.NotFoundError, service.PermissionDeniedError) as exc:
        raise PermanentJobError("access_revoked") from exc
