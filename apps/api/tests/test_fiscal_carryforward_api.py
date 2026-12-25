"""Year-end close, carryforward and reopening through the ledger API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from tests import test_journals_api as journals
from tests.test_access_api import _login, _user
from tests.test_periods_api import _close_months

books = journals.books
_ok = journals._ok
_created = journals._created
_post = journals._post


def _close_draft(books: journals.Books, key: str) -> dict:
    return _created(
        books.manager.post(
            f"{books.base}/periods/1405/closing-draft",
            json={
                "request_key": key,
                "reason": "Reviewed source balances for the fiscal year",
            },
        )
    )


def _reverse(books: journals.Books, posted: dict, key: str) -> dict:
    return _created(
        books.manager.post(
            f"{books.base}/journals/{posted['id']}/corrections",
            json={
                "request_key": key,
                "version": posted["version"],
                "digest": posted["digest"],
                "document_date": posted["document_date"],
                "reason": "Authorized year-end correction",
            },
        )
    )


def _trial(books: journals.Books, **params) -> dict[str, dict]:
    report = _ok(books.manager.get(f"{books.base}/ledger/trial-balance", params=params))
    return {row["account_code"]: row for row in report["rows"]}


def _post_opening_after_year_lock(books: journals.Books, next_opening: dict) -> tuple[dict, str]:
    manager, base = books.manager, books.base
    _close_months(manager, f"{base}/periods", 1405)
    lock = f"{base}/periods/1405/lock"
    _ok(manager.put(lock, json={"version": 1, "is_closed": True, "reason": "Year reconciled"}))
    carried = _ok(_post(books, next_opening))
    year_after = _trial(books, fiscal_year=1406)
    assert year_after["10101"]["opening_debit_irr"] == "900"
    assert year_after["50301"]["opening_debit_irr"] == "100"
    assert "80207" not in year_after
    spanning = _trial(books, start_date="2026-03-21", end_date="2027-03-21")
    assert spanning["10101"]["closing_debit_irr"] == "900"
    return carried, lock


def test_manual_closing_is_rejected(books: journals.Books) -> None:
    draft = books.draft("manual-close", "100")
    draft["kind"] = "closing"
    response = books.manager.post(f"{books.base}/journals", json=draft)
    assert response.status_code == 422


def test_initial_balance_entry_cannot_supersede_carryforward(books: journals.Books) -> None:
    manager, base = books.manager, books.base
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    opening = _created(journals._create_journal(
        manager, base, books.draft("migration", "100", opening=True),
    ))
    _ok(_post(books, opening))
    expense = _created(manager.post(f"{base}/journals", json=books.draft("expense", "90")))
    _ok(_post(books, expense))
    _ok(_post(books, _close_draft(books, "close-for-carryforward")))
    body = books.draft("another-opening", "20", opening=True)
    response = manager.post(f"{base}/journals/opening-balances/1406", json={
        key: value for key, value in body.items() if key not in {"kind", "document_date"}
    })
    assert response.status_code == 409
    assert response.json()["error"]["message"] == (
        "this fiscal year's opening is reserved for its approved carryforward"
    )


def test_approved_close_generates_one_opening_and_preserves_audited_reopen(
    books: journals.Books,
) -> None:
    manager, base = books.manager, books.base
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    opening = _created(
        journals._create_journal(manager, base, books.draft("migration", "100", opening=True))
    )
    _ok(_post(books, opening))
    expense = _created(manager.post(f"{base}/journals", json=books.draft("expense", "90")))
    _ok(_post(books, expense))

    stale = _close_draft(books, "close-review-1")
    later = _created(manager.post(f"{base}/journals", json=books.draft("late-expense", "10")))
    _ok(_post(books, later))
    assert _post(books, stale).status_code == 409
    draft = _close_draft(books, "close-review-2")
    assert _close_draft(books, "close-review-2") == draft
    assert draft["kind"] == "closing"
    assert draft["status"] == "draft"
    assert draft["total_debit_irr"] == draft["total_credit_irr"] == "100"
    assert _post(books, draft, client=books.owner).status_code == 403
    pending = _created(manager.post(f"{base}/journals", json=books.draft("adjustment", "25")))

    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [pool.submit(_post, books, draft) for _ in range(2)]
        posted, replay = [_ok(item.result()) for item in posts]
    assert posted == replay
    assert _post(books, pending).status_code == 409
    assert _trial(books, fiscal_year=1405)["80207"]["closing_debit_irr"] == "0"

    carry = f"{base}/periods/1405/carryforwards"
    [link] = _ok(manager.get(carry))
    assert link["closing_journal_id"] == posted["id"]
    opening_id = link["opening_journal_id"]
    next_opening = _ok(manager.get(f"{base}/journals/{opening_id}"))
    assert next_opening["document_date"] == "2027-03-21"
    assert next_opening["kind"] == "opening"
    assert _trial(books, fiscal_year=1406) == {}

    carried, lock = _post_opening_after_year_lock(books, next_opening)

    reversal = _reverse(books, posted, "reverse-close")
    assert _post(books, reversal).status_code == 409
    _ok(
        manager.put(
            lock, json={"version": 2, "is_closed": False, "reason": "Investigate adjustment"}
        )
    )
    _ok(
        manager.put(
            f"{base}/periods/1405/months/12/lock",
            json={
                "version": 2,
                "is_closed": False,
                "reason": "Reopen year-end period",
            },
        )
    )
    assert _post(books, reversal).status_code == 409
    _ok(_post(books, _reverse(books, carried, "reverse-carry-forward")))
    _ok(_post(books, reversal))
    _ok(
        manager.put(
            f"{base}/periods/1405/months/1/lock",
            json={
                "version": 2,
                "is_closed": False,
                "reason": "Reopen the original month",
            },
        )
    )
    _ok(_post(books, pending))
    fresh = _ok(_post(books, _close_draft(books, "reclose")))
    new_link, old_link = _ok(manager.get(carry))
    assert old_link == link
    assert new_link["closing_journal_id"] == fresh["id"]
    new_opening = _ok(manager.get(f"{base}/journals/{new_link['opening_journal_id']}"))
    assert new_opening["status"] == "draft"
    _ok(_post(books, new_opening))
    assert _trial(books, fiscal_year=1406)["10101"]["opening_debit_irr"] == "875"
    assert _ok(manager.get(f"{base}/journals/{posted['id']}"))["digest"] == posted["digest"]


def _foreign_branch(books: journals.Books, mixed: bool) -> str | None:
    if not mixed:
        return None
    branch_id = _created(books.admin.post(f"{books.base}/branches", json={
        "name": "FX branch", "code": "FX",
    }))["id"]
    expense = _created(books.manager.post(
        f"{books.base}/journals", json=books.draft("general expense", "45"),
    ))
    _ok(_post(books, expense))
    return branch_id


@pytest.mark.parametrize("mixed", (False, True))
@pytest.mark.usefixtures("opened_ledger")
def test_foreign_cash_carryforward_keeps_original_position_through_the_next_revaluation(
    books: journals.Books, mixed: bool,
) -> None:
    manager, base = books.manager, books.base
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    branch_id = _foreign_branch(books, mixed)
    source = "Reviewed treasury rates"
    _ok(manager.put(f"{base}/master-data/currencies/USD", json={
        "name": "US dollar", "default_rate_source": source, "version": 0,
    }))
    currency = f"{base}/fx-rates/USD"

    def rate(day: str, amount: str) -> None:
        _created(manager.post(currency, json={
            "effective_date": day, "rate_irr": amount, "source": source,
            "source_evidence": "Reviewed source sheet",
        }))

    book = _created(manager.post(f"{base}/master-data/cash_box", json={
        "code": "YEAR-END-USD", "name": "USD cash", "currency_code": "USD",
    }))
    day, year_end, next_year = "2026-04-04", "2027-03-20", "2027-03-21"
    rate(day, "400")
    receipt = books.draft("Foreign cash sale", "800", branch_id=branch_id)
    receipt.update(
        currency_code="USD", rate_effective_date=day, rate_version=1,
        rate_irr="400", rate_source=source,
    )
    receipt["lines"][0].update(detail1_id=book["id"], side="debit", amount_currency="2")
    receipt["lines"][1].update(
        account_id=books.chart["60101"], side="credit", amount_currency="2",
    )
    _ok(_post(books, _created(manager.post(f"{base}/journals", json=receipt))))
    rate(year_end, "600")
    stale = manager.post(f"{base}/periods/1405/closing-draft", json={
        "request_key": "before-fx", "reason": "Review year-end currency positions",
    })
    assert stale.status_code == 409

    path = f"{base}/fx-rates/revaluation/instruments"

    def review(day: str) -> dict:
        params = {"as_of": day, **({"branch_id": branch_id} if branch_id else {})}
        return _ok(manager.get(path, params=params))

    def revalue(day: str) -> None:
        evidence = review(day)
        assert evidence["limitations"] == []
        draft = _created(manager.post(path, json={
            "as_of": day, "digest": evidence["digest"], "branch_id": branch_id,
        }))
        _ok(_post(books, draft["journal"]))

    revalue(year_end)
    closed = _ok(_post(books, _close_draft(books, "close-fx")))
    [carry] = _ok(manager.get(f"{base}/periods/1405/carryforwards"))
    assert carry["closing_journal_id"] == closed["id"]
    opening = _ok(manager.get(f"{base}/journals/{carry['opening_journal_id']}"))
    _close_months(manager, f"{base}/periods", 1405)
    _ok(manager.put(f"{base}/periods/1405/lock", json={
        "version": 1, "is_closed": True, "reason": "Year reconciled",
    }))
    package = _created(manager.post(f"{base}/periods/1405/close-packages", json={
        "request_key": "fx-close-package", "period_version": 2,
    }))
    fx_basis = package["snapshot"]["close_evidence"]["foreign_currency_basis"]
    if mixed:
        [fx_basis] = fx_basis["branches"]
        assert fx_basis["branch_id"] == branch_id
    assert fx_basis["as_of"] == year_end
    [snapshot] = fx_basis["instruments"]
    assert (snapshot["original_balance"], snapshot["after_irr"], snapshot["rate_version"]) == (
        "2", "1200", 1,
    )
    _ok(_post(books, opening))
    branch = {"branch_id": branch_id} if branch_id else {}
    assert _trial(books, fiscal_year=1406, **branch)["10101"]["opening_debit_irr"] == "1200"

    rate(next_year, "700")
    [position] = review(next_year)["positions"]
    assert (position["original_balance"], position["before_irr"], position["after_irr"]) == (
        "2", "1200", "1400",
    )
    revalue(next_year)
    assert _trial(books, fiscal_year=1406, **branch)["10101"]["closing_debit_irr"] == "1400"


@pytest.mark.usefixtures("opened_ledger")
def test_one_fiscal_opening_preserves_the_branch_of_each_balance(books: journals.Books) -> None:
    manager, base = books.manager, books.base
    branch = _created(
        books.admin.post(f"{base}/branches", json={"name": "Second scope", "code": "B"})
    )
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    branch_id = branch["id"]
    for key, scope, amount in (("general", None, "30"), ("branch", branch_id, "70")):
        draft = _created(
            manager.post(f"{base}/journals", json=books.draft(key, amount, branch_id=scope))
        )
        _ok(_post(books, draft))
    closing = _close_draft(books, "mixed-close")
    assert {row["branch_id"] for row in closing["lines"]} == {None, branch_id}
    _ok(_post(books, closing))
    [carry] = _ok(manager.get(f"{base}/periods/1405/carryforwards"))
    opening_path = f"{base}/journals/{carry['opening_journal_id']}"
    opening = _ok(manager.get(opening_path))
    _close_months(manager, f"{base}/periods", 1405)
    _ok(manager.put(f"{base}/periods/1405/lock", json={
        "version": 1, "is_closed": True, "reason": "Year reconciled by branch",
    }))
    posted = _ok(_post(books, opening))
    assert posted["kind"] == "opening"
    assert _trial(books, fiscal_year=1406)["10101"]["opening_credit_irr"] == "100"
    branch_trial = _trial(books, fiscal_year=1406, branch_id=branch_id)
    assert branch_trial["10101"]["opening_credit_irr"] == "70"
    _user(books.admin, "branch-viewer")
    _created(books.admin.post(f"{base}/members", json={
        "email": "branch-viewer@example.com", "profile_ids": ["viewer"],
        "branch_scope": "selected", "branch_ids": [branch_id],
    }))
    viewer = _login("branch-viewer@example.com")
    scoped = _ok(viewer.get(f"{base}/ledger/trial-balance", params={"fiscal_year": 1406}))
    cash, = [line for line in scoped["rows"] if line["account_code"] == "10101"]
    assert cash["opening_credit_irr"] == "70"
    assert viewer.get(opening_path).status_code == 404
    reversed_opening = _reverse(books, posted, "mixed-reverse")
    assert {row["branch_id"] for row in reversed_opening["lines"]} == {None, branch_id}
    _ok(_post(books, reversed_opening))
    branch_trial = _trial(books, fiscal_year=1406, branch_id=branch_id)
    assert branch_trial["10101"]["opening_credit_irr"] == "0"
