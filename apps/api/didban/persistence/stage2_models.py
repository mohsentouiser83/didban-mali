"""Persistence mappings for remaining Stage 2 commercial workflows."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class TradeReturn(Base):
    __tablename__ = "trade_returns"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    direction: Mapped[str] = mapped_column(String(8))
    document_date: Mapped[date] = mapped_column(Date)
    warehouse_id: Mapped[uuid.UUID | None] = _uuid()
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    source_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    source_purchase_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    reference: Mapped[str] = mapped_column(String(120))
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    posted_by: Mapped[uuid.UUID | None] = _uuid()
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TradeReturnLine(Base):
    __tablename__ = "trade_return_lines"
    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    return_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[uuid.UUID] = _uuid()
    source_line_id: Mapped[uuid.UUID | None] = _uuid()
    dispatch_line_id: Mapped[uuid.UUID | None] = _uuid()
    receipt_line_id: Mapped[uuid.UUID | None] = _uuid()
    stock_state: Mapped[str | None] = mapped_column(String(12))
    inspection_evidence: Mapped[str | None] = mapped_column(String(500))
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    unit_price_irr: Mapped[Decimal] = mapped_column(Numeric)


class InventoryStocktake(Base):
    __tablename__ = "inventory_stocktakes"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    count_date: Mapped[date] = mapped_column(Date)
    reference: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    ledger_based: Mapped[bool] = mapped_column(Boolean, server_default="false")
    request_key: Mapped[str | None] = mapped_column(String(120))
    request_digest: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    posted_by: Mapped[uuid.UUID | None] = _uuid()
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InventoryStocktakeLine(Base):
    __tablename__ = "inventory_stocktake_lines"
    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    stocktake_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), server_default=func.gen_random_uuid())
    item_id: Mapped[uuid.UUID] = _uuid()
    lot_id: Mapped[uuid.UUID | None] = _uuid()
    stock_state: Mapped[str] = mapped_column(String(12), server_default="available")
    expected_quantity: Mapped[Decimal] = mapped_column(Numeric)
    counted_quantity: Mapped[Decimal] = mapped_column(Numeric)
    reason: Mapped[str | None] = mapped_column(String(500))
    cutoff_posting_sequence: Mapped[int | None] = mapped_column(BigInteger)

    @property
    def difference_quantity(self) -> Decimal:
        return self.counted_quantity - self.expected_quantity


class InventoryAdjustment(Base):
    __tablename__ = "inventory_adjustments"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    stocktake_id: Mapped[uuid.UUID | None] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    direction: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class InventoryLotSerial(Base):
    __tablename__ = "inventory_lot_serials"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    lot_code: Mapped[str] = mapped_column(String(60))
    expires_on: Mapped[date | None] = mapped_column(Date)
    serial_code: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class InventoryConsignment(Base):
    __tablename__ = "inventory_consignments"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    owner_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    status: Mapped[str] = mapped_column(String(12))
    reference: Mapped[str] = mapped_column(String(120))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class InventoryValuationAction(Base):
    __tablename__ = "inventory_valuation_actions"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID | None] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    journal_id: Mapped[uuid.UUID | None] = _uuid()
    action_kind: Mapped[str] = mapped_column(String(12))
    as_of: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    net_realizable_value_irr: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class CommercialContract(Base):
    __tablename__ = "commercial_contracts"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    contract_kind: Mapped[str] = mapped_column(String(40))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    terms: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class CommercialPriceRule(Base):
    __tablename__ = "commercial_price_rules"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    sales_channel_id: Mapped[uuid.UUID | None] = _uuid()
    contract_id: Mapped[uuid.UUID | None] = _uuid()
    price_group: Mapped[str] = mapped_column(String(40))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    min_quantity: Mapped[Decimal] = mapped_column(Numeric)
    unit_price_irr: Mapped[Decimal] = mapped_column(Numeric)
    margin_floor_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class LegacyCommercialCreditLimit(Base):
    """Historical limits retained for references from sales order confirmations."""

    __tablename__ = "commercial_credit_limits"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    counterparty_id: Mapped[uuid.UUID | None] = _uuid()
    credit_group: Mapped[str | None] = mapped_column(String(40))
    limit_irr: Mapped[Decimal] = mapped_column(Numeric)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class SettlementAdjustment(Base):
    __tablename__ = "settlement_adjustments"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    direction: Mapped[str] = mapped_column(String(12))
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    source_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    journal_id: Mapped[uuid.UUID | None] = _uuid()
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class ReplenishmentSuggestion(Base):
    __tablename__ = "replenishment_suggestions"
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    on_hand_quantity: Mapped[Decimal] = mapped_column(Numeric)
    reserved_quantity: Mapped[Decimal] = mapped_column(Numeric)
    in_transit_quantity: Mapped[Decimal] = mapped_column(Numeric)
    minimum_quantity: Mapped[Decimal] = mapped_column(Numeric)
    suggested_quantity: Mapped[Decimal] = mapped_column(Numeric)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = _created()


class InventoryReplenishmentPolicy(Base):
    __tablename__ = "inventory_replenishment_policies"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    minimum_quantity: Mapped[Decimal] = mapped_column(Numeric)
    maximum_quantity: Mapped[Decimal] = mapped_column(Numeric)
    lead_time_days: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()
