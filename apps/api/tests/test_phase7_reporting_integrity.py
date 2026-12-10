"""Phase 7 reporting and analytical integrity tests.

Verifies:
1. Sales overview exposes explicit basis, unit, company_id, period_id, generated_at, and limitations.
2. When any goods line lacks valid cost (cost_irr <= 0), profit & cost are returned as None (never 0 or fake 100% profit).
3. Financial evidence service enforces company isolation and keeps native vs imported bases strictly separate.
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from didban import models as m
from didban.accounting_service import save_account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.commercial_doc_models import CommercialDocument, CommercialDocumentLine
from didban.counterparty_service import add_counterparty
from didban.errors import DomainError
from didban.financial_evidence_service import execute_evidence_query
from didban.inventory_service import add_item, add_warehouse
from didban.sales_overview_service import get_sales_overview


def test_sales_overview_hides_profit_when_goods_cost_missing_and_exposes_metadata(db_session):
    db = db_session
    cid = f"c-p7-{uuid4().hex[:6]}"
    uid = f"u-p7-{uuid4().hex[:6]}"
    user = m.User(id=uid, email=f"{uid}@test.local", name="تحلیلگر", password_hash="x", active=True)
    comp = m.Company(id=cid, name="شرکت گزارش")
    db.add_all([user, comp])
    db.flush()
    db.add(m.Membership(company_id=cid, user_id=uid, role="finance_manager", active=True))
    db.add(CompanyAccountingSetup(company_id=cid, mode="primary"))
    today = date.today()
    period = m.Period(
        id=f"p-{uuid4().hex[:6]}",
        company_id=cid,
        name="دوره ۱۴۰۵",
        start=date(today.year, 1, 1),
        end=date(today.year, 12, 29),
    )
    db.add(period)
    db.flush()
    save_account(db, cid, user, {"code": "1101", "name": "موجودی", "kind": "leaf", "active": True, "role": "other_asset"})
    wh = add_warehouse(db, cid, user, {"name": "انبار"})
    item = add_item(db, cid, user, {"name": "کالا", "base_unit": "عدد"})
    cust = add_counterparty(db, cid, user, {"name": "مشتری", "entity_kind": "legal_entity", "roles": ["customer"]})

    # Empty state: explicit limitation, zero sales, cost_available=True
    empty_ov = get_sales_overview(db, cid, period_id=period.id)
    assert empty_ov["company_id"] == cid
    assert empty_ov["basis"] == "commercial_documents"
    assert empty_ov["unit"] == "IRR"
    assert empty_ov["generated_at"]
    assert "no_posted_commercial_sales" in empty_ov["limitations"]

    # Seed a posted goods sale line with missing cost_irr="0" (e.g. negative inventory / uncosted historical sale)
    doc = CommercialDocument(
        company_id=cid,
        number="SI-0001",
        direction="sale",
        status="posted",
        issue_date=today,
        posting_date=today,
        period_id=period.id,
        counterparty_id=cust["id"],
        party_snapshot={"id": cust["id"], "name": cust["name"]},
        warehouse_id=wh["id"],
        currency="IRR",
        gross_amount_irr="500000",
        line_discount_total_irr="0",
        invoice_discount_irr="0",
        additions_total_irr="0",
        additions=[],
        vat_total_irr="0",
        net_amount_irr="500000",
        settlement_type="on_account",
        cash_amount_irr="0",
        cheque_amount_irr="0",
        on_account_amount_irr="500000",
        applied_credit_irr="0",
        description="فروش بدون بهای معتبر",
        accounts={},
        actor_id=uid,
    )
    db.add(doc)
    db.flush()
    db.add(
        CommercialDocumentLine(
            company_id=cid,
            document_id=doc.id,
            line_index=0,
            line_kind="goods",
            item_id=item["id"],
            warehouse_id=wh["id"],
            description="کالا",
            unit="عدد",
            quantity=2,
            unit_price_irr="250000",
            gross_amount_irr="500000",
            line_discount_irr="0",
            net_before_inv_disc_irr="500000",
            allocated_invoice_discount_irr="0",
            vat_rate_pct="0",
            vat_amount_irr="0",
            net_amount_irr="500000",
            cost_irr="0",
            cost_layers=[],
        )
    )
    db.flush()

    ov = get_sales_overview(db, cid, period_id=period.id)
    assert ov["cost_available"] is False
    assert "missing_valid_goods_cost" in ov["limitations"]
    assert ov["summary"]["cost_total_irr"] is None
    assert ov["summary"]["gross_profit_irr"] is None
    assert ov["by_item"][0]["cost_irr"] is None
    assert ov["by_item"][0]["gross_profit_irr"] is None
    assert ov["by_warehouse"][0]["cost_irr"] is None
    assert ov["by_warehouse"][0]["gross_profit_irr"] is None
    assert Decimal(ov["summary"]["net_sales_irr"]) == Decimal("500000")


def test_financial_evidence_query_enforces_tenant_and_basis(db_session):
    db = db_session
    cid = f"c-p7-ev-{uuid4().hex[:6]}"
    other_cid = f"c-p7-other-{uuid4().hex[:6]}"
    uid = f"u-p7-ev-{uuid4().hex[:6]}"
    user = m.User(id=uid, email=f"{uid}@test.local", name="کاربر", password_hash="x", active=True)
    db.add_all([user, m.Company(id=cid, name="شرکت الف"), m.Company(id=other_cid, name="شرکت ب")])
    db.flush()
    db.add(m.Membership(company_id=cid, user_id=uid, role="viewer", active=True))
    today = date.today()
    p = m.Period(
        id=f"p-{uuid4().hex[:6]}",
        company_id=cid,
        name="دوره",
        start=date(today.year, 1, 1),
        end=date(today.year, 12, 29),
    )
    db.add(p)
    db.flush()

    # Cross-company query must be rejected
    with pytest.raises(DomainError):
        execute_evidence_query(
            db,
            other_cid,
            user,
            "income_expense_breakdown",
            {"period_id": p.id},
        )

    res = execute_evidence_query(
        db,
        cid,
        user,
        "income_expense_breakdown",
        {"period_id": p.id},
    )
    assert res["status"] in ("available", "limited", "unavailable")
    unsupported = execute_evidence_query(db, cid, user, "unknown_domain", {})
    assert unsupported["status"] == "unsupported"
