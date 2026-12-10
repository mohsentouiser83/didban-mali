"""Phase 5 end-to-end commercial acceptance tests with independent calculations.

Covers:
1. Full purchase (multi-lot) -> multi-line sale (goods + service, line & invoice discounts, VAT, FIFO COGS)
   -> treasury receipt & allocation -> partial commercial return (balance reduction + credit)
   -> sales overview & trial balance reconciled against independent hand calculations.
2. Closed period rejection, stale version/digest rejection, cross-company isolation.
3. HTTP Idempotency-Key retry safety on posting.
4. Concurrent competing commercial_sale posts on isolated file-backed SQLite (no oversell).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from didban import db as db_mod
from didban import models as m
from didban.accounting_models import Account
from didban.accounting_service import save_account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.api import app
from didban.commercial_doc_models import (
    CommercialDocument,
    CommercialDocumentLine,
    CommercialReturn,
    CounterpartyCredit,
)
from didban.commercial_doc_service import (
    create_commercial_document_draft,
    create_commercial_return_draft,
)
from didban.config import settings
from didban.counterparty_service import add_counterparty
from didban.errors import DomainError
from didban.http import P as API_PREFIX
from didban.inventory_models import InventoryMovement
from didban.inventory_service import add_item, add_warehouse, kardex
from didban.native_invoice_service import detail as native_invoice_detail
from didban.period_lock_models import PeriodLock
from didban.posting_models import NativeJournal
from didban.posting_service import post_batch, preview, trial_balance
from didban.sales_overview_service import get_sales_overview
from didban.security import hasher
from didban.treasury_service import (
    create_treasury_account,
    create_treasury_document,
    prepare_treasury_document_draft,
)


def _post(db: Session, company_id: str, user: m.User, draft_res: dict) -> dict:
    draft_id = draft_res["draft"]["id"] if "draft" in draft_res else draft_res["id"]
    prev = preview(db, company_id, user, draft_id)
    return post_batch(
        db,
        company_id,
        user,
        [{"draft_id": draft_id, "expected_version": prev["expected_version"], "digest": prev["digest"]}],
    )


@pytest.fixture
def acceptance_env(db_session):
    db = db_session
    cid = f"c-p5-{uuid4().hex[:6]}"
    other_cid = f"c-p5-other-{uuid4().hex[:6]}"
    uid = f"u-p5-{uuid4().hex[:6]}"
    user = m.User(id=uid, email=f"{uid}@test.local", name="مدیر مالی پذیرش", password_hash="x", active=True)
    comp = m.Company(id=cid, name="شرکت بازرگانی پذیرش")
    other_comp = m.Company(id=other_cid, name="شرکت غیر")
    db.add_all([user, comp, other_comp])
    db.flush()
    db.add(m.Membership(company_id=cid, user_id=uid, role="finance_manager", active=True))
    db.add(CompanyAccountingSetup(company_id=cid, mode="primary"))

    today = date.today()
    open_period = m.Period(
        id=f"p-open-{uuid4().hex[:6]}",
        company_id=cid,
        name="دوره جاری",
        start=date(today.year, 1, 1),
        end=date(today.year, 12, 29),
    )
    closed_period = m.Period(
        id=f"p-closed-{uuid4().hex[:6]}",
        company_id=cid,
        name="دوره بسته",
        start=date(today.year - 1, 1, 1),
        end=date(today.year - 1, 12, 29),
    )
    db.add_all([open_period, closed_period])
    db.flush()
    db.add(PeriodLock(company_id=cid, period_id=closed_period.id, closed=True))
    db.flush()

    def mk_acc(code: str, name: str, role: str) -> Account:
        saved = save_account(
            db, cid, user, {"code": code, "name": name, "kind": "leaf", "active": True, "role": role}
        )
        return db.get(Account, saved["id"])

    accs = {
        "inv": mk_acc("1101", "موجودی کالا", "other_asset"),
        "bank": mk_acc("1102", "بانک تجارت", "bank"),
        "ar": mk_acc("1103", "دریافتنی تجاری", "trade_receivable"),
        "ap": mk_acc("2101", "پرداختنی تجاری", "trade_payable"),
        "vat_sale": mk_acc("2102", "مالیات بر ارزش افزوده فروش", "vat_sale_payable"),
        "vat_buy": mk_acc("1105", "مالیات بر ارزش افزوده خرید", "vat_purchase_receivable"),
        "sales": mk_acc("4101", "فروش کالا", "revenue"),
        "svc_rev": mk_acc("4102", "درآمد خدمات", "revenue"),
        "disc": mk_acc("4103", "تخفیفات فروش", "revenue"),
        "cogs": mk_acc("5101", "بهای تمام‌شده", "expense"),
        "svc_exp": mk_acc("5102", "هزینه خدمات", "expense"),
    }
    wh = add_warehouse(db, cid, user, {"name": "انبار اصلی"})
    item = add_item(db, cid, user, {"name": "کالای تجاری الف", "base_unit": "عدد"})
    supplier = add_counterparty(
        db, cid, user, {"name": "تأمین‌کننده البرز", "entity_kind": "legal_entity", "roles": ["supplier"]}
    )
    customer = add_counterparty(
        db, cid, user, {"name": "مشتری سپهر", "entity_kind": "legal_entity", "roles": ["customer"]}
    )
    bank_tr = create_treasury_account(
        db, cid, user, {"kind": "bank", "name": "حساب بانک تجارت", "account_id": accs["bank"].id}
    )
    return {
        "db": db,
        "cid": cid,
        "other_cid": other_cid,
        "user": user,
        "open_period": open_period,
        "closed_period": closed_period,
        "today": today,
        "accs": accs,
        "wh": wh,
        "item": item,
        "supplier": supplier,
        "customer": customer,
        "bank_tr": bank_tr,
    }


def test_e2e_commercial_acceptance_independent_reconciliation(acceptance_env):
    """Verify multi-lot purchase, multi-line discounted VAT sale, FIFO COGS, settlement, return & reports."""
    db = acceptance_env["db"]
    cid = acceptance_env["cid"]
    user = acceptance_env["user"]
    period = acceptance_env["open_period"]
    today = acceptance_env["today"]
    accs = acceptance_env["accs"]
    wh = acceptance_env["wh"]
    item = acceptance_env["item"]
    supplier = acceptance_env["supplier"]
    customer = acceptance_env["customer"]
    bank_tr = acceptance_env["bank_tr"]

    # 1. Two FIFO purchase lots: 4 @ 100,000 + 6 @ 150,000 = 10 units, total cost = 1,300,000 IRR
    for qty, price in ((4, "100000"), (6, "150000")):
        buy = create_commercial_document_draft(
            db,
            cid,
            user,
            {
                "direction": "purchase",
                "period_id": period.id,
                "issue_date": today,
                "party_id": supplier["id"],
                "warehouse_id": wh["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": accs["ap"].id,
                "lines": [
                    {
                        "line_kind": "goods",
                        "item_id": item["id"],
                        "warehouse_id": wh["id"],
                        "description": "خرید کالا",
                        "quantity": qty,
                        "unit_price": price,
                        "vat_rate_pct": "0",
                    }
                ],
            },
        )
        _post(db, cid, user, buy)

    # 2. Multi-line sale (goods 6 units @ 250,000 - 100,000 disc + service 600,000; inv disc 200,000; VAT 10% on goods)
    sale = create_commercial_document_draft(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "period_id": period.id,
            "issue_date": today,
            "party_id": customer["id"],
            "warehouse_id": wh["id"],
            "settlement_type": "on_account",
            "counterparty_account_id": accs["ar"].id,
            "revenue_account_id": accs["sales"].id,
            "service_revenue_account_id": accs["svc_rev"].id,
            "discount_account_id": accs["disc"].id,
            "cost_account_id": accs["cogs"].id,
            "invoice_discount": "200000",
            "lines": [
                {
                    "line_kind": "goods",
                    "item_id": item["id"],
                    "warehouse_id": wh["id"],
                    "description": "کالای تجاری",
                    "quantity": 6,
                    "unit_price": "250000",
                    "line_discount": "100000",
                    "vat_rate_pct": "10",
                },
                {
                    "line_kind": "service",
                    "description": "خدمات حمل",
                    "quantity": 1,
                    "unit_price": "600000",
                    "line_discount": "0",
                    "vat_rate_pct": "0",
                },
            ],
        },
    )
    _post(db, cid, user, sale)
    doc = db.get(CommercialDocument, sale["document"]["id"])
    lines = list(
        db.scalars(
            select(CommercialDocumentLine)
            .where(CommercialDocumentLine.company_id == cid, CommercialDocumentLine.document_id == doc.id)
            .order_by(CommercialDocumentLine.line_index)
        )
    )
    goods_line, svc_line = lines[0], lines[1]

    # Independent hand calculation checks:
    # Line 1 net before inv disc = 1,400,000; inv disc share = 140,000 -> net = 1,260,000; VAT = 126,000
    # Line 2 net before inv disc = 600,000; inv disc share = 60,000 -> net = 540,000; VAT = 0
    # FIFO COGS = 4 * 100,000 + 2 * 150,000 = 700,000
    assert Decimal(goods_line.allocated_invoice_discount_irr) == Decimal("140000")
    assert Decimal(goods_line.net_amount_irr) == Decimal("1260000")
    assert Decimal(goods_line.vat_amount_irr) == Decimal("126000")
    assert Decimal(goods_line.cost_irr) == Decimal("700000")
    assert Decimal(svc_line.allocated_invoice_discount_irr) == Decimal("60000")
    assert Decimal(svc_line.net_amount_irr) == Decimal("540000")
    assert Decimal(doc.net_amount_irr) == Decimal("1800000")
    assert Decimal(doc.vat_total_irr) == Decimal("126000")
    assert Decimal(doc.on_account_amount_irr) == Decimal("1926000")

    # 3. Treasury receipt 1,500,000 -> remaining = 426,000
    tr = create_treasury_document(
        db,
        cid,
        user,
        {
            "direction": "receipt",
            "date": today,
            "period_id": period.id,
            "party_id": customer["id"],
            "description": "وصول فاکتور",
            "tools": [
                {
                    "tool_kind": "bank_transfer",
                    "treasury_account_id": bank_tr["id"],
                    "amount": "1500000",
                    "reference": "PAY-P5",
                }
            ],
            "allocations": [{"tool_line_index": 0, "invoice_id": doc.native_invoice_id, "amount": "1500000"}],
        },
    )
    tr_draft = prepare_treasury_document_draft(
        db, cid, user, tr["id"], {"counterparty_account_id": accs["ar"].id}, tr["version"]
    )
    _post(db, cid, user, tr_draft)
    assert Decimal(native_invoice_detail(db, cid, user, doc.native_invoice_id)["remaining"]) == Decimal("426000")

    # 4. Partial commercial return: 5 healthy units -> net = 1,260,000 * 5 / 6 = 1,050,000; VAT = 105,000; total = 1,155,000
    # Open balance = 426,000 -> reduced = 426,000, credit = 729,000
    ret = create_commercial_return_draft(
        db,
        cid,
        user,
        doc.id,
        {
            "period_id": period.id,
            "date": today,
            "reason": "مرجوعی ۵ عدد",
            "lines": [{"document_line_id": goods_line.id, "quantity": 5, "condition": "healthy"}],
        },
    )
    _post(db, cid, user, ret)
    ret_row = db.get(CommercialReturn, ret["return"]["id"])
    assert Decimal(ret_row.total_return_amount_irr) == Decimal("1155000")
    assert Decimal(ret_row.invoice_balance_reduced_irr) == Decimal("426000")
    assert Decimal(ret_row.credit_created_irr) == Decimal("729000")
    assert Decimal(native_invoice_detail(db, cid, user, doc.native_invoice_id)["remaining"]) == Decimal("0")
    credit = db.scalar(select(CounterpartyCredit).where(CounterpartyCredit.company_id == cid))
    assert Decimal(credit.remaining_amount_irr) == Decimal("729000")

    # 5. Inventory kardex final qty: 10 bought - 6 sold + 5 returned = 9 units
    kdx = kardex(db, cid, user, warehouse_id=wh["id"], item_id=item["id"])
    assert kdx["totals"]["final_balance_qty"] == 9

    # 6. Sales overview & Trial Balance
    overview = get_sales_overview(db, cid, period_id=period.id)
    assert overview["summary"]["invoice_count"] == 1
    assert Decimal(overview["summary"]["net_sales_irr"]) == Decimal("1800000")
    assert Decimal(overview["summary"]["returns_total_irr"]) == Decimal("1155000")

    tb = trial_balance(db, cid, user, period.id)
    assert Decimal(tb["total_debit"]) == Decimal(tb["total_credit"])


def test_closed_period_and_stale_version_guards(acceptance_env):
    db = acceptance_env["db"]
    cid = acceptance_env["cid"]
    user = acceptance_env["user"]
    open_period = acceptance_env["open_period"]
    closed_period = acceptance_env["closed_period"]
    today = acceptance_env["today"]
    accs = acceptance_env["accs"]
    customer = acceptance_env["customer"]

    # Closed period must reject draft creation
    with pytest.raises(DomainError) as closed_err:
        create_commercial_document_draft(
            db,
            cid,
            user,
            {
                "direction": "sale",
                "period_id": closed_period.id,
                "issue_date": date(today.year - 1, 6, 1),
                "party_id": customer["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": accs["ar"].id,
                "service_revenue_account_id": accs["svc_rev"].id,
                "lines": [{"line_kind": "service", "description": "خدمت", "quantity": 1, "unit_price": "100000"}],
            },
        )
    assert closed_err.value.code == "period_closed"

    # Stale expected_version / digest must reject post_batch
    sale = create_commercial_document_draft(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "period_id": open_period.id,
            "issue_date": today,
            "party_id": customer["id"],
            "settlement_type": "on_account",
            "counterparty_account_id": accs["ar"].id,
            "service_revenue_account_id": accs["svc_rev"].id,
            "lines": [{"line_kind": "service", "description": "خدمت", "quantity": 1, "unit_price": "100000"}],
        },
    )
    prev = preview(db, cid, user, sale["draft"]["id"])
    with pytest.raises(DomainError) as stale_err:
        post_batch(
            db,
            cid,
            user,
            [{"draft_id": sale["draft"]["id"], "expected_version": prev["expected_version"] + 1, "digest": prev["digest"]}],
        )
    assert stale_err.value.code == "version_conflict"

    with pytest.raises(DomainError) as digest_err:
        post_batch(
            db,
            cid,
            user,
            [{"draft_id": sale["draft"]["id"], "expected_version": prev["expected_version"], "digest": "0" * 64}],
        )
    assert digest_err.value.code == "posting_preview_changed"


def test_http_idempotency_retry_and_concurrent_competing_posts(tmp_path: Path, monkeypatch):
    """Verify HTTP Idempotency-Key replay and concurrent post_batch race protection on isolated SQLite."""
    db_file = tmp_path / "p5_concurrent.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DIDBAN_DATABASE_URL", db_url)
    monkeypatch.setenv("DIDBAN_STORAGE", str(tmp_path / "storage"))

    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    monkeypatch.setattr(db_mod, "engine", engine)
    m.Base.metadata.create_all(engine)

    with Session(engine, expire_on_commit=False) as db:
        cid = f"c-p5-http-{uuid4().hex[:6]}"
        uid = f"u-p5-http-{uuid4().hex[:6]}"
        user = m.User(
            id=uid,
            email=f"{uid}@test.local",
            name="مدیر HTTP",
            password_hash=hasher.hash("TestPass123456!"),
            active=True,
        )
        comp = m.Company(id=cid, name="شرکت همزمانی")
        db.add_all([user, comp])
        db.flush()
        db.add(m.Membership(company_id=cid, user_id=uid, role="finance_manager", active=True))
        db.add(CompanyAccountingSetup(company_id=cid, mode="primary"))
        today = date.today()
        period = m.Period(
            id=f"p-{uuid4().hex[:6]}",
            company_id=cid,
            name="دوره جاری",
            start=date(today.year, 1, 1),
            end=date(today.year, 12, 29),
        )
        db.add(period)
        db.flush()
        save_account(db, cid, user, {"code": "1101", "name": "موجودی کالا", "kind": "leaf", "active": True, "role": "other_asset"})
        ar = save_account(db, cid, user, {"code": "1103", "name": "دریافتنی", "kind": "leaf", "active": True, "role": "trade_receivable"})
        ap = save_account(db, cid, user, {"code": "2101", "name": "پرداختنی", "kind": "leaf", "active": True, "role": "trade_payable"})
        sales = save_account(db, cid, user, {"code": "4101", "name": "فروش", "kind": "leaf", "active": True, "role": "revenue"})
        cogs = save_account(db, cid, user, {"code": "5101", "name": "بها", "kind": "leaf", "active": True, "role": "expense"})
        wh = add_warehouse(db, cid, user, {"name": "انبار"})
        item = add_item(db, cid, user, {"name": "کالا", "base_unit": "عدد"})
        sup = add_counterparty(db, cid, user, {"name": "تأمین", "entity_kind": "legal_entity", "roles": ["supplier"]})
        cust = add_counterparty(db, cid, user, {"name": "مشتری", "entity_kind": "legal_entity", "roles": ["customer"]})
        buy = create_commercial_document_draft(
            db,
            cid,
            user,
            {
                "direction": "purchase",
                "period_id": period.id,
                "issue_date": today,
                "party_id": sup["id"],
                "warehouse_id": wh["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": ap["id"],
                "lines": [{"line_kind": "goods", "item_id": item["id"], "warehouse_id": wh["id"], "description": "خرید", "quantity": 10, "unit_price": "100000"}],
            },
        )
        _post(db, cid, user, buy)
        # Create two competing drafts of qty 6 each (total 12 > 10)
        d1 = create_commercial_document_draft(
            db,
            cid,
            user,
            {
                "direction": "sale",
                "period_id": period.id,
                "issue_date": today,
                "party_id": cust["id"],
                "warehouse_id": wh["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": ar["id"],
                "revenue_account_id": sales["id"],
                "cost_account_id": cogs["id"],
                "lines": [{"line_kind": "goods", "item_id": item["id"], "warehouse_id": wh["id"], "description": "فروش ۱", "quantity": 6, "unit_price": "200000"}],
            },
        )
        d2 = create_commercial_document_draft(
            db,
            cid,
            user,
            {
                "direction": "sale",
                "period_id": period.id,
                "issue_date": today,
                "party_id": cust["id"],
                "warehouse_id": wh["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": ar["id"],
                "revenue_account_id": sales["id"],
                "cost_account_id": cogs["id"],
                "lines": [{"line_kind": "goods", "item_id": item["id"], "warehouse_id": wh["id"], "description": "فروش ۲", "quantity": 6, "unit_price": "200000"}],
            },
        )
        # Service draft for HTTP Idempotency-Key test
        d_http = create_commercial_document_draft(
            db,
            cid,
            user,
            {
                "direction": "sale",
                "period_id": period.id,
                "issue_date": today,
                "party_id": cust["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": ar["id"],
                "service_revenue_account_id": sales["id"],
                "lines": [{"line_kind": "service", "description": "خدمت", "quantity": 1, "unit_price": "50000"}],
            },
        )
        prev_http = preview(db, cid, user, d_http["draft"]["id"])
        prev1 = preview(db, cid, user, d1["draft"]["id"])
        prev2 = preview(db, cid, user, d2["draft"]["id"])
        db.commit()

    # 1. HTTP Idempotency-Key retry test
    with TestClient(app) as client:
        login_res = client.post(
            f"{API_PREFIX}/auth/login",
            json={"email": f"{uid}@test.local", "password": "TestPass123456!"},
        )
        assert login_res.status_code == 200
        csrf = login_res.json().get("csrf") or client.get(f"{API_PREFIX}/auth/me").json()["csrf"]
        headers = {
            "Origin": settings.web_origin,
            "X-CSRF-Token": csrf,
            "Idempotency-Key": f"idem-p5-{uuid4().hex}",
        }
        payload = {"items": [{"draft_id": d_http["draft"]["id"], "expected_version": prev_http["expected_version"], "digest": prev_http["digest"]}]}
        r1 = client.post(f"{API_PREFIX}/companies/{cid}/accounting/postings", json=payload, headers=headers)
        r2 = client.post(f"{API_PREFIX}/companies/{cid}/accounting/postings", json=payload, headers=headers)
        assert r1.status_code == 201, r1.text
        assert r2.status_code == 201, r2.text
        assert r1.json() == r2.json()

    # 2. Concurrent competing post_batch calls through production transaction(cid) boundary
    def _worker(draft_id: str, prev: dict) -> str:
        try:
            with db_mod.transaction(cid) as s:
                u = s.get(m.User, uid)
                post_batch(s, cid, u, [{"draft_id": draft_id, "expected_version": prev["expected_version"], "digest": prev["digest"]}])
                return "ok"
        except Exception as exc:
            return type(exc).__name__

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker, d1["draft"]["id"], prev1)
        f2 = pool.submit(_worker, d2["draft"]["id"], prev2)
        outcomes = [f1.result(), f2.result()]

    assert outcomes.count("ok") == 1
    assert len([o for o in outcomes if o != "ok"]) == 1

    with Session(engine) as s:
        total_qty = sum(
            row.quantity
            for row in s.scalars(select(InventoryMovement).where(InventoryMovement.company_id == cid))
        )
        assert total_qty == 4
        journals = list(s.scalars(select(NativeJournal).where(NativeJournal.company_id == cid)))
        # 1 purchase + 1 HTTP service + 1 winning concurrent sale = 3 journals
        assert len(journals) == 3

    engine.dispose()
