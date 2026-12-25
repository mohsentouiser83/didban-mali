"""Year-end reconciliation and discrepancy ownership through the API."""

from __future__ import annotations

from datetime import date, datetime

from didban.treasury.liquidity import TEHRAN
from tests import test_checks_api as checks
from tests import test_payroll_accruals_api as payroll
from tests import test_purchase_invoice_posting_api as purchases
from tests import test_sales_dispatch_posting_api as dispatches
from tests import test_sales_invoice_posting_api as sales
from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_trade_documents_api import TradeDrafts, _created, _reject

admin = purchases.admin
drafts = purchases.drafts
books = purchases.books
sales_books = sales.sales_books
payroll_books = payroll.books


def _control(books: TradeDrafts, name: str, *, year: int = 1405) -> dict:
    report = _ok(books.manager.get(f"{books.base}/periods/{year}/close-readiness"))
    return next(row for row in report["controls"] if row["control"] == name)


def _check_monthly_blockers(books: TradeDrafts, case: dict) -> None:
    cutoff = min(datetime.now(TEHRAN).date(), date(2027, 3, 20))
    monthly = _ok(books.manager.get(
        f"{books.base}/financial-review/monthly", params={"as_of": cutoff.isoformat()}
    ))
    blockers = monthly["monthly_controls"]["open_close_blockers"]
    event = case["current"]
    happened_on = datetime.fromisoformat(event["created_at"]).astimezone(TEHRAN).date()
    if happened_on <= cutoff and event["status"] == "open":
        [blocker] = blockers
        assert blocker["id"] == case["id"] and blocker["version"] == 2
        assert blocker["source_path"] == f"{books.base}/periods/close-cases/{case['id']}/history"
    else:
        assert blockers == []


def test_close_freezes_interim_comparison_and_exact_case_assignment(books: TradeDrafts) -> None:
    post_zero_opening(books)
    manager, base = books.manager, books.base
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    purchases._post_receipt(books, "grni-receipt", "1.25", "250")
    control = "goods_received_not_invoiced"
    outstanding = _control(books, control)
    assert (outstanding["status"], outstanding["ledger_irr"], outstanding["subledger_irr"]) == (
        "attention",
        "250",
        "250",
    )

    accounts = {
        row["code"]: row["id"] for row in _ok(manager.get(f"{base}/chart-of-accounts/accounts"))
    }
    manual = _created(
        manager.post(
            f"{base}/journals",
            json={
                "request_key": "interim-difference",
                "kind": "manual",
                "document_date": "2026-12-20",
                "branch_id": books.north,
                "description": "Manual entry requiring investigation",
                "lines": [
                    {
                        "account_id": accounts["80207"],
                        "side": "debit",
                        "amount": "75",
                        "unit": "rial",
                    },
                    {
                        "account_id": accounts["30103"],
                        "side": "credit",
                        "amount": "75",
                        "unit": "rial",
                    },
                ],
            },
        )
    )
    _ok(manager.post(f"{base}/journals/{manual['id']}/post", json=_approval(manual)))

    difference = _control(books, control)
    assert (difference["status"], difference["ledger_irr"], difference["difference_irr"]) == (
        "differences",
        "325",
        "-75",
    )
    closing = f"{base}/periods/1405/closing-draft"
    review = {"request_key": "grni-close", "reason": "Reviewed interim balances and open cases"}
    _reject(manager.post(closing, json=review), "reconciliation", status=409)

    [member] = _ok(manager.get(f"{base}/members"))
    collection = f"{base}/periods/1405/close-cases"
    case_body = {
        "control": control,
        "owner_membership_id": member["membership_id"],
        "evidence_key": difference["evidence_key"],
        "description": "Investigate 75 rial GRNI difference",
    }
    case = _created(manager.post(collection, json=case_body))
    assert _created(manager.post(collection, json=case_body)) == case
    draft = _created(manager.post(closing, json=review))

    case_path = f"{base}/periods/close-cases/{case['id']}"
    event = {
        "version": 1,
        "owner_membership_id": member["membership_id"],
        "status": "open",
        "note": "Supplier documentation still pending",
    }
    updated = _ok(manager.post(f"{case_path}/review", json=event))
    assert updated["current"]["version"] == 2
    assert _ok(manager.post(f"{case_path}/review", json=event)) == updated
    _check_monthly_blockers(books, updated)
    _reject(
        manager.post(f"{base}/journals/{draft['id']}/post", json=_approval(draft)),
        "version",
        status=409,
    )
    fresh = _created(manager.post(closing, json={**review, "request_key": "grni-close-revised"}))
    posted = _ok(manager.post(f"{base}/journals/{fresh['id']}/post", json=_approval(fresh)))
    proof = f"{base}/periods/1405/closing-evidence/{posted['id']}"
    assessment = _ok(manager.get(proof))
    saved = next(row for row in assessment["controls"] if row["control"] == control)
    assert saved["case_id"] == case["id"]
    assert saved["case_version"] == 2
    assert saved["difference_irr"] == "-75"

    resolved = _ok(
        manager.post(
            f"{case_path}/review",
            json={
                **event,
                "version": 2,
                "status": "resolved",
                "note": "Supplier documentation reviewed",
            },
        )
    )
    history = _ok(manager.get(f"{case_path}/history"))
    assert [row["status"] for row in history] == ["resolved", "open", "open"]
    _check_monthly_blockers(books, resolved)
    assert _ok(manager.get(proof)) == assessment

    [carry] = _ok(manager.get(f"{base}/periods/1405/carryforwards"))
    opening = _ok(manager.get(f"{base}/journals/{carry['opening_journal_id']}"))
    _ok(manager.post(f"{base}/journals/{opening['id']}/post", json=_approval(opening)))
    stock = _control(books, "inventory", year=1406)
    assert (stock["status"], stock["ledger_irr"], stock["subledger_irr"]) == (
        "matched",
        "250",
        "250",
    )


