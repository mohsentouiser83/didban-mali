"""Phase 6 boundary tests for treasury allocations, cheque separation, internal transfers, and matching."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from didban.accounting_models import Account
from didban.accounting_service import save_account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.cheque_models import ChequeEvent
from didban.cheque_service import act as act_cheque
from didban.cheque_service import create as create_cheque
from didban.commercial_service import add_counterparty
from didban.errors import DomainError
from didban.models import AuditEvent, Base, Company, Membership, Period, User
from didban.operation_service import create as create_operation
from didban.posting_service import post_batch, preview, trial_balance
from didban.treasury_models import TreasuryAllocation
from didban.treasury_service import (
    allocate_treasury_tool,
    create_treasury_account,
    create_treasury_document,
    prepare_treasury_document_draft,
    reverse_treasury_allocation,
)


@pytest.fixture()
def treasury_env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'phase6.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        u1 = User(id="u1", email="u1@test.local", name="مدیر مالی", password_hash="test")
        u2 = User(id="u2", email="u2@test.local", name="کاربر شرکت دو", password_hash="test")
        c1 = Company(id="c1", name="شرکت خزانه یک", business_mode="trading")
        c2 = Company(id="c2", name="شرکت خزانه دو", business_mode="trading")
        db.add_all([u1, u2, c1, c2])
        db.flush()
        db.add_all(
            [
                Membership(company_id="c1", user_id="u1", role="finance_manager", active=True),
                Membership(company_id="c2", user_id="u2", role="finance_manager", active=True),
                CompanyAccountingSetup(company_id="c1", mode="primary"),
                CompanyAccountingSetup(company_id="c2", mode="primary"),
            ]
        )
        p1 = Period(id="p1", company_id="c1", name="۱۴۰۵", start=date(2026, 1, 1), end=date(2026, 12, 31))
        db.add(p1)
        db.flush()

        def mk_acc(code: str, name: str, kind: str) -> Account:
            res = save_account(db, "c1", u1, {"code": code, "name": name, "kind": kind})
            return db.get(Account, res["id"])

        accs = {
            "bank1": mk_acc("101", "بانک ملت", "asset"),
            "bank2": mk_acc("102", "بانک ملی", "asset"),
            "ar": mk_acc("103", "حساب‌های دریافتنی", "asset"),
            "notes_rec": mk_acc("104", "اسناد دریافتنی", "asset"),
            "rev": mk_acc("401", "درآمد خدمات", "revenue"),
        }
        bank1 = create_treasury_account(
            db,
            "c1",
            u1,
            {"kind": "bank", "name": "ملت جاری", "bank_name": "ملت", "ledger_account_id": accs["bank1"].id},
        )
        cust = add_counterparty(db, "c1", u1, {"code": "C1", "name": "مشتری خزانه", "type": "customer"})
        db.commit()
        yield {"db": db, "u1": u1, "u2": u2, "p1": p1, "accs": accs, "bank1": bank1, "cust": cust}
    engine.dispose()


def test_treasury_allocation_capacity_duplicates_cross_company_and_reversal(treasury_env):
    env = treasury_env
    db, u1, u2, p1, accs, bank1, cust = (
        env["db"],
        env["u1"],
        env["u2"],
        env["p1"],
        env["accs"],
        env["bank1"],
        env["cust"],
    )
    today = date.today()

    # 1. Create and post a sale_service operation -> NativeInvoice for 5,000 IRR
    sale_op = create_operation(
        db,
        "c1",
        u1,
        {
            "kind": "sale_service",
            "period_id": p1.id,
            "date": today,
            "description": "فروش خدمات",
            "source_reference": "SVC-1",
            "unit": "IRR",
            "party_id": cust["id"],
            "accounts": {"trade_receivable": accs["ar"].id, "service_revenue": accs["rev"].id},
            "amounts": {"amount": "5000"},
        },
    )
    sp = preview(db, "c1", u1, sale_op["draft"]["id"])
    sj = post_batch(db, "c1", u1, [{"draft_id": sp["draft_id"], "expected_version": sp["expected_version"], "digest": sp["digest"]}])["items"][0]
    from didban.native_invoice_service import create as create_native_invoice

    ni = create_native_invoice(
        db,
        "c1",
        u1,
        {
            "operation_id": sale_op["operation_id"],
            "journal_digest": sj["digest"],
            "reference": sale_op["source_reference"],
            "due_date": (today + timedelta(days=10)).isoformat(),
            "due_unknown": False,
            "expected_date": None,
            "expected_unknown": True,
        },
    )

    # 2. Create and post a treasury receipt for 5,000 IRR
    td = create_treasury_document(
        db,
        "c1",
        u1,
        {
            "direction": "receipt",
            "period_id": p1.id,
            "date": today,
            "party_id": cust["id"],
            "counterparty_account_id": accs["ar"].id,
            "description": "دریافت بانکی",
            "tools": [{"tool_kind": "bank_transfer", "treasury_account_id": bank1["id"], "amount": "5000", "reference": "TRX-1"}],
        },
    )
    prep = prepare_treasury_document_draft(
        db, "c1", u1, td["id"], {"counterparty_account_id": accs["ar"].id}, td["version"]
    )
    tp = preview(db, "c1", u1, prep["draft"]["id"])
    post_batch(db, "c1", u1, [{"draft_id": tp["draft_id"], "expected_version": tp["expected_version"], "digest": tp["digest"]}])
    tool_line_id = td["tools"][0]["id"]

    # Negative / zero allocation rejected
    with pytest.raises(DomainError):
        allocate_treasury_tool(
            db, "c1", u1, td["id"], {"tool_line_id": tool_line_id, "invoice_id": ni["id"], "amount": "-100"}, td["version"] + 1
        )

    # Refresh doc version after posting
    from didban.treasury_models import TreasuryDocument

    td_row = db.get(TreasuryDocument, td["id"])
    # Allocate 3,000
    alloc1 = allocate_treasury_tool(
        db, "c1", u1, td["id"], {"tool_line_id": tool_line_id, "invoice_id": ni["id"], "amount": "3000"}, td_row.version
    )
    alloc_id = alloc1["allocations"][0]["id"]

    # Over-capacity / duplicate allocation (> remaining 2,000) rejected
    with pytest.raises(DomainError) as over_err:
        allocate_treasury_tool(
            db, "c1", u1, td["id"], {"tool_line_id": tool_line_id, "invoice_id": ni["id"], "amount": "3000"}, alloc1["version"]
        )
    assert over_err.value.status in (409, 422)

    # Cross-company allocation rejected
    with pytest.raises(DomainError) as cross_err:
        allocate_treasury_tool(
            db, "c1", u2, td["id"], {"tool_line_id": tool_line_id, "invoice_id": ni["id"], "amount": "1000"}, alloc1["version"]
        )
    assert cross_err.value.status in (403, 404)

    # Stale version reversal rejected
    with pytest.raises(DomainError) as stale_rev:
        reverse_treasury_allocation(db, "c1", u1, alloc_id, "اصلاح تخصیص", alloc1["version"] + 99)
    assert stale_rev.value.status == 409

    # Valid reversal preserves history row and releases capacity
    rev_res = reverse_treasury_allocation(db, "c1", u1, alloc_id, "اصلاح تخصیص", alloc1["version"])
    alloc_row = db.get(TreasuryAllocation, alloc_id)
    assert alloc_row.reversed_at is not None
    assert alloc_row.reversal_reason == "اصلاح تخصیص"
    assert db.scalar(select(AuditEvent).where(AuditEvent.company_id == "c1", AuditEvent.action == "treasury.allocation_reversed")) is not None

    # Re-allocate full 5,000 after reversal succeeds
    alloc2 = allocate_treasury_tool(
        db, "c1", u1, td["id"], {"tool_line_id": tool_line_id, "invoice_id": ni["id"], "amount": "5000"}, rev_res["version"]
    )
    assert len([a for a in alloc2["allocations"] if a["reversed_at"] is None]) == 1


def test_cheque_receipt_separated_from_clearance_and_internal_transfer_neutral_to_pnl(treasury_env):
    env = treasury_env
    db, u1, p1, accs, cust = env["db"], env["u1"], env["p1"], env["accs"], env["cust"]
    today = date.today()

    # 1. Receiving a cheque keeps status 'received' with zero clearance/bank inflow until explicit clearance
    chq = create_cheque(
        db,
        "c1",
        u1,
        {
            "period_id": p1.id,
            "direction": "received",
            "number": "123456",
            "bank_name": "ملت",
            "bank_account": "101",
            "party_id": cust["id"],
            "issuer_name": "مشتری خزانه",
            "amount": "2000",
            "unit": "IRR",
            "issue_date": today,
            "received_date": today,
            "due_date": today + timedelta(days=15),
        },
    )
    assert chq["state"] == "received"
    # Attempting to clear without deposit/bank movement or stale version is rejected
    with pytest.raises(DomainError) as stale_chq:
        act_cheque(db, "c1", u1, chq["id"], {"action": "deposit", "period_id": p1.id, "event_date": today, "reason": "واگذاری به بانک"}, chq["version"] + 5)
    assert stale_chq.value.status == 409

    deposited = act_cheque(db, "c1", u1, chq["id"], {"action": "deposit", "period_id": p1.id, "event_date": today, "reason": "واگذاری به بانک"}, chq["version"])
    assert deposited["state"] == "deposited"
    events = list(db.scalars(select(ChequeEvent).where(ChequeEvent.company_id == "c1", ChequeEvent.cheque_id == chq["id"])))
    assert len(events) >= 2

    # 2. Internal transfer between bank1 and bank2 does not affect revenue or expense in trial balance
    xfer = create_operation(
        db,
        "c1",
        u1,
        {
            "kind": "transfer",
            "period_id": p1.id,
            "date": today,
            "description": "انتقال بین دو بانک شرکت",
            "source_reference": "XFER-1",
            "unit": "IRR",
            "party_id": "",
            "accounts": {"bank_a": accs["bank1"].id, "bank_b": accs["bank2"].id},
            "amounts": {"amount": "4000", "fee": "0"},
        },
    )
    xp = preview(db, "c1", u1, xfer["draft"]["id"])
    post_batch(db, "c1", u1, [{"draft_id": xp["draft_id"], "expected_version": xp["expected_version"], "digest": xp["digest"]}])
    tb = trial_balance(db, "c1", u1, p1.id)
    # Revenue account (401) must remain absent/zero after internal transfer
    assert not any(r["code"] == "401" for r in tb["items"])
    # Bank1 credited 4000, Bank2 debited 4000 -> net cash across company is 0
    b1_net = sum((Decimal(r["debit"]) - Decimal(r["credit"]) for r in tb["items"] if r["code"] == "101"), Decimal(0))
    b2_net = sum((Decimal(r["debit"]) - Decimal(r["credit"]) for r in tb["items"] if r["code"] == "102"), Decimal(0))
    assert b1_net + b2_net == Decimal(0)
