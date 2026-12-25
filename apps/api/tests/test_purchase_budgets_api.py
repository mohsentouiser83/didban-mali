"""Verify procurement budget versions and their posted usage through the API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from didban.treasury.liquidity import TEHRAN
from tests import test_purchase_receipt_posting_api as receipt_api
from tests import test_purchase_return_posting_api as return_api
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.access_helpers import change_access
from tests.journal_helpers import post_zero_opening
from tests.test_access_api import _company, _login, _member, _user
from tests.test_inventory_reports_api import _north_member
from tests.test_purchase_receipt_posting_api import _approval, _ok, _trial
from tests.test_trade_documents_api import TradeDrafts, _created, _order, _reject, _submit
from tests.test_trade_orders_api import _branch, _register

admin = receipt_api.admin
drafts = receipt_api.drafts
books = receipt_api.books


def _budget(books: TradeDrafts) -> str:
    return f"{books.base}/budgets/purchases/1405"


def _revision(
    books: TradeDrafts,
    amount: str,
    *,
    prior: int = 0,
    policy: str = "block",
    **dimensions: str,
) -> dict:
    return _ok(
        books.manager.post(
            f"{_budget(books)}/versions",
            params={"branch_id": books.north, **dimensions},
            json={
                "previous_version": prior,
                "limit_irr": amount,
                "overrun_policy": policy,
                "evidence": "Reviewed annual procurement forecast",
            },
        )
    )


def _activate(books: TradeDrafts, revision: dict, **dimensions: str) -> dict:
    return _ok(
        books.manager.post(
            f"{_budget(books)}/approve",
            params={"branch_id": books.north, **dimensions},
            json=_approval(revision),
        )
    )


def _order_review(books: TradeDrafts, path: str) -> dict:
    review = _ok(books.manager.get(f"{path}/approval"))
    return {
        **_approval(review),
        "warehouse_id": books.warehouse,
        "expected_receipt_date": "2026-12-20",
    }


def _variance(books: TradeDrafts, **params: int | str) -> dict:
    return _ok(
        books.manager.get(
            f"{_budget(books)}/variance",
            params={"branch_id": books.north, **params},
        )
    )


def _amounts(row: dict, *keys: str) -> tuple[Decimal, ...]:
    return tuple(Decimal(row[key]) for key in keys)


def test_overlapping_budget_dimensions_pin_each_policy_and_track_the_same_receipt(
    books: TradeDrafts,
) -> None:
    post_zero_opening(books)
    manager = books.manager
    project = {"project_id": _register(manager, books.base, "project", "expansion")}
    center = {"cost_center_id": _register(manager, books.base, "cost_center", "operations")}
    both = {**project, **center}
    branch_budget = _activate(books, _revision(books, "6000"))
    project_budget = _activate(
        books,
        _revision(books, "1000", policy="allow_exception", **project),
        **project,
    )
    center_budget = _activate(
        books,
        _revision(books, "1000", policy="allow_exception", **center),
        **center,
    )
    narrow_budget = _activate(books, _revision(books, "1400", **both), **both)
    docs, lines = _order(manager, books.base, "purchase", books.north, "dimensional", **both)
    path = docs.removesuffix("/documents")
    order = _ok(manager.get(path))
    assert {field: order[field] for field in both} == both
    review = _ok(manager.get(f"{path}/approval"))
    assert {item["budget_id"] for item in review["budget_assessments"]} == {
        row["budget_id"] for row in (branch_budget, project_budget, center_budget, narrow_budget)
    }
    request = {
        **_order_review(books, path),
        "exception_reason": "Approved project equipment replacement",
        "exception_budget_digest": project_budget["digest"],
    }
    _reject(manager.post(f"{path}/approve", json=request), "exception_budget_digest", status=409)
    request["exception_budget_digest"] = review["exception_budget_digest"]
    new_center = _activate(
        books,
        _revision(books, "1100", prior=1, policy="allow_exception", **center),
        **center,
    )
    _reject(manager.post(f"{path}/approve", json=request), "exception_budget_digest", status=409)
    review = _ok(manager.get(f"{path}/approval"))
    request["exception_budget_digest"] = review["exception_budget_digest"]
    result = _ok(manager.post(f"{path}/approve", json=request))
    decisions = {row["budget_id"]: row for row in result["budget_decisions"]}
    assert result["budget_decision"] == decisions[branch_budget["budget_id"]]
    assert decisions[new_center["budget_id"]]["budget_version"] == 2
    assert decisions[new_center["budget_id"]]["exception_reason"] == request["exception_reason"]
    assert decisions[narrow_budget["budget_id"]]["exception_reason"] is None
    assert _ok(manager.post(f"{path}/approve", json=request)) == result

    plain = books.documents.removesuffix("/documents")
    _ok(manager.post(f"{plain}/approve", json=_order_review(books, plain)))
    receipt, _, receipt_review = dispatch_api._receipt(
        replace(books, documents=docs),
        "dimensional-budget",
        "2026-12-20",
        (lines[0], "1.25", "300"),
    )
    _ok(manager.post(f"{receipt}/post", json=_approval(receipt_review)))
    for dimensions in (project, center, both):
        variance = _variance(books, **dimensions)
        assert _amounts(variance, "actual_irr", "committed_irr") == (300, 1110)
    assert _amounts(_variance(books), "actual_irr", "committed_irr") == (300, 2470)


def test_budget_versions_and_partial_receipt_use_the_order_branch_once(
    books: TradeDrafts,
    admin: TestClient,
) -> None:
    post_zero_opening(books)
    manager = books.manager
    budget = _budget(books)
    original = _revision(books, "1500")
    assert _revision(books, "1500") == original
    scenario = _revision(books, "2500", prior=1)
    _reject(
        manager.post(
            f"{budget}/approve",
            params={"branch_id": books.north},
            json={
                "version": original["version"],
                "digest": "0" * 64,
            },
        ),
        "version",
        status=409,
    )
    assert _activate(books, original) == _activate(books, original)
    before = _variance(books, scenario_version=2)
    assert before["approved"]["version"] == 1
    assert before["scenario"]["approval"] is None
    assert _amounts(before, "approved_available_irr", "scenario_available_irr") == (1500, 2500)

    path = books.documents.removesuffix("/documents")
    trial = _trial(books)
    request = _order_review(books, path)
    approval = _ok(manager.post(f"{path}/approve", json=request))
    assert _ok(manager.post(f"{path}/approve", json=request)) == approval
    assert _amounts(approval["budget_decision"], "order_commitment_irr", "available_after_irr") == (
        1360,
        140,
    )
    assert _trial(books) == trial

    receipt, _, review = dispatch_api._receipt(
        books,
        "budget-partial",
        "2026-12-20",
        (books.order_lines[0], "1.25", "300"),
    )
    posted = _ok(manager.post(f"{receipt}/post", json=_approval(review)))
    assert _ok(manager.post(f"{receipt}/post", json=_approval(review))) == posted
    after = _variance(books, scenario_version=2)
    assert _amounts(
        after,
        "receipts_irr",
        "actual_irr",
        "committed_irr",
        "approved_available_irr",
        "scenario_available_irr",
    ) == (300, 300, 1110, 90, 1090)

    before_delivery = _ok(
        manager.get(f"{budget}/variance", params={"branch_id": books.north, "as_of": "2026-12-19"})
    )
    assert before_delivery["as_of"] == "2026-12-19"
    assert Decimal(before_delivery["actual_irr"]) == 0
    _check_monthly_purchase_budget(books)

    _activate(books, scenario)
    approved = _variance(books)
    assert approved["original"]["version"] == 1
    assert approved["approved"]["version"] == 2
    assert _amounts(approved, "original_available_irr", "approved_available_irr") == (90, 1090)
    versions = _ok(manager.get(f"{budget}/versions", params={"branch_id": books.north}))
    assert [version["version"] for version in versions] == [2, 1]

    south = _branch(admin, books.company, "South")
    _ok(
        manager.post(
            f"{budget}/versions",
            params={"branch_id": south},
            json={
                "previous_version": 0,
                "limit_irr": "1",
                "overrun_policy": "block",
                "evidence": "South plan",
            },
        )
    )
    other = _ok(manager.get(f"{budget}/variance", params={"branch_id": south}))
    assert _amounts(other, "actual_irr", "committed_irr") == (0, 0)
    scoped = _north_member(admin, books, "budget-viewer", "viewer")
    assert scoped.get(f"{budget}/variance", params={"branch_id": south}).status_code == 403
    assert scoped.get(f"{budget}/variance").status_code == 403
    register = _ok(manager.get(f"{budget}/register"))
    assert {
        row["scope"]["branch_id"]: [version["version"] for version in row["versions"]]
        for row in register
    } == {books.north: [2, 1], south: [1]}
    assert _ok(scoped.get(f"{budget}/register")) == [
        row for row in register if row["scope"]["branch_id"] == books.north
    ]
    other_company = _company(admin, "Unrelated company")
    assert (
        manager.get(f"/api/companies/{other_company}/budgets/purchases/1405/variance").status_code
        == 404
    )


def _check_monthly_purchase_budget(books: TradeDrafts) -> None:
    # Keep the forecast cutoff within the fixture fiscal year even when rerun later.
    as_of = min(datetime.now(TEHRAN).date(), date(2027, 3, 20))
    result = _ok(
        books.manager.get(
            f"{books.base}/financial-review/monthly",
            params={
                "as_of": as_of.isoformat(),
                "start_date": "2026-12-13",
                "end_date": as_of.isoformat(),
                "branch_id": books.north,
            },
        )
    )
    controls = result["monthly_controls"]
    reviewed = controls["purchase_budget"]
    assert reviewed["fiscal_year"] == 1405 and reviewed["branch_id"] == books.north
    assert controls["open_close_blockers"] is None
    basis = _ok(books.manager.get(reviewed["source_path"]))
    assert Decimal(reviewed["actual_irr"]) == Decimal(basis["actual_irr"])
    assert Decimal(reviewed["committed_irr"]) == Decimal(basis["committed_irr"])
    if as_of < date(2027, 3, 20):
        assert reviewed["approved_version"] == 1
        assert Decimal(reviewed["approved_limit_irr"]) == 1500
        assert Decimal(reviewed["actual_irr"]) == (300 if as_of >= date(2026, 12, 20) else 0)


def test_simultaneous_approvals_and_exact_budget_overrun_permission(
    books: TradeDrafts,
    admin: TestClient,
) -> None:
    manager = books.manager
    approved_budget = _activate(books, _revision(books, "2000", policy="allow_exception"))
    original_path = books.documents.removesuffix("/documents")
    second_docs, _ = _order(manager, books.base, "purchase", books.north, "budget-concurrent")
    other_path = second_docs.removesuffix("/documents")
    requests = {path: _order_review(books, path) for path in (original_path, other_path)}
    with ThreadPoolExecutor(max_workers=2) as pool:
        approvals = {
            path: pool.submit(manager.post, f"{path}/approve", json=body)
            for path, body in requests.items()
        }
        results = {path: future.result() for path, future in approvals.items()}
    assert sorted(result.status_code for result in results.values()) == [200, 409]
    blocked = next(path for path, result in results.items() if result.status_code == 409)
    _reject(results[blocked], "exception_reason", status=409)
    assert _amounts(_variance(books), "committed_irr") == (1360,)

    _user(admin, "budget-purchaser")
    member = _member(admin, books.company, "budget-purchaser", "finance_manager")["member"]
    _ok(
        change_access(
            admin,
            f"{books.base}/members/{member['membership_id']}/permissions/budgets/approve",
            json={"version": member["version"], "effect": "deny"},
        )
    )
    purchaser = _login("budget-purchaser@example.com")
    override = {
        **requests[blocked],
        "exception_reason": "Approved emergency replacement purchase",
        "exception_budget_digest": approved_budget["digest"],
    }
    assert purchaser.post(f"{blocked}/approve", json=override).status_code == 403
    _reject(
        manager.post(
            f"{blocked}/approve",
            json={
                **override,
                "exception_budget_digest": "0" * 64,
            },
        ),
        "exception_budget_digest",
        status=409,
    )
    posted = _ok(manager.post(f"{blocked}/approve", json=override))
    assert posted["budget_decision"]["exception_reason"] == override["exception_reason"]
    assert posted == _ok(manager.post(f"{blocked}/approve", json=override))
    assert _amounts(_variance(books), "committed_irr", "approved_available_irr") == (2720, -720)


def test_purchase_return_reduces_actual_without_reopening_order_quantity(
    books: TradeDrafts,
) -> None:
    post_zero_opening(books)
    _activate(books, _revision(books, "2000"))
    manager = books.manager
    path = books.documents.removesuffix("/documents")
    _ok(manager.post(f"{path}/approve", json=_order_review(books, path)))
    _, source, _ = return_api._posted_bill(books)
    before = _variance(books)
    root = f"{books.base}/stage2/purchase-returns"
    returned = _created(
        _submit(
            manager,
            root,
            {
                **source,
                "document_date": "2026-12-21",
                "quantity": "0.25",
            },
            "budget-return",
        )
    )
    posting = f"{root}/{returned['id']}/posting"
    draft = _ok(manager.put(posting, json={}))
    _ok(manager.post(f"{posting}/post", json=_approval(draft)))
    after = _variance(books)
    assert _amounts(after, "receipts_irr", "returns_irr", "actual_irr") == (250, 50, 200)
    assert Decimal(before["committed_irr"]) == Decimal(after["committed_irr"])
