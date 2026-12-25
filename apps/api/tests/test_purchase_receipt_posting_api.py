"""Purchase receipt posting through the approved journal and inventory workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from tests import test_trade_documents_api
from tests.test_access_api import _login, _member, _user
from tests.test_trade_documents_api import TradeDrafts, _created, _document, _line, _reject, _submit

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = test_trade_documents_api.admin
drafts = test_trade_documents_api.drafts
_FISCAL_YEAR = 1405
_INVENTORY_ACCOUNT = "10501"
_CLEARING_ACCOUNT = "30103"


def _ok(response: Response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def books(drafts: TradeDrafts) -> TradeDrafts:
    manager = drafts.manager
    _created(manager.post(f"{drafts.base}/periods", json={"fiscal_year": _FISCAL_YEAR}))
    chart = f"{drafts.base}/chart-of-accounts"
    _created(manager.post(chart, json={"template_code": "commercial"}))
    accounts_response = manager.get(f"{chart}/accounts")
    assert accounts_response.status_code == 200, accounts_response.text
    parent = next(account["id"] for account in accounts_response.json() if account["code"] == "301")
    clearing = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": _CLEARING_ACCOUNT,
                "parent_id": parent,
                "level": "subsidiary",
                "normal_balance": "credit",
                "title": "Goods received not invoiced",
            },
        )
    )
    _ok(
        manager.put(
            f"{chart}/roles/goods_received_not_invoiced",
            json={"account_id": clearing["id"], "version": 0},
        )
    )
    return drafts


def _receipt(books: TradeDrafts, key: str, *order_lines: tuple[str, str]) -> tuple[str, dict]:
    movements = f"{books.documents}/movement"
    lines = [_line(order_line, quantity) for order_line, quantity in order_lines]
    receipt = _created(_submit(books.manager, movements, _document(books.warehouse, *lines), key))
    assert receipt["status"] == "draft"
    return f"{movements}/{receipt['id']}/posting", receipt


def _preparation(receipt: dict, *values: str, version: int | None = None) -> dict:
    return {
        "version": version,
        "control_confirmed": True,
        "control_evidence": "Signed warehouse delivery and transfer of control",
        "cost_evidence": "Supplier order and accepted provisional cost statement",
        "lines": [
            {"receipt_line_id": line["id"], "value_irr": value}
            for line, value in zip(receipt["lines"], values, strict=True)
        ],
    }


def _approval(draft: dict) -> dict:
    return {"version": draft["version"], "digest": draft["digest"]}


def _trial(books: TradeDrafts) -> dict[str, tuple[str, str]]:
    result = _ok(
        books.manager.get(
            f"{books.base}/ledger/trial-balance", params={"fiscal_year": _FISCAL_YEAR}
        )
    )
    return {
        row["account_code"]: (row["closing_debit_irr"], row["closing_credit_irr"])
        for row in result["rows"]
    }


def _layers(books: TradeDrafts) -> dict[str, tuple[str, str, str, Decimal, Decimal]]:
    from didban.persistence.database import transaction
    from didban.persistence.inventory_models import PurchaseReceiptLayer

    with transaction(UUID(books.company)) as session:
        return {
            str(layer.receipt_line_id): (
                str(layer.receipt_id),
                str(layer.warehouse_id),
                str(layer.journal_id),
                layer.quantity,
                layer.value_irr,
            )
            for layer in session.scalars(select(PurchaseReceiptLayer))
        }


def test_approved_receipt_reconciles_exact_inventory_and_clearing_once(books: TradeDrafts) -> None:
    manager = books.manager
    first, second = books.order_lines
    path, receipt = _receipt(books, "fractional-receipt", (first, "1.25"), (second, "0.5"))
    _reject(manager.put(path, json=_preparation(receipt, "250.1", "90")), "lines.0.value_irr")
    unconfirmed = {**_preparation(receipt, "250", "90"), "control_confirmed": False}
    assert manager.put(path, json=unconfirmed).status_code == 422

    initial = _ok(manager.put(path, json=_preparation(receipt, "250", "90")))
    generic = f"{books.base}/journals/{initial['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(initial)).status_code == 409
    revised_body = _preparation(receipt, "251", "90", version=initial["version"])
    draft = _ok(manager.put(path, json=revised_body))
    assert draft["journal_id"] == initial["journal_id"]
    assert draft["version"] == initial["version"] + 1
    assert draft["total_irr"] == "341"
    assert _ok(manager.get(path))["digest"] == draft["digest"]
    assert manager.post(f"{path}/post", json=_approval(initial)).status_code == 409
    assert _trial(books) == {}
    assert _layers(books) == {}

    posted = _ok(manager.post(f"{path}/post", json=_approval(draft)))
    assert posted["status"] == "posted"
    assert posted["posted_at"]
    assert posted["journal_number"] == "JV-1405-000002"
    assert _ok(manager.post(f"{path}/post", json=_approval(draft))) == posted
    _assert_no_generic_correction(manager, generic)
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: ("341", "0"),
        _CLEARING_ACCOUNT: ("0", "341"),
    }
    prefix = (receipt["id"], books.warehouse, posted["journal_id"])
    assert _layers(books) == {
        receipt["lines"][0]["id"]: (*prefix, Decimal("1.25"), Decimal("251")),
        receipt["lines"][1]["id"]: (*prefix, Decimal("0.5"), Decimal("90")),
    }


def _assert_no_generic_correction(manager: TestClient, journal: str) -> None:
    posted = _ok(manager.get(journal))
    correction = manager.post(
        f"{journal}/corrections",
        json={
            **_approval(posted),
            "request_key": "receipt-correction-bypass",
            "reason": "Attempt generic reversal of receipt",
        },
    )
    assert correction.status_code == 409, correction.text


def test_database_rolls_back_receipt_journal_without_stock_layers(books: TradeDrafts) -> None:
    from didban.access import service
    from didban.http.security import SESSION_COOKIE
    from didban.ledger import journals
    from didban.persistence.database import transaction

    path, receipt = _receipt(books, "atomic-receipt", (books.order_lines[0], "1.25"))
    draft = _ok(books.manager.put(path, json=_preparation(receipt, "251")))
    company_id = UUID(books.company)
    with pytest.raises(IntegrityError, match="requires its valued receipt layers"), transaction(
        company_id
    ) as session:
        actor = service.resolve_session(session, books.manager.cookies.get(SESSION_COOKIE))
        assert actor is not None
        access = service.load_access(session, actor, company_id)
        journals.post(
            session,
            access,
            journal_id=UUID(draft["journal_id"]),
            version=draft["version"],
            approved_digest=draft["digest"],
            purchase_receipt_id=UUID(receipt["id"]),
        )
    assert _trial(books) == {}
    assert _layers(books) == {}
    assert _ok(books.manager.get(path))["status"] == "draft"


def test_changed_clearing_mapping_requires_a_new_review_without_using_a_number(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    path, receipt = _receipt(books, "remapped-receipt", (books.order_lines[0], "1.25"))
    prepared = _ok(manager.put(path, json=_preparation(receipt, "251")))
    chart = f"{books.base}/chart-of-accounts"
    accounts = manager.get(f"{chart}/accounts")
    assert accounts.status_code == 200, accounts.text
    parent = next(account["id"] for account in accounts.json() if account["code"] == "301")
    clearing = _created(manager.post(f"{chart}/accounts", json={
        "code": "30104",
        "parent_id": parent,
        "level": "subsidiary",
        "normal_balance": "credit",
        "title": "Second receiving clearing account",
    }))
    _ok(manager.put(f"{chart}/roles/goods_received_not_invoiced", json={
        "account_id": clearing["id"], "version": 1,
    }))

    stale = manager.post(f"{path}/post", json=_approval(prepared))
    assert stale.status_code == 409, stale.text
    assert _trial(books) == {}
    assert _layers(books) == {}
    updated = _ok(manager.put(path, json=_preparation(receipt, "251", version=prepared["version"])))
    posted = _ok(manager.post(f"{path}/post", json=_approval(updated)))
    assert posted["journal_number"] == "JV-1405-000002"
    assert _trial(books) == {_INVENTORY_ACCOUNT: ("251", "0"), "30104": ("0", "251")}


def test_concurrent_partial_receipts_share_order_capacity_and_rollback_the_loser(
    books: TradeDrafts,
) -> None:
    manager = books.manager
    source = books.order_lines[0]
    prepared = []
    for key, quantity, value in (("first", "3.25", "650"), ("second", "2.5", "500")):
        path, receipt = _receipt(books, key, (source, quantity))
        draft = _ok(manager.put(path, json=_preparation(receipt, value)))
        prepared.append((path, receipt, draft))

    def post(index: int) -> Response:
        path, _, draft = prepared[index]
        return manager.post(f"{path}/post", json=_approval(draft))

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(post, range(2)))
    assert sorted(response.status_code for response in responses) == [200, 422], [
        response.text for response in responses
    ]
    winner = next(index for index, response in enumerate(responses) if response.status_code == 200)
    loser = 1 - winner
    _reject(responses[loser], "lines.0.quantity")
    posted = responses[winner].json()
    losing_url, _, losing_draft = prepared[loser]
    assert _ok(manager.get(losing_url))["status"] == "draft"
    assert (
        _ok(manager.get(f"{books.base}/journals/{losing_draft['journal_id']}"))["status"] == "draft"
    )
    assert posted["journal_number"] == "JV-1405-000002"
    assert _trial(books) == {
        _INVENTORY_ACCOUNT: (posted["total_irr"], "0"),
        _CLEARING_ACCOUNT: ("0", posted["total_irr"]),
    }
    winner_receipt = prepared[winner][1]
    assert set(_layers(books)) == {winner_receipt["lines"][0]["id"]}


def test_receipt_post_honors_closed_month_and_separation(
    admin: TestClient, books: TradeDrafts
) -> None:
    manager = books.manager
    _user(admin, "receipt-approver")
    _member(admin, books.company, "receipt-approver", "finance_manager")
    approver = _login("receipt-approver@example.com")
    settings_path = f"{books.base}/company-settings"
    settings = _ok(manager.get(settings_path))
    _ok(manager.put(settings_path, json={**settings, "separate_posting_approval": True}))
    lock = f"{books.base}/periods/{_FISCAL_YEAR}/months/9/lock"
    _ok(manager.put(lock, json={"version": 1, "is_closed": True, "reason": "Month close"}))

    path, receipt = _receipt(books, "reviewed-receipt", (books.order_lines[0], "1.25"))
    draft = _ok(manager.put(path, json=_preparation(receipt, "250")))
    assert manager.post(f"{path}/post", json=_approval(draft)).status_code == 403
    rejected = approver.post(f"{path}/post", json=_approval(draft))
    assert rejected.status_code == 409, rejected.text
    assert rejected.json()["error"]["message"] == "fiscal month is closed"
    assert _layers(books) == {}
    assert _trial(books) == {}

    _ok(manager.put(lock, json={"version": 2, "is_closed": False, "reason": "Reopen for receipt"}))
    assert _ok(approver.post(f"{path}/post", json=_approval(draft)))["status"] == "posted"


def test_purchase_transit_is_unavailable_until_exact_physical_arrival(books: TradeDrafts) -> None:
    from uuid import uuid4

    manager = books.manager
    path, receipt = _receipt(books, "transit-receipt", (books.order_lines[0], "2"))
    review = _preparation(receipt, "400")
    review.update(in_transit=True, control_evidence="Supplier invoice and transfer of control")
    draft = _ok(manager.put(path, json=review))
    assert draft["in_transit"] is True
    assert [(entry["account_code"], entry["side"]) for entry in draft["entries"]] == [
        ("10502", "debit"),
        (_CLEARING_ACCOUNT, "credit"),
    ]
    _ok(manager.post(f"{path}/post", json=_approval(draft)))
    assert _trial(books)["10502"] == ("400", "0")
    stock = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert [
        (row["stock_state"], Decimal(row["quantity"]), Decimal(row["sellable_quantity"]))
        for row in stock
    ] == [("in_transit", Decimal(2), Decimal(0))]
    arrival = {
        "arrival_id": str(uuid4()),
        "receipt_line_id": receipt["lines"][0]["id"],
        "document_date": "2026-12-17",
        "quantity": "1.5",
        "evidence": "Signed physical delivery",
    }
    preview = _ok(manager.post(f"{path}/arrivals", json=arrival))
    assert Decimal(preview["value_irr"]) == 300
    journal = preview["journal"]
    assert (
        manager.post(
            f"{books.base}/journals/{journal['id']}/post", json=_approval(journal)
        ).status_code
        == 409
    )
    _reject(
        manager.post(
            f"{path}/arrivals/{journal['id']}/post", json={**_approval(journal), "digest": "0" * 64}
        ),
        "version",
        status=409,
    )
    posted = _ok(manager.post(f"{path}/arrivals/{journal['id']}/post", json=_approval(journal)))
    assert (
        _ok(manager.post(f"{path}/arrivals/{journal['id']}/post", json=_approval(journal)))
        == posted
    )
    assert _trial(books)["10501"] == ("300", "0")
    assert _trial(books)["10502"] == ("100", "0")
    stock = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert {row["stock_state"]: Decimal(row["quantity"]) for row in stock} == {
        "available": Decimal("1.5"),
        "in_transit": Decimal("0.5"),
    }
    _reject(
        manager.post(
            f"{path}/arrivals", json={**arrival, "arrival_id": str(uuid4()), "quantity": "1"}
        ),
        "lines.0.quantity",
    )
