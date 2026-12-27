"""Accounting and permission regression cases through the journal HTTP workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient

from didban.http.app import create_app
from tests.access_helpers import change_access
from tests.journal_helpers import post_zero_opening

_PASSPHRASE = "a local passphrase for posting tests"
_PERIOD = 1405
_OPENING_DATE = "2026-03-21"
_DOCUMENT_DATE = "2026-04-04"
_CORRECTION_DATE = "2026-04-08"


def _client() -> TestClient:
    return TestClient(create_app(), headers={"X-Didban-Request": "1"})


def _created(response) -> dict:
    assert response.status_code == 201, response.text
    return response.json()


def _ok(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def _create_journal(client: TestClient, base: str, body: dict):
    if body["kind"] == "opening":
        return client.post(
            f"{base}/journals/opening-balances/{_PERIOD}",
            json={key: value for key, value in body.items() if key != "kind"},
        )
    return client.post(f"{base}/journals", json=body)


@dataclass
class Books:
    admin: TestClient
    manager: TestClient
    owner: TestClient
    base: str
    other: str
    manager_membership: str
    cash_box_id: str
    chart: dict[str, str]

    def draft(
        self,
        key: str,
        amount: str,
        *,
        opening: bool = False,
        branch_id: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        cash_side = "debit" if opening else "credit"
        unit = "toman" if opening else "rial"
        return {
            "request_key": key,
            "kind": "opening" if opening else "manual",
            "document_date": _OPENING_DATE if opening else _DOCUMENT_DATE,
            "branch_id": branch_id,
            "description": key,
            "lines": [
                {
                    "account_id": self.chart["10101"],
                    "side": cash_side,
                    "amount": amount,
                    "unit": unit,
                    "detail1_id": self.cash_box_id,
                },
                {
                    "account_id": self.chart["50402" if opening else "80207"],
                    "side": "credit" if opening else "debit",
                    "amount": amount,
                    "unit": unit,
                    "project_id": project_id,
                },
            ],
        }


@pytest.fixture
def books() -> Books:
    admin = _client()
    _created(
        admin.post(
            "/api/setup",
            json={
                "organization_name": "Accounting",
                "email": "admin@example.com",
                "display_name": "Admin",
                "passphrase": _PASSPHRASE,
            },
        )
    )
    company = _created(
        admin.post("/api/companies", json={"name": "First", "profile": "commercial"})
    )
    other = _created(admin.post("/api/companies", json={"name": "Other", "profile": "commercial"}))
    base = f"/api/companies/{company['company_id']}"
    other_base = f"/api/companies/{other['company_id']}"
    clients = []
    manager_membership = ""
    for role, name in (("finance_manager", "manager"), ("owner", "owner")):
        email = f"{name}@example.com"
        _created(
            admin.post(
                "/api/users",
                json={"email": email, "display_name": name, "passphrase": _PASSPHRASE},
            )
        )
        membership = _created(
            admin.post(f"{base}/members", json={"email": email, "profile_ids": [role]})
        )
        if role == "finance_manager":
            manager_membership = membership["member"]["membership_id"]
        client = _client()
        _ok(client.post("/api/auth/login", json={"email": email, "passphrase": _PASSPHRASE}))
        clients.append(client)
    manager, owner = clients

    _created(manager.post(f"{base}/periods", json={"fiscal_year": _PERIOD}))
    _created(manager.post(f"{base}/chart-of-accounts", json={"template_code": "commercial"}))
    chart = {
        row["code"]: row["id"] for row in _ok(manager.get(f"{base}/chart-of-accounts/accounts"))
    }
    cash = _created(
        manager.post(
            f"{base}/master-data/cash_box",
            json={"code": "001", "name": "Opening cash box", "currency_code": "IRR"},
        )
    )
    return Books(admin, manager, owner, base, other_base, manager_membership, cash["id"], chart)


def _post(books: Books, draft: dict, client: TestClient | None = None):
    return (client or books.manager).post(
        f"{books.base}/journals/{draft['id']}/post",
        json={"version": draft["version"], "digest": draft["digest"]},
    )


def test_extended_chart_codes_and_optional_detail(books: Books) -> None:
    path = f"{books.base}/chart-of-accounts/accounts"
    group = _created(books.manager.post(path, json={
        "level": "group", "code": "12", "title": "Assets",
    }))
    general = _created(books.manager.post(path, json={
        "level": "general", "code": "1201", "title": "Cash", "parent_id": group["id"],
    }))
    body = {
        "level": "subsidiary", "code": "120101", "title": "Cash balance",
        "parent_id": general["id"], "normal_balance": "debit",
        "detail1": {"type": "any", "required": False},
    }
    for code in ("12011", "120100", "1201010", "120201"):
        assert books.manager.post(path, json={**body, "code": code}).status_code == 422
    account = _created(books.manager.post(path, json=body))
    assert account["detail1"] == body["detail1"]
    draft = books.draft("extended chart", "50")
    draft["lines"][0]["account_id"] = account["id"]
    saved = _created(books.manager.post(f"{books.base}/journals", json=draft))
    assert saved["lines"][0]["account_code"] == "120101"
    assert saved["lines"][0]["detail1_label"] == "001 Opening cash box"
    draft["request_key"] = "without detail"
    draft["lines"][0]["detail1_id"] = None
    _created(books.manager.post(f"{books.base}/journals", json=draft))
    draft["request_key"] = "invalid detail"
    draft["lines"][0]["detail1_id"] = account["id"]
    assert books.manager.post(f"{books.base}/journals", json=draft).status_code == 422

    combined = _created(books.manager.post(path, json={
        **body, "code": "120102", "detail1": {"type": "cash_box", "required": True},
        "detail2": {"type": "counterparty", "required": True},
    }))
    party = _created(books.manager.post(f"{books.base}/master-data/counterparty", json={
        "code": "A12", "name": "مشتری",
    }))
    draft = books.draft("two details", "50")
    for line in draft["lines"]:
        line.update(account_id=combined["id"], detail1_id=books.cash_box_id, detail2_id=party["id"])
    saved = _created(books.manager.post(f"{books.base}/journals", json=draft))
    summaries = _ok(books.manager.get(
        f"{books.base}/journals/summaries",
        params={"detail": "A\u06f1۲ مشتري", "detail_exact": True},
    ))
    assert [row["id"] for row in summaries] == [saved["id"]]
    assert summaries[0]["detail_labels"] == ["001 Opening cash box", "A12 مشتری"]
    assert summaries[0]["total_debit_irr"] == "50"


@pytest.mark.parametrize("per_line", [False, True])
def test_manual_draft_requires_description_only_at_posting(books: Books, per_line: bool) -> None:
    post_zero_opening(books)
    body = books.draft("expense", "50")
    body["description"] = "  "
    body["lines"][0]["description"] = "Payment per receipt 12"
    path = f"{books.base}/journals"
    draft = _created(books.manager.post(path, json=body))
    denied = _post(books, draft)
    assert denied.status_code == 422
    assert denied.json()["error"]["field"] == "description"
    assert _ok(books.manager.get(f"{path}/{draft['id']}")) == draft

    if per_line:
        body["lines"][1]["description"] = "Supplies per invoice 34"
    else:
        body["description"] = "Supplies per invoice 34"
    body.pop("request_key")
    body.pop("kind")
    updated = _ok(books.manager.put(f"{path}/{draft['id']}", json={
        **body, "version": draft["version"],
    }))
    assert _ok(_post(books, updated))["number"] == "JV-1405-000002"


def test_ordinary_posting_requires_effective_opening_and_preserves_sequence(books: Books) -> None:
    draft = _created(books.manager.post(
        f"{books.base}/journals", json=books.draft("before opening", "50"),
    ))
    denied = _post(books, draft)
    assert denied.status_code == 409
    assert denied.json()["error"]["message"] == (
        "post the fiscal year opening before other journals"
    )
    assert _ok(books.manager.get(f"{books.base}/journals/{draft['id']}")) == draft
    post_zero_opening(books)
    assert _ok(_post(books, draft))["number"] == "JV-1405-000002"


def test_summary_matches_visible_current_journals(books: Books) -> None:
    manager, base = books.manager, books.base
    opening = _created(_create_journal(manager, base, books.draft("opening", "100", opening=True)))
    _ok(_post(books, opening))
    _created(_create_journal(manager, base, books.draft("draft", "100000000000000001")))
    for params in ({}, {"status": "posted"}, {"search": "draft"}, {"limit": 1, "offset": 1}):
        rows = _ok(manager.get(f"{base}/journals", params=params))
        summaries = _ok(manager.get(f"{base}/journals/summaries", params=params))
        fields = (
            "id", "provisional_number", "number", "status", "kind", "document_date",
            "display_unit", "total_debit_irr", "version", "digest",
        )
        assert summaries == [
            {
                **{key: row[key] for key in fields},
                "detail_labels": ["001 Opening cash box"],
                "can_post": row["status"] == "draft",
                "asset_posting": None,
            }
            for row in rows
        ]
    assert manager.get(f"{books.other}/journals/summaries").status_code == 404
    owner_drafts = _ok(books.owner.get(f"{base}/journals/summaries", params={"status": "draft"}))
    assert owner_drafts and not any(row["can_post"] for row in owner_drafts)
    workspace = _ok(manager.get(f"{base}/periods/workspace"))
    assert workspace["access"] == _ok(manager.get(f"{base}/access"))
    assert workspace["periods"] == _ok(manager.get(f"{base}/periods"))


def test_foreign_manual_journal_requires_confirmation_and_preserves_rate_on_reversal(
    books: Books,
) -> None:
    post_zero_opening(books)
    base, manager = books.base, books.manager
    _ok(
        manager.put(
            f"{base}/master-data/currencies/USD",
            json={
                "name": "USD",
                "default_rate_source": "approved-source",
                "version": 0,
            },
        )
    )
    currency = f"{base}/fx-rates/USD"
    prior = "2026-04-02"
    _created(
        manager.post(
            currency,
            json={
                "effective_date": prior,
                "rate_irr": "500",
                "source": "approved-source",
                "source_evidence": "Reviewed source sheet",
            },
        )
    )
    cash = _created(
        manager.post(
            f"{base}/master-data/cash_box",
            json={
                "code": "USD",
                "name": "USD cash",
                "currency_code": "USD",
            },
        )
    )
    request = books.draft("Foreign petty cash expense", "500")
    request.update(
        currency_code="USD",
        rate_effective_date=prior,
        rate_version=1,
        rate_irr="500",
        rate_source="approved-source",
    )
    request["lines"][0]["detail1_id"] = cash["id"]
    for line in request["lines"]:
        line["amount_currency"] = "1"
    journals = f"{base}/journals"
    draft = _created(manager.post(journals, json=request))
    assert _post(books, draft).status_code == 422
    _ok(
        manager.post(
            f"{currency}/confirm",
            json={
                "target_date": _DOCUMENT_DATE,
                "rate_effective_date": prior,
                "rate_version": 1,
                "source": "approved-source",
                "evidence": "Verified source",
                "reason": "No daily rate",
            },
        )
    )
    posted = _ok(_post(books, draft))
    assert posted["rate_confirmation_id"] and posted["rate_confirmed_by"]
    assert posted["currency_code"] == "USD"
    version = {"version": posted["version"], "digest": posted["digest"]}
    reversal = _created(
        manager.post(
            f"{journals}/{posted['id']}/corrections",
            json={
                **version,
                "request_key": "Reverse expense",
                "document_date": _CORRECTION_DATE,
                "reason": "Duplicate expense evidence",
            },
        )
    )
    opposite = {"credit": "debit", "debit": "credit"}
    assert [
        (row["currency_code"], row["amount_currency"], row["side"]) for row in reversal["lines"]
    ] == [("USD", "1", opposite[row["side"]]) for row in posted["lines"]]
    corrected = _ok(_post(books, reversal))
    assert corrected["rate_confirmation_id"] == posted["rate_confirmation_id"]
    assert corrected["rate_effective_date"] == prior


def test_opening_post_correction_and_reports_reconcile_exact_amounts(books: Books) -> None:
    base, manager = books.base, books.manager
    opening = _created(
        _create_journal(
            manager,
            base,
            books.draft("imported opening", "123456789012345678901234.5", opening=True),
        )
    )
    assert opening["total_debit_irr"] == "1234567890123456789012345"
    assert opening["lines"][0]["amount"] == "123456789012345678901234.5"
    assert opening["lines"][0]["detail1_label"] == "001 Opening cash box"
    assert opening["number"] is None
    assert (
        _ok(manager.get(f"{base}/ledger/trial-balance", params={"fiscal_year": _PERIOD}))["rows"]
        == []
    )
    assert _post(books, opening, books.owner).status_code == 403
    assert _ok(_post(books, opening))["number"] == "JV-1405-000001"

    project = _created(
        manager.post(
            f"{base}/master-data/project",
            json={"code": "1", "name": "Shop opening"},
        )
    )
    request = books.draft("supplies receipt", "450", project_id=project["id"])
    manual = _created(manager.post(f"{base}/journals", json=request))
    assert _created(manager.post(f"{base}/journals", json=request))["id"] == manual["id"]
    assert (
        manager.post(f"{base}/journals", json={**request, "description": "changed"}).status_code
        == 409
    )
    updated = _ok(
        manager.put(
            f"{base}/journals/{manual['id']}",
            json={
                "version": manual["version"],
                "document_date": _DOCUMENT_DATE,
                "description": "Office supplies",
                "lines": request["lines"],
            },
        )
    )
    assert updated["version"] == 2
    assert _post(books, manual).status_code == 409
    old = _ok(manager.get(f"{base}/journals/{manual['id']}/versions/1"))
    assert old["digest"] == manual["digest"]

    # D30: the document date falls in the first month of 1405; its lock blocks posting.
    close_url = f"{base}/periods/{_PERIOD}/months/1/lock"
    _ok(manager.put(close_url, json={"version": 1, "is_closed": True, "reason": "reconciled"}))
    assert _post(books, updated).status_code == 409
    _ok(
        manager.put(
            close_url, json={"version": 2, "is_closed": False, "reason": "approve adjustment"}
        )
    )

    permission = f"{base}/members/{books.manager_membership}/permissions/journals/post"
    denied = _ok(change_access(books.admin, permission, json={"version": 1, "effect": "deny"}))
    assert _post(books, updated).status_code == 403
    _ok(
        change_access(
            books.admin,
            permission,
            json={"version": denied["member"]["version"], "effect": "inherit"},
        )
    )
    posted = _ok(_post(books, updated))
    assert posted["number"] == "JV-1405-000002"
    assert (posted["posted_period_version"], posted["posted_month_version"]) == (1, 3)
    assert _ok(_post(books, updated))["id"] == posted["id"]
    assert manager.get(f"{books.other}/journals/{posted['id']}").status_code == 404

    correction_body = {
        "request_key": "approved expense correction",
        "version": posted["version"],
        "digest": posted["digest"],
        "document_date": _CORRECTION_DATE,
        "reason": "Corrected receipt",
        "replacement": {
            "description": "Verified office supplies",
            "lines": books.draft("unused", "325", project_id=project["id"])["lines"],
        },
    }
    draft = _created(
        manager.post(f"{base}/journals/{posted['id']}/corrections", json=correction_body)
    )
    assert draft["reverses_id"] == posted["id"]
    assert draft["replacement"]["total_debit_irr"] == "325"
    assert draft["lines"][0]["side"] == "debit"
    assert draft["lines"][0]["amount"] == "450"
    reversal = _ok(_post(books, draft))
    assert reversal["number"] == "JV-1405-000003"
    assert _ok(_post(books, draft))["replacement_id"] == reversal["replacement_id"]
    replacement = _ok(manager.get(f"{base}/journals/{reversal['replacement_id']}"))
    assert replacement["replaces_id"] == posted["id"]
    assert replacement["number"] == "JV-1405-000004"
    retained = _ok(manager.get(f"{base}/journals/{posted['id']}"))
    assert retained["digest"] == posted["digest"]
    assert retained["lines"] == posted["lines"]
    assert retained["reversal_id"] == reversal["id"]
    assert retained["replacement_id"] == replacement["id"]

    _verify_reports(books, project["id"], posted["id"], reversal["id"], replacement["id"])


def _verify_reports(
    books: Books,
    project_id: str,
    posted_id: str,
    reversal_id: str,
    replacement_id: str,
) -> None:
    base, manager = books.base, books.manager
    result = _ok(manager.get(f"{base}/ledger/trial-balance", params={"fiscal_year": _PERIOD}))
    cash = next(row for row in result["rows"] if row["account_code"] == "10101")
    assert cash["opening_debit_irr"] == "1234567890123456789012345"
    assert cash["debit_irr"] == "450"
    assert cash["credit_irr"] == "775"
    assert cash["closing_debit_irr"] == "1234567890123456789012020"
    ledger = _ok(
        manager.get(
            f"{base}/ledger/activity",
            params={
                "account_id": books.chart["101"],
                "start_date": "2026-04-01",
                "end_date": "2027-04-01",
            },
        )
    )
    assert ledger["fiscal_year"] is None
    assert ledger["coverage_reasons"] == ["missing_period"]
    assert [row["journal_id"] for row in ledger["rows"]] == [
        posted_id,
        reversal_id,
        replacement_id,
    ]
    assert all(row["account_code"] == "10101" for row in ledger["rows"])
    dimensions = _ok(
        manager.get(
            f"{base}/ledger/dimension-balances",
            params={
                "dimension": "project",
                "start_date": _CORRECTION_DATE,
                "end_date": _CORRECTION_DATE,
            },
        )
    )
    assert dimensions["rows"] == [
        {
            "dimension_id": project_id,
            "dimension_label": "Shop opening",
            "debit_irr": "325",
            "credit_irr": "450",
        },
        {
            "dimension_id": None,
            "dimension_label": None,
            "debit_irr": "450",
            "credit_irr": "325",
        },
    ]


def test_parallel_approval_and_competing_correction_apply_once(books: Books) -> None:
    post_zero_opening(books)
    base, manager = books.base, books.manager
    draft = _created(manager.post(f"{base}/journals", json=books.draft("one posting", "100")))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda value: _post(books, value), [draft, draft]))
    posted, replay = [_ok(result) for result in results]
    assert posted["number"] == replay["number"] == "JV-1405-000002"

    first, second = [
        _created(
            manager.post(
                f"{base}/journals/{posted['id']}/corrections",
                json={
                    "request_key": key,
                    "version": posted["version"],
                    "digest": posted["digest"],
                    "document_date": _CORRECTION_DATE,
                    "reason": key,
                },
            )
        )
        for key in ("first reversal", "second reversal")
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda value: _post(books, value), [first, second]))
    assert sorted(result.status_code for result in results) == [200, 409]
    successful = next(result.json() for result in results if result.status_code == 200)
    assert successful["number"] == "JV-1405-000003"
    entries = _ok(manager.get(f"{base}/ledger/activity", params={"fiscal_year": _PERIOD}))["rows"]
    assert len(entries) == 4
    assert {row["journal_id"] for row in entries} == {posted["id"], successful["id"]}


def test_branch_and_confidential_posted_values_are_scoped(books: Books) -> None:
    post_zero_opening(books)
    base, manager = books.base, books.manager
    branch = _created(manager.post(f"{base}/branches", json={"code": "001", "name": "Main"}))
    other = _created(manager.post(f"{base}/branches", json={"code": "002", "name": "Other"}))
    _created(
        books.admin.post(
            "/api/users",
            json={
                "email": "selected@example.com",
                "display_name": "Selected",
                "passphrase": _PASSPHRASE,
            },
        )
    )
    _created(
        books.admin.post(
            f"{base}/members",
            json={
                "email": "selected@example.com",
                "profile_ids": ["viewer"],
                "branch_scope": "selected",
                "branch_ids": [branch["id"]],
            },
        )
    )
    scoped = _client()
    _ok(
        scoped.post(
            "/api/auth/login", json={"email": "selected@example.com", "passphrase": _PASSPHRASE}
        )
    )

    first = _created(
        manager.post(f"{base}/journals", json=books.draft("visible", "100", branch_id=branch["id"]))
    )
    second = _created(
        manager.post(f"{base}/journals", json=books.draft("other", "250", branch_id=other["id"]))
    )
    employee = _created(
        manager.post(
            f"{base}/master-data/employee", json={"code": "001", "name": "Private employee"}
        )
    )
    confidential_body = books.draft("private", "400", branch_id=branch["id"])
    confidential_body["lines"][0].update(
        {"account_id": books.chart["10102"], "detail1_id": employee["id"]}
    )
    private = _created(manager.post(f"{base}/journals", json=confidential_body))
    for draft in (first, second, private):
        _ok(_post(books, draft))

    assert [record["id"] for record in _ok(scoped.get(f"{base}/journals"))] == [first["id"]]
    assert scoped.get(f"{base}/journals/{second['id']}").status_code == 404
    assert scoped.get(f"{base}/journals/{private['id']}").status_code == 404
    assert books.owner.get(f"{base}/journals/{private['id']}").status_code == 404
    limited = _ok(scoped.get(f"{base}/ledger/activity", params={"fiscal_year": _PERIOD}))
    assert limited["coverage_limited"] is True
    assert {row["journal_id"] for row in limited["rows"]} == {first["id"]}
    assert (
        scoped.get(
            f"{base}/ledger/activity",
            params={
                "fiscal_year": _PERIOD,
                "branch_id": other["id"],
            },
        ).status_code
        == 403
    )


def test_copy_posted_journal_as_template_keeps_provenance(books: Books) -> None:
    post_zero_opening(books)
    base, manager = books.base, books.manager
    source = _created(manager.post(f"{base}/journals", json=books.draft("expense source", "10")))
    url = f"{base}/journals/{source['id']}/copy-as-template"
    body = {"request_key": "new supplier expense", "document_date": _CORRECTION_DATE}
    assert manager.post(url, json=body).status_code == 409
    _ok(_post(books, source))
    copied = _created(manager.post(url, json=body))
    assert copied["kind"] == "template"
    assert copied["template_origin_id"] == source["id"]
    assert copied["lines"] == source["lines"]
    assert copied["number"] is None
    assert _created(manager.post(url, json=body))["id"] == copied["id"]
    posted = _ok(_post(books, copied))
    assert posted["template_origin_id"] == source["id"]
    report = _ok(
        manager.get(
            f"{base}/ledger/activity",
            params={
                "start_date": _CORRECTION_DATE,
                "end_date": _CORRECTION_DATE,
            },
        )
    )
    assert {row["template_origin_id"] for row in report["rows"]} == {source["id"]}


def test_journal_exports_keep_filters_and_recheck_permissions(books: Books) -> None:
    from io import BytesIO

    from openpyxl import load_workbook

    post_zero_opening(books)
    base, manager = books.base, books.manager
    draft = _created(manager.post(f"{base}/journals", json=books.draft("waiting", "7")))
    posted = _created(manager.post(f"{base}/journals", json=books.draft("approved", "18")))
    _ok(_post(books, posted))
    export_path = f"{base}/exports/journals"
    filters = {"fiscal_year": _PERIOD, "status": "posted"}
    workbook = manager.get(export_path, params=filters)
    assert workbook.status_code == 200, workbook.text
    rows = list(load_workbook(BytesIO(workbook.content), read_only=True).worksheets[0].values)
    assert len(rows) == 2
    assert rows[1][0] == "JV-1405-000002"
    assert rows[1][5] == rows[1][6] == "18"
    assert rows[1][11] == posted["digest"]
    assert rows[1][12] == posted["id"] != draft["id"]
    assert rows[0][-1] == "تفصیلی"
    assert rows[1][-1] == "001 Opening cash box"
    for detail, expected in (("cash", [posted["id"]]), ("%", []), ("unknown", [])):
        params = {**filters, "detail": detail}
        summaries = _ok(manager.get(f"{base}/journals/summaries", params=params))
        assert [row["id"] for row in summaries] == expected
        result = manager.get(export_path, params=params)
        exported = load_workbook(BytesIO(result.content), read_only=True).worksheets[0].values
        assert [row[12] for row in list(exported)[1:]] == expected
    assert _ok(manager.get(
        f"{base}/journals/summaries", params={"detail": "cash", "detail_exact": True}
    )) == []

    pdf = manager.get(export_path, params={**filters, "format": "pdf"})
    assert pdf.status_code == 200, pdf.text[:150]
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["cache-control"] == "private, no-store"
    assert pdf.content.startswith(b"%PDF-")

    # Search applies to all authorized records, before pagination and export.
    number = "JV-1405-000002"
    localized_numbers = [
        number.translate(str.maketrans("0123456789", "".join(chr(base + i) for i in range(10))))
        for base in (0x06F0, 0x0660)
    ]
    for term in ("approved", number, *localized_numbers):
        search_filters = {**filters, "search": term}
        listed = _ok(manager.get(f"{base}/journals", params=search_filters))
        assert [row["id"] for row in listed] == [posted["id"]]
        result = manager.get(export_path, params=search_filters)
        assert result.status_code == 200
        filtered_rows = load_workbook(BytesIO(result.content), read_only=True).worksheets[0].values
        assert list(filtered_rows) == rows[:2]
    assert [
        row["id"]
        for row in _ok(
            manager.get(f"{base}/journals", params={"search": draft["provisional_number"]})
        )
    ] == [draft["id"]]
    assert _ok(manager.get(f"{base}/journals", params={"search": "%"})) == []
    assert manager.get(f"{books.other}/journals", params={"search": "approved"}).status_code == 404

    permission = f"{base}/members/{books.manager_membership}/permissions/journals/export"
    _ok(change_access(books.admin, permission, json={"version": 1, "effect": "deny"}))
    assert manager.get(export_path, params=filters).status_code == 403
    assert manager.get(export_path, params={**filters, "format": "pdf"}).status_code == 403
    assert (
        manager.get(f"{books.other}/exports/journals", params={"format": "pdf"}).status_code == 404
    )


def test_ledger_amounts_are_whole_rials_and_closed_periods_accept_drafts(books: Books) -> None:
    """D29 whole-rial amounts and D30 drafts in a closed period."""
    base, manager = books.base, books.manager
    for amount, unit in (("450.5", "rial"), ("45.05", "toman")):
        request = books.draft(f"fractional {unit}", amount)
        request["lines"] = [{**line, "unit": unit} for line in request["lines"]]
        rejected = manager.post(f"{base}/journals", json=request)
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["error"]["field"] == "lines.0.amount"
    tenth = books.draft("toman tenth", "45.5")
    tenth["lines"] = [{**line, "unit": "toman"} for line in tenth["lines"]]
    assert _created(manager.post(f"{base}/journals", json=tenth))["total_debit_irr"] == "455"

    # D30: drafts stay allowed in a closed month and year; the lock is checked at posting.
    months_url = f"{base}/periods/{_PERIOD}/months"
    month_lock = {"version": 1, "is_closed": True, "reason": "month end"}
    _ok(manager.put(f"{months_url}/1/lock", json=month_lock))
    prepared = _created(manager.post(f"{base}/journals", json=books.draft("after close", "7")))
    assert prepared["status"] == "draft"
    denied = _post(books, prepared)
    assert denied.status_code == 409
    assert denied.json()["error"]["message"] == "fiscal month is closed"

    for number in range(2, 13):
        _ok(manager.put(f"{months_url}/{number}/lock", json=month_lock))
    close_url = f"{base}/periods/{_PERIOD}/lock"
    _ok(manager.put(close_url, json={"version": 1, "is_closed": True, "reason": "year end"}))
    denied = _post(books, prepared)
    assert denied.status_code == 409
    assert denied.json()["error"]["message"] == "fiscal period is closed"


def test_company_can_require_separate_preparer_and_poster(books: Books) -> None:
    """D27: off by default; when enabled the preparer cannot approve and post."""
    post_zero_opening(books)
    base, manager = books.base, books.manager
    first = _created(manager.post(f"{base}/journals", json=books.draft("own default", "5")))
    assert _post(books, first).status_code == 200

    settings_path = f"{base}/company-settings"
    settings = _ok(manager.get(settings_path))
    assert settings["separate_posting_approval"] is False
    enabled = _ok(manager.put(settings_path, json={**settings, "separate_posting_approval": True}))
    assert enabled["separate_posting_approval"] is True
    snapshot = _ok(manager.get(f"{settings_path}/versions/{enabled['version']}"))
    assert snapshot["snapshot"]["separate_posting_approval"] is True

    draft = _created(manager.post(f"{base}/journals", json=books.draft("separated", "9")))
    denied = _post(books, draft)
    assert denied.status_code == 403
    assert denied.json()["error"]["message"] == (
        "the preparer of a journal cannot approve and post it"
    )

    _created(
        books.admin.post(
            "/api/users",
            json={
                "email": "approver@example.com",
                "display_name": "approver",
                "passphrase": _PASSPHRASE,
            },
        )
    )
    _created(
        books.admin.post(
            f"{base}/members",
            json={"email": "approver@example.com", "profile_ids": ["finance_manager"]},
        )
    )
    approver = _client()
    _ok(
        approver.post(
            "/api/auth/login", json={"email": "approver@example.com", "passphrase": _PASSPHRASE}
        )
    )
    posted = _ok(_post(books, draft, approver))
    assert posted["status"] == "posted"
    assert posted["posted_by"] != first["posted_by"]


def test_initial_balance_entry_generates_balanced_opening_draft(books: Books) -> None:
    manager, base = books.manager, books.base
    input_body = books.draft("initial balance entry", "10.5", opening=True)
    assert manager.post(f"{base}/journals", json=input_body).status_code == 422
    body = {key: value for key, value in input_body.items() if key not in {"kind", "document_date"}}
    path = f"{base}/journals/opening-balances/{_PERIOD}"
    unbalanced = {**body, "lines": [body["lines"][0], {**body["lines"][1], "amount": "10"}]}
    rejected = manager.post(path, json=unbalanced)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["field"] == "lines"
    assert manager.get(f"{base}/journals").json() == []

    draft = _created(manager.post(path, json=body))
    assert draft["document_date"] == _OPENING_DATE
    assert draft["kind"] == "opening"
    assert draft["status"] == "draft"
    assert draft["number"] is None
    assert draft["total_debit_irr"] == draft["total_credit_irr"] == "105"
    assert _created(manager.post(path, json=body)) == draft
    assert _ok(_post(books, draft))["status"] == "posted"


def test_opening_journal_date_and_single_effective_opening(books: Books) -> None:
    """D31: opening journals use the first day of the year, one effective per year."""
    base, manager = books.base, books.manager
    misdated = {
        **books.draft("late opening", "10", opening=True),
        "document_date": _DOCUMENT_DATE,
    }
    rejected = _create_journal(manager, base, misdated)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["field"] == "document_date"

    first = _created(_create_journal(manager, base, books.draft("opening a", "10", opening=True)))
    second = _created(_create_journal(manager, base, books.draft("opening b", "20", opening=True)))
    first = _ok(_post(books, first))
    duplicate = _post(books, second)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["message"] == (
        "the fiscal year already has an effective opening journal"
    )

    moved = manager.post(
        f"{base}/journals/{first['id']}/corrections",
        json={
            "request_key": "moved opening",
            "version": first["version"],
            "digest": first["digest"],
            "document_date": _DOCUMENT_DATE,
            "reason": "wrong",
        },
    )
    assert moved.status_code == 422
    reversal = _created(
        manager.post(
            f"{base}/journals/{first['id']}/corrections",
            json={
                "request_key": "undo opening",
                "version": first["version"],
                "digest": first["digest"],
                "reason": "wrong amounts",
            },
        )
    )
    assert reversal["document_date"] == _OPENING_DATE
    _ok(_post(books, reversal))
    assert _ok(_post(books, second))["status"] == "posted"


def test_prior_year_correction_uses_prior_period_adjustments(books: Books) -> None:
    """D28: income and expense lines of a prior-year correction move to 50302."""
    post_zero_opening(books)
    base, manager = books.base, books.manager
    _created(manager.post(f"{base}/periods", json={"fiscal_year": _PERIOD + 1}))
    post_zero_opening(books, _PERIOD + 1)
    posted = _ok(
        _post(
            books,
            _created(manager.post(f"{base}/journals", json=books.draft("last year expense", "40"))),
        )
    )
    correction = {
        "version": posted["version"],
        "digest": posted["digest"],
        "reason": "expense belonged to another company",
    }
    path = f"{base}/journals/{posted['id']}/corrections"
    same_year = manager.post(
        path,
        json={
            **correction,
            "request_key": "same year",
            "document_date": _CORRECTION_DATE,
            "prior_year_treatment": "current_profit_loss",
            "treatment_reason": "small",
        },
    )
    assert same_year.status_code == 422
    assert same_year.json()["error"]["field"] == "prior_year_treatment"

    next_year = {**correction, "document_date": "2027-04-10"}
    unexplained = manager.post(
        path,
        json={
            **next_year,
            "request_key": "no reason",
            "prior_year_treatment": "current_profit_loss",
        },
    )
    assert unexplained.status_code == 422
    assert unexplained.json()["error"]["field"] == "treatment_reason"

    draft = _created(manager.post(path, json={**next_year, "request_key": "adjust"}))
    assert draft["fiscal_year"] == _PERIOD + 1
    assert draft["prior_year_treatment"] == "prior_period_adjustments"
    codes = {(line["account_code"], line["side"]) for line in draft["lines"]}
    assert codes == {("10101", "debit"), ("50302", "credit")}
    reversal = _ok(_post(books, draft))
    assert reversal["status"] == "posted"
    trial = _ok(manager.get(f"{base}/ledger/trial-balance", params={"fiscal_year": _PERIOD + 1}))
    assert "80207" not in {row["account_code"] for row in trial["rows"]}


def test_journal_range_locks_block_date_or_sequence_and_preserve_number(books: Books) -> None:
    post_zero_opening(books)
    base = f"{books.base}/periods/journal-ranges"
    payload = {
        "fiscal_year": _PERIOD,
        "start_date": _DOCUMENT_DATE,
        "end_date": _DOCUMENT_DATE,
        "start_sequence": 3,
        "end_sequence": 3,
        "reason": "Reviewed range",
    }
    assert books.owner.post(base, json=payload).status_code == 403
    locked = _created(books.manager.post(base, json=payload))
    first = _created(
        books.manager.post(f"{books.base}/journals", json=books.draft("range-first", "100"))
    )
    assert _post(books, first).status_code == 409
    second_body = {**books.draft("range-second", "100"), "document_date": _CORRECTION_DATE}
    second = _created(books.manager.post(f"{books.base}/journals", json=second_body))
    assert _post(books, second).status_code == 200
    third_body = {**books.draft("range-third", "100"), "document_date": _CORRECTION_DATE}
    third = _created(books.manager.post(f"{books.base}/journals", json=third_body))
    assert _post(books, third).status_code == 409
    reopen = f"{base}/{locked['id']}/reopen"
    assert books.owner.post(reopen, json={"reason": "Correction"}).status_code == 403
    assert books.manager.post(reopen, json={"reason": "Correction"}).status_code == 200
    result = _ok(_post(books, third))
    assert result["number"].endswith("000003")
    assert _post(books, first).status_code == 200
    assert books.manager.get(base).json()[0]["reopen_reason"] == "Correction"


def test_retired_period_adjustments_are_unavailable(books: Books) -> None:
    assert books.manager.post(f"{books.base}/period-adjustments", json={}).status_code == 404
