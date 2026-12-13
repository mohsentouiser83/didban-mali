"""Verify customer receipts allocate within invoice balances and keep excess as advances."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from httpx import Response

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


def _posted_bill(books: TradeDrafts) -> tuple[str, str]:
    """Post a 250 rial purchase invoice for a matched receipt and return it with its supplier."""
    receipt = _post_receipt(books, "bill-receipt", "1.25", "250")
    path, invoice = _purchase_invoice(books, "bill", "1.25", (receipt, "1.25"))
    prepared = _ok(books.manager.put(path, json=_invoice_evidence("SUP-PAY")))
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
) -> Response:
    return client.post(
        f"{books.base}/settlements/{direction}",
        json={
            "settlement_date": _SETTLEMENT_DATE,
            "branch_id": books.north,
            "counterparty_id": counterparty,
            "instrument_kind": "cash_box",
            "instrument_id": cash,
            "amount_irr": amount,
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
    before = _ok(
        manager.get(
            f"{books.base}/settlements/receipt/open-items",
            params={"as_of": "2026-12-19", "counterparty_id": customer},
        )
    )
    assert [item["open_irr"] for item in before] == ["800"]

    second = _created(_receipt(manager, books, "second", customer, cash, "300"))
    _reject(_prepare(books, second, (invoice, "201")), "allocations.0.amount_irr")
    assert _ok(_prepare(books, second, (invoice, "200")))["advance_irr"] == "100"

    assert manager.get(f"{books.base}/settlements/payment/{created['id']}").status_code == 404


def test_payment_settles_supplier_invoice_and_keeps_excess_as_supplier_advance(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    invoice, supplier = _posted_bill(books)
    cash = _cash_box(books)
    payments = f"{books.base}/settlements/payment"

    created = _created(
        _receipt(manager, books, "pay", supplier, cash, "300", direction="payment")
    )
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
