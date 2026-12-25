"""Fixed close packages preserve statements, cases, source journals and approvals."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from uuid import UUID

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy.exc import IntegrityError

from didban.access import service as access_service
from didban.http.journal_routes import CreateJournalRequest, journal_out
from didban.ledger import journals as journal_service
from didban.persistence.database import transaction
from didban.persistence.period_close_package_models import PeriodClosePackageJournal
from didban.workbooks.workbook import MEDIA_TYPE
from tests import test_fiscal_carryforward_api as closes
from tests import test_journals_api as journals
from tests.access_helpers import change_access
from tests.test_periods_api import _close_months
from tests.test_trade_documents_api import _reject

books = journals.books
_ok = journals._ok
_created = journals._created
_post = journals._post


def _annual_lock(
    books: journals.Books, version: int, *, closed: bool = True, year: int = 1405
) -> dict:
    return _ok(
        books.manager.put(
            f"{books.base}/periods/{year}/lock",
            json={
                "version": version,
                "is_closed": closed,
                "reason": "Authorized year-end review",
            },
        )
    )


def _posted_journal(books: journals.Books, body: dict) -> dict:
    return _ok(_post(books, _created(journals._create_journal(books.manager, books.base, body))))


def _case(books: journals.Books, key: str) -> dict:
    return _created(
        books.manager.post(
            f"{books.base}/periods/1405/close-cases",
            json={
                "control": "tax",
                "owner_membership_id": books.manager_membership,
                "evidence_key": key,
                "description": "Review of supporting tax evidence",
            },
        )
    )


def _resolve(books: journals.Books, case: dict) -> None:
    _ok(
        books.manager.post(
            f"{books.base}/periods/close-cases/{case['id']}/review",
            json={
                "version": case["current"]["version"],
                "owner_membership_id": books.manager_membership,
                "status": "resolved",
                "note": "The original source evidence was reviewed",
            },
        )
    )


def _setup_closed_books(books: journals.Books) -> tuple[dict, dict, dict]:
    base, manager = books.base, books.manager
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1406}))
    _posted_journal(books, books.draft("migration opening", "100", opening=True))
    revenue = books.draft("counter sale", "600")
    revenue["lines"][0]["side"] = "debit"
    revenue["lines"][1].update(account_id=books.chart["60101"], side="credit")
    _posted_journal(books, revenue)

    # Seed evidence saved by the former workflow without restoring its API.
    body = CreateJournalRequest.model_validate(books.draft("unbilled expense", "100"))
    with transaction() as session:
        actor = access_service.authenticate(
            session, email="manager@example.com", passphrase=journals._PASSPHRASE,
        ).actor
    assert actor is not None
    with transaction() as session:
        access = access_service.load_access(session, actor, UUID(base.rsplit("/", 1)[1]))
        historical = journal_service.create_controlled_draft(
            session, access, request_key="system:historical-adjustment", draft=body.draft(),
            operation={
                "workflow": "period_adjustment",
                "kind": "period_adjustment",
                "source_reference": "adjustment-001",
                "basis": "Approved expense reconciliation",
                "reason": "Recognize reviewed expense",
                "covered_from": "2026-04-04",
                "covered_through": "2026-04-04",
                "source_journal_id": None,
                "source_version": None,
            },
        )
        draft = journal_out(historical).model_dump(mode="json")
    source = _ok(_post(books, draft))
    pending = _case(books, "open-item")
    _resolve(books, _case(books, "resolved-item"))
    closing = _ok(_post(books, closes._close_draft(books, "close-for-report")))
    _close_months(manager, f"{base}/periods", 1405)
    assert _annual_lock(books, 1)["version"] == 2
    return source, closing, pending


def _create_package(
    books: journals.Books, key: str, period_version: int, *, year: int = 1405
) -> dict:
    return _created(
        books.manager.post(
            f"{books.base}/periods/{year}/close-packages",
            json={
                "request_key": key,
                "period_version": period_version,
            },
        )
    )


def _approve_independently(books: journals.Books, path: str, package: dict) -> dict:
    manager, admin, base = books.manager, books.admin, books.base
    permissions = f"{base}/members/{books.manager_membership}/permissions"
    denial = _ok(
        change_access(
            admin, f"{permissions}/reports/approve", json={"version": 1, "effect": "deny"}
        )
    )
    assert manager.post(path, json={"digest": package["digest"]}).status_code == 403
    restored = _ok(
        change_access(
            admin,
            f"{permissions}/reports/approve",
            json={
                "version": denial["member"]["version"],
                "effect": "inherit",
            },
        )
    )
    posting = _ok(
        change_access(
            admin,
            f"{permissions}/journals/post",
            json={
                "version": restored["member"]["version"],
                "effect": "deny",
            },
        )
    )
    assert books.owner.post(path, json={"digest": package["digest"]}).status_code == 403
    result = _ok(manager.post(path, json={"digest": package["digest"]}))
    _ok(
        change_access(
            admin,
            f"{permissions}/journals/post",
            json={
                "version": posting["member"]["version"],
                "effect": "inherit",
            },
        )
    )
    return result


def test_packages_freeze_statement_basis_journal_versions_and_independent_approval(
    books: journals.Books,
) -> None:
    manager = books.manager
    root = f"{books.base}/periods/1405/close-packages"
    _reject(
        manager.post(root, json={"request_key": "open-year", "period_version": 1}),
        "period_version",
        status=409,
    )
    source, closing, pending = _setup_closed_books(books)

    with ThreadPoolExecutor(max_workers=2) as pool:
        submissions = [pool.submit(_create_package, books, "approve-close", 2) for _ in range(2)]
        package, replay = [task.result() for task in submissions]
    assert package == replay
    assert package["version"] == 1
    assert package["approval"] is None
    assert _ok(manager.get(root))[0]["digest"] == package["digest"]
    snapshot = package["snapshot"]
    statements = snapshot["statements"]
    assert statements["profit_and_loss"]["profit_or_loss_irr"] == "500"
    position = statements["financial_position"]
    assert position["opening"]["total_assets_irr"] == "1000"
    assert (
        position["closing"]["total_assets_irr"] == position["closing"]["total_equity_irr"] == "1500"
    )
    assert position["closing"]["unclosed_result_irr"] == "0"
    assert statements["cash_and_bank_rollforward"]["change_irr"] == "500"
    assert snapshot["close_evidence"]["closing"]["journal_id"] == closing["id"]
    assert snapshot["close_evidence"]["opening"]["posted_at"] is None
    assert len(snapshot["closing_locks"]["months"]) == 12
    assert {row["status"] for row in snapshot["discrepancies"]} == {"open", "resolved"}

    path = f"{root}/1"
    [evidence] = _ok(
        manager.get(
            f"{path}/journals",
            params={
                "category": "adjustment",
                "account_id": books.chart["80207"],
            },
        )
    )
    assert evidence["journal_id"] == source["id"]
    assert evidence["digest"] == source["digest"]
    detail = _ok(manager.get(f"{path}/journals/{source['id']}"))
    assert detail["adjustment"]["source_reference"] == "adjustment-001"
    assert {line["amount_irr"] for line in detail["lines"]} == {"100"}
    assert (
        manager.get(
            f"{path}/journals/{snapshot['close_evidence']['opening']['journal_id']}"
        ).status_code
        == 404
    )

    _reject(manager.post(f"{path}/approve", json={"digest": "0" * 64}), "digest", status=409)
    approved = _approve_independently(books, f"{path}/approve", package)
    assert approved["approval"]["approved_digest"] == package["digest"]
    assert approved["approval"]["permission_source"] == "access_profile"
    assert approved["snapshot"] == snapshot
    _resolve(books, pending)
    assert _ok(manager.get(path)) == approved
    assert manager.get(f"{books.other}/periods/1405/close-packages/1").status_code == 404


def test_commercial_books_accounting_workbook_uses_the_approved_manifest(
    books: journals.Books,
) -> None:
    manager = books.manager
    _, closing, _ = _setup_closed_books(books)
    package = _create_package(books, "commercial-book-basis", 2)
    path = f"{books.base}/periods/1405/close-packages/1"
    workbook_path = f"{path}/commercial-books/accounting-workbook"
    assert manager.get(workbook_path).status_code == 409
    assert books.owner.get(workbook_path).status_code == 403
    _ok(manager.post(f"{path}/approve", json={"digest": package["digest"]}))

    def workbook_values() -> tuple[list[tuple], dict]:
        response = manager.get(workbook_path)
        assert response.status_code == 200
        assert response.headers["cache-control"].endswith("no-store")
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            return list(workbook.worksheets[0].values)[1:], dict(workbook.worksheets[1].values)
        finally:
            workbook.close()

    lines, basis = workbook_values()
    debits = sum(Decimal(line[6]) for line in lines)
    credits = sum(Decimal(line[7]) for line in lines)
    assert debits == credits == 2300
    closing_lines = [row for row in lines if row[9] == closing["id"]]
    assert closing_lines and {row[11] for row in closing_lines} == {closing["digest"]}
    assert basis["اثر انگشت بسته"] == package["digest"]
    _annual_lock(books, 2, closed=False)
    assert workbook_values() == (lines, basis)


def test_filing_workbook_fills_the_supplied_nine_column_template_from_approved_journals(
    books: journals.Books,
) -> None:
    _setup_closed_books(books)
    package = _create_package(books, "filing-workbook", 2)
    root = f"{books.base}/periods/1405/close-packages/1"
    path = f"{root}/commercial-books/filing-workbook"
    headings = (
        "ردیف",
        "تاریخ",
        "کد حساب کل",
        "عنوان حساب کل",
        "کد حساب معین",
        "عنوان حساب معین",
        "شرح",
        "مبلغ بدهکار (ریال)",
        "مبلغ بستانکار (ریال)",
    )
    template = Workbook()
    template.active.title = "قالب"
    template.active.append(headings)
    stream = BytesIO()
    template.save(stream)
    params = {"content": stream.getvalue(), "headers": {"Content-Type": MEDIA_TYPE}}
    assert books.manager.post(path, **params).status_code == 409
    _ok(books.manager.post(f"{root}/approve", json={"digest": package["digest"]}))
    response = books.manager.post(path, **params)
    assert response.status_code == 200 and response.headers["content-type"] == MEDIA_TYPE
    formatted = load_workbook(BytesIO(response.content), read_only=True)
    try:
        assert formatted.sheetnames == ["قالب"]
        first, *rows = list(formatted.active.values)
        assert first == headings
        assert sum(row[7] for row in rows) == sum(row[8] for row in rows) == 2300
        assert all(row[2] == row[4][:3] for row in rows)
        assert rows[0][1] == "1405/01/01"
        assert rows[0][0:2] == rows[1][0:2]
    finally:
        formatted.close()
    invalid = books.manager.post(path, params={"start_date": "2025-01-01"}, **params)
    assert invalid.status_code == 422
    assert books.owner.post(path, **params).status_code == 403
    template.active.append(("old data",))
    revised = BytesIO()
    template.save(revised)
    assert (
        books.manager.post(
            path,
            content=revised.getvalue(),
            headers={"Content-Type": MEDIA_TYPE},
        ).status_code
        == 422
    )


def test_fiscal_reopen_and_reclose_preserve_old_packages_and_comparative_reference(
    books: journals.Books,
) -> None:
    manager, base = books.manager, books.base
    _, closing, _ = _setup_closed_books(books)
    root = f"{base}/periods/1405/close-packages"
    original = _create_package(books, "original-close", 2)
    approved = _ok(manager.post(f"{root}/1/approve", json={"digest": original["digest"]}))
    stale = _create_package(books, "old-unapproved-copy", 2)

    _annual_lock(books, 2, closed=False)
    for month in (1, 12):
        _ok(
            manager.put(
                f"{base}/periods/1405/months/{month}/lock",
                json={
                    "version": 2,
                    "is_closed": False,
                    "reason": "Authorized year-end correction",
                },
            )
        )
    _reject(
        manager.post(f"{root}/2/approve", json={"digest": stale["digest"]}), "version", status=409
    )
    assert _ok(manager.post(f"{root}/1/approve", json={"digest": original["digest"]})) == approved
    _ok(_post(books, closes._reverse(books, closing, "reverse prior close")))
    additional = _posted_journal(books, books.draft("late reviewed expense", "200"))
    company_id = UUID(books.base.rsplit("/", 1)[-1])
    with (
        pytest.raises(IntegrityError, match="only capture posted journals"),
        transaction(company_id) as session,
    ):
        session.add(
            PeriodClosePackageJournal(
                company_id=company_id,
                fiscal_year=1405,
                package_version=1,
                journal_id=UUID(additional["id"]),
                journal_version=additional["version"],
                category="activity",
            )
        )
        session.flush()
    corrected = _ok(_post(books, closes._close_draft(books, "corrected close")))
    for month in (1, 12):
        _ok(
            manager.put(
                f"{base}/periods/1405/months/{month}/lock",
                json={
                    "version": 3,
                    "is_closed": True,
                    "reason": "Reconciled after correction",
                },
            )
        )
    _annual_lock(books, 3)
    latest = _create_package(books, "reclosed", 4)
    assert (latest["version"], latest["period_version"]) == (3, 4)
    assert latest["snapshot"]["statements"]["profit_and_loss"]["profit_or_loss_irr"] == "300"
    assert latest["snapshot"]["close_evidence"]["closing"]["journal_id"] == corrected["id"]
    assert _ok(manager.get(f"{root}/1")) == approved
    assert manager.get(f"{root}/1/journals/{additional['id']}").status_code == 404
    assert (
        _ok(manager.get(f"{root}/3/journals/{additional['id']}"))["digest"] == additional["digest"]
    )
    _ok(manager.post(f"{root}/3/approve", json={"digest": latest["digest"]}))

    opening_id = latest["snapshot"]["close_evidence"]["opening"]["journal_id"]
    _ok(_post(books, _ok(manager.get(f"{base}/journals/{opening_id}"))))
    _close_months(manager, f"{base}/periods", 1406)
    _annual_lock(books, 1, year=1406)
    next_year = _create_package(books, "next-fiscal-year", 2, year=1406)
    comparative = next_year["snapshot"]["comparative"]
    assert (comparative["fiscal_year"], comparative["version"], comparative["digest"]) == (
        1405,
        3,
        latest["digest"],
    )
    assert comparative["profit_or_loss_irr"] == "300"
    assert (
        next_year["snapshot"]["statements"]["financial_position"]["opening"]["total_assets_irr"]
        == "1300"
    )
