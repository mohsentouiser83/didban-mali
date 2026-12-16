"""Year-end close, carryforward and reopening through the ledger API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from tests import test_journals_api as journals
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


def test_approved_close_generates_one_opening_and_preserves_audited_reopen(
    books: journals.Books,
) -> None:
    manager, base = books.manager, books.base
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    opening = _created(
        manager.post(f"{base}/journals", json=books.draft("migration", "100", opening=True))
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


def test_carryforward_does_not_merge_different_branch_balances(books: journals.Books) -> None:
    manager, base = books.manager, books.base
    branch = _created(
        books.admin.post(f"{base}/branches", json={"name": "Second scope", "code": "B"})
    )
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    for key, branch_id in (("general", None), ("branch", branch["id"])):
        draft = _created(
            manager.post(f"{base}/journals", json=books.draft(key, "30", branch_id=branch_id))
        )
        _ok(_post(books, draft))
    response = manager.post(
        f"{base}/periods/1405/closing-draft",
        json={
            "request_key": "mixed-close",
            "reason": "Preserve branch accounting dimensions",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "fiscal_year"
