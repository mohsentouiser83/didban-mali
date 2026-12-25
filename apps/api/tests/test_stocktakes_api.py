"""Verify stocktake cutoff evidence and approval through the company API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests import test_purchase_receipt_posting_api as receipt_api
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.test_access_api import _login, _user
from tests.test_purchase_receipt_posting_api import (
    _approval,
    _assert_no_generic_correction,
    _ok,
    _trial,
)
from tests.test_trade_documents_api import TradeDrafts, _created, _reject, _submit
from tests.test_trade_orders_api import _branch

pytestmark = pytest.mark.usefixtures("opened_ledger")

admin = receipt_api.admin
drafts = receipt_api.drafts
books = receipt_api.books

_CUTOFF = "2026-12-14"


def _prepare_stock(books: TradeDrafts, *, day: str, quantity: str, cost: str) -> str:
    source = books.order_lines[0]
    path, _, draft = dispatch_api._receipt(books, f"count-{day}", day, (source, quantity, cost))
    _ok(books.manager.post(f"{path}/post", json=_approval(draft)))
    order = _ok(books.manager.get(books.documents.removesuffix("/documents")))
    return next(row["item_id"] for row in order["lines"] if row["id"] == source)


def _count_input(books: TradeDrafts, *lines: dict) -> dict:
    return {
        "warehouse_id": books.warehouse,
        "count_date": _CUTOFF,
        "reference": "Count sheet A",
        "lines": list(lines),
    }


def _state_change(books: TradeDrafts, item: str, action: str, quantity: str) -> None:
    response = books.manager.post(
        f"{books.base}/inventory/{action}",
        json={
            "item_id": item,
            "warehouse_id": books.warehouse,
            "branch_id": books.north,
            "line_id": str(uuid4()),
            "document_id": str(uuid4()),
            "document_date": _CUTOFF,
            "quantity": quantity,
        },
    )
    assert response.status_code == (201 if action == "quarantine" else 200), response.text


def test_count_preserves_quantity_at_cutoff_and_confirms_without_financial_effect(
    books: TradeDrafts,
) -> None:
    item = _prepare_stock(books, day="2026-12-13", quantity="1.5", cost="150")
    _state_change(books, item, "quarantine", "0.5")
    _prepare_stock(books, day="2026-12-15", quantity="1", cost="100")
    manager = books.manager
    url = f"{books.base}/stage2/stocktakes"
    body = _count_input(
        books,
        {"item_id": item, "counted_quantity": "1"},
        {"item_id": item, "stock_state": "quarantined", "counted_quantity": "0.5"},
    )
    initial = _ok(_submit(manager, url, body, "matched-count"))
    assert _ok(manager.get(url)) == [initial]
    assert initial["branch_id"] == books.north
    assert initial["status"] == "draft"
    assert initial["ledger_based"] is True
    assert [Decimal(row["expected_quantity"]) for row in initial["lines"]] == [
        Decimal(1),
        Decimal("0.5"),
    ]
    assert all(Decimal(row["difference_quantity"]) == 0 for row in initial["lines"])
    assert _ok(_submit(manager, url, body, "matched-count")) == initial
    _reject(
        _submit(manager, url, {**body, "reference": "Other sheet"}, "matched-count"),
        "idempotency_key",
        status=409,
    )
    details = f"{url}/{initial['id']}"
    entries = _trial(books)
    movements = _ok(manager.get(f"{books.base}/inventory/cardex"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [
            pool.submit(manager.post, f"{details}/post", json={"version": 1}) for _ in range(2)
        ]
        confirmed, retry = [_ok(post.result()) for post in posts]
    assert confirmed == retry == _ok(manager.get(details))
    assert confirmed["status"] == "confirmed"
    assert confirmed["version"] == 2
    assert confirmed["posted_by"] == initial["created_by"]
    assert _trial(books) == entries
    assert _ok(manager.get(f"{books.base}/inventory/cardex")) == movements


def test_discrepancies_remain_drafts_and_server_rejects_stale_count_basis(
    books: TradeDrafts,
) -> None:
    from didban.persistence.database import transaction

    item = _prepare_stock(books, day="2026-12-13", quantity="2", cost="200")
    _state_change(books, item, "quarantine", "0.5")
    manager = books.manager
    url = f"{books.base}/stage2/stocktakes"
    _reject(
        manager.post(
            url,
            json=_count_input(
                books, {"item_id": item, "counted_quantity": "1.5", "expected_quantity": "2"}
            ),
        ),
        "lines.0.expected_quantity",
        status=409,
    )
    _reject(
        manager.post(url, json=_count_input(books, {"item_id": item, "counted_quantity": "1"})),
        "lines.0.reason",
    )
    draft = _ok(
        manager.post(
            url,
            json=_count_input(
                books,
                {"item_id": item, "counted_quantity": "1.25", "reason": "Short by a quarter"},
                {
                    "item_id": item,
                    "stock_state": "quarantined",
                    "counted_quantity": "0.75",
                    "reason": "Surplus by a quarter",
                },
            ),
        )
    )
    assert [Decimal(row["difference_quantity"]) for row in draft["lines"]] == [
        Decimal("-0.25"),
        Decimal("0.25"),
    ]
    details = f"{url}/{draft['id']}"
    shortage, surplus = _ok(manager.get(f"{details}/variances"))
    assert shortage["valuation_status"] == "fifo"
    assert Decimal(shortage["value_irr"]) == 25
    assert Decimal(shortage["layers"][0]["quantity"]) == Decimal("0.25")
    assert surplus["valuation_status"] == "needs_evidence"
    assert surplus["value_irr"] is None
    entries = _trial(books)
    _reject(
        manager.post(f"{details}/post", json={"version": 1}),
        "lines.0.counted_quantity",
        status=409,
    )
    with pytest.raises(IntegrityError, match="without variances"):
        with transaction(UUID(books.company)) as session:
            session.execute(
                text(
                    "UPDATE inventory_stocktakes SET status = 'confirmed', version = 2,"
                    " posted_at = now(), posted_by = :actor WHERE id = :id"
                ),
                {"actor": UUID(draft["created_by"]), "id": UUID(draft["id"])},
            )
    assert _ok(manager.get(details)) == draft
    assert _trial(books) == entries

    unchanged = _ok(
        manager.post(url, json=_count_input(books, {"item_id": item, "counted_quantity": "1.5"}))
    )
    _state_change(books, item, "quarantine", "0.25")
    _state_change(books, item, "release", "0.25")
    _reject(
        manager.post(f"{url}/{unchanged['id']}/post", json={"version": 1}),
        "lines.0.expected_quantity",
        status=409,
    )


def test_count_access_is_scoped_by_branch_company_and_action(
    books: TradeDrafts,
    admin: TestClient,
) -> None:
    from didban.persistence.database import transaction

    item = _prepare_stock(books, day="2026-12-13", quantity="1", cost="100")
    south = _branch(admin, books.company, "South")
    url = f"{books.base}/stage2/stocktakes"
    request = _count_input(books, {"item_id": item, "counted_quantity": "1"})
    draft = _ok(books.manager.post(url, json=request))
    for user, role, branch in (
        ("count-viewer", "viewer", books.north),
        ("count-south", "finance_manager", south),
    ):
        _user(admin, user)
        _created(
            admin.post(
                f"{books.base}/members",
                json={
                    "email": f"{user}@example.com",
                    "profile_ids": [role],
                    "branch_scope": "selected",
                    "branch_ids": [branch],
                },
            )
        )
    details = f"{url}/{draft['id']}"
    viewer = _login("count-viewer@example.com")
    assert _ok(viewer.get(details)) == draft
    assert viewer.post(f"{details}/post", json={"version": 1}).status_code == 403
    south_user = _login("count-south@example.com")
    assert south_user.get(details).status_code == 404
    assert south_user.post(f"{details}/post", json={"version": 1}).status_code == 404
    _reject(south_user.post(url, json=request), "warehouse_id")
    with transaction(uuid4()) as session:
        assert session.scalar(text("SELECT count(*) FROM inventory_stocktakes")) == 0
        assert session.scalar(text("SELECT count(*) FROM inventory_stocktake_lines")) == 0


def _shortage_accounts(books: TradeDrafts) -> tuple[str, str]:
    chart = f"{books.base}/chart-of-accounts"
    manager = books.manager
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    expense = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "80499",
                "parent_id": accounts["804"],
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Stocktake shortage expense",
            },
        )
    )
    replacement = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "10599",
                "parent_id": accounts["105"],
                "level": "subsidiary",
                "normal_balance": "debit",
                "title": "Inventory used for future purchases",
            },
        )
    )
    role = next(row for row in _ok(manager.get(f"{chart}/roles")) if row["role"] == "inventory")
    _ok(
        manager.put(
            f"{chart}/roles/inventory",
            json={
                "account_id": replacement["id"],
                "version": role["version"],
            },
        )
    )
    return expense["id"], replacement["id"]


def test_shortage_posts_once_to_historical_inventory_and_approved_expense(
    books: TradeDrafts,
) -> None:
    item = _prepare_stock(books, day="2026-12-13", quantity="2.5", cost="250")
    _state_change(books, item, "quarantine", "0.5")
    expense, unused_inventory = _shortage_accounts(books)
    manager = books.manager
    base = f"{books.base}/stage2/stocktakes"
    count = _ok(
        manager.post(
            base,
            json=_count_input(
                books,
                {"item_id": item, "counted_quantity": "1.5", "reason": "Missing half a unit"},
                {
                    "item_id": item,
                    "stock_state": "quarantined",
                    "counted_quantity": "0.25",
                    "reason": "Missing quarter unit from quarantine",
                },
            ),
        )
    )
    path = f"{base}/{count['id']}/posting"
    preparation = {"count_version": 1, "journal_version": None, "expense_account_id": expense}
    _reject(
        manager.put(path, json={**preparation, "expense_account_id": unused_inventory}),
        "expense_account_id",
    )
    draft = _ok(manager.put(path, json=preparation))
    assert draft == _ok(manager.get(path))
    assert draft["status"] == "draft"
    assert [Decimal(row["value_irr"]) for row in draft["shortages"]] == [50, 25]
    approval = {"count_version": 1, **_approval(draft)}
    generic = f"{books.base}/journals/{draft['journal_id']}"
    assert manager.post(f"{generic}/post", json=_approval(draft)).status_code == 409
    _reject(
        manager.post(f"{path}/post", json={**approval, "digest": "0" * 64}),
        "version",
        status=409,
    )

    # A later reservation must be rechecked when approving the exact journal version.
    docs, order_line, _ = dispatch_api._sale_order(books, "shortage-reservation", "2")
    order = _ok(manager.get(docs.removesuffix("/documents/movement")))
    reservations = f"{books.base}/inventory/reservations"
    reservation = _created(
        manager.post(
            reservations,
            json={
                "order_id": order["id"],
                "order_line_id": order_line,
                "item_id": item,
                "warehouse_id": books.warehouse,
                "branch_id": books.north,
                "quantity": "1.75",
            },
        )
    )
    initial_ledger = _trial(books)
    _reject(manager.post(f"{path}/post", json=approval), "lines.0.counted_quantity", status=409)
    assert _trial(books) == initial_ledger
    _ok(manager.post(f"{reservations}/{reservation['id']}/release", json={"version": 1}))

    months = f"{books.base}/periods/1405/months"
    month = next(
        row for row in _ok(manager.get(months)) if row["start_date"] <= _CUTOFF <= row["end_date"]
    )
    lock = f"{months}/{month['month']}/lock"
    closed = _ok(manager.put(lock, json={"is_closed": True, "reason": "Reviewed", "version": 1}))
    assert manager.post(f"{path}/post", json=approval).status_code == 409
    assert _trial(books) == initial_ledger
    _ok(
        manager.put(
            lock,
            json={
                "is_closed": False,
                "reason": "Approved stocktake adjustment",
                "version": closed["version"],
            },
        )
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = [pool.submit(manager.post, f"{path}/post", json=approval) for _ in range(2)]
        posted = _ok(first.result())
        assert _ok(second.result()) == posted
    assert posted["status"] == "posted"
    assert posted == _ok(manager.get(path))
    assert _ok(manager.get(f"{base}/{count['id']}"))["status"] == "adjusted"
    ledger = _trial(books)
    assert ledger["10501"] == ("175", "0")
    assert ledger["80499"] == ("75", "0")
    assert "10599" not in ledger
    _assert_no_generic_correction(manager, generic)
    cardex = _ok(manager.get(f"{books.base}/inventory/cardex", params={"item_id": item}))
    adjustments = [row for row in cardex if row["movement_kind"] == "adjustment_out"]
    assert {row["stock_state"] for row in adjustments} == {"available", "quarantined"}
    assert {row["journal_id"] for row in adjustments} == {posted["journal_id"]}
    assert Decimal(cardex[-1]["quantity_balance"]) == Decimal("1.75")
    assert Decimal(cardex[-1]["value_balance_irr"]) == 175


def test_shortage_journal_cannot_commit_without_inventory_effects(books: TradeDrafts) -> None:
    from didban.access import service
    from didban.http.security import SESSION_COOKIE
    from didban.ledger import journals
    from didban.persistence.database import transaction

    item = _prepare_stock(books, day="2026-12-13", quantity="1", cost="100")
    expense, _ = _shortage_accounts(books)
    base = f"{books.base}/stage2/stocktakes"
    manager = books.manager
    count = _ok(
        manager.post(
            base,
            json=_count_input(
                books, {"item_id": item, "counted_quantity": "0.75", "reason": "Short quarter"}
            ),
        )
    )
    path = f"{base}/{count['id']}/posting"
    draft = _ok(
        manager.put(
            path,
            json={
                "count_version": 1,
                "journal_version": None,
                "expense_account_id": expense,
            },
        )
    )
    company_id = UUID(books.company)
    with (
        pytest.raises(IntegrityError, match="requires every shortage movement"),
        transaction(company_id) as session,
    ):
        actor = service.resolve_session(session, manager.cookies.get(SESSION_COOKIE))
        assert actor is not None
        access = service.load_access(session, actor, company_id)
        journals.post(
            session,
            access,
            journal_id=UUID(draft["journal_id"]),
            version=draft["version"],
            approved_digest=draft["digest"],
            stocktake_id=UUID(count["id"]),
        )
    assert _ok(manager.get(path)) == draft
    assert _trial(books)["10501"] == ("100", "0")
    assert "80499" not in _trial(books)


def test_documented_surplus_and_shortage_post_atomically_and_feed_fifo(books: TradeDrafts) -> None:
    item = _prepare_stock(books, day="2026-12-13", quantity="2", cost="200")
    _state_change(books, item, "quarantine", "0.5")
    expense, inventory = _shortage_accounts(books)
    manager = books.manager
    chart = f"{books.base}/chart-of-accounts"
    accounts = {row["code"]: row["id"] for row in _ok(manager.get(f"{chart}/accounts"))}
    income = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "code": "60399",
                "parent_id": accounts["603"],
                "level": "subsidiary",
                "normal_balance": "credit",
                "title": "Stocktake surplus income",
            },
        )
    )["id"]
    base = f"{books.base}/stage2/stocktakes"
    count = _ok(
        manager.post(
            base,
            json=_count_input(
                books,
                {"item_id": item, "counted_quantity": "2", "reason": "Verified surplus"},
                {
                    "item_id": item,
                    "stock_state": "quarantined",
                    "counted_quantity": "0.25",
                    "reason": "Missing quarter",
                },
            ),
        )
    )
    path = f"{base}/{count['id']}/posting"
    preparation = {
        "count_version": 1,
        "journal_version": None,
        "expense_account_id": expense,
        "income_account_id": income,
        "surpluses": [{"position": 1, "value_irr": "75", "evidence": "Cost review A"}],
    }
    _reject(
        manager.put(path, json={**preparation, "surpluses": []}),
        "lines.0.counted_quantity",
        status=409,
    )
    _reject(
        manager.put(path, json={**preparation, "income_account_id": expense}), "income_account_id"
    )
    draft = _ok(manager.put(path, json=preparation))
    assert draft["surpluses"][0]["evidence"] == "Cost review A"
    assert draft["surpluses"][0]["inventory_account_id"] == inventory
    assert Decimal(draft["surplus_value_irr"]) == 75
    assert Decimal(draft["value_irr"]) == 25
    initial = _trial(books)
    approval = {"count_version": 1, **_approval(draft)}
    _reject(
        manager.post(f"{path}/post", json={**approval, "digest": "0" * 64}), "version", status=409
    )
    assert _trial(books) == initial
    posted = _ok(manager.post(f"{path}/post", json=approval))
    assert _ok(manager.post(f"{path}/post", json=approval)) == posted
    assert _ok(manager.get(f"{base}/{count['id']}"))["status"] == "adjusted"
    balances = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert sum(Decimal(row["quantity"]) for row in balances) == Decimal("2.25")
    assert sum(Decimal(row["value_irr"]) for row in balances) == 250
    # The next count consumes both an original receipt layer and the new surplus layer.
    next_body = _count_input(
        books, {"item_id": item, "counted_quantity": "0", "reason": "Verified subsequent shortage"}
    )
    next_count = _ok(manager.post(base, json={**next_body, "count_date": "2026-12-15"}))
    next_path = f"{base}/{next_count['id']}/posting"
    next_draft = _ok(
        manager.put(
            next_path,
            json={"count_version": 1, "journal_version": None, "expense_account_id": expense},
        )
    )
    assert Decimal(next_draft["value_irr"]) == 225
    _ok(manager.post(f"{next_path}/post", json={"count_version": 1, **_approval(next_draft)}))
    remaining = _ok(manager.get(f"{books.base}/inventory/balances"))
    assert sum(Decimal(row["value_irr"]) for row in remaining) == 25
