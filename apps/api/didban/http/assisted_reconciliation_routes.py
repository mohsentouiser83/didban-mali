"""Evidence-based bank analysis and explicit preparation of a suggested draft."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from didban.assistant import reconciliation
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor

router = APIRouter(
    prefix="/api/companies/{company_id}/reconciliation/assisted",
    tags=["assisted reconciliation"],
)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: Digest


@router.get("/bank-lines/{line_id}")
def analyze(
    company_id: uuid.UUID,
    line_id: uuid.UUID,
    actor: CurrentActor,
) -> reconciliation.Analysis:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return reconciliation.analyze(session, access, line_id)


@router.post("/bank-lines/{line_id}/prepare", response_model=JournalOut)
def prepare(
    company_id: uuid.UUID, line_id: uuid.UUID, actor: CurrentActor, body: Review
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(reconciliation.prepare(session, access, line_id, body.digest))
