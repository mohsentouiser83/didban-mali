"""Prepare and revalidate the VAT effect carried by a commercial invoice journal."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal, localcontext

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_inputs import LineInput, money
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts
from didban.persistence.journal_models import JournalVersion
from didban.persistence.models import ChartAccountRole
from didban.persistence.trade_document_models import TradeDocument
from didban.tax import rates
from didban.trade import documents
from didban.trade.orders import OrderKind
from didban.trade.return_evidence import original_leg


@dataclass(frozen=True)
class Vat:
    total: int
    evidence: dict
    lines: tuple[LineInput, ...]


def capitalized_amount(evidence: dict) -> int:
    if evidence.get("capitalized"):
        return int(evidence.get("nonrecoverable_irr", evidence["total_irr"]))
    return 0


def is_capitalized_line(evidence: dict, line_id: str) -> bool:
    selected = evidence.get("nonrecoverable_line_ids")
    return bool(evidence.get("capitalized")) and (selected is None or line_id in selected)


def plan(  # noqa: PLR0912
    session: Session,
    access: CompanyAccess,
    invoice: TradeDocument,
    direction: OrderKind,
    net_by_line: dict[str, int],
    *,
    expected: Decimal | None,
    no_vat_confirmed: bool,
    recoverable: bool = False,
    nonrecoverable: bool = False,
    nonrecoverable_line_ids: tuple[uuid.UUID, ...] = (),
) -> Vat:
    if no_vat_confirmed:
        if expected is not None or recoverable or nonrecoverable or nonrecoverable_line_ids:
            raise InvalidInputError("select one VAT treatment", field_name="expected_vat_irr")
        return Vat(0, {}, ())
    if expected is None:
        raise InvalidInputError(
            "confirm the no-VAT basis or enter reviewed VAT", field_name="no_vat_confirmed",
        )
    access.require("tax", "view")
    foreign = invoice.currency_code not in (None, "IRR")
    if foreign and (direction != "purchase" or invoice.warehouse_id is not None):
        raise InvalidInputError(
            "a posted VAT basis requires a rial invoice", field_name="currency_code",
        )
    invoice_lines = documents.document_lines(session, invoice)
    items = {order_line.item_id for _, order_line in invoice_lines}
    rules = rates.applicable_for_posting(
        session, access.company_id, items, direction, invoice.document_date,
    )
    if rules.keys() != items:
        raise InvalidInputError(
            "approve a dated VAT rule for every invoice item", field_name="vat_basis",
        )
    total = 0
    entries = []
    original_total = Decimal(0)
    with localcontext(prec=65):
        for line, order_line in invoice_lines:
            rule = rules[order_line.item_id]
            taxable = net_by_line[str(line.id)]
            calculated = taxable * rule.rate_percent / 100
            if calculated != calculated.to_integral_value():
                raise InvalidInputError(
                    "the calculated VAT requires an approved rounding basis",
                    field_name="expected_vat_irr",
                )
            currency_evidence = {}
            if foreign:
                original_basis = line.quantity * line.unit_price_currency
                original_tax = original_basis * rule.rate_percent / 100
                if (original_tax != original_tax.quantize(Decimal("1e-10"))
                        or original_tax * invoice.rate_irr != calculated):
                    raise InvalidInputError(
                        "VAT must convert exactly from the original invoice currency",
                        field_name="expected_vat_irr",
                    )
                original_total += original_tax
                currency_evidence = {
                    "basis_original": money(original_basis),
                    "amount_original": money(original_tax),
                }
            total += int(calculated)
            entries.append({
                "invoice_line_id": str(line.id), "rule_id": str(rule.id),
                "rule_version": rule.version, "rate_percent": money(rule.rate_percent),
                "treatment": rule.treatment, "basis_irr": str(taxable),
                "amount_irr": money(calculated), **currency_evidence,
            })
    if expected != total:
        raise InvalidInputError(
            "reviewed VAT must equal the approved per-line basis", field_name="expected_vat_irr",
        )
    if nonrecoverable and (recoverable or direction != "purchase" or not total
                           or nonrecoverable_line_ids):
        raise InvalidInputError(
            "confirm one treatment for the assessed purchase VAT",
            field_name="nonrecoverable_vat_confirmed",
        )
    selected = {str(line_id) for line_id in nonrecoverable_line_ids}
    assessed = {entry["invoice_line_id"]: int(entry["amount_irr"])
                for entry in entries if int(entry["amount_irr"])}
    if selected and (direction != "purchase" or len(selected) != len(nonrecoverable_line_ids)
                     or not selected <= assessed.keys()):
        raise InvalidInputError(
            "select each nonrecoverable taxable invoice line once",
            field_name="nonrecoverable_vat_line_ids",
        )
    capitalized = total if nonrecoverable else sum(assessed[line_id] for line_id in selected)
    control = total - capitalized
    if direction == "purchase" and control and not recoverable:
        raise InvalidInputError(
            "confirm recoverable input VAT for the remaining assessed tax",
            field_name="recoverable_vat_confirmed",
        )
    mapping = _tax_mapping(session, access, direction) if control else None
    side = "debit" if direction == "purchase" else "credit"
    tax_lines = (
        LedgerLeg(mapping.account_id, None, None).whole_rial_lines(control, side) if mapping else ()
    )
    return Vat(total, {
        "total_irr": str(total), "lines": entries,
        **({"total_original": money(original_total), "currency_code": invoice.currency_code}
           if foreign else {}),
        "account_id": str(mapping.account_id) if mapping else None,
        "account_role_version": mapping.version if mapping else None,
        **({"recoverable": recoverable} if direction == "purchase" else {}),
        **({"capitalized": True} if capitalized else {}),
        **({"nonrecoverable_line_ids": sorted(selected), "nonrecoverable_irr": str(capitalized)}
           if selected else {}),
    }, tuple(tax_lines))


def _tax_mapping(
    session: Session, access: CompanyAccess, direction: OrderKind,
) -> ChartAccountRole:
    role, side, group = (
        ("input_vat", "debit", "1") if direction == "purchase" else ("output_vat", "credit", "3")
    )
    mapping = session.get(ChartAccountRole, (access.company_id, role), populate_existing=True)
    accounts = get_accounts(session, access, {mapping.account_id}) if mapping else {}
    account = accounts.get(mapping.account_id) if mapping else None
    if (
        account is None or not account.is_active or account.level != "subsidiary"
        or account.normal_balance != side or not account.code.startswith(group)
    ):
        raise InvalidInputError("configure the separate VAT account", field_name="account_mapping")
    return mapping


def verify(
    session: Session, access: CompanyAccess, invoice: TradeDocument, direction: OrderKind,
    approved: dict | None, net: dict[str, int],
) -> None:
    if approved is None:
        return
    current = plan(
        session, access, invoice, direction, net,
        expected=Decimal(approved["total_irr"]), no_vat_confirmed=False,
        recoverable=approved.get("recoverable", False),
        nonrecoverable=approved.get("capitalized", False) and
        "nonrecoverable_line_ids" not in approved,
        nonrecoverable_line_ids=tuple(
            uuid.UUID(line_id) for line_id in approved.get("nonrecoverable_line_ids", ())
        ),
    )
    if current.evidence != approved:
        raise ConflictError("approved invoice VAT evidence has changed", field_name="version")


def returned_amount(
    session: Session, revision: JournalVersion, invoice_line_id: uuid.UUID,
    quantity: Decimal, *, purchase: bool,
) -> int:
    if "vat" not in (revision.operation or {}):
        return 0
    result = session.scalar(select(func.didban_returned_vat(
        revision.company_id, revision.journal_id, invoice_line_id, quantity, purchase,
    )))
    return int(result)


def reversal_lines(
    session: Session, revision: JournalVersion, amount: Decimal,
    *, purchase: bool, other_accounts: set[uuid.UUID],
) -> list[LineInput]:
    if not amount:
        return []
    account = revision.operation["vat"]["account_id"]
    if uuid.UUID(account) in other_accounts:
        raise InvalidInputError("use a separate VAT account", field_name="account_mapping")
    leg = original_leg(session, revision, account, "debit" if purchase else "credit")
    return leg.whole_rial_lines(int(amount), "credit" if purchase else "debit")
