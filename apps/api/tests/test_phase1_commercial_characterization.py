"""Phase 1 characterization and anti-double-counting reference tests for the commercial chain.

Covers:
1. Full commercial flow: Proforma -> Multi-line CommercialDocument -> Draft -> Preview/Post ->
   NativeJournal + InventoryMovement + NativeInvoice -> TreasuryDocument + TreasuryAllocation ->
   CommercialReturn + CounterpartyCredit + CounterpartyCreditApplication -> Sales Overview & Trial Balance.
2. Anti-double-counting invariants across ledger, inventory, invoice, allocation, credit, and reports.
3. Tenant isolation across commercial, inventory, and treasury boundaries.
4. Explicit characterization of proven Phase 1 gaps (to be addressed in Phase 3 without altering Phase 1 rules).
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from didban import models as m
from didban.accounting_models import Account
from didban.accounting_service import save_account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.cheque_models import Cheque
from didban.commercial_doc_models import (
    CommercialDocument,
    CommercialDocumentLine,
    CommercialReturn,
    CounterpartyCredit,
)
from didban.commercial_doc_service import (
    apply_credit_to_document,
    create_commercial_document_draft,
    create_commercial_return_draft,
)
from didban.commercial_service import (
    add_counterparty,
    convert_proforma,
    create_proforma,
    get_proforma,
)
from didban.errors import DomainError
from didban.inventory_models import InventoryMovement
from didban.inventory_service import add_item, add_warehouse, create_opening_stock_draft
from didban.native_invoice_service import detail as native_invoice_detail
from didban.posting_models import NativeJournal, NativeJournalLine
from didban.posting_service import (
    create_reversal,
    discard_draft,
    post_batch,
    preview,
    trial_balance,
)
from didban.sales_overview_service import get_sales_overview
from didban.treasury_service import (
    create_treasury_account,
    create_treasury_document,
    prepare_treasury_document_draft,
)


def _post_draft(db, company_id: str, user: m.User, draft_res: dict) -> dict:
    draft_id = draft_res["draft"]["id"] if "draft" in draft_res else draft_res["id"]
    prev = preview(db, company_id, user, draft_id)
    return post_batch(
        db,
        company_id,
        user,
        [{"draft_id": draft_id, "expected_version": prev["expected_version"], "digest": prev["digest"]}],
    )


@pytest.fixture
def phase1_env(db_session):
    db = db_session
    cid = f"c-p1-{uuid4().hex[:6]}"
    other_cid = f"c-p1-other-{uuid4().hex[:6]}"
    uid = f"u-p1-{uuid4().hex[:6]}"
    user = m.User(id=uid, email=f"{uid}@test.local", name="مدیر بازرگانی", password_hash="x", active=True)
    comp = m.Company(id=cid, name="شرکت بازرگانی فاز ۱")
    other_comp = m.Company(id=other_cid, name="شرکت دیگر")
    db.add_all([user, comp, other_comp])
    db.flush()

    db.add(m.Membership(company_id=cid, user_id=uid, role="finance_manager", active=True))
    db.add(CompanyAccountingSetup(company_id=cid, mode="primary"))
    db.add(CompanyAccountingSetup(company_id=other_cid, mode="primary"))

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

    def mk_acc(code: str, name: str, role: str) -> Account:
        saved = save_account(
            db, cid, user, {"code": code, "name": name, "kind": "leaf", "active": True, "role": role}
        )
        return db.get(Account, saved["id"])

    accs = {
        "inv": mk_acc("1101", "موجودی کالا", "other_asset"),
        "bank": mk_acc("1102", "بانک ملت", "bank"),
        "ar": mk_acc("1103", "دریافتنی تجاری", "trade_receivable"),
        "notes_rec": mk_acc("1104", "اسناد دریافتنی", "other_asset"),
        "ap": mk_acc("2101", "پرداختنی تجاری", "trade_payable"),
        "vat_sale": mk_acc("2102", "مالیات بر ارزش افزوده فروش", "vat_sale_payable"),
        "equity": mk_acc("3101", "سرمایه", "equity"),
        "sales": mk_acc("4101", "فروش کالا", "revenue"),
        "svc_rev": mk_acc("4102", "درآمد خدمات", "revenue"),
        "disc": mk_acc("4103", "تخفیفات فروش", "revenue"),
        "cogs": mk_acc("5101", "بهای تمام‌شده", "expense"),
        "svc_exp": mk_acc("5102", "هزینه خدمات", "expense"),
    }
    wh = add_warehouse(db, cid, user, {"name": "انبار مرکزی"})
    item = add_item(db, cid, user, {"name": "کالای نمونه", "base_unit": "عدد"})
    customer = add_counterparty(
        db,
        cid,
        user,
        {"name": "مشتری پارس", "entity_kind": "legal_entity", "roles": ["customer"]},
    )
    bank_tr = create_treasury_account(
        db,
        cid,
        user,
        {"kind": "bank", "name": "حساب بانک ملت", "account_id": accs["bank"].id},
    )
    opening = create_opening_stock_draft(
        db,
        cid,
        user,
        {
            "period_id": period.id,
            "date": date(today.year, 1, 2),
            "item_id": item["id"],
            "warehouse_id": wh["id"],
            "quantity": 10,
            "unit_price": "100000",
            "unit": "IRR",
            "equity_account_id": accs["equity"].id,
            "description": "موجودی اولیه",
        },
    )
    _post_draft(db, cid, user, opening)

    return {
        "db": db,
        "cid": cid,
        "other_cid": other_cid,
        "user": user,
        "period": period,
        "today": today,
        "accs": accs,
        "wh": wh,
        "item": item,
        "customer": customer,
        "bank_tr": bank_tr,
    }


def test_commercial_chain_end_to_end_and_no_double_counting(phase1_env):
    """Characterize full chain and verify no double-counting across ledger, stock, invoice, treasury, and report."""
    db = phase1_env["db"]
    cid = phase1_env["cid"]
    user = phase1_env["user"]
    period = phase1_env["period"]
    today = phase1_env["today"]
    accs = phase1_env["accs"]
    wh = phase1_env["wh"]
    item = phase1_env["item"]
    customer = phase1_env["customer"]
    bank_tr = phase1_env["bank_tr"]

    # 1. Proforma creation (no financial effect)
    pf = create_proforma(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "date": today,
            "party_id": customer["id"],
            "currency": "IRR",
            "invoice_discount": "100000",
            "lines": [
                {
                    "line_kind": "goods",
                    "item_id": item["id"],
                    "warehouse_id": wh["id"],
                    "description": "فروش کالا",
                    "quantity": 2,
                    "unit_price": "400000",
                    "discount": "0",
                    "vat_rate_pct": "10",
                },
                {
                    "line_kind": "service",
                    "description": "نصب و راه‌اندازی",
                    "quantity": 1,
                    "unit_price": "200000",
                    "discount": "0",
                    "vat_rate_pct": "0",
                },
            ],
        },
    )
    assert pf["status"] == "issued"
    assert db.scalar(select(CommercialDocument.id).where(CommercialDocument.company_id == cid)) is None

    # 2. Convert proforma -> CommercialDocument draft (still no posted effect)
    conv = convert_proforma(
        db,
        cid,
        user,
        pf["id"],
        pf["version"],
        {
            "period_id": period.id,
            "issue_date": today,
            "warehouse_id": wh["id"],
            "settlement_type": "on_account",
            "counterparty_account_id": accs["ar"].id,
            "revenue_account_id": accs["sales"].id,
            "service_revenue_account_id": accs["svc_rev"].id,
            "discount_account_id": accs["disc"].id,
            "cost_account_id": accs["cogs"].id,
        },
    )
    assert conv["financial_effect"] is False
    pf_pending = get_proforma(db, cid, pf["id"])
    assert pf_pending["status"] == "conversion_pending"

    # Duplicate conversion must fail
    with pytest.raises(DomainError) as dup_pf_err:
        convert_proforma(
            db,
            cid,
            user,
            pf["id"],
            pf_pending["version"],
            {
                "period_id": period.id,
                "issue_date": today,
                "warehouse_id": wh["id"],
                "settlement_type": "on_account",
                "counterparty_account_id": accs["ar"].id,
                "revenue_account_id": accs["sales"].id,
                "service_revenue_account_id": accs["svc_rev"].id,
                "cost_account_id": accs["cogs"].id,
            },
        )
    assert dup_pf_err.value.code in ("proforma_not_convertible", "proforma_already_converted")

    # 3. Post draft -> NativeJournal + NativeJournalLine + InventoryMovement + NativeInvoice
    doc_id = conv["document"]["id"]
    draft_id = conv["draft"]["id"]
    prev = preview(db, cid, user, draft_id)
    posted = post_batch(
        db,
        cid,
        user,
        [{"draft_id": draft_id, "expected_version": prev["expected_version"], "digest": prev["digest"]}],
    )
    assert len(posted["items"]) == 1
    journal_id = posted["items"][0]["id"]

    # Stale version/re-post must never create a second journal or movement
    with pytest.raises(DomainError):
        post_batch(
            db,
            cid,
            user,
            [{"draft_id": draft_id, "expected_version": prev["expected_version"], "digest": prev["digest"]}],
        )

    doc = db.get(CommercialDocument, doc_id)
    assert doc.status == "posted"
    assert doc.journal_id == journal_id
    assert doc.native_invoice_id is not None
    # Net = (800,000 + 200,000) - 100,000 = 900,000; VAT = 10% of (800,000 - 80,000) = 72,000; Total = 972,000
    assert Decimal(doc.net_amount_irr) == Decimal("900000")
    assert Decimal(doc.vat_total_irr) == Decimal("72000")
    assert Decimal(doc.on_account_amount_irr) == Decimal("972000")

    assert get_proforma(db, cid, pf["id"])["status"] == "converted"

    # Exactly 1 InventoryMovement for the goods line (opening was 1, sale is 1 -> total 2)
    movs = list(
        db.scalars(
            select(InventoryMovement).where(
                InventoryMovement.company_id == cid,
                InventoryMovement.journal_id == journal_id,
            )
        )
    )
    assert len(movs) == 1
    assert movs[0].quantity == -2

    # NativeInvoice mirrors on_account_amount_irr without duplicating ledger balance
    ni = native_invoice_detail(db, cid, user, doc.native_invoice_id)
    assert Decimal(ni["amount"]) == Decimal("972000")
    assert Decimal(ni["remaining"]) == Decimal("972000")

    # 4. Treasury receipt + allocation
    tr_doc = create_treasury_document(
        db,
        cid,
        user,
        {
            "direction": "receipt",
            "date": today,
            "period_id": period.id,
            "party_id": customer["id"],
            "description": "دریافت بخشی از فاکتور",
            "tools": [
                {
                    "tool_kind": "bank_transfer",
                    "treasury_account_id": bank_tr["id"],
                    "amount": "500000",
                    "reference": "TRX-1",
                }
            ],
            "allocations": [{"tool_line_index": 0, "invoice_id": doc.native_invoice_id, "amount": "500000"}],
        },
    )
    tr_draft = prepare_treasury_document_draft(
        db,
        cid,
        user,
        tr_doc["id"],
        {"counterparty_account_id": accs["ar"].id},
        tr_doc["version"],
    )
    _post_draft(db, cid, user, tr_draft)

    ni_after_pay = native_invoice_detail(db, cid, user, doc.native_invoice_id)
    assert Decimal(ni_after_pay["remaining"]) == Decimal("472000")

    # Over-allocation beyond remaining 472,000 must fail
    with pytest.raises(DomainError) as over_err:
        create_treasury_document(
            db,
            cid,
            user,
            {
                "direction": "receipt",
                "date": today,
                "period_id": period.id,
                "party_id": customer["id"],
                "description": "تخصیص مازاد",
                "tools": [
                    {
                        "tool_kind": "bank_transfer",
                        "treasury_account_id": bank_tr["id"],
                        "amount": "500000",
                        "reference": "TRX-2",
                    }
                ],
                "allocations": [{"tool_line_index": 0, "invoice_id": doc.native_invoice_id, "amount": "500000"}],
            },
        )
    assert over_err.value.code == "treasury_allocation_capacity"

    # 5. Partial commercial return exceeding remaining 472,000 -> reduces invoice balance & creates CounterpartyCredit (D25/D26)
    doc_lines = list(
        db.scalars(
            select(CommercialDocumentLine)
            .where(CommercialDocumentLine.company_id == cid, CommercialDocumentLine.document_id == doc.id)
            .order_by(CommercialDocumentLine.line_index)
        )
    )
    goods_line = doc_lines[0]
    ret_draft = create_commercial_return_draft(
        db,
        cid,
        user,
        doc.id,
        {
            "period_id": period.id,
            "date": today,
            "reason": "برگشت کامل ردیف کالا",
            "lines": [
                {
                    "document_line_id": goods_line.id,
                    "quantity": 2,
                    "condition": "healthy",
                }
            ],
        },
    )
    _post_draft(db, cid, user, ret_draft)

    ret_row = db.get(CommercialReturn, ret_draft["return"]["id"])
    assert ret_row.status == "posted"
    # Returned line net = 720,000 + VAT 72,000 = 792,000; open before = 472,000 -> reduced = 472,000, credit = 320,000
    assert Decimal(ret_row.invoice_balance_reduced_irr) == Decimal("472000")
    assert Decimal(ret_row.credit_created_irr) == Decimal("320000")

    ni_after_ret = native_invoice_detail(db, cid, user, doc.native_invoice_id)
    assert Decimal(ni_after_ret["remaining"]) == Decimal("0")

    credit_row = db.scalar(select(CounterpartyCredit).where(CounterpartyCredit.company_id == cid))
    assert credit_row is not None
    assert Decimal(credit_row.remaining_amount_irr) == Decimal("320000")

    # 6. Second sale + apply credit (no duplicate cash movement)
    sale2 = create_commercial_document_draft(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "period_id": period.id,
            "issue_date": today,
            "party_id": customer["id"],
            "settlement_type": "on_account",
            "counterparty_account_id": accs["ar"].id,
            "service_revenue_account_id": accs["svc_rev"].id,
            "lines": [
                {
                    "line_kind": "service",
                    "description": "خدمات پشتیبانی",
                    "quantity": 1,
                    "unit_price": "500000",
                    "vat_rate_pct": "0",
                }
            ],
        },
    )
    _post_draft(db, cid, user, sale2)
    doc2_id = sale2["document"]["id"]
    apply_credit_to_document(
        db,
        cid,
        user,
        credit_row.id,
        {"target_document_id": doc2_id, "amount_irr": "320000", "date": today},
    )
    doc2 = db.get(CommercialDocument, doc2_id)
    ni2 = native_invoice_detail(db, cid, user, doc2.native_invoice_id)
    assert Decimal(ni2["remaining"]) == Decimal("180000")

    # 7. Sales overview & trial balance remain consistent and non-duplicated
    overview = get_sales_overview(db, cid, period_id=period.id)
    assert overview["summary"]["invoice_count"] == 2
    assert Decimal(overview["summary"]["gross_sales_irr"]) == Decimal("1500000")
    assert Decimal(overview["summary"]["returns_total_irr"]) == Decimal("792000")

    tb = trial_balance(db, cid, user, period.id)
    assert Decimal(tb["total_debit"]) == Decimal(tb["total_credit"])
    assert tb["includes_imported_ledger"] is False


def test_proforma_discard_restores_status_and_marks_document_discarded(phase1_env):
    db = phase1_env["db"]
    cid = phase1_env["cid"]
    user = phase1_env["user"]
    period = phase1_env["period"]
    today = phase1_env["today"]
    accs = phase1_env["accs"]
    customer = phase1_env["customer"]

    pf = create_proforma(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "date": today,
            "party_id": customer["id"],
            "currency": "IRR",
            "lines": [
                {
                    "line_kind": "service",
                    "description": "مشاوره",
                    "quantity": 1,
                    "unit_price": "100000",
                }
            ],
        },
    )
    conv = convert_proforma(
        db,
        cid,
        user,
        pf["id"],
        pf["version"],
        {
            "period_id": period.id,
            "issue_date": today,
            "settlement_type": "on_account",
            "counterparty_account_id": accs["ar"].id,
            "service_revenue_account_id": accs["svc_rev"].id,
        },
    )
    discard_draft(db, cid, user, conv["draft"]["id"], "انصراف مشتری", conv["draft"]["version"])

    assert get_proforma(db, cid, pf["id"])["status"] == "issued"
    assert db.get(CommercialDocument, conv["document"]["id"]).status == "discarded"
    assert db.scalar(select(NativeJournal.id).where(NativeJournal.company_id == cid)) is not None  # only opening stock


def test_cross_company_isolation_in_commercial_and_treasury(phase1_env):
    db = phase1_env["db"]
    cid = phase1_env["cid"]
    other_cid = phase1_env["other_cid"]
    user = phase1_env["user"]
    today = phase1_env["today"]
    customer = phase1_env["customer"]

    pf = create_proforma(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "date": today,
            "party_id": customer["id"],
            "currency": "IRR",
            "lines": [{"line_kind": "service", "description": "خدمت", "quantity": 1, "unit_price": "50000"}],
        },
    )
    with pytest.raises(DomainError) as err:
        get_proforma(db, other_cid, pf["id"])
    assert err.value.code in ("company_access_denied", "forbidden", "permission_denied", "not_found")


def test_characterize_proven_gaps_current_behavior(phase1_env):
    """Explicitly characterize proven Phase 1 gaps without changing financial rules yet."""
    db = phase1_env["db"]
    cid = phase1_env["cid"]
    user = phase1_env["user"]
    period = phase1_env["period"]
    today = phase1_env["today"]
    accs = phase1_env["accs"]
    wh = phase1_env["wh"]
    item = phase1_env["item"]
    customer = phase1_env["customer"]

    # Gap A & B: Cheque created at draft time persists after discard; commercial_sale has 0 cost_irr/value_irr
    sale_with_cheque = create_commercial_document_draft(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "period_id": period.id,
            "issue_date": today,
            "party_id": customer["id"],
            "warehouse_id": wh["id"],
            "settlement_type": "mixed",
            "cash_amount": "0",
            "cheque_amount": "150000",
            "on_account_amount": "150000",
            "counterparty_account_id": accs["ar"].id,
            "cheque_account_id": accs["notes_rec"].id,
            "revenue_account_id": accs["sales"].id,
            "cost_account_id": accs["cogs"].id,
            "cheque_number": "CHQ-PHASE1-01",
            "cheque_due_date": today,
            "cheque_bank_name": "ملت",
            "lines": [
                {
                    "line_kind": "goods",
                    "item_id": item["id"],
                    "warehouse_id": wh["id"],
                    "description": "کالای با چک",
                    "quantity": 1,
                    "unit_price": "300000",
                }
            ],
        },
    )
    doc_cheque_line = db.scalar(
        select(CommercialDocumentLine).where(
            CommercialDocumentLine.company_id == cid,
            CommercialDocumentLine.document_id == sale_with_cheque["document"]["id"],
        )
    )
    # FIFO cost & cost_layers are computed on commercial_sale from opening stock (1 unit * 100,000 IRR)
    assert Decimal(doc_cheque_line.cost_irr) == Decimal("100000")
    assert len(doc_cheque_line.cost_layers) == 1

    # Phase 3 fix: Cheque is NOT created during draft creation; discarding draft leaves no orphaned Cheque
    assert db.scalar(select(Cheque).where(Cheque.company_id == cid, Cheque.number == "CHQ-PHASE1-01")) is None
    discard_draft(db, cid, user, sale_with_cheque["draft"]["id"], "تست انصراف", sale_with_cheque["draft"]["version"])
    assert db.scalar(select(Cheque).where(Cheque.company_id == cid, Cheque.number == "CHQ-PHASE1-01")) is None

    # Re-create with cheque and post -> Cheque is created atomically on post_batch
    sale_with_cheque_post = create_commercial_document_draft(
        db,
        cid,
        user,
        {
            "direction": "sale",
            "period_id": period.id,
            "issue_date": today,
            "party_id": customer["id"],
            "warehouse_id": wh["id"],
            "settlement_type": "mixed",
            "cash_amount": "0",
            "cheque_amount": "150000",
            "on_account_amount": "150000",
            "counterparty_account_id": accs["ar"].id,
            "cheque_account_id": accs["notes_rec"].id,
            "revenue_account_id": accs["sales"].id,
            "cost_account_id": accs["cogs"].id,
            "cheque_number": "CHQ-PHASE1-01",
            "cheque_due_date": today,
            "cheque_bank_name": "ملت",
            "lines": [
                {
                    "line_kind": "goods",
                    "item_id": item["id"],
                    "warehouse_id": wh["id"],
                    "description": "کالای با چک",
                    "quantity": 1,
                    "unit_price": "300000",
                }
            ],
        },
    )
    _post_draft(db, cid, user, sale_with_cheque_post)
    chq_created = db.scalar(select(Cheque).where(Cheque.company_id == cid, Cheque.number == "CHQ-PHASE1-01"))
    assert chq_created is not None
    assert chq_created.party_id == customer["id"]

    # Phase 3 fix: Reversing a posted CommercialDocument journal sets CommercialDocument.status == 'reversed'
    sale_post = create_commercial_document_draft(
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
            "cost_account_id": accs["cogs"].id,
            "lines": [
                {
                    "line_kind": "goods",
                    "item_id": item["id"],
                    "warehouse_id": wh["id"],
                    "description": "کالای برگشت‌سند",
                    "quantity": 1,
                    "unit_price": "250000",
                }
            ],
        },
    )
    posted_res = _post_draft(db, cid, user, sale_post)
    j_id = posted_res["items"][0]["id"]
    rev_draft = create_reversal(
        db,
        cid,
        user,
        j_id,
        {"period_id": period.id, "date": today, "reason": "برگشت سند فاکتور"},
    )
    _post_draft(db, cid, user, rev_draft)

    rev_journal = db.scalar(
        select(NativeJournal).where(NativeJournal.company_id == cid, NativeJournal.reversal_of == j_id)
    )
    assert rev_journal is not None
    assert db.scalar(select(NativeJournalLine.id).where(NativeJournalLine.journal_id == rev_journal.id)) is not None
    assert db.get(CommercialDocument, sale_post["document"]["id"]).status == "reversed"


def test_sequential_posting_of_competing_commercial_drafts_prevents_oversell(phase1_env):
    """Two drafts created against the same stock cannot both post if total exceeds available quantity."""
    db = phase1_env["db"]
    cid = phase1_env["cid"]
    user = phase1_env["user"]
    period = phase1_env["period"]
    today = phase1_env["today"]
    accs = phase1_env["accs"]
    wh = phase1_env["wh"]
    item = phase1_env["item"]
    customer = phase1_env["customer"]

    def mk_sale(qty: int):
        return create_commercial_document_draft(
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
                "cost_account_id": accs["cogs"].id,
                "lines": [
                    {
                        "line_kind": "goods",
                        "item_id": item["id"],
                        "warehouse_id": wh["id"],
                        "description": "فروش رقابتی",
                        "quantity": qty,
                        "unit_price": "100000",
                    }
                ],
            },
        )

    # Opening stock is 10; create two drafts of 6 each while unposted
    d1 = mk_sale(6)
    d2 = mk_sale(6)
    _post_draft(db, cid, user, d1)
    with pytest.raises(DomainError) as err:
        _post_draft(db, cid, user, d2)
    assert err.value.code == "inventory_insufficient"
