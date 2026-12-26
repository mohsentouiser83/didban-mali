"""Asset acquisition debits and the unit register reserved by a posted purchase."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import register
from didban.ledger import journals
from didban.ledger.journal_inputs import LineInput, money
from didban.ledger.journal_references import get_accounts
from didban.persistence.fixed_asset_models import (
    FixedAsset,
    FixedAssetCategory,
    FixedAssetPurchaseUnit,
)
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.tax import invoice_vat
from didban.trade import documents, orders


class AssetDebit(TypedDict):
    category_id: str
    account_id: str
    account_version: int
    cost_position: int
    cost_irr: str
    quantity: int


@dataclass(frozen=True)
class InvoiceSource:
    order_id: uuid.UUID
    invoice_id: uuid.UUID
    line_id: uuid.UUID


def invoice_source(
    session: Session, access: CompanyAccess, asset: FixedAsset,
) -> InvoiceSource | None:
    if not asset.purchase_line_id or not access.can("purchasing", "view"):
        return None
    line = session.scalar(select(TradeDocumentLine).where(
        TradeDocumentLine.company_id == access.company_id,
        TradeDocumentLine.id == asset.purchase_line_id,
    ))
    if not line:
        raise ConflictError("asset invoice line not found")
    return InvoiceSource(line.order_id, line.document_id, line.id)


def debits(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    rows: Sequence[tuple[TradeDocumentLine, TradeOrderLine]],
    vat: dict,
    *,
    first_position: int,
) -> tuple[list[LineInput], dict[str, AssetDebit]]:
    entries: list[LineInput] = []
    evidence: dict[str, AssetDebit] = {}
    asset_lines = [(line, item) for line, item in rows if item.asset_category_id]
    if not asset_lines:
        return entries, evidence
    access.require("asset_categories", "view")
    access.require("chart_of_accounts", "view")
    categories = {
        row.id: row for row in session.scalars(
            select(FixedAssetCategory).where(
                FixedAssetCategory.company_id == access.company_id,
                FixedAssetCategory.id.in_({item.asset_category_id for _, item in asset_lines}),
            )
        )
    }
    accounts = get_accounts(session, access, {row.cost_account_id for row in categories.values()})
    taxes = {
        row["invoice_line_id"]: int(row["amount_irr"])
        for row in vat.get("lines", ())
        if invoice_vat.is_capitalized_line(vat, row["invoice_line_id"])
    }
    for line, item in asset_lines:
        category = categories[item.asset_category_id]
        account = accounts.get(category.cost_account_id)
        if (
            account is None or not account.is_active or account.level != "subsidiary"
            or account.normal_balance != "debit" or not account.code.startswith("2")
            or (account.detail1_required and account.detail1_type != "counterparty")
            or (account.detail2_required and account.detail2_type != "counterparty")
        ):
            raise InvalidInputError("invalid asset purchase account", field_name="account_mapping")
        cost = int(line.quantity * line.unit_price_irr) + taxes.get(str(line.id), 0)
        if cost >= 10**24:
            raise InvalidInputError("asset purchase exceeds the journal limit", field_name="lines")
        evidence[str(line.id)] = {
            "category_id": str(category.id),
            "account_id": str(account.id),
            "account_version": account.version,
            "cost_position": first_position + len(entries),
            "cost_irr": str(cost),
            "quantity": int(line.quantity),
        }
        entries.append(LineInput(
            account.id, "debit", str(cost), "rial",
            detail1_id=order.counterparty_id if account.detail1_type == "counterparty" else None,
            detail2_id=order.counterparty_id if account.detail2_type == "counterparty" else None,
            description=f"{item.item_name} · ردیف {line.position}",
        ))
    return entries, evidence


def create_units(
    session: Session, access: CompanyAccess, order: TradeOrder, source: journals.JournalRecord,
    invoice: TradeDocument, rows: Sequence[tuple[TradeDocumentLine, TradeOrderLine]],
    assets: dict[str, AssetDebit], vat: dict,
) -> None:
    if not assets:
        return
    _, current = debits(
        session, access, order, rows, vat,
        first_position=min(row["cost_position"] for row in assets.values()),
    )
    if current != assets:
        raise ConflictError("asset purchase account changed", field_name="version")
    for line_id, debit in assets.items():
        quotient, remainder = divmod(int(debit["cost_irr"]), debit["quantity"])
        session.add_all(
            FixedAssetPurchaseUnit(
                company_id=invoice.company_id,
                invoice_id=invoice.id,
                invoice_line_id=uuid.UUID(line_id),
                unit_number=number,
                source_journal_id=source.id,
                source_version=source.version,
                cost_position=debit["cost_position"],
                proposed_cost_irr=Decimal(quotient + (number <= remainder)),
            )
            for number in range(1, debit["quantity"] + 1)
        )
    session.flush()


@dataclass(frozen=True)
class UnitInput:
    unit_number: int
    code: str
    name: str
    serial_number: str | None
    location: str
    custodian: str | None
    cost_irr: str


@dataclass(frozen=True)
class UnitRecord(UnitInput):
    asset_id: uuid.UUID | None


@dataclass(frozen=True)
class Batch:
    source_journal_id: uuid.UUID
    source_version: int
    digest: str
    category_name: str
    total_irr: str
    units: list[UnitRecord]


@dataclass(frozen=True)
class _Purchase:
    source: journals.JournalRecord
    category: FixedAssetCategory
    line: TradeDocumentLine
    item: TradeOrderLine
    units: list[FixedAssetPurchaseUnit]
    registered: list[FixedAsset]

    def batch(self) -> Batch:
        by_number = {asset.purchase_unit: asset for asset in self.registered}
        result = []
        for unit in self.units:
            number = unit.unit_number
            asset = by_number.get(number)
            result.append(UnitRecord(
                unit_number=number,
                asset_id=asset.id if asset else None,
                name=asset.name if asset else self.item.item_name,
                code=asset.code if asset else f"{self.line.id.hex[:12]}-{number}",
                cost_irr=money(asset.cost_irr if asset else unit.proposed_cost_irr),
                serial_number=asset.serial_number if asset else None,
                location=asset.location if asset else "",
                custodian=asset.custodian if asset else None,
            ))
        return Batch(
            self.source.id, self.source.version, self.source.digest, self.category.name,
            money(sum(unit.proposed_cost_irr for unit in self.units)), result,
        )


def _purchase(
    session: Session, access: CompanyAccess, order_id: uuid.UUID, invoice_id: uuid.UUID,
    line_id: uuid.UUID, *, write: bool,
) -> _Purchase:
    access.require("purchasing", "view")
    access.require("asset_register", "view")
    access.require("journals", "view")
    _, invoice = documents.get_document(
        session, access, kind="purchase", order_id=order_id, document_type="invoice",
        document_id=invoice_id,
    )
    pair = next(
        ((line, item) for line, item in documents.document_lines(session, invoice)
         if line.id == line_id and item.asset_category_id), None,
    )
    if not pair:
        raise NotFoundError("asset invoice line not found")
    line, item = pair
    category = register.category(session, access, item.asset_category_id)
    source = journals.purchase_invoice_detail(session, access, invoice.id)
    if not source or not source.journal.posted_at:
        raise ConflictError("post the purchase invoice first")
    if write:
        source = register._locked_source(session, access, source.id)
    units = list(session.scalars(select(FixedAssetPurchaseUnit).where(
        FixedAssetPurchaseUnit.company_id == access.company_id,
        FixedAssetPurchaseUnit.invoice_id == invoice.id,
        FixedAssetPurchaseUnit.invoice_line_id == line.id,
        FixedAssetPurchaseUnit.source_journal_id == source.id,
        FixedAssetPurchaseUnit.source_version == source.version,
    ).order_by(FixedAssetPurchaseUnit.unit_number)))
    if len(units) != line.quantity:
        raise ConflictError("purchase units are incomplete", field_name="source_version")
    registered = list(session.scalars(select(FixedAsset).where(
        FixedAsset.company_id == access.company_id, FixedAsset.purchase_line_id == line.id,
    )))
    return _Purchase(source, category, line, item, units, registered)


def get_batch(
    session: Session, access: CompanyAccess, order_id: uuid.UUID, invoice_id: uuid.UUID,
    line_id: uuid.UUID,
) -> Batch:
    return _purchase(session, access, order_id, invoice_id, line_id, write=False).batch()


def complete(
    session: Session, access: CompanyAccess, order_id: uuid.UUID, invoice_id: uuid.UUID,
    line_id: uuid.UUID, *, source_journal_id: uuid.UUID, source_version: int, digest: str,
    rows: list[UnitInput],
) -> Batch:
    access = orders.lock_current_membership(session, access)
    access.require("asset_register", "create")
    purchase = _purchase(session, access, order_id, invoice_id, line_id, write=True)
    source = purchase.source
    if (source.id, source.version, source.digest) != (source_journal_id, source_version, digest):
        raise ConflictError("purchase journal version changed", field_name="source_version")
    if [row.unit_number for row in rows] != [unit.unit_number for unit in purchase.units]:
        raise InvalidInputError("provide each purchase unit once in order", field_name="units")
    batch = purchase.batch()
    if purchase.registered:
        if any(
            (saved.code, saved.name, saved.serial_number, saved.location, saved.custodian,
             saved.cost_irr) != (row.code, row.name, row.serial_number, row.location,
                                  row.custodian, row.cost_irr)
            for saved, row in zip(batch.units, rows, strict=True)
        ):
            raise ConflictError("purchase units have already been registered")
        return batch
    if sum(int(row.cost_irr) for row in rows) != int(batch.total_irr):
        raise InvalidInputError("asset costs must equal the invoice debit", field_name="units")
    serials: set[str] = set()
    for index, row in enumerate(rows):
        if row.serial_number:
            if row.serial_number in serials:
                raise InvalidInputError(
                    "duplicate serial number", field_name=f"units.{index}.serial_number"
                )
            serials.add(row.serial_number)
        if int(row.cost_irr) <= 0:
            raise InvalidInputError(
                "positive asset cost required", field_name=f"units.{index}.cost_irr"
            )
    # Use a consistent code lock order across concurrent purchases.
    for index in sorted(range(len(rows)), key=lambda index: rows[index].code):
        row, unit = rows[index], purchase.units[index]
        values = register.AssetInput(
            code=row.code, name=row.name, location=row.location, custodian=row.custodian,
            serial_number=row.serial_number, category_id=purchase.category.id,
            acquired_on=source.revision.document_date, basis="acquired",
            source_journal_id=source.id, cost_position=unit.cost_position,
            cost_irr=row.cost_irr, accumulated_position=None, opening_accumulated_irr="0",
            evidence=f"فاکتور خرید {source.revision.operation['invoice_reference']} · "
                     f"ردیف {purchase.line.position} · واحد {unit.unit_number}",
        )
        try:
            asset = register.register_from_source(
                session, access, values, purchase.category, source, unit=unit,
            )
        except ConflictError as exc:
            raise ConflictError(str(exc), field_name=f"units.{index}.code") from exc
        purchase.registered.append(asset)
    return purchase.batch()
