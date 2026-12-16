"""Period adjustment evidence follows the exact-version journal workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from tests import test_journals_api as journal_api

books = journal_api.books
_ok = journal_api._ok
_created = journal_api._created
_post = journal_api._post


def test_period_adjustment_keeps_evidence_and_respects_the_posting_lock(
    books: journal_api.Books,
) -> None:
    manager = books.manager
    base = books.base
    source = _created(manager.post(f"{base}/journals", json=books.draft("basis", "100")))
    posted_source = _ok(_post(books, source))
    assert posted_source["adjustment"] is None

    vendor = _created(
        manager.post(
            f"{base}/master-data/counterparty",
            json={"code": "UTILITY", "name": "Utility company"},
        )
    )
    root = f"{base}/period-adjustments"
    body = {
        "document_date": "2026-04-04",
        "description": "Review of unbilled utilities for the reporting period",
        "lines": [
            {"account_id": books.chart["80207"], "side": "debit", "amount": "35", "unit": "rial"},
            {
                "account_id": books.chart["30207"],
                "side": "credit",
                "amount": "35",
                "unit": "rial",
                "detail1_id": vendor["id"],
            },
        ],
        "adjustment": {
            "kind": "expense_accrual",
            "source_reference": "meter-reading/1405-01",
            "basis": "Signed usage report and supplier rate statement",
            "reason": "Supplier invoice is pending",
            "covered_from": "2026-03-21",
            "covered_through": "2026-04-03",
            "source_journal_id": posted_source["id"],
            "source_version": posted_source["version"],
        },
    }
    assert (
        manager.post(
            root,
            json={
                **body,
                "adjustment": {**body["adjustment"], "covered_through": "2026-04-05"},
            },
        ).status_code
        == 422
    )
    draft = _created(manager.post(root, json=body))
    assert _created(manager.post(root, json=body)) == draft
    assert draft["status"] == "draft"
    assert draft["adjustment"]["source_digest"] == posted_source["digest"]
    assert manager.post(root, json={**body, "description": "Different request"}).status_code == 409

    journal = f"{base}/journals/{draft['id']}"
    assert (
        manager.put(
            journal,
            json={
                "version": draft["version"],
                "document_date": body["document_date"],
                "lines": body["lines"],
            },
        ).status_code
        == 409
    )
    updated = _ok(
        manager.put(
            f"{root}/{draft['id']}",
            json={
                **body,
                "version": draft["version"],
                "adjustment": {
                    **body["adjustment"],
                    "basis": "Reviewed bill and signed meter reading",
                },
            },
        )
    )
    assert updated["version"] == draft["version"] + 1
    assert _post(books, draft).status_code == 409
    assert _post(books, updated, client=books.owner).status_code == 403
    assert _ok(manager.get(f"{journal}/versions/1"))["adjustment"] == draft["adjustment"]

    lock = f"{base}/periods/1405/months/1/lock"
    _ok(manager.put(lock, json={"version": 1, "is_closed": True, "reason": "Reviewed period"}))
    assert _post(books, updated).status_code == 409
    _ok(manager.put(lock, json={"version": 2, "is_closed": False, "reason": "Approved adjustment"}))
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [pool.submit(_post, books, updated) for _ in range(2)]
        posted, replay = [_ok(item.result()) for item in posts]
    assert posted == replay
    assert posted["posted_month_version"] == 3
    assert posted["adjustment"] == updated["adjustment"]
    trial = _ok(manager.get(f"{base}/ledger/trial-balance", params={"fiscal_year": 1405}))
    assert (
        next(row for row in trial["rows"] if row["account_code"] == "30207")["credit_irr"] == "35"
    )
    reverse = _created(
        manager.post(
            f"{journal}/corrections",
            json={
                "version": posted["version"],
                "digest": posted["digest"],
                "request_key": "reverse-accrual",
                "document_date": body["document_date"],
                "reason": "Supplier invoice recognition supersedes accrual",
            },
        )
    )
    reversed_journal = _ok(_post(books, reverse))
    assert reversed_journal["reverses_id"] == posted["id"]
    assert _ok(manager.get(journal))["adjustment"] == posted["adjustment"]


def test_scheduled_prepayment_recognition_enforces_coverage_and_source_capacity(
    books: journal_api.Books,
) -> None:
    manager = books.manager
    base = books.base
    prepayment_body = books.draft("prepayment-source", "100")
    prepayment_body["lines"][1]["account_id"] = books.chart["10602"]
    source = _ok(
        _post(
            books,
            _created(manager.post(f"{base}/journals", json=prepayment_body)),
        )
    )
    root = f"{base}/period-adjustments"

    def prepare(key: str, day: str, amount: str, *, posting_day: str | None = None) -> dict:
        return _created(
            manager.post(
                root,
                json={
                    "document_date": posting_day or day,
                    "lines": [
                        {
                            "account_id": books.chart["80207"],
                            "side": "debit",
                            "amount": amount,
                            "unit": "rial",
                        },
                        {
                            "account_id": books.chart["10602"],
                            "side": "credit",
                            "amount": amount,
                            "unit": "rial",
                        },
                    ],
                    "adjustment": {
                        "kind": "prepayment_recognition",
                        "source_reference": key,
                        "basis": "Approved service coverage schedule",
                        "reason": "Service received",
                        "covered_from": day,
                        "covered_through": day,
                        "source_journal_id": source["id"],
                        "source_version": source["version"],
                        "source_position": 2,
                    },
                },
            )
        )

    first = prepare("service-04", "2026-04-04", "60")
    second = prepare("service-05", "2026-04-05", "60")
    assert first["adjustment"]["source_amount_irr"] == "100"
    assert first["adjustment"]["recognized_irr"] == "60"
    with ThreadPoolExecutor(max_workers=2) as pool:
        posts = [pool.submit(_post, books, part) for part in (first, second)]
        results = [post.result() for post in posts]
    assert sorted(result.status_code for result in results) == [200, 409]
    accepted = next(result.json() for result in results if result.status_code == 200)
    rejected = next(result.json() for result in results if result.status_code == 409)
    assert rejected["error"]["field"] == "lines"
    covered = accepted["adjustment"]["covered_through"]
    overlap = _post(books, prepare("duplicate-coverage", covered, "20"))
    assert overlap.status_code == 409
    assert overlap.json()["error"]["field"] == "covered_from"
    _ok(_post(books, prepare("service-06", "2026-04-06", "40")))

    source_reversal = _created(
        manager.post(
            f"{base}/journals/{source['id']}/corrections",
            json={
                "version": source["version"],
                "digest": source["digest"],
                "request_key": "reverse-source-prepayment",
                "document_date": "2026-04-06",
                "reason": "Reverse source",
            },
        )
    )
    assert _post(books, source_reversal).status_code == 409

    release_reversal = _created(
        manager.post(
            f"{base}/journals/{accepted['id']}/corrections",
            json={
                "version": accepted["version"],
                "digest": accepted["digest"],
                "request_key": "reverse-scheduled-release",
                "document_date": "2026-04-06",
                "reason": "Revise amount",
            },
        )
    )
    _ok(_post(books, release_reversal))
    assert _post(books, prepare("service-backdated", covered, "60")).status_code == 409
    effective = _ok(
        _post(
            books,
            prepare("service-revised", covered, "60", posting_day="2026-04-06"),
        )
    )
    assert effective["adjustment"]["recognized_irr"] == "60"
    trial = _ok(manager.get(f"{base}/ledger/trial-balance", params={"fiscal_year": 1405}))
    assert (
        next(row for row in trial["rows"] if row["account_code"] == "10602")["closing_debit_irr"]
        == "0"
    )


def test_provision_basis_is_preserved_in_the_posted_version(books: journal_api.Books) -> None:
    manager = books.manager
    account = _created(
        manager.post(
            f"{books.base}/chart-of-accounts/accounts",
            json={
                "code": "30255",
                "parent_id": books.chart["302"],
                "level": "subsidiary",
                "normal_balance": "credit",
                "title": "Product warranty provision",
            },
        )
    )
    root = f"{books.base}/period-adjustments"
    body = {
        "document_date": "2026-04-04",
        "lines": [
            {"account_id": books.chart["80207"], "side": "debit", "amount": "25", "unit": "rial"},
            {"account_id": account["id"], "side": "credit", "amount": "25", "unit": "rial"},
        ],
        "adjustment": {
            "kind": "provision",
            "source_reference": "warranty/1405-01",
            "basis": "Approved warranty exposure review dated 2026-04-04",
            "reason": "Estimated warranty obligations from fulfilled contracts",
            "covered_from": "2026-03-21",
            "covered_through": "2026-04-04",
        },
    }
    rejected = manager.post(
        root,
        json={
            **body,
            "adjustment": {**body["adjustment"], "basis": "  "},
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["field"] == "basis"
    review = _created(manager.post(root, json=body))
    posted = _ok(_post(books, review))
    assert posted["adjustment"] == review["adjustment"]
    assert posted["adjustment"]["kind"] == "provision"
    trial = _ok(manager.get(f"{books.base}/ledger/trial-balance", params={"fiscal_year": 1405}))
    assert (
        next(row for row in trial["rows"] if row["account_code"] == "30255")["credit_irr"] == "25"
    )
