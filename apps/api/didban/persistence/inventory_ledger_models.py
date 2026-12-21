"""Persist the shared inventory ledger: movements, FIFO layers, balances and reservations."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, Numeric, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class InventoryItemProfile(Base):
    __tablename__ = "inventory_item_profiles"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    item_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    base_unit: Mapped[str] = mapped_column(String(40))
    quantity_scale: Mapped[int] = mapped_column(SmallInteger)
    valuation_method: Mapped[str] = mapped_column(String(10), server_default="fifo")
    tracks_lots: Mapped[bool] = mapped_column(Boolean, server_default="false")
    tracks_serials: Mapped[bool] = mapped_column(Boolean, server_default="false")
    valuation_start_date: Mapped[date] = mapped_column(Date)
    weight_per_base_unit: Mapped[Decimal | None] = mapped_column(Numeric)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class InventoryUnitConversion(Base):
    __tablename__ = "inventory_unit_conversions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    item_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    unit: Mapped[str] = mapped_column(String(40), primary_key=True)
    base_quantity: Mapped[Decimal] = mapped_column(Numeric)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class InventoryItemBarcode(Base):
    __tablename__ = "inventory_item_barcodes"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    barcode: Mapped[str] = mapped_column(String(64), primary_key=True)
    item_id: Mapped[uuid.UUID] = _uuid()
    unit: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class InventoryLot(Base):
    __tablename__ = "inventory_lots"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    lot_code: Mapped[str] = mapped_column(String(60))
    expires_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class InventoryPostingCounter(Base):
    __tablename__ = "inventory_posting_counters"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    last_sequence: Mapped[int] = mapped_column(BigInteger)


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    posting_sequence: Mapped[int] = mapped_column(BigInteger)
    movement_kind: Mapped[str] = mapped_column(String(20))
    direction: Mapped[str] = mapped_column(String(3))
    item_id: Mapped[uuid.UUID] = _uuid()
    profile_version: Mapped[int] = mapped_column(Integer)
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    lot_id: Mapped[uuid.UUID | None] = _uuid()
    stock_state: Mapped[str] = mapped_column(String(12), server_default="available")
    ownership: Mapped[str] = mapped_column(String(10), server_default="owned")
    owner_id: Mapped[uuid.UUID | None] = _uuid()
    document_date: Mapped[date] = mapped_column(Date)
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    value_irr: Mapped[Decimal] = mapped_column(Numeric)
    source_kind: Mapped[str] = mapped_column(String(30))
    source_document_id: Mapped[uuid.UUID] = _uuid()
    source_line_id: Mapped[uuid.UUID] = _uuid()
    journal_id: Mapped[uuid.UUID | None] = _uuid()
    counterpart_movement_id: Mapped[uuid.UUID | None] = _uuid()
    reverses_movement_id: Mapped[uuid.UUID | None] = _uuid()
    posted_by: Mapped[uuid.UUID] = _uuid()
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class InventoryCostLayer(Base):
    __tablename__ = "inventory_cost_layers"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    movement_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    lot_id: Mapped[uuid.UUID | None] = _uuid()
    stock_state: Mapped[str] = mapped_column(String(12))
    received_on: Mapped[date] = mapped_column(Date)
    posting_sequence: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    value_irr: Mapped[Decimal] = mapped_column(Numeric)
    origin_layer_id: Mapped[uuid.UUID | None] = _uuid()
    fifo_root_layer_id: Mapped[uuid.UUID | None] = _uuid()
    accounting_movement_id: Mapped[uuid.UUID | None] = _uuid()
    movement_position: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = _created()


class InventoryLayerConsumption(Base):
    __tablename__ = "inventory_layer_consumptions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    movement_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    layer_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    value_irr: Mapped[Decimal] = mapped_column(Numeric)


class InventoryLayerAdjustment(Base):
    __tablename__ = "inventory_layer_adjustments"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    layer_id: Mapped[uuid.UUID] = _uuid()
    adjustment_kind: Mapped[str] = mapped_column(String(20))
    document_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    remaining_share_irr: Mapped[Decimal] = mapped_column(Numeric)
    consumed_share_irr: Mapped[Decimal] = mapped_column(Numeric)
    capitalized_quantity: Mapped[Decimal | None] = mapped_column(Numeric)
    journal_id: Mapped[uuid.UUID] = _uuid()
    source_kind: Mapped[str] = mapped_column(String(30))
    source_document_id: Mapped[uuid.UUID] = _uuid()
    posted_by: Mapped[uuid.UUID] = _uuid()
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class InventoryAdjustmentConsumption(Base):
    __tablename__ = "inventory_adjustment_consumptions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    adjustment_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    movement_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    value_irr: Mapped[Decimal] = mapped_column(Numeric)
    basis_quantity: Mapped[Decimal | None] = mapped_column(Numeric)


class InventoryLandedCostConsumption(Base):
    __tablename__ = "inventory_landed_cost_consumptions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    movement_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    layer_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    adjustment_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    value_irr: Mapped[Decimal] = mapped_column(Numeric)


class InventoryCarriedLandedCost(Base):
    __tablename__ = "inventory_carried_landed_costs"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    layer_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    adjustment_id: Mapped[uuid.UUID] = _uuid()
    value_irr: Mapped[Decimal] = mapped_column(Numeric)


class InventoryValuationAllowance(Base):
    __tablename__ = "inventory_valuation_allowances"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID | None] = _uuid()
    allowance_kind: Mapped[str] = mapped_column(String(12))
    as_of: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    net_realizable_value_irr: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    journal_id: Mapped[uuid.UUID] = _uuid()
    posted_by: Mapped[uuid.UUID] = _uuid()
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class InventoryReservation(Base):
    __tablename__ = "inventory_reservations"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    order_line_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    lot_id: Mapped[uuid.UUID | None] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    consumed_quantity: Mapped[Decimal] = mapped_column(Numeric, server_default="0")
    status: Mapped[str] = mapped_column(String(10), server_default="active")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class PurchaseCostDocument(Base):
    __tablename__ = "purchase_cost_documents"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    cost_date: Mapped[date] = mapped_column(Date)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    counterparty_id: Mapped[uuid.UUID | None] = _uuid()
    source_document_id: Mapped[uuid.UUID | None] = _uuid()
    basis: Mapped[str] = mapped_column(String(8))
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PurchaseCostLine(Base):
    __tablename__ = "purchase_cost_lines"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    cost_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    receipt_line_id: Mapped[uuid.UUID] = _uuid()
    layer_id: Mapped[uuid.UUID] = _uuid()
    basis_amount: Mapped[Decimal] = mapped_column(Numeric)
    allocated_irr: Mapped[Decimal] = mapped_column(Numeric)
    remaining_share_irr: Mapped[Decimal] = mapped_column(Numeric)
    consumed_share_irr: Mapped[Decimal] = mapped_column(Numeric)


class InventoryStockBalance(Base):
    __tablename__ = "inventory_stock_balances"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    lot_id: Mapped[uuid.UUID | None] = _uuid()
    stock_state: Mapped[str] = mapped_column(String(12))
    ownership: Mapped[str] = mapped_column(String(10))
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    value_irr: Mapped[Decimal] = mapped_column(Numeric)
    last_posting_sequence: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = _created()