def test_unbilled_sales_reconcile_before_and_after_invoicing(sales_books: TradeDrafts) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    manager = books.manager
    sales._stock(books, "4", "800")
    documents, order_line, _ = dispatches._sale_order(books, "pending-revenue", "2")
    _, movement = sales._post_delivery(
        books,
        documents,
        order_line,
        "2",
        "pending-revenue-delivery",
        day="2026-12-15",
    )
    before = _control(books, "unbilled_sales")
    assert (before["status"], before["ledger_irr"], before["subledger_irr"]) == (
        "attention",
        "800",
        "800",
    )
    invoice, _ = sales._invoice(
        books,
        documents,
        order_line,
        "billing",
        "2",
        (movement, "2"),
    )
    prepared = _ok(manager.put(invoice, json=sales._review("SALE-YEAR-END")))
    _ok(manager.post(f"{invoice}/post", json=_approval(prepared)))
    after = _control(books, "unbilled_sales")
    assert (after["status"], after["ledger_irr"], after["subledger_irr"]) == ("matched", "0", "0")


def test_check_reconciliation_uses_the_effective_posted_bank_stage(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    books = sales_books
    invoice, customer = checks._posted_invoice(books, "close-check")
    bank = checks._bank(books)
    check = _created(checks._register(books, customer))
    checks._settle(books, check, invoice, "close-check-receipt")
    assert _control(books, "notes_receivable")["subledger_irr"] == "800"
    checks._bank_stage(books, check, bank, "check_presentment", "2026-12-21")
    assert _control(books, "notes_receivable")["subledger_irr"] == "0"
    presented = _control(books, "notes_in_collection")
    assert (presented["ledger_irr"], presented["subledger_irr"]) == ("800", "800")
    checks._bank_stage(books, check, bank, "check_clearance", "2026-12-22")
    cleared = _control(books, "notes_in_collection")
    assert (cleared["status"], cleared["ledger_irr"], cleared["subledger_irr"]) == (
        "matched",
        "0",
        "0",
    )


def test_year_end_payroll_compares_net_payable_after_posted_payment(
    payroll_books: payroll.Books,
) -> None:
    post_zero_opening(payroll_books)
    books = payroll_books
    manager = books.manager
    employee = payroll._employee_path(books)
    _created(manager.post(f"{employee}/agreements", json=payroll._agreement(0, "2026-04-01")))
    payslip = f"{employee}/payslips/1405/1"
    draft = _ok(
        manager.put(
            payslip,
            json={
                "version": None,
                "components": {"base_wage_irr": "1080"},
                "attendance_evidence": "Reviewed complete month",
                "rates_evidence": "Reviewed source calculation",
            },
        )
    )["journal"]
    _ok(manager.post(f"{payslip}/post", json=_approval(draft)))
    payment = _created(
        manager.post(
            f"{payslip}/payments",
            headers={"Idempotency-Key": "cash-pay"},
            json={
                "payment_date": "2026-04-22",
                "instrument_kind": "cash_box",
                "instrument_id": books.cash_box_id,
                "amount_irr": "800",
                "reference": "Actual payment",
                "evidence": "Approved disbursement receipt",
            },
        )
    )
    _ok(
        manager.post(f"{payslip}/payments/{payment['id']}/post", json=_approval(payment["journal"]))
    )
    compared = _control(books, "payroll")
    assert (compared["ledger_irr"], compared["subledger_irr"], compared["difference_irr"]) == (
        "280",
        "280",
        "0",
    )
    assert compared["coverage_limits"] == ["statutory_remittances"]
