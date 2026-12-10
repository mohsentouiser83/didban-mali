"""Phase 4 end-to-end commercial accounting flow & boundary tests (proforma -> invoice -> journal -> settlement -> report)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from didban.accounting_models import Account, Draft
from didban.accounting_service import save_account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.commercial_doc_models import CommercialDocument
from didban.commercial_doc_service import create_commercial_document_draft, get_document
from didban.commercial_models import ProformaInvoice
from didban.commercial_service import add_counterparty, convert_proforma, create_proforma
from didban.errors import DomainError
from didban.inventory_models import InventoryMovement
from didban.inventory_service import add_item, add_warehouse
from didban.models import Base, Company, Membership, Period, User
from didban.native_invoice_models import NativeInvoice
from didban.native_invoice_service import allocate as allocate_native_invoice
from didban.operation_service import create as create_operation
from didban.period_lock_models import PeriodLock
from didban.posting_models import NativeJournal
from didban.posting_service import discard_draft, post_batch, preview, trial_balance


@pytest.fixture()
def commercial_e2e_env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'phase4.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        u1 = User(id="u-fm", email="fm@test.local", name="مدیر مالی", password_hash="test")
        u2 = User(id="u-other", email="other@test.local", name="کاربر شرکت دیگر", password_hash="test")
        c1 = Company(id="c1", name="شرکت بازرگانی یک", business_mode="trading", allow_negative_inventory=True)
        c2 = Company(id="c2", name="شرکت بازرگانی دو", business_mode="trading")
        db.add_all([u1, u2, c1, c2])
        db.flush()
        db.add_all(
            [
                Membership(company_id="c1", user_id="u-fm", role="finance_manager", active=True),
                Membership(company_id="c2", user_id="u-other", role="finance_manager", active=True),
                CompanyAccountingSetup(company_id="c1", mode="primary"),
                CompanyAccountingSetup(company_id="c2", mode="primary"),
            ]
        )
        p1 = Period(id="p1", company_id="c1", name="۱۴۰۵", start=date(2026, 1, 1), end=date(2026, 12, 31))
        p2 = Period(id="p2", company_id="c2", name="۱۴۰۵", start=date(2026, 1, 1), end=date(2026, 12, 31))
        db.add_all([p1, p2])
        db.flush()

        def mk_acc(code: str, name: str, kind: str) -> Account:
            res = save_account(db, "c1", u1, {"code": code, "name": name, "kind": kind})
            return db.get(Account, res["id"])

        accs = {
            "cash": mk_acc("101", "نقد و بانک", "asset"),
            "ar": mk_acc("102", "حساب‌های دریافتنی", "asset"),
            "inv": mk_acc("103", "موجودی کالا", "asset"),
            "notes_rec": mk_acc("104", "اسناد دریافتنی", "asset"),
            "ap": mk_acc("201", "حساب‌های پرداختنی", "liability"),
            "sales": mk_acc("401", "فروش کالا", "revenue"),
            "svc_rev": mk_acc("402", "درآمد خدمات", "revenue"),
            "disc": mk_acc("403", "تخفیفات فروش", "revenue"),
            "cogs": mk_acc("501", "بهای تمام‌شده", "expense"),
        }
        wh = add_warehouse(db, "c1", u1, {"code": "WH1", "name": "انبار مرکزی"})
        item = add_item(
            db,
            "c1",
            u1,
            {"code": "ITM1", "name": "کالای تجاری", "item_kind": "goods", "inventory_account_id": accs["inv"].id},
        )
        cust = add_counterparty(db, "c1", u1, {"code": "C1", "name": "مشتری الف", "type": "customer"})
        supp = add_counterparty(db, "c1", u1, {"code": "S1", "name": "تأمین‌کننده ب", "type": "supplier"})
        db.commit()
        yield {
            "db": db,
            "u1": u1,
            "u2": u2,
            "c1": c1,
            "c2": c2,
            "p1": p1,
            "accs": accs,
            "wh": wh,
            "item": item,
            "cust": cust,
            "supp": supp,
        }
    engine.dispose()


def test_proforma_to_invoice_journal_settlement_and_report_e2e(commercial_e2e_env):
    env = commercial_e2e_env
    db, u1, cid, p1, accs, wh, item, cust = (
        env["db"],
        env["u1"],
        "c1",
        env["p1"],
        env["accs"],
        env["wh"],
        env["item"],
        env["cust"],
    )
    today = date.today()

    # 1. Issue multi-line proforma (goods + service, line discount + invoice discount)
    pf = create_proforma(
        db,
        cid,
        u1,
        {
            "direction": "sale",
            "date": today,
            "expiry_date": today + timedelta(days=10),
            "party_id": cust["id"],
            "description": "پیش‌فاکتور فروش E2E",
            "invoice_discount": "500",
            "lines": [
                {"line_kind": "goods", "item_id": item["id"], "description": "کالای تجاری", "quantity": 2, "unit_price": "5000", "discount": "1000"},
                {"line_kind": "service", "description": "نصب و راه‌اندازی", "quantity": 1, "unit_price": "1000", "discount": "0"},
            ],
        },
    )
    assert pf["status"] == "issued"
    # Before conversion: zero journals, zero commercial docs, zero movements
    assert db.scalar(select(NativeJournal).where(NativeJournal.company_id == cid)) is None
    assert db.scalar(select(CommercialDocument).where(CommercialDocument.company_id == cid)) is None

    # 2. Convert proforma -> creates CommercialDocument + Draft; proforma becomes conversion_pending
    conv = convert_proforma(
        db,
        cid,
        u1,
        pf["id"],
        pf["version"],
        {
            "period_id": p1.id,
            "warehouse_id": wh["id"],
            "settlement_type": "mixed",
            "cash_amount": "3500",
            "on_account_amount": "6000",
            "cash_account_id": accs["cash"].id,
            "counterparty_account_id": accs["ar"].id,
            "revenue_account_id": accs["sales"].id,
            "service_revenue_account_id": accs["svc_rev"].id,
            "discount_account_id": accs["disc"].id,
            "cost_account_id": accs["cogs"].id,
        },
    )
    pf_row = db.get(ProformaInvoice, pf["id"])
    assert pf_row.status == "conversion_pending"
    assert conv["financial_effect"] is False

    # 3. Discard draft -> proforma reverts to issued, doc becomes discarded
    draft_row = db.get(Draft, conv["draft"]["id"])
    discard_draft(db, cid, u1, draft_row.id, "اصلاح پیش‌فاکتور", draft_row.version)
    db.refresh(pf_row)
    assert pf_row.status == "issued"
    assert get_document(db, cid, u1, conv["document"]["id"])["status"] == "discarded"

    # 4. Re-convert & post exact version/digest
    conv2 = convert_proforma(
        db,
        cid,
        u1,
        pf["id"],
        pf_row.version,
        {
            "period_id": p1.id,
            "warehouse_id": wh["id"],
            "settlement_type": "mixed",
            "cash_amount": "3500",
            "on_account_amount": "6000",
            "cash_account_id": accs["cash"].id,
            "counterparty_account_id": accs["ar"].id,
            "revenue_account_id": accs["sales"].id,
            "service_revenue_account_id": accs["svc_rev"].id,
            "discount_account_id": accs["disc"].id,
            "cost_account_id": accs["cogs"].id,
        },
    )
    prev = preview(db, cid, u1, conv2["draft"]["id"])
    # Stale version rejected
    with pytest.raises(DomainError) as stale_err:
        post_batch(
            db,
            cid,
            u1,
            [{"draft_id": prev["draft_id"], "expected_version": prev["expected_version"] + 99, "digest": prev["digest"]}],
        )
    assert stale_err.value.status == 409

    # Valid posting
    posted = post_batch(
        db,
        cid,
        u1,
        [{"draft_id": prev["draft_id"], "expected_version": prev["expected_version"], "digest": prev["digest"]}],
    )
    journal_id = posted["items"][0]["id"]
    db.refresh(pf_row)
    assert pf_row.status == "converted"

    doc_after = get_document(db, cid, u1, conv2["document"]["id"])
    assert doc_after["status"] == "posted"
    # Manual reference math:
    # Line 1: 2*5000 = 10000, line_disc = 1000 -> net_before_inv = 9000
    # Line 2: 1*1000 = 1000, line_disc = 0 -> net_before_inv = 1000
    # Total before inv disc = 10000; inv_disc = 500 -> D24 shares: 450 & 50 -> Net = 8550 + 950 = 9500
    assert Decimal(doc_after["net_amount_irr"]) == Decimal("9500")
    assert Decimal(doc_after["cash_amount_irr"]) == Decimal("3500")
    assert Decimal(doc_after["on_account_amount_irr"]) == Decimal("6000")

    # Separate realities linked: CommercialDocument, NativeJournal, InventoryMovement, NativeInvoice
    movs = list(db.scalars(select(InventoryMovement).where(InventoryMovement.company_id == cid, InventoryMovement.journal_id == journal_id)))
    assert len(movs) == 1
    assert movs[0].quantity == -2
    ni = db.get(NativeInvoice, doc_after["native_invoice_id"])
    assert ni is not None and ni.direction == "sale"

    # Duplicate posting rejected
    with pytest.raises(DomainError) as dup_err:
        post_batch(
            db,
            cid,
            u1,
            [{"draft_id": prev["draft_id"], "expected_version": prev["expected_version"] + 1, "digest": prev["digest"]}],
        )
    assert dup_err.value.status == 409

    # 5. Settlement (receipt for 6,000 on-account) -> post -> allocate to NativeInvoice
    rec_op = create_operation(
        db,
        cid,
        u1,
        {
            "kind": "receipt",
            "period_id": p1.id,
            "date": today,
            "description": "وصول مانده فاکتور",
            "source_reference": "REC-E2E-1",
            "unit": "IRR",
            "party_id": cust["id"],
            "accounts": {"bank_a": accs["cash"].id, "trade_receivable": accs["ar"].id},
            "amounts": {"amount": "6000"},
        },
    )
    rec_prev = preview(db, cid, u1, rec_op["draft"]["id"])
    rec_post = post_batch(
        db,
        cid,
        u1,
        [{"draft_id": rec_prev["draft_id"], "expected_version": rec_prev["expected_version"], "digest": rec_prev["digest"]}],
    )
    alloc = allocate_native_invoice(
        db,
        cid,
        u1,
        ni.id,
        {"operation_id": rec_op["operation_id"], "journal_digest": rec_post["items"][0]["digest"], "amount": "6000"},
        ni.version,
    )
    assert Decimal(alloc["remaining"]) == Decimal("0")

    # 6. Trial balance matches manual reference without double-counting
    tb = trial_balance(db, cid, u1, p1.id)

    def debit_by_code(c: str) -> Decimal:
        return sum((Decimal(r["debit"]) for r in tb["items"] if r["code"] == c), Decimal(0))

    def credit_by_code(c: str) -> Decimal:
        return sum((Decimal(r["credit"]) for r in tb["items"] if r["code"] == c), Decimal(0))
    # Cash: 3500 (sale cash) + 6000 (receipt) = 9500 debit
    assert debit_by_code("101") == Decimal("9500")
    # AR: 6000 debit (sale) and 6000 credit (receipt) -> 0 net balance
    assert debit_by_code("102") == Decimal("6000")
    assert credit_by_code("102") == Decimal("6000")


def test_commercial_purchase_and_duplicate_batch_rejection(commercial_e2e_env):
    env = commercial_e2e_env
    db, u1, cid, p1, accs, wh, item, supp = (
        env["db"],
        env["u1"],
        "c1",
        env["p1"],
        env["accs"],
        env["wh"],
        env["item"],
        env["supp"],
    )
    today = date.today()
    purch = create_commercial_document_draft(
        db,
        cid,
        u1,
        {
            "direction": "purchase",
            "period_id": p1.id,
            "issue_date": today,
            "party_id": supp["id"],
            "warehouse_id": wh["id"],
            "settlement_type": "on_account",
            "counterparty_account_id": accs["ap"].id,
            "inventory_account_id": accs["inv"].id,
            "lines": [
                {"line_kind": "goods", "item_id": item["id"], "description": "خرید کالا", "quantity": 4, "unit_price": "2500", "line_discount": "0"}
            ],
        },
    )
    prev = preview(db, cid, u1, purch["draft"]["id"])
    # Same draft twice in one batch (simulating concurrent/duplicate request) is rejected
    with pytest.raises(DomainError) as dup_batch:
        post_batch(
            db,
            cid,
            u1,
            [
                {"draft_id": prev["draft_id"], "expected_version": prev["expected_version"], "digest": prev["digest"]},
                {"draft_id": prev["draft_id"], "expected_version": prev["expected_version"], "digest": prev["digest"]},
            ],
        )
    assert dup_batch.value.code == "duplicate_draft"

    posted = post_batch(
        db,
        cid,
        u1,
        [{"draft_id": prev["draft_id"], "expected_version": prev["expected_version"], "digest": prev["digest"]}],
    )
    assert len(posted["items"]) == 1
    doc = get_document(db, cid, u1, purch["document"]["id"])
    assert doc["status"] == "posted"
    assert Decimal(doc["net_amount_irr"]) == Decimal("10000")
    tb = trial_balance(db, cid, u1, p1.id)
    by_code = {r["code"]: r for r in tb["items"]}
    assert Decimal(by_code["201"]["credit"]) == Decimal("10000")


def test_commercial_boundaries_closed_period_cross_company_and_invalid_settlement(commercial_e2e_env):
    env = commercial_e2e_env
    db, u1, u2, p1, accs, wh, item, cust = (
        env["db"],
        env["u1"],
        env["u2"],
        env["p1"],
        env["accs"],
        env["wh"],
        env["item"],
        env["cust"],
    )
    today = date.today()

    # Cross-company isolation: u2 (company c2) cannot access c1 proforma or create c1 doc
    pf = create_proforma(
        db,
        "c1",
        u1,
        {
            "direction": "sale",
            "date": today,
            "party_id": cust["id"],
            "lines": [{"line_kind": "service", "description": "خدمت", "quantity": 1, "unit_price": "1000"}],
        },
    )
    with pytest.raises(DomainError) as cross_err:
        convert_proforma(db, "c1", u2, pf["id"], pf["version"], {"period_id": p1.id, "settlement_type": "on_account"})
    assert cross_err.value.status in (403, 404)

    # Ambiguous / mismatched settlement sum rejected without guessing
    with pytest.raises(DomainError) as bad_settle:
        create_commercial_document_draft(
            db,
            "c1",
            u1,
            {
                "direction": "sale",
                "period_id": p1.id,
                "issue_date": today,
                "party_id": cust["id"],
                "warehouse_id": wh["id"],
                "settlement_type": "mixed",
                "cash_amount": "500",
                "on_account_amount": "100",
                "cash_account_id": accs["cash"].id,
                "counterparty_account_id": accs["ar"].id,
                "revenue_account_id": accs["sales"].id,
                "lines": [{"line_kind": "goods", "item_id": item["id"], "description": "کالا", "quantity": 1, "unit_price": "1000"}],
            },
        )
    assert bad_settle.value.status == 422

    # Closed period blocks commercial document draft creation
    db.add(PeriodLock(company_id="c1", period_id=p1.id, closed=True))
    db.flush()
    with pytest.raises(DomainError) as lock_err:
        create_commercial_document_draft(
            db,
            "c1",
            u1,
            {
                "direction": "sale",
                "period_id": p1.id,
                "issue_date": today,
                "party_id": cust["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": accs["ar"].id,
                "service_revenue_account_id": accs["svc_rev"].id,
                "lines": [{"line_kind": "service", "description": "خدمت", "quantity": 1, "unit_price": "1000"}],
            },
        )
    assert lock_err.value.status == 409
