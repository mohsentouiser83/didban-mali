"""Verify extracted evidence is resolved only against visible, current accounting data."""

from json import dumps

from fastapi.testclient import TestClient

from didban.integrations.contracts import InferenceResult, ProviderResult
from didban.worker.runner import run_once
from tests import test_daily_liquidity_api as cash_tests
from tests.access_helpers import change_access
from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created

admin = cash_tests.admin
drafts = cash_tests.drafts
books = cash_tests.books
sales_books = cash_tests.sales_books


def test_extracted_counterparty_account_and_duplicate_hints_are_source_bound(
    sales_books: TradeDrafts,
    admin: TestClient,
) -> None:
    post_zero_opening(sales_books)
    source = sales_books
    manager = source.manager
    cash_tests._stock(source, "2", "200")
    documents, order_line, customer = cash_tests._sale_order(source, "intake-hints", "1")
    invoice = cash_tests._sale_invoice(source, documents, order_line, "printed-sale", "2026-12-20")
    party = next(
        row
        for row in _ok(manager.get(f"{source.base}/master-data/counterparty"))
        if row["id"] == customer
    )
    trial = _trial(source)
    root = f"{source.base}/invoice-intake"
    uploaded = _created(
        manager.post(
            f"{root}/sources/sale",
            headers={"Content-Type": "image/png"},
            content=b"\x89PNG\r\n\x1a\nSynthetic image evidence",
        )
    )

    evidence = [
        {"field": kind, "value": value, "evidence": quote, "page": 1}
        for kind, value, quote in (
            ("counterparty", party["name"], "printed customer"),
            ("account_hint", "10101", "printed account code"),
            ("invoice_reference", "printed-sale", "printed invoice reference"),
            ("total", "400 ریال", "printed total"),
        )
    ]

    class Model:
        def infer(self, _context, _payload):
            payload = dumps({"fields": evidence, "questions": []}, ensure_ascii=False).encode()
            return InferenceResult(ProviderResult("accepted"), payload, "local-test-model")

    assert run_once(10, model_provider=Model()) == 1
    reviewed = _ok(manager.get(f"{root}/{uploaded['id']}"))
    path = f"{root}/{uploaded['id']}/versions/{reviewed['version']}/review-hints"
    hints = _ok(manager.get(path))
    assert hints["intake_digest"] == reviewed["digest"]
    [matched_party] = hints["counterparties"]
    [matched_account] = hints["accounts"]
    [duplicate] = hints["possible_duplicates"]
    assert matched_party["record_id"] == customer and matched_party["evidence"] == [evidence[0]]
    assert matched_account["code"] == "10101" and matched_account["evidence"] == [evidence[1]]
    assert duplicate["invoice_id"] == invoice and duplicate["booked_amount_irr"] == "400"
    assert duplicate["evidence"] == [evidence[0], evidence[2]]
    assert manager.get(duplicate["source_path"]).status_code == 200
    assert hints["reported_totals"] == [evidence[3]]
    assert admin.get(path).status_code == 404

    [member] = _ok(admin.get(f"{source.base}/members"))
    permissions = f"{source.base}/members/{member['membership_id']}/permissions"
    _ok(
        change_access(
            admin, f"{permissions}/counterparties/view", json={"version": 1, "effect": "deny"}
        )
    )
    restricted = _ok(manager.get(path))
    assert not restricted["counterparties"] and not restricted["possible_duplicates"]
    assert restricted["accounts"] == hints["accounts"]
    _ok(
        change_access(
            admin, f"{permissions}/counterparties/view", json={"version": 2, "effect": "inherit"}
        )
    )
    assert _trial(source) == trial
