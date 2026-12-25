"""Verify auditable payment promises and read-only liquidity scenarios."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from didban.treasury.liquidity import TEHRAN
from tests import test_daily_liquidity_api as cash_tests
from tests.journal_helpers import post_zero_opening
from tests.test_access_api import _login, _member, _user
from tests.test_fx_invoice_settlements_api import _posted_foreign_invoice
from tests.test_purchase_receipt_posting_api import _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created

admin = cash_tests.admin
drafts = cash_tests.drafts
books = cash_tests.books
sales_books = cash_tests.sales_books


def _invoices(source: TradeDrafts) -> tuple[str, str, str]:
    cash_tests._stock(source, "2", "200")
    documents, order_line, customer = cash_tests._sale_order(source, "payment-promises", "2")
    first = cash_tests._sale_invoice(source, documents, order_line, "with-promise", "2026-12-20")
    second = cash_tests._sale_invoice(
        source, documents, order_line, "without-promise", "2026-12-14"
    )
    return first, second, customer


def test_promise_review_preserves_history_and_compares_the_same_invoice_once(
    sales_books: TradeDrafts, admin: TestClient, tmp_path: Path,
) -> None:
    post_zero_opening(sales_books)
    source = sales_books
    manager = source.manager
    invoice, second, _ = _invoices(source)
    today = datetime.now(TEHRAN).date()
    promised_on = (today + timedelta(days=3)).isoformat()
    known_cutoff = {"as_of": today.isoformat()}
    base = f"{source.base}/financial-review/collections-priority"
    history = f"{source.base}/settlements/receipt/open-items/{invoice}/payment-promises"
    initial = _ok(manager.get(base, params=known_cutoff))
    amounts = {row["item"]["invoice_id"]: row["item"]["open_irr"] for row in initial["rows"]}
    assert amounts == {invoice: "400", second: "400"}
    trial = _trial(source)
    revision = {
        "expected_version": 0, "promised_on": promised_on, "promised_amount": "400",
        "evidence": "Customer confirmed the due day in a synthetic follow-up.",
    }

    def save(key: str, **updates):
        return manager.post(
            history, json=revision | updates, headers={"Idempotency-Key": key}
        )

    assert save("over-open", promised_amount="401").status_code == 409
    promise = _created(save("full"))
    assert _created(save("full")) == promise
    assert _created(save("full", promised_amount="400.00")) == promise
    assert save("stale", promised_amount="300").status_code == 409
    assert save("full", promised_amount="300").status_code == 409
    assert promise["version"] == 1
    assert promise["open_at_capture_amount"] == "400"

    reviewed = _ok(manager.get(base, params=known_cutoff))
    assert reviewed["total_open_irr"] == "800"
    assert reviewed["source_version"] != initial["source_version"]
    row = next(item for item in reviewed["rows"] if item["item"]["invoice_id"] == invoice)
    assert row["approved_timing"]["missing"] == "insufficient_receipt_history"
    assert row["payment_evidence"]["source_path"] == history
    assert row["in_horizon_promise_scenario_inflow_irr"] == "400"
    assert {item["invoice_id"] for item in _ok(manager.get(row["open_items_path"]))} == {
        invoice, second,
    }
    assert _ok(manager.get(history)) == [promise]
    _check_comparison(manager, base, known_cutoff, invoice, reviewed["source_version"], promised_on)
    assert _trial(source) == trial

    _check_followup_and_export(source, admin, tmp_path, row, reviewed, known_cutoff)
    old = _ok(manager.get(base, params={"as_of": (today - timedelta(days=1)).isoformat()}))
    old_row = next(row for row in old["rows"] if row["item"]["invoice_id"] == invoice)
    assert old_row["payment_evidence"] is None
    explanation = _ok(manager.get(
        f"{source.base}/financial-review/explanations/collections", params=known_cutoff,
    ))
    assert any(
        fact["key"] == "customer_payment_promise" and fact["source_path"] == history
        for fact in explanation["facts"]
    )

    partial = _created(save("partial", expected_version=1, promised_amount="200"))
    interim = _ok(manager.get(base, params=known_cutoff))
    row = next(row for row in interim["rows"] if row["item"]["invoice_id"] == invoice)
    assert row["payment_evidence"]["promised_amount"] == "200"
    assert row["in_horizon_promise_scenario_inflow_irr"] is None
    withdrawn = _created(save(
        "withdraw", expected_version=2, promised_on=None, promised_amount=None,
        evidence="Customer withdrew the promise.",
    ))
    assert _ok(manager.get(history)) == [withdrawn, partial, promise]
    assert manager.get(reviewed["export_path"]).status_code == 409
    _check_concurrent_promises(manager, history, revision, [withdrawn, partial, promise])
    assert _trial(source) == trial


def _check_concurrent_promises(
    manager: TestClient, history: str, terms: dict, expected_history: list[dict],
) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(
                manager.post, history, json=terms | {"expected_version": 3},
                headers={"Idempotency-Key": key},
            )
            for key in ("parallel-1", "parallel-2")
        ]
        assert sorted(job.result().status_code for job in jobs) == [201, 409]
    latest, *previous = _ok(manager.get(history))
    assert latest["version"] == 4 and previous == expected_history


def _check_comparison(
    manager: TestClient, base: str, cutoff: dict, invoice: str, version: str, promised_on: str,
) -> None:
    comparison = _ok(manager.post(f"{base}/compare", json={
        **cutoff, "invoice_id": invoice, "source_version": version,
    }))
    assert any(item["source_id"] == invoice for item in comparison["baseline"]["unknown_drivers"])
    [scenario] = comparison["scenarios"]
    occurrences = [
        (day["day"], item["amount_irr"])
        for day in scenario["projection"]["days"]
        for item in day["drivers"]
        if item["source_id"] == invoice
    ]
    assert occurrences == [(promised_on, "400")]
    assert scenario["projection"]["closing_irr"] is None


def _check_followup_and_export(
    source: TradeDrafts, admin: TestClient, tmp_path: Path, row: dict, report: dict, cutoff: dict,
) -> None:
    manager = source.manager
    [owner] = _ok(manager.get(f"{source.base}/members"))
    case = _created(manager.post(f"{source.base}/finance-work", json={
        "request_key": "promise-review",
        "owner_membership_id": owner["membership_id"],
        "due_on": cutoff["as_of"],
        "source": row["followup_source"],
        "note": "Review the recorded payment promise.",
    }))
    assert case["evidence"]["expected_irr"] == "400"
    assert case["evidence"]["source"]["source_id"] == row["item"]["invoice_id"]
    export = manager.get(report["export_path"])
    assert export.status_code == 200
    workbook = load_workbook(BytesIO(export.content), read_only=True)
    try:
        _, *rows = list(workbook.worksheets[0].values)
        assert len(rows) == 2 and {row_data[3] for row_data in rows} == {"400"}
    finally:
        workbook.close()
    pdf = manager.get(f"{report['export_path']}&format=pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    (tmp_path / "collection-priority.pdf").write_bytes(pdf.content)
    _user(admin, "promise-viewer")
    _member(admin, source.company, "promise-viewer", "viewer")
    viewer = _login("promise-viewer@example.com")
    history = row["payment_evidence"]["source_path"]
    assert viewer.get(history).status_code == 200
    assert viewer.get(report["export_path"]).status_code == 403
    response = viewer.post(history, json={
        "expected_version": 1, "promised_on": None, "promised_amount": None, "evidence": "attempt",
    }, headers={"Idempotency-Key": "viewer"})
    assert response.status_code == 403
    assert viewer.get(history.replace(row["item"]["invoice_id"], str(uuid4()))).status_code == 404


def test_currency_promise_keeps_source_currency_and_leaves_cash_unestimated(
    sales_books: TradeDrafts,
) -> None:
    post_zero_opening(sales_books)
    source = sales_books
    _ok(source.manager.put(
        f"{source.base}/master-data/currencies/USD",
        json={"name": "US dollar", "default_rate_source": "corporate rates", "version": 0},
    ))
    invoice, _, _ = _posted_foreign_invoice(source, "receipt", invoice_day="2026-12-16")
    today = datetime.now(TEHRAN).date()
    path = f"{source.base}/settlements/receipt/open-items/{invoice}/payment-promises"
    promise = _created(source.manager.post(path, headers={"Idempotency-Key": "usd"}, json={
        "expected_version": 0, "promised_on": (today + timedelta(days=2)).isoformat(),
        "promised_amount": "1.25", "evidence": "Confirmed amount in invoice currency.",
    }))
    assert promise["currency_code"] == "USD"
    assert promise["open_at_capture_amount"] == "2"
    query = {"as_of": today.isoformat()}
    review_path = f"{source.base}/financial-review/collections-priority"
    review = _ok(source.manager.get(review_path, params=query))
    [row] = review["rows"]
    assert row["item"]["open_irr"] == "800"
    assert row["payment_evidence"]["promised_amount"] == "1.25"
    assert row["approved_timing"]["missing"] == "foreign_currency_cash_amount_unavailable"
    assert row["in_horizon_promise_scenario_inflow_irr"] is None
