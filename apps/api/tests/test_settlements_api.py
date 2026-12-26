"""Verify customer receipts allocate within invoice balances and keep excess as advances."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from openpyxl import load_workbook

from tests import test_sales_invoice_posting_api
from tests.test_purchase_invoice_posting_api import (
    _PAYABLE_ACCOUNT,
    _invoice_evidence,
    _post_receipt,
)
from tests.test_purchase_invoice_posting_api import _invoice as _purchase_invoice
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_sales_dispatch_posting_api import _DISPATCH_DATE, _sale_order
from tests.test_sales_invoice_posting_api import _invoice, _post_delivery, _review, _stock
from tests.test_trade_documents_api import TradeDrafts, _created, _reject

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = test_sales_invoice_posting_api.admin
drafts = test_sales_invoice_posting_api.drafts
books = test_sales_invoice_posting_api.books
sales_books = test_sales_invoice_posting_api.sales_books

_SETTLEMENT_DATE = "2026-12-20"
_CASH_ACCOUNT = "10101"
_RECEIVABLE_ACCOUNT = "10301"
_CUSTOMER_ADVANCE_ACCOUNT = "30301"
_SUPPLIER_ADVANCE_ACCOUNT = "10601"


def _posted_invoice(books: TradeDrafts, key: str) -> tuple[str, str]:
    """Post an 800 rial sales invoice for two delivered units and return it with its customer."""
    _stock(books, "4", "800")
    documents, order_line, customer = _sale_order(books, key, "2")
    _, movement = _post_delivery(books, documents, order_line, "2", f"{key}-d", day=_DISPATCH_DATE)
    path, invoice = _invoice(books, documents, order_line, f"{key}-i", "2", (movement, "2"))
    review = _ok(books.manager.put(path, json=_review(f"SALE-{key}")))
    posted = _ok(books.manager.post(f"{path}/post", json=_approval(review)))
    assert posted["receivable_irr"] == "800"
    return invoice["id"], customer


def _posted_bill(books: TradeDrafts, *, due_date: str | None = None) -> tuple[str, str]:
    """Post a 250 rial purchase invoice for a matched receipt and return it with its supplier."""
    receipt = _post_receipt(books, "bill-receipt", "1.25", "250")
    path, invoice = _purchase_invoice(books, "bill", "1.25", (receipt, "1.25"))
    prepared = _ok(books.manager.put(path, json=_invoice_evidence("SUP-PAY", due_date=due_date)))
    posted = _ok(books.manager.post(f"{path}/post", json=_approval(prepared)))
    assert posted["payable_irr"] == "250"
    order = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    return invoice["id"], order["counterparty_id"]


def _cash_box(books: TradeDrafts) -> str:
    cash = _created(
        books.manager.post(
            f"{books.base}/master-data/cash_box",
            json={"code": "C01", "name": "Main cash box", "currency_code": "IRR"},
        )
    )
    return cash["id"]


def _receipt(
    client: TestClient,
    books: TradeDrafts,
    key: str,
    counterparty: str,
    cash: str,
    amount: str,
    *,
    direction: str = "receipt",
    instrument_kind: str = "cash_box",
    bank_fee_irr: str | None = None,
) -> Response:
    return client.post(
        f"{books.base}/settlements/{direction}",
        json={
            "settlement_date": _SETTLEMENT_DATE,
            "branch_id": books.north,
            "counterparty_id": counterparty,
            "instrument_kind": instrument_kind,
            "instrument_id": cash,
            "amount_irr": amount,
            "bank_fee_irr": bank_fee_irr,
            "reference": f"RCPT-{key}",
        },
        headers={"Idempotency-Key": key},
    )


def _prepare(
    books: TradeDrafts,
    settlement: dict,
    *allocations: tuple[str, str],
    version: int | None = None,
    direction: str = "receipt",
) -> Response:
    return books.manager.put(
        f"{books.base}/settlements/{direction}/{settlement['id']}/posting",
        json={
            "version": version,
            "evidence": "Counted cash and signed customer receipt",
            "allocations": [
                {"invoice_id": invoice, "amount_irr": amount} for invoice, amount in allocations
            ],
        },
    )


def test_receipt_allocates_within_invoice_balance_and_keeps_excess_as_advance(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice, customer = _posted_invoice(books, "settle")
    cash = _cash_box(books)

    created = _created(_receipt(manager, books, "first", customer, cash, "1000"))
    assert created["status"] == "unprepared"
    replay = _created(_receipt(manager, books, "first", customer, cash, "1000"))
    assert replay["id"] == created["id"]
    _reject(
        _receipt(manager, books, "first", customer, cash, "999"),
        "idempotency_key",
        status=409,
    )

    _reject(_prepare(books, created, (invoice, "801")), "allocations.0.amount_irr")
    draft = _ok(_prepare(books, created, (invoice, "600")))
    assert draft["status"] == "draft"
    assert (draft["allocated_irr"], draft["advance_irr"]) == ("600", "400")
    assert _ok(_prepare(books, created, (invoice, "600")))["version"] == draft["version"]

    generic = f"{books.base}/journals/{draft['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(draft)).status_code == 409

    path = f"{books.base}/settlements/receipt/{created['id']}/posting/post"
    posted = _ok(manager.post(path, json=_approval(draft)))
    assert posted["status"] == "posted"
    assert posted["journal_number"]
    assert _ok(manager.post(path, json=_approval(draft))) == posted

    trial = _trial(books)
    assert trial[_CASH_ACCOUNT] == ("1000", "0")
    assert trial[_RECEIVABLE_ACCOUNT] == ("200", "0")
    assert trial[_CUSTOMER_ADVANCE_ACCOUNT] == ("0", "400")

    items = _ok(
        manager.get(
            f"{books.base}/settlements/receipt/open-items",
            params={"as_of": _SETTLEMENT_DATE, "counterparty_id": customer},
        )
    )
    assert [(item["invoice_id"], item["settled_irr"], item["open_irr"]) for item in items] == [
        (invoice, "600", "200")
    ]
    assert items[0]["branch_id"] == books.north
    before = _ok(
        manager.get(
            f"{books.base}/settlements/receipt/open-items",
            params={"as_of": "2026-12-19", "counterparty_id": customer},
        )
    )
    assert [item["open_irr"] for item in before] == ["800"]
    response = manager.get(
        f"{books.base}/exports/settlements/receipt/open-items",
        params={"as_of": _SETTLEMENT_DATE, "counterparty_id": customer},
    )
    assert response.status_code == 200, response.text
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        [row] = list(workbook.worksheets[0].values)[1:]
    finally:
        workbook.close()
    assert (row[0], row[6], row[8]) == (invoice, "600", "200")

    second = _created(_receipt(manager, books, "second", customer, cash, "300"))
    _reject(_prepare(books, second, (invoice, "201")), "allocations.0.amount_irr")
    assert _ok(_prepare(books, second, (invoice, "200")))["advance_irr"] == "100"

    assert manager.get(f"{books.base}/settlements/payment/{created['id']}").status_code == 404


def test_assistant_creates_unposted_receipt_using_the_same_settlement_validation(
    sales_books: TradeDrafts,
) -> None:
    source = sales_books
    manager = source.manager
    _, customer = _posted_invoice(source, "assistant-receipt")
    cash = _cash_box(source)
    thread = _created(manager.post(f"{source.base}/assistant/threads"))["id"]
    path = f"{source.base}/assistant/threads/{thread}"
    prompt = {"request_key": "assistant-receipt", "text": "پیش‌نویس دریافت را بساز"}
    pending = _ok(manager.post(f"{path}/text", json=prompt))
    assert pending["required_field"] == "settlement"
    answer = f"{path}/requests/{pending['id']}/answer"
    record = {
        "settlement_date": _SETTLEMENT_DATE, "branch_id": source.north,
        "counterparty_id": customer, "instrument_kind": "cash_box", "instrument_id": cash,
        "amount_irr": "250", "reference": "Reviewed assistant receipt",
    }
    trial = _trial(source)
    invalid = manager.post(answer, json={
        "version": pending["version"],
        "answer": {"settlement": {**record, "amount_irr": "1.25"}},
    })
    assert invalid.status_code == 422
    created = _ok(manager.post(answer, json={
        "version": pending["version"], "answer": {"settlement": record},
    }))
    assert created["status"] == "completed"
    settlement = _ok(manager.get(created["result"]["path"]))
    assert settlement["status"] == "unprepared" and settlement["amount_irr"] == "250"
    assert _ok(manager.post(f"{path}/text", json=prompt)) == created
    assert _trial(source) == trial


@pytest.mark.parametrize(
    ("direction", "action", "amount", "source_kind"),
    [
        ("receipt", "collection_reminder", "800", "collection_due"),
        ("payment", "payment_reminder", "250", "payment_due"),
    ],
)
def test_automation_reminds_only_for_a_dated_open_balance(
    sales_books: TradeDrafts, admin: TestClient, monkeypatch, direction, action, amount, source_kind
) -> None:
    from didban.reporting import automation
    from didban.worker.runner import run_once

    class ReminderClock(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz == automation.TEHRAN:
                return datetime(2027, 1, 15, 12, tzinfo=tz)
            return datetime.now(tz)

    monkeypatch.setattr(automation, "datetime", ReminderClock)
    trade = sales_books
    manager = trade.manager
    invoice, party = (
        _posted_invoice(trade, "due-collection")
        if direction == "receipt"
        else _posted_bill(trade, due_date="2027-01-14")
    )
    automation_path = f"{trade.base}/finance-automation"
    [membership] = [
        row["membership_id"]
        for row in _ok(admin.get(f"{trade.base}/members"))
        if row["email"] == "document-manager@example.com"
    ]
    settings = {
        "first_run_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        "action": {
            "action": action,
            "invoice_id": invoice,
            "owner_membership_id": membership,
        },
    }

    def schedule(key: str) -> str:
        request = {"request_key": key, **settings}
        rule = _created(manager.post(automation_path, json=request))
        assert _created(manager.post(automation_path, json=request)) == rule
        assert run_once(10) == 1
        assert run_once(10) == 0
        return f"{automation_path}/{rule['id']}/history"

    trial = _trial(trade)
    history = _ok(manager.get(schedule("open-balance")))
    [run] = history
    assert run["outcome"] == "invoice_reminder_created", history
    [case] = _ok(manager.get(f"{trade.base}/finance-work"))
    assert case["id"] == run["record_id"]
    assert case["evidence"]["source"] == {
        "kind": source_kind, "source_id": invoice, "as_of": "2027-01-15"
    }
    assert case["evidence"]["expected_irr"] == amount
    assert _ok(manager.get(case["evidence"]["source_path"]))[0]["open_irr"] == amount
    assert _trial(trade) == trial

    cash = _cash_box(trade)
    settlement = _created(
        _receipt(manager, trade, "clear-reminder", party, cash, amount, direction=direction)
    )
    posting = _ok(_prepare(trade, settlement, (invoice, amount), direction=direction))
    path = f"{trade.base}/settlements/{direction}/{settlement['id']}/posting/post"
    assert _ok(manager.post(path, json=_approval(posting)))["status"] == "posted"
    [cleared] = _ok(manager.get(schedule("cleared-balance")))
    assert cleared["outcome"] == "invoice_balance_cleared" and cleared["record_id"] is None


@pytest.mark.parametrize(
    ("direction", "amount", "side", "fee", "net"),
    [
        ("receipt", "800", "debit", None, "800"),
        ("payment", "250", "credit", None, "250"),
        ("receipt", "800", "debit", "25", "775"),
        ("payment", "250", "credit", "25", "275"),
    ],
)
def test_bank_customer_receipts_and_supplier_payments_post_to_the_bank_register(
    sales_books: TradeDrafts,
    direction: str,
    amount: str,
    side: str,
    fee: str | None,
    net: str,
) -> None:
    books = sales_books
    target, party = (
        _posted_invoice(books, "bank-receipt") if direction == "receipt" else _posted_bill(books)
    )
    bank = _created(
        books.manager.post(
            f"{books.base}/master-data/bank_account",
            json={"code": "BANK", "name": "Treasury bank", "currency_code": "IRR"},
        )
    )["id"]
    settlement = _created(
        _receipt(
            books.manager,
            books,
            f"bank-{direction}",
            party,
            bank,
            amount,
            direction=direction,
            instrument_kind="bank_account",
            bank_fee_irr=fee,
        )
    )
    assert settlement["bank_fee_irr"] == fee
    if fee:
        _reject(_receipt(
            books.manager, books, f"bank-{direction}", party, bank, amount,
            direction=direction, instrument_kind="bank_account", bank_fee_irr="26",
        ), "idempotency_key", status=409)
        _reject(_receipt(
            books.manager, books, "invalid", party, bank, amount,
            direction=direction, bank_fee_irr=fee,
        ), "bank_fee_irr")
        if direction == "receipt":
            _reject(_receipt(
                books.manager, books, "too-high", party, bank, amount,
                instrument_kind="bank_account", bank_fee_irr=amount,
            ), "bank_fee_irr")
    draft = _ok(_prepare(books, settlement, (target, amount), direction=direction))
    posted = _ok(
        books.manager.post(
            f"{books.base}/settlements/{direction}/{settlement['id']}/posting/post",
            json=_approval(draft),
        )
    )
    assert posted["status"] == "posted"
    report = _ok(
        books.manager.get(
            f"{books.base}/treasury/activity/bank_account/{bank}",
            params={
                "start_date": _SETTLEMENT_DATE,
                "end_date": _SETTLEMENT_DATE,
                "branch_id": books.north,
            },
        )
    )
    assert posted["allocated_irr"] == amount and posted["advance_irr"] == "0"
    assert posted["bank_fee_irr"] == fee
    assert report["ledger_position"][f"closing_{side}_irr"] == net
    assert {(row["side"], row["amount_irr"]) for row in report["rows"]} == {(side, net)}
    fees = [line for line in posted["entries"] if line["account_code"] == "80302"]
    assert [(line["side"], line["amount_irr"]) for line in fees] == (
        [("debit", fee)] if fee else []
    )


def test_channel_settlement_creates_receivable_effect_and_channel_evidence_atomically(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    invoice, customer = _posted_invoice(books, "channel-receipt")
    chart = _ok(books.manager.get(f"{books.base}/chart-of-accounts/accounts"))
    parent = next(row["id"] for row in chart if row["code"] == "101")
    clearing = _created(
        books.manager.post(
            f"{books.base}/chart-of-accounts/accounts",
            json={
                "level": "subsidiary",
                "parent_id": parent,
                "code": "10109",
                "title": "POS clearing",
                "normal_balance": "debit",
            },
        )
    )
    channel = _created(
        books.manager.post(
            f"{books.base}/treasury/channels",
            json={
                "kind": "pos",
                "code": "POS-1",
                "name": "POS counter",
                "branch_id": books.north,
                "clearing_account_id": clearing["id"],
            },
        )
    )
    path = f"{books.base}/settlements/receipt"
    body = {
        "instrument_kind": "payment_channel",
        "instrument_id": channel["id"],
        "counterparty_id": customer,
        "branch_id": books.north,
        "reference": "POS-TX1",
        "settlement_date": _SETTLEMENT_DATE,
        "amount_irr": "400",
    }
    receipt = _created(
        books.manager.post(path, json=body, headers={"Idempotency-Key": "channel-a"})
    )
    draft = _ok(_prepare(books, receipt, (invoice, "400")))
    posted = _ok(books.manager.post(f"{path}/{receipt['id']}/posting/post", json=_approval(draft)))
    [proof] = _ok(books.manager.get(f"{books.base}/treasury/channels/{channel['id']}/receipts"))
    assert (proof["journal_id"], proof["unsettled_irr"]) == (posted["journal_id"], "400")
    duplicate = _created(
        books.manager.post(
            path,
            json=body,
            headers={"Idempotency-Key": "channel-b"},
        )
    )
    duplicate_draft = _ok(_prepare(books, duplicate, (invoice, "400")))
    rejected = books.manager.post(
        f"{path}/{duplicate['id']}/posting/post",
        json=_approval(duplicate_draft),
    )
    assert rejected.status_code == 409
    open_items = _ok(
        books.manager.get(
            f"{path}/open-items",
            params={
                "as_of": _SETTLEMENT_DATE,
                "counterparty_id": customer,
            },
        )
    )
    assert [item["open_irr"] for item in open_items] == ["400"]


def test_payment_settles_supplier_invoice_and_keeps_excess_as_supplier_advance(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    invoice, supplier = _posted_bill(books)
    cash = _cash_box(books)
    payments = f"{books.base}/settlements/payment"

    created = _created(_receipt(manager, books, "pay", supplier, cash, "300", direction="payment"))
    assert (created["direction"], created["status"]) == ("payment", "unprepared")
    assert manager.get(f"{books.base}/settlements/receipt/{created['id']}").status_code == 404

    _reject(
        _prepare(books, created, (invoice, "251"), direction="payment"),
        "allocations.0.amount_irr",
    )
    draft = _ok(_prepare(books, created, (invoice, "250"), direction="payment"))
    assert (draft["allocated_irr"], draft["advance_irr"]) == ("250", "50")

    generic = f"{books.base}/journals/{draft['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(draft)).status_code == 409
    posted = _ok(manager.post(f"{payments}/{created['id']}/posting/post", json=_approval(draft)))
    assert posted["status"] == "posted"

    trial = _trial(books)
    assert trial[_CASH_ACCOUNT] == ("0", "300")
    assert trial.get(_PAYABLE_ACCOUNT, ("0", "0")) == ("0", "0")
    assert trial[_SUPPLIER_ADVANCE_ACCOUNT] == ("50", "0")

    items = _ok(
        manager.get(
            f"{payments}/open-items",
            params={"as_of": _SETTLEMENT_DATE, "counterparty_id": supplier},
        )
    )
    assert [item for item in items if item["open_irr"] != "0"] == []

    second = _created(
        _receipt(manager, books, "pay-again", supplier, cash, "10", direction="payment")
    )
    _reject(
        _prepare(books, second, (invoice, "1"), direction="payment"),
        "allocations.0.amount_irr",
    )


def test_concurrent_receipts_serialize_on_the_invoice_and_reject_the_overallocation(
    sales_books: TradeDrafts,
) -> None:
    books = sales_books
    manager = books.manager
    invoice, customer = _posted_invoice(books, "race")
    cash = _cash_box(books)
    receipts = f"{books.base}/settlements/receipt"

    prepared = []
    for key in ("race-a", "race-b"):
        settlement = _created(_receipt(manager, books, key, customer, cash, "600"))
        prepared.append((settlement, _ok(_prepare(books, settlement, (invoice, "600")))))

    def post(index: int) -> Response:
        settlement, draft = prepared[index]
        return manager.post(f"{receipts}/{settlement['id']}/posting/post", json=_approval(draft))

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(post, range(2)))
    assert sorted(response.status_code for response in responses) == [200, 422], [
        response.text for response in responses
    ]
    winner = next(index for index, response in enumerate(responses) if response.status_code == 200)
    loser = 1 - winner
    _reject(responses[loser], "allocations.0.amount_irr")
    losing, losing_draft = prepared[loser]
    assert _ok(manager.get(f"{receipts}/{losing['id']}"))["status"] == "draft"
    journal = _ok(manager.get(f"{books.base}/journals/{losing_draft['journal_id']}"))
    assert journal["status"] == "draft"

    trial = _trial(books)
    assert trial[_CASH_ACCOUNT] == ("600", "0")
    assert trial[_RECEIVABLE_ACCOUNT] == ("200", "0")

    rest = _created(_receipt(manager, books, "race-rest", customer, cash, "200"))
    draft = _ok(_prepare(books, rest, (invoice, "200")))
    path = f"{receipts}/{rest['id']}/posting/post"
    with ThreadPoolExecutor(max_workers=2) as pool:
        replays = list(pool.map(lambda _: manager.post(path, json=_approval(draft)), range(2)))
    assert [response.status_code for response in replays] == [200, 200], [
        response.text for response in replays
    ]
    assert replays[0].json() == replays[1].json()

    trial = _trial(books)
    assert trial[_CASH_ACCOUNT] == ("800", "0")
    assert trial.get(_RECEIVABLE_ACCOUNT, ("0", "0")) == ("0", "0")
    items = _ok(
        manager.get(
            f"{receipts}/open-items",
            params={"as_of": _SETTLEMENT_DATE, "counterparty_id": customer},
        )
    )
    assert [item for item in items if item["open_irr"] != "0"] == []
