"""Published asset impairment assessments used by valuation and depreciation."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.persistence.fixed_asset_models import FixedAsset, FixedAssetImpairment

WORKFLOW = "fixed_asset_impairment"


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)


def latest(
    session: Session, asset: FixedAsset, through: date | None = None,
) -> FixedAssetImpairment | None:
    entry = FixedAssetImpairment
    query = select(entry).where(entry.company_id == asset.company_id, entry.asset_id == asset.id)
    if through is not None:
        query = query.where(entry.effective_on <= through)
    return session.scalar(query.order_by(entry.effective_on.desc()).limit(1))
