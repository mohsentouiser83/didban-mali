"""Specialized workbook imports through the HTTP and restricted-role worker entry points."""

from __future__ import annotations

from io import BytesIO
from json import loads
from urllib.parse import quote
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import Engine, text

from didban.http.app import create_app
from didban.tax import fiscal_comparisons
from didban.workbooks.workbook import MEDIA_TYPE
from didban.worker.runner import run_once
from tests.access_helpers import change_access
from tests.journal_helpers import post_empty_year

PASSPHRASE = "a local passphrase for workbook tests"


def _client() -> TestClient:
    return TestClient(create_app(), headers={"X-Didban-Request": "1"})


def _login(name: str) -> TestClient:
    client = _client()
    result = client.post(
        "/api/auth/login", json={"email": f"{name}@example.com", "passphrase": PASSPHRASE}
    )
    assert result.status_code == 200, result.text
    return client


@pytest.fixture
def companies(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> tuple[str, str, TestClient, TestClient, TestClient]:
    from didban.settings import get_settings

    monkeypatch.setenv("DIDBAN_PRIVATE_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    admin = _client()
    response = admin.post(
        "/api/setup",
        json={
            "organization_name": "Workbook test",
            "email": "admin@example.com",
            "display_name": "Admin",
            "passphrase": PASSPHRASE,
        },
    )
    assert response.status_code == 201, response.text
    bases = []
    for name in ("First", "Second"):
        response = admin.post("/api/companies", json={"name": name, "profile": "commercial"})
        assert response.status_code == 201, response.text
        bases.append(f"/api/companies/{response.json()['company_id']}")
    first, second = bases
    roles = (("manager", "finance_manager"), ("viewer", "viewer"), ("other", "finance_manager"))
    for name, role in roles:
        user = admin.post(
            "/api/users",
            json={"email": f"{name}@example.com", "display_name": name, "passphrase": PASSPHRASE},
        )
        assert user.status_code == 201, user.text
        base = second if name == "other" else first
        member = admin.post(
            f"{base}/members", json={"email": f"{name}@example.com", "profile_ids": [role]}
        )
        assert member.status_code == 201, member.text
    return first, second, _login("manager"), _login("viewer"), _login("other")


def _bytes(book: Workbook) -> bytes:
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def _standard(client: TestClient, path: str, *rows: dict[str, str]) -> bytes:
    response = client.get(f"{path}/template")
    assert response.status_code == 200
    assert response.content == client.get(f"{path}/template").content
    assert response.headers["content-type"] == MEDIA_TYPE
    book = load_workbook(BytesIO(response.content))
    sheet = book["Import"]
    keys = [cell.value for cell in sheet[1]]
    for values in rows:
        sheet.append([values.get(key) for key in keys])
    return _bytes(book)


def _upload(client: TestClient, path: str, content: bytes, mode: str = "standard") -> dict:
    queued = client.post(
        path,
        params={"mode": mode},
        content=content,
        headers={"Content-Type": MEDIA_TYPE, "X-Didban-Source-Name": quote("نمونه.xlsx")},
    )
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "processing"
    assert run_once(10) == 1
    preview = client.get(f"{path}/{queued.json()['id']}")
    assert preview.status_code == 200, preview.text
    return preview.json()


def _confirm(client: TestClient, path: str, preview: dict) -> dict:
    result = client.post(f"{path}/{preview['id']}/confirm", json={"version": preview["version"]})
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "confirmed"
    return result.json()


@pytest.mark.parametrize("mode", ("standard", "external"))
def test_purchase_budget_workbook_creates_only_a_reviewable_scenario(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    mode: str,
) -> None:
    base, _, manager, viewer, other = companies
    assert manager.post(f"{base}/periods", json={"fiscal_year": 1403}).status_code == 201
    project = manager.post(
        f"{base}/master-data/project",
        json={
            "code": "PROJECT",
            "name": "Equipment renewal",
        },
    )
    assert project.status_code == 201
    identifier = project.json()["id"]
    row = {
        "fiscal_year": "1403",
        "project_id": identifier,
        "previous_version": "0",
        "limit_irr": "٣٥٠٠",
        "overrun_policy": "allow_exception",
        "evidence": "Approved plan basis",
    }
    admin = _login("admin")
    member = next(
        entry
        for entry in admin.get(f"{base}/members").json()
        if entry["email"] == "manager@example.com"
    )
    override = change_access(
        admin,
        f"{base}/members/{member['membership_id']}/permissions/budgets/create",
        json={"effect": "deny", "version": member["version"]},
    )
    assert override.status_code == 200
    path = f"{base}/imports/purchase-budgets"
    assert manager.get(f"{path}/template").status_code == 403
    restored = change_access(
        admin,
        f"{base}/members/{member['membership_id']}/permissions/budgets/create",
        json={"effect": "allow", "version": member["version"] + 1},
    )
    assert restored.status_code == 200
    if mode == "standard":
        content = _standard(manager, path, row)
    else:
        book = Workbook()
        book.active.title = "Budget input"
        book.active.append(list(row))
        book.active.append(list(row.values()))
        content = _bytes(book)
    preview = _upload(manager, path, content, mode)
    if mode == "external":
        source = f"{path}/{preview['id']}"
        mapping = {"sheet": "Budget input", "columns": {key: i for i, key in enumerate(row, 1)}}
        assert (
            manager.put(
                f"{source}/mapping",
                json={"version": preview["version"], **mapping},
            ).status_code
            == 202
        )
        assert run_once(10) == 1
        preview = manager.get(source).json()
    assert preview["status"] == "ready" and preview["rows"][0]["errors"] == []
    budget = f"{base}/budgets/purchases/1403"
    params = {"project_id": identifier}
    assert manager.get(f"{budget}/versions", params=params).status_code == 404
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    (effect,) = confirmed["effects"]
    response = manager.get(f"{budget}/versions", params=params)
    assert response.status_code == 200
    (revision,) = response.json()
    assert revision["budget_id"] == effect["id"] and revision["limit_irr"] == "3500"
    assert revision["approval"] is None
    approved = manager.post(
        f"{budget}/approve",
        params=params,
        json={key: revision[key] for key in ("version", "digest")},
    )
    assert approved.status_code == 200 and approved.json()["approval"] is not None
    evidence = f"{path}/{preview['id']}/source"
    assert manager.get(evidence).content == content
    assert other.get(evidence).status_code == 404
    assert viewer.get(evidence).content == content
    assert (
        viewer.post(
            f"{path}/{preview['id']}/confirm",
            json={
                "version": preview["version"],
            },
        ).status_code
        == 403
    )


@pytest.mark.parametrize("mode", ("standard", "external"))
def test_settlement_workbook_creates_unprepared_drafts_with_source_evidence(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    mode: str,
) -> None:
    base, _, manager, viewer, other = companies
    party = manager.post(
        f"{base}/master-data/counterparty",
        json={
            "code": "BUYER",
            "name": "Buyer",
        },
    )
    cash = manager.post(
        f"{base}/master-data/cash_box",
        json={
            "code": "CASH",
            "name": "Cash",
            "currency_code": "IRR",
        },
    )
    assert party.status_code == cash.status_code == 201
    row = {
        "reference": "Reviewed source",
        "direction": "receipt",
        "date": "2026-04-04",
        "counterparty_id": party.json()["id"],
        "instrument_kind": "cash_box",
        "instrument_id": cash.json()["id"],
        "amount_irr": "۱۲۰",
    }
    path = f"{base}/imports/settlement-drafts"
    if mode == "standard":
        content = _standard(manager, path, row)
    else:
        book = Workbook()
        book.active.title = "Settlement records"
        book.active.append(list(row))
        book.active.append(list(row.values()))
        content = _bytes(book)
    preview = _upload(manager, path, content, mode)
    if mode == "external":
        source = f"{path}/{preview['id']}"
        mapping = {
            "sheet": "Settlement records",
            "columns": {key: i for i, key in enumerate(row, 1)},
        }
        assert (
            manager.put(
                f"{source}/mapping",
                json={"version": preview["version"], **mapping},
            ).status_code
            == 202
        )
        assert run_once(10) == 1
        preview = manager.get(source).json()
    assert preview["rows"][0]["errors"] == []
    root = f"{base}/settlements/receipt"
    assert manager.get(root).json() == []
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    (effect,) = confirmed["effects"]
    record = manager.get(f"{root}/{effect['id']}").json()
    assert record["status"] == "unprepared" and record["amount_irr"] == "120"
    assert manager.get(f"{base}/journals").json() == []
    duplicate = _upload(manager, path, _standard(manager, path, row, {**row, "amount_irr": "121"}))
    assert duplicate["rows"][1]["errors"] == [{"field": "reference", "code": "duplicate"}]
    source = f"{path}/{preview['id']}/source"
    assert manager.get(source).content == content
    assert other.get(source).status_code == 404
    assert (
        viewer.post(
            f"{path}/{preview['id']}/confirm",
            json={
                "version": preview["version"],
            },
        ).status_code
        == 403
    )


@pytest.mark.parametrize("mode", ("standard", "external"))
def test_replenishment_workbook_preserves_exact_quantity_and_version(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    mode: str,
) -> None:
    base, _, manager, viewer, other = companies
    item = manager.post(
        f"{base}/master-data/item",
        json={
            "code": "REORDER",
            "name": "Reorder item",
            "unit": "kg",
        },
    )
    warehouse = manager.post(
        f"{base}/master-data/warehouse",
        json={
            "code": "STOCK",
            "name": "Stock",
        },
    )
    assert item.status_code == warehouse.status_code == 201
    row = {
        "item_id": item.json()["id"],
        "warehouse_id": warehouse.json()["id"],
        "minimum_quantity": "1.25",
        "maximum_quantity": "3.75",
        "lead_time_days": "3",
    }
    path = f"{base}/imports/replenishment-policies"
    if mode == "standard":
        content = _standard(manager, path, row)
    else:
        book = Workbook()
        book.active.title = "Stock rules"
        book.active.append(list(row))
        book.active.append(list(row.values()))
        content = _bytes(book)
    preview = _upload(manager, path, content, mode)
    if mode == "external":
        source = f"{path}/{preview['id']}"
        mapping = {"sheet": "Stock rules", "columns": {key: i for i, key in enumerate(row, 1)}}
        assert (
            manager.put(
                f"{source}/mapping",
                json={"version": preview["version"], **mapping},
            ).status_code
            == 202
        )
        assert run_once(10) == 1
        preview = manager.get(source).json()
    assert preview["rows"][0]["errors"] == []
    policies = f"{base}/stage2/replenishment/policies"
    assert manager.get(policies).json() == []
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    [effect] = confirmed["effects"]
    [policy] = manager.get(policies).json()
    assert policy["id"] == effect["id"] and policy["version"] == 1
    assert (policy["minimum_quantity"], policy["maximum_quantity"]) == ("1.250000", "3.750000")
    [invalid] = _upload(
        manager,
        path,
        _standard(
            manager,
            path,
            {
                **row,
                "version": "2",
                "maximum_quantity": "6",
            },
        ),
    )["rows"]
    assert invalid["errors"] == [{"field": "version", "code": "conflict"}]
    evidence = f"{path}/{preview['id']}/source"
    assert viewer.get(evidence).content == content
    assert other.get(evidence).status_code == 404


@pytest.mark.parametrize(
    ("target", "kind", "module", "mode"),
    [
        ("purchase-orders", "purchase", "purchasing", "standard"),
        ("sales-orders", "sale", "sales", "external"),
    ],
)
def test_order_workbook_imports_reviewed_drafts_with_independent_authority(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    target: str,
    kind: str,
    module: str,
    mode: str,
) -> None:
    base, _, manager, viewer, other = companies
    path = f"{base}/imports/{target}"
    orders = f"{base}/trade/{kind}/orders"
    counterparty = manager.post(
        f"{base}/master-data/counterparty",
        json={"code": "SUP", "name": "Supplier"},
    ).json()["id"]
    item = manager.post(
        f"{base}/master-data/item",
        json={"code": "ITEM", "name": "Goods", "unit": "kg"},
    ).json()["id"]
    branch = manager.post(f"{base}/branches", json={"code": "01", "name": "Main"}).json()["id"]
    other_branch = manager.post(
        f"{base}/branches",
        json={"code": "02", "name": "Other"},
    ).json()["id"]
    row = {
        "order_reference": "ORDER-001",
        "line_number": "2",
        "date": "2026-04-04",
        "counterparty_id": counterparty,
        "branch_code": "01",
        "item_id": item,
        "quantity": "1.25",
        "unit_price_irr": "3.2",
    }
    earlier = {**row, "line_number": "1", "quantity": "2"}
    admin = _login("admin")
    member = next(
        entry
        for entry in admin.get(f"{base}/members").json()
        if entry["email"] == "manager@example.com"
    )
    denied = change_access(
        admin,
        f"{base}/members/{member['membership_id']}/permissions/{module}/create",
        json={"effect": "deny", "version": member["version"]},
    )
    assert denied.status_code == 200, denied.text
    assert (
        manager.post(
            orders,
            json={
                "order_date": row["date"],
                "counterparty_id": counterparty,
                "branch_id": branch,
                "lines": [{"item_id": item, "quantity": "1", "unit_price_irr": "1"}],
            },
            headers={"Idempotency-Key": "manual"},
        ).status_code
        == 403
    )

    assert manager.get(f"{path}/template").status_code == 403
    restored = change_access(
        admin,
        f"{base}/members/{member['membership_id']}/permissions/{module}/create",
        json={"effect": "allow", "version": member["version"] + 1},
    )
    assert restored.status_code == 200
    content = _standard(manager, path, row, earlier)
    if mode == "external":
        book = Workbook()
        book.active.title = "Orders"
        book.active.append(list(row))
        book.active.append(list(row.values()))
        book.active.append([earlier[key] for key in row])
        content = _bytes(book)
    preview = _upload(manager, path, content, mode)
    if mode == "external":
        assert preview["status"] == "needs_mapping"
        detail = f"{path}/{preview['id']}"
        mapping = {"sheet": "Orders", "columns": {key: i for i, key in enumerate(row, 1)}}
        assert (
            manager.put(
                f"{detail}/mapping",
                json={"version": preview["version"], **mapping},
            ).status_code
            == 202
        )
        assert run_once(10) == 1
        preview = manager.get(detail).json()
    assert preview["status"] == "ready" and [line["errors"] for line in preview["rows"]] == [[], []]
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    assert len(confirmed["effects"]) == 1
    line = manager.get(f"{orders}/{confirmed['effects'][0]['id']}").json()
    assert line["status"] == "draft" and line["subtotal_irr"] == "10.4"
    assert [entry["quantity"] for entry in line["lines"]] == ["2", "1.25"]
    assert (line["workbook_import_id"], line["workbook_import_version"]) == (
        preview["id"],
        preview["version"],
    )
    assert line["workbook_reference"] == "ORDER-001"
    assert manager.get(f"{base}/journals").json() == []
    source = f"{path}/{preview['id']}/source"
    assert manager.get(source).content == content
    assert (
        other.get(source).status_code,
        viewer.post(
            f"{path}/{preview['id']}/confirm",
            json={"version": preview["version"]},
        ).status_code,
    ) == (404, 403)

    duplicate = _upload(manager, path, _standard(manager, path, {**row, "quantity": "9"}))
    assert duplicate["rows"][0]["errors"] == [{"field": "order_reference", "code": "duplicate"}]
    malformed = _upload(
        manager,
        path,
        _standard(
            manager,
            path,
            {**row, "order_reference": "BAD", "quantity": "-1"},
        ),
    )
    assert malformed["rows"][0]["errors"] == [{"field": "quantity", "code": "invalid_value"}]
    changed = admin.patch(
        f"{base}/members/{member['membership_id']}",
        json={
            "version": member["version"] + 2,
            "branch_scope": "selected",
            "branch_ids": [other_branch],
        },
    )
    assert changed.status_code == 200, changed.text
    assert (
        manager.get(source).status_code,
        manager.get(f"{path}/{preview['id']}").status_code,
    ) == (404, 404)


def test_chart_template_preview_then_confirm_preserves_source_and_one_effect(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, viewer, other = companies
    path = f"{base}/imports/chart"
    account_path = f"{base}/chart-of-accounts/accounts"
    content = _standard(
        manager,
        path,
        {
            "code": "10101",
            "title": "Till",
            "level": "subsidiary",
            "normal_balance": "debit",
            "operating_role": "cash",
        },
        {"code": "1", "title": "Assets", "level": "group"},
        {"code": "101", "title": "Cash", "level": "general"},
    )
    preview = _upload(manager, path, content)
    assert preview["status"] == "ready" and preview["mapping_source"] == "template"
    assert [row["errors"] for row in preview["rows"]] == [[], [], []]
    assert manager.get(account_path).json() == []
    assert viewer.get(f"{path}/{preview['id']}/source").status_code == 404
    assert other.get(f"{path}/{preview['id']}/source").status_code == 404
    assert (
        manager.post(
            f"{path}/{preview['id']}/confirm", json={"version": preview["version"] - 1}
        ).status_code
        == 409
    )
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    assert [row["code"] for row in manager.get(account_path).json()] == ["1", "101", "10101"]
    assert len(confirmed["effects"]) == 3
    roles = manager.get(f"{base}/chart-of-accounts/roles").json()
    assert [row["role"] for row in roles] == ["cash"]
    assert roles[0]["account_id"] == manager.get(account_path).json()[-1]["id"]
    original = viewer.get(f"{path}/{preview['id']}/source")
    assert original.status_code == 200
    assert original.content == content
    assert original.headers["cache-control"] == "private, no-store"
    assert other.get(f"{path}/{preview['id']}/source").status_code == 404
    assert (
        viewer.post(
            path,
            params={"filename": "chart.xlsx"},
            content=content,
            headers={
                "Content-Type": MEDIA_TYPE,
            },
        ).status_code
        == 403
    )


def test_fiscal_workbook_records_source_observations_without_posting(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    owner_engine: Engine,
) -> None:
    base, _, manager, viewer, other = companies
    path = f"{base}/imports/fiscal-invoice-observations"
    comparisons = f"{base}/tax/fiscal-comparisons"
    fields = {
        "direction": "sale",
        "fiscal_id": "TESTSALESINV0000000001",
        "subject": "original",
        "report_version": "Fixture statement 1",
        "date": "2026-04-04",
        "net_irr": "1000",
        "vat_irr": "100",
        "other_levies_irr": "0",
        "gross_irr": "1100",
        "observed_status": "accepted",
    }
    bad = _upload(manager, path, _standard(manager, path, {**fields, "gross_irr": "1101"}))
    assert bad["rows"][0]["errors"] == [{"field": "gross_irr", "code": "invalid_value"}]
    assert (
        manager.post(
            f"{path}/{bad['id']}/confirm",
            json={"version": bad["version"]},
        ).status_code
        == 422
    )
    assert manager.get(comparisons, params={"direction": "sale"}).json() == []

    original_compare = fiscal_comparisons.compare
    lock_checks = []

    def compare(session, access, value):
        if value.source_row == 2:
            with owner_engine.begin() as competing:
                available = competing.scalar(
                    text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
                    {"key": f"fiscal-comparison:{access.company_id}:row:{value.source_sha256}:3"},
                )
            lock_checks.append(available)
        return original_compare(session, access, value)

    monkeypatch.setattr(fiscal_comparisons, "compare", compare)
    content = _standard(manager, path, fields, {**fields, "fiscal_id": "TESTSALESINV0000000002"})
    review = _upload(manager, path, content)
    assert [row["errors"] for row in review["rows"]] == [[], []]
    assert manager.get(comparisons, params={"direction": "sale"}).json() == []
    confirmed = _confirm(manager, path, review)
    assert lock_checks == [False, False]
    assert _confirm(manager, path, review) == confirmed
    linked = manager.get(f"{comparisons}/{confirmed['effects'][0]['id']}")
    assert linked.status_code == 200, linked.text
    saved = linked.json()
    assert (saved["source_sha256"], saved["source_row"]) == (review["sha256"], 2)
    assert saved["snapshot"]["comparison_status"] == "unlinked"
    assert saved["observed"]["observed_status"] == "accepted"
    source = f"{path}/{confirmed['id']}/source"
    assert viewer.get(source).content == content
    assert other.get(source).status_code == 404
    assert manager.get(f"{base}/journals").json() == []


def test_payroll_workbooks_preserve_confidentiality_and_versioned_evidence(companies):
    base, _, manager, viewer, other = companies
    employees = f"{base}/imports/employees"
    payload = _standard(manager, employees, {"code": "PAY-1", "name": "Payroll fixture"})
    assert viewer.get(f"{employees}/template").status_code == 403
    employee_import = _confirm(manager, employees, _upload(manager, employees, payload))
    [worker] = employee_import["effects"]
    employee = f"{base}/payroll/employees/{worker['id']}"
    assert viewer.get(f"{employees}/{employee_import['id']}/source").status_code == 403
    assert other.get(f"{employees}/{employee_import['id']}/source").status_code == 404

    agreements = f"{base}/imports/employment-agreements"
    row = {
        "employee_id": worker["id"],
        "previous_version": "0",
        "reference": "AG-01",
        "signed_on": "2026-04-04",
        "effective_from": "2026-04-04",
        "job_title": "Fixture",
        "workplace": "Test office",
        "wage_basis": "monthly",
        "base_wage_irr": "5000",
        "working_terms": "Reviewed agreement",
        "evidence": "Sample archive",
    }
    agreement = _upload(manager, agreements, _standard(manager, agreements, row))
    assert agreement["rows"][0]["errors"] == []
    assert manager.get(f"{employee}/agreements").json() == []
    assert _confirm(manager, agreements, agreement)["effects"][0]["version"] == 1
    assert manager.get(f"{employee}/agreements").json()[0]["reference"] == "AG-01"
    stale = _upload(
        manager,
        agreements,
        _standard(
            manager,
            agreements,
            {**row, "reference": "AG-02"},
        ),
    )
    assert stale["rows"][0]["errors"] == [{"field": "version", "code": "conflict"}]

    attendance = f"{base}/imports/payroll-attendance"
    external = _standard(
        manager,
        attendance,
        {
            "employee_id": worker["id"],
            "previous_version": "0",
            "work_date": "2026-04-05",
            "regular_minutes": "420",
            "overtime_minutes": "15",
            "evidence": "Signed time record",
        },
    )
    proposal = _upload(manager, attendance, external, mode="external")
    assert proposal["status"] == "needs_mapping"
    path = f"{attendance}/{proposal['id']}"
    assert (
        manager.put(
            f"{path}/mapping",
            json={"version": proposal["version"], **proposal["mapping"]},
        ).status_code
        == 202
    )
    assert run_once(10) == 1
    ready = manager.get(path).json()
    assert ready["rows"][0]["errors"] == []
    assert _confirm(manager, attendance, ready)["effects"][0]["work_date"] == "2026-04-05"
    assert manager.get(f"{path}/source").content == external


def _bank_statement_fields(
    manager: TestClient, base: str, *, branch_id: str | None = None
) -> dict[str, str]:
    bank = manager.post(
        f"{base}/master-data/bank_account",
        json={"code": "TEST", "name": "Test bank", "currency_code": "IRR", "branch_id": branch_id},
    )
    assert bank.status_code == 201, bank.text
    return {
        "bank_account_id": bank.json()["id"],
        "date": "۱۴۰۵/۰۱/۱۵",  # noqa: RUF001
        "calendar": "jalali",
        "amount_irr": "۱۰۰۰",  # noqa: RUF001
        "external_id": "000123",
        "description": "Test deposit",
    }


def test_bank_workbook_confirm_links_each_statement_line_to_reviewed_source(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, viewer, other = companies
    path = f"{base}/imports/bank-statements"
    lines = f"{base}/reconciliation/bank-lines"
    bank_branch = manager.post(f"{base}/branches", json={"code": "01", "name": "Bank branch"})
    other_branch = manager.post(f"{base}/branches", json={"code": "02", "name": "Other branch"})
    assert bank_branch.status_code == other_branch.status_code == 201
    deposit = _bank_statement_fields(manager, base, branch_id=bank_branch.json()["id"])
    withdrawal = {**deposit, "external_id": "000124", "amount_irr": "−۲۵۰"}  # noqa: RUF001
    content = _standard(manager, path, deposit, withdrawal)
    assert viewer.get(f"{path}/template").status_code == 403
    preview = _upload(manager, path, content)
    assert preview["status"] == "ready"
    assert [row["errors"] for row in preview["rows"]] == [[], []]
    assert manager.get(lines).json() == []
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    assert all(effect["resource"] == "bank_statement_line" for effect in confirmed["effects"])
    records = sorted(manager.get(lines).json(), key=lambda record: record["source_row"])
    assert [
        (row["id"], row["value_date"], row["amount_irr"], row["external_id"], row["source_row"])
        for row in records
    ] == [
        (confirmed["effects"][0]["id"], "2026-04-04", "1000", "000123", 2),
        (confirmed["effects"][1]["id"], "2026-04-04", "-250", "000124", 3),
    ]
    assert all(row["source_workbook_id"] == preview["id"] for row in records)
    assert all(row["source_workbook_version"] == preview["version"] for row in records)
    source = f"{path}/{preview['id']}/source"
    assert manager.get(source).content == content
    assert other.get(source).status_code == 404
    admin = _login("admin")
    member = next(
        row for row in admin.get(f"{base}/members").json() if row["email"] == "manager@example.com"
    )
    changed = admin.patch(
        f"{base}/members/{member['membership_id']}",
        json={
            "version": member["version"],
            "branch_scope": "selected",
            "branch_ids": [other_branch.json()["id"]],
        },
    )
    assert changed.status_code == 200, changed.text
    assert manager.get(source).status_code == 404
    assert manager.get(f"{path}/{preview['id']}").status_code == 404
    assert manager.get(lines).json() == []


def test_bank_workbook_rechecks_duplicates_and_applies_all_rows_atomically(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, _, _ = companies
    path = f"{base}/imports/bank-statements"
    lines = f"{base}/reconciliation/bank-lines"
    deposit = _bank_statement_fields(manager, base)
    invalid = _upload(
        manager,
        path,
        _standard(
            manager,
            path,
            deposit,
            {**deposit, "description": "Duplicate"},
            {**deposit, "external_id": "fractional", "amount_irr": "12.5"},
        ),
    )
    assert [row["duplicate"] for row in invalid["rows"]] == [True, True, False]
    assert invalid["rows"][2]["errors"] == [{"field": "amount_irr", "code": "invalid_value"}]
    earlier = {**deposit, "external_id": "000122"}
    content = _standard(manager, path, earlier, deposit)
    preview = _upload(manager, path, content)
    assert [row["errors"] for row in preview["rows"]] == [[], []]

    manual = manager.post(
        lines,
        json={k: v for k, v in deposit.items() if k not in {"date", "calendar", "amount_irr"}}
        | {"value_date": "2026-04-04", "amount_irr": "1000"},
        headers={"Idempotency-Key": "manual-bank-line"},
    )
    assert manual.status_code == 201, manual.text
    result = manager.post(f"{path}/{preview['id']}/confirm", json={"version": preview["version"]})
    assert result.status_code == 409, result.text
    assert [line["id"] for line in manager.get(lines).json()] == [manual.json()["id"]]

    refreshed = _upload(manager, path, _standard(manager, path, deposit))
    assert refreshed["rows"][0]["errors"] == [{"field": "external_id", "code": "duplicate"}]


def test_external_workbook_requires_explicit_review_and_flags_duplicate_rows(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, viewer, other = companies
    path = f"{base}/imports/counterparties"
    book = Workbook()
    sheet = book.active
    sheet.title = "اشخاص"
    sheet.append(["خروجی نرم‌افزار قبلی"])
    sheet.append(["عنوان", "کد", "شناسهٔ قدیمی"])
    sheet.append(["Supplier", "00001", "reference"])
    sheet.append(["Duplicate", "00001", "second reference"])
    result = _upload(manager, path, _bytes(book), mode="external")
    assert result["status"] == "needs_mapping"
    assert result["mapping_source"] == "header_match"
    assert result["mapping_warning"] == "ai_unavailable"
    assert result["mapping"]["header_row"] == 2
    detail = f"{path}/{result['id']}"
    assert manager.post(f"{detail}/confirm", json={"version": result["version"]}).status_code == 409
    review_input = {"version": result["version"], **result["mapping"]}
    reviewed = manager.put(f"{detail}/mapping", json=review_input)
    assert reviewed.status_code == 202, reviewed.text
    assert run_once(10) == 1
    current = manager.get(detail).json()
    assert current["status"] == "ready" and current["mapping_source"] == "reviewed"
    assert [(row["row"], row["duplicate"], row["values"]["code"]) for row in current["rows"]] == [
        (3, True, "00001"),
        (4, True, "00001"),
    ]
    rejected = manager.post(f"{detail}/confirm", json={"version": current["version"]})
    assert rejected.status_code == 422
    reviewed_version = manager.get(detail, params={"version": result["version"]}).json()
    assert reviewed_version["status"] == "needs_mapping"
    assert manager.get(f"{base}/master-data/counterparty").json() == []
    export = f"{base}/exports/imports/counterparties/{result['id']}/preview"
    assert manager.get(export, params={"version": result["version"]}).status_code == 409
    assert viewer.get(export).status_code == 403
    assert other.get(export).status_code == 404
    response = manager.get(export, params={"version": current["version"]})
    assert response.status_code == 200, response.text
    with BytesIO(response.content) as stream:
        workbook = load_workbook(stream, read_only=True)
        try:
            data, basis = [list(sheet.values) for sheet in workbook.worksheets]
        finally:
            workbook.close()
    assert [row[0] for row in data[1:]] == [3, 4]
    assert [row[2] for row in data[1:]] == ["00001", "00001"]
    assert all("تکراری" in row[1] for row in data[1:])
    assert dict(basis)["نسخهٔ منبع"] == current["version"]


@pytest.mark.parametrize("mode", ("standard", "external"))
def test_manual_journal_workbook_preserves_exact_amounts_and_requires_posting(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    mode: str,
) -> None:
    base, _, manager, viewer, other = companies
    assert manager.post(f"{base}/periods", json={"fiscal_year": 1403}).status_code == 201
    chart = f"{base}/imports/chart"
    chart_file = _standard(
        manager,
        chart,
        {"code": "1", "title": "Assets", "level": "group"},
        {"code": "101", "title": "Assets", "level": "general"},
        {"code": "10101", "title": "Cash", "level": "subsidiary", "normal_balance": "debit"},
        {"code": "3", "title": "Liabilities", "level": "group"},
        {"code": "301", "title": "Liabilities", "level": "general"},
        {"code": "30101", "title": "Deposit", "level": "subsidiary", "normal_balance": "credit"},
    )
    _confirm(manager, chart, _upload(manager, chart, chart_file))
    path = f"{base}/imports/manual-journals"
    debit = {
        "date": "2024-05-01",
        "account_code": "10101",
        "side": "debit",
        "amount": "125.1",
        "unit": "toman",
        "journal_description": "Reviewed deposit",
    }
    credit = {
        "date": "2024-05-01",
        "account_code": "30101",
        "side": "credit",
        "amount": "1251",
        "unit": "rial",
    }
    if mode == "standard":
        content = _standard(manager, path, debit, credit)
    else:
        book = Workbook()
        book.active.title = "Deposits"
        book.active.append(list(debit))
        for row in (debit, credit):
            book.active.append([row.get(key) for key in debit])
        content = _bytes(book)
    preview = _upload(manager, path, content, mode)
    if mode == "external":
        source = f"{path}/{preview['id']}"
        mapping = {"sheet": "Deposits", "columns": {key: i for i, key in enumerate(debit, 1)}}
        assert (
            manager.put(
                f"{source}/mapping",
                json={"version": preview["version"], **mapping},
            ).status_code
            == 202
        )
        assert run_once(10) == 1
        preview = manager.get(source).json()
    assert preview["status"] == "ready"
    assert [row["errors"] for row in preview["rows"]] == [[], []]
    assert manager.get(f"{base}/journals").json() == []
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    [effect] = confirmed["effects"]
    journal_path = f"{base}/journals/{effect['id']}"
    draft = manager.get(journal_path).json()
    assert (draft["kind"], draft["status"], draft["source_id"]) == (
        "manual",
        "draft",
        preview["id"],
    )
    assert draft["source_kind"] == "manual-journals"
    assert draft["description"] == "Reviewed deposit"
    assert [line["amount_irr"] for line in draft["lines"]] == ["1251", "1251"]
    approval = {key: draft[key] for key in ("version", "digest")}
    assert viewer.post(f"{journal_path}/post", json=approval).status_code == 403
    post_empty_year(manager, base, 1403)
    posted = manager.post(f"{journal_path}/post", json=approval)
    assert posted.status_code == 200 and posted.json()["status"] == "posted"
    evidence = f"{path}/{preview['id']}/source"
    assert viewer.get(evidence).content == content
    assert other.get(evidence).status_code == 404
    invalid = _upload(manager, path, _standard(manager, path, debit, {**credit, "amount": "1252"}))
    assert invalid["rows"][0]["errors"]
    assert (
        manager.post(
            f"{path}/{invalid['id']}/confirm",
            json={"version": invalid["version"]},
        ).status_code
        == 422
    )


def test_opening_import_is_a_balanced_draft_with_exact_line_amounts_and_evidence(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    tmp_path,
) -> None:
    from sqlalchemy import select

    from didban.persistence.database import transaction
    from didban.persistence.journal_models import Journal, JournalLine

    base, _, manager, viewer, _ = companies
    assert manager.post(f"{base}/periods", json={"fiscal_year": 1403}).status_code == 201
    chart = f"{base}/imports/chart"
    code = _standard(
        manager,
        chart,
        {"code": "1", "title": "Assets", "level": "group"},
        {"code": "101", "title": "Assets", "level": "general"},
        {
            "code": "10101",
            "title": "Opening asset",
            "level": "subsidiary",
            "normal_balance": "debit",
        },
        {"code": "3", "title": "Liabilities", "level": "group"},
        {"code": "301", "title": "Liabilities", "level": "general"},
        {
            "code": "30101",
            "title": "Opening liability",
            "level": "subsidiary",
            "normal_balance": "credit",
        },
    )
    _confirm(manager, chart, _upload(manager, chart, code))
    path = f"{base}/imports/opening-balances"
    opening = _standard(
        manager,
        path,
        {
            "date": "۱۴۰۳-۰۱-۰۱",  # noqa: RUF001 (intentional Persian digits)
            "calendar": "شمسی",
            "account_code": "10101",
            "side": "debit",
            "amount": "12345678901234567.8",
            "unit": "toman",
        },
        {
            "date": "2024-03-20",
            "account_code": "30101",
            "side": "credit",
            "amount": "123456789012345678",
            "unit": "rial",
        },
    )
    preview = _upload(manager, path, opening)
    assert preview["status"] == "ready"
    assert [row["errors"] for row in preview["rows"]] == [[], []]
    confirmed = _confirm(manager, path, preview)
    assert _confirm(manager, path, preview) == confirmed
    assert confirmed["effects"][0]["resource"] == "journal"
    company_id = base.rsplit("/", 1)[-1]
    with transaction(company_id) as session:
        [draft] = session.scalars(select(Journal)).all()
        assert draft.kind == "opening" and draft.posted_at is None and draft.number is None
        assert str(draft.source_id) == preview["id"]
        rows = session.scalars(select(JournalLine).order_by(JournalLine.position)).all()
        assert [int(row.amount_irr) for row in rows] == [123456789012345678, 123456789012345678]
    assert viewer.get(f"{path}/{preview['id']}/source").content == opening
    export = f"{base}/exports/imports/opening-balances/{preview['id']}/preview"
    params = {"version": preview["version"]}
    response = manager.get(export, params=params)
    assert response.status_code == 200, response.text
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        headers, first, second = list(workbook.worksheets[0].values)
    finally:
        workbook.close()
    assert [row[headers.index("مبلغ")] for row in (first, second)] == [
        "12345678901234567.8",
        "123456789012345678",
    ]
    pdf = manager.get(export, params={**params, "format": "pdf"})
    assert pdf.status_code == 200, pdf.text[:150]
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")
    (tmp_path / "workbook-preview.pdf").write_bytes(pdf.content)


def test_invalid_workbook_is_rejected_by_worker_with_an_actionable_state(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, _, _ = companies
    path = f"{base}/imports/items"
    assert (
        manager.post(
            path,
            params={"filename": "items.xlsx"},
            content=b"not a workbook",
            headers={"Content-Type": "text/plain"},
        ).status_code
        == 415
    )
    assert (
        manager.post(
            path,
            params={"filename": "items.xlsx"},
            content=b"not a workbook",
            headers={"Content-Type": MEDIA_TYPE},
        ).status_code
        == 422
    )
    valid = manager.get(f"{path}/template")
    malformed = BytesIO()
    with ZipFile(BytesIO(valid.content)) as original, ZipFile(malformed, "w") as rewritten:
        for name in original.namelist():
            contents = original.read(name) if name != "xl/worksheets/sheet1.xml" else b"<worksheet"
            rewritten.writestr(name, contents)
    invalid = _upload(manager, path, malformed.getvalue())
    assert invalid["status"] == "failed"
    assert invalid["error"] == "invalid_workbook"


def test_excel_report_includes_all_filtered_rows_and_exact_display_amounts(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, viewer, other = companies
    assert manager.post(f"{base}/periods", json={"fiscal_year": 1403}).status_code == 201
    chart = f"{base}/chart-of-accounts"
    assert manager.post(chart, json={"template_code": "commercial"}).status_code == 201
    accounts = {row["code"]: row["id"] for row in manager.get(f"{chart}/accounts").json()}
    amount = "600000000000000001"
    post_empty_year(manager, base, 1403)
    lines = [
        {
            "account_id": accounts[code],
            "side": side,
            "amount": amount,
            "unit": "rial",
            "description": "=1+1",
        }
        for _ in range(51)
        for code, side in (("10401", "debit"), ("50402", "credit"))
    ]
    draft = manager.post(
        f"{base}/journals",
        json={
            "request_key": "excel-posted-journal-1",
            "kind": "manual",
            "document_date": "2024-06-01",
            "lines": lines,
        },
    )
    assert draft.status_code == 201, draft.text
    payload = draft.json()
    posted = manager.post(
        f"{base}/journals/{payload['id']}/post",
        json={"version": payload["version"], "digest": payload["digest"]},
    )
    assert posted.status_code == 200, posted.text
    args = {"fiscal_year": 1403, "account_id": accounts["10401"]}
    api_rows = manager.get(f"{base}/ledger/activity", params={**args, "limit": 50}).json()["rows"]
    assert len(api_rows) == 50
    export = f"{base}/exports/journal-ledger"
    first = manager.get(export, params=args)
    assert first.status_code == 200, first.text
    opened = load_workbook(BytesIO(first.content), data_only=False)
    rows = list(opened.worksheets[0].rows)[1:]
    assert len(rows) == 51 and {row[5].value for row in rows} == {"10401"}
    assert rows[-1][8].value == amount and rows[-1][8].data_type == "s"
    assert rows[0][9].value == "=1+1" and rows[0][9].data_type == "s"
    opened.close()
    assert viewer.get(export, params=args).status_code == 403
    assert other.get(export, params=args).status_code == 404
    settings_path = f"{base}/company-settings"
    settings = manager.get(settings_path).json()
    updated = manager.put(settings_path, json={**settings, "display_unit": "IRT"})
    assert updated.status_code == 200, updated.text
    second = manager.get(export, params=args)
    assert second.status_code == 200
    opened = load_workbook(BytesIO(second.content), data_only=False)
    assert opened.worksheets[0]["I2"].value == "60000000000000000.1"
    assert opened.worksheets[1]["B4"].value == "تومان"
    opened.close()


def test_model_proposal_is_validated_and_cannot_bypass_human_review(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from didban.jobs.registry import HANDLERS
    from didban.workbooks import service, workbook

    class NonSendingMapper:
        def propose(
            self, sheets: list[workbook.Sheet], fields: tuple[workbook.Field, ...]
        ) -> service.SuggestedMapping:
            assert sheets[0].name == "Legacy"
            assert {field.key for field in fields} >= {"name", "code", "unit"}
            return service.SuggestedMapping(
                "ai:fixture-v1", workbook.Mapping("Legacy", {"name": 1, "code": 2, "unit": 3})
            )

    def run_with_fixture(session, payload) -> None:
        service.process_job(session, payload, mapper=NonSendingMapper())

    monkeypatch.setitem(HANDLERS, service.PROCESS_TOPIC, run_with_fixture)
    base, _, manager, _, _ = companies
    path = f"{base}/imports/items"
    book = Workbook()
    book.active.title = "Legacy"
    book.active.append(["Description", "Stock keeping number", "Counting reference"])
    book.active.append(["Test goods", "00001", "unit"])
    proposal = _upload(manager, path, _bytes(book), mode="external")
    assert proposal["status"] == "needs_mapping"
    assert proposal["mapping_source"] == "ai:fixture-v1"
    assert proposal["mapping_warning"] is None
    assert proposal["rows"] == []
    detail = f"{path}/{proposal['id']}"
    assert (
        manager.post(f"{detail}/confirm", json={"version": proposal["version"]}).status_code == 409
    )
    review = manager.put(
        f"{detail}/mapping", json={"version": proposal["version"], **proposal["mapping"]}
    )
    assert review.status_code == 202
    assert run_once(10) == 1
    ready = manager.get(detail).json()
    assert ready["rows"][0]["values"]["code"] == "00001"
    _confirm(manager, path, ready)
    assert manager.get(f"{base}/master-data/item").json()[0]["code"] == "00001"


@pytest.mark.parametrize("valid_suggestion", [True, False])
def test_worker_uses_model_headers_and_preserves_review_on_budget_exhaustion(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
    monkeypatch: pytest.MonkeyPatch,
    valid_suggestion: bool,
) -> None:
    from didban.integrations.contracts import InferenceResult, ProviderResult
    from didban.settings import get_settings

    monkeypatch.setenv("DIDBAN_AI_DAILY_INFERENCE_ATTEMPT_LIMIT", "1")
    get_settings.cache_clear()
    base, _, manager, _, _ = companies
    path = f"{base}/imports/items"
    calls = []

    class Model:
        def infer(self, context, payload):
            calls.append((context.request_id, loads(payload)))
            assert b"private sheet" not in payload and b"private data row" not in payload
            candidate = (
                b'{"candidate":{"sheet_index":1,"header_row":2,'
                b'"columns":{"name":1,"code":2,"unit":3}}}'
                if valid_suggestion
                else (
                    b'{"candidate":{"sheet_index":1,"header_row":3,'
                    b'"columns":{"name":1,"code":2,"unit":3}}}'
                )
            )
            return InferenceResult(
                ProviderResult("accepted"),
                candidate,
                "local-fixture-v1",
            )

    provider = Model()
    book = Workbook()
    book.active.title = "private sheet"
    book.active.append(["Stock catalog"])
    book.active.append(["Description", "Stock keeping number", "Counting reference"])
    book.active.append(["private data row", "00001", "unit"])
    submitted = {
        "params": {"mode": "external", "filename": "external.xlsx"},
        "content": _bytes(book),
        "headers": {"Content-Type": MEDIA_TYPE},
    }
    upload = manager.post(path, **submitted)
    assert upload.status_code == 202, upload.text
    detail = f"{path}/{upload.json()['id']}"
    assert run_once(10, model_provider=provider) == 1
    proposal = manager.get(detail).json()
    assert proposal["status"] == "needs_mapping" and proposal["rows"] == []
    expected_mapping = {
        "sheet": "private sheet",
        "header_row": 2,
        "columns": {"name": 1, "code": 2, "unit": 3},
    }
    if valid_suggestion:
        assert proposal["mapping_source"] == "model"
        assert proposal["mapping_model_version"] == "local-fixture-v1"
        assert proposal["mapping"] == expected_mapping
    else:
        assert proposal["mapping_warning"] == "ai_invalid_suggestion"
        assert proposal["mapping"] is None
    assert calls[0][1]["header_candidates"] == [
        {
            "sheet_index": 1,
            "header_row": 2,
            "columns": ["Description", "Stock keeping number", "Counting reference"],
        }
    ]
    assert (
        manager.post(f"{detail}/confirm", json={"version": proposal["version"]}).status_code == 409
    )
    review = manager.put(
        f"{detail}/mapping", json={"version": proposal["version"], **expected_mapping}
    )
    assert review.status_code == 202, review.text
    assert run_once(10, model_provider=provider) == 1
    ready = manager.get(detail).json()
    assert ready["mapping_model_version"] == ("local-fixture-v1" if valid_suggestion else None)
    assert ready["rows"][0]["values"]["code"] == "00001"
    _confirm(manager, path, ready)
    assert manager.post(path, **submitted).json()["id"] == upload.json()["id"]

    content = _standard(manager, path, {"code": "00002", "name": "Second goods", "unit": "unit"})
    queued = manager.post(path, **(submitted | {"content": content}))
    assert queued.status_code == 202, queued.text
    assert run_once(10, model_provider=provider) == 1
    fallback = manager.get(f"{path}/{queued.json()['id']}").json()
    assert fallback["status"] == "needs_mapping"
    assert fallback["mapping_source"] == "header_match"
    assert fallback["mapping_warning"] == "ai_unavailable"
    assert len(calls) == 1
    assert _login("admin").get(f"{base}/assistant/model-usage").json()["reserved_attempts"] == 1
    get_settings.cache_clear()


def test_reupload_retries_failed_worker_only_after_import_authority_returns(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, _, _ = companies
    admin = _login("admin")
    member = next(
        row for row in admin.get(f"{base}/members").json() if row["email"] == "manager@example.com"
    )
    permission = f"{base}/members/{member['membership_id']}/permissions/items/create"
    path = f"{base}/imports/items"
    content = _standard(manager, path, {"code": "00001", "name": "Goods", "unit": "unit"})
    upload = {
        "params": {"filename": "items.xlsx"},
        "content": content,
        "headers": {"Content-Type": MEDIA_TYPE},
    }
    queued = manager.post(path, **upload).json()
    assert queued["status"] == "processing"
    assert (
        change_access(
            admin, permission, json={"effect": "deny", "version": member["version"]}
        ).status_code
        == 200
    )
    assert run_once(10) == 1
    assert manager.post(path, **upload).status_code == 403
    restored = change_access(
        admin, permission, json={"effect": "allow", "version": member["version"] + 1}
    )
    assert restored.status_code == 200, restored.text
    failed = manager.get(f"{path}/{queued['id']}").json()
    assert failed["status"] == "failed" and failed["error"] == "access_revoked"
    replacement = _upload(manager, path, content)
    assert replacement["status"] == "ready" and replacement["id"] == queued["id"]
    assert replacement["version"] > failed["version"]
    assert manager.post(path, **upload).json() == replacement


def test_warehouse_workbook_preserves_storage_location_parent(companies) -> None:
    base, _, manager, _, _ = companies
    path = f"{base}/imports/warehouses"
    content = _standard(
        manager,
        path,
        {"code": "BIN", "name": "Bin", "parent_warehouse_code": "ROOT"},
        {"code": "ROOT", "name": "Root warehouse"},
    )
    preview = _upload(manager, path, content)
    assert preview["status"] == "ready"
    _confirm(manager, path, preview)
    records = {row["code"]: row for row in manager.get(f"{base}/master-data/warehouse").json()}
    assert records["BIN"]["parent_warehouse_id"] == records["ROOT"]["id"]
    exported = manager.get(f"{base}/exports/warehouses")
    assert exported.status_code == 200
    workbook = load_workbook(BytesIO(exported.content), read_only=True)
    try:
        rows = list(workbook.worksheets[0].values)
        column = rows[0].index("کد انبار اصلی")
        assert next(row for row in rows[1:] if row[0] == "BIN")[column] == "ROOT"
    finally:
        workbook.close()
    legacy = Workbook()
    legacy.active.title = "Import"
    legacy.active.append(["code", "name", "branch_code", "is_active"])
    legacy.active.append(["LEGACY", "Legacy warehouse", None, "true"])
    previous = _upload(manager, path, _bytes(legacy))
    assert previous["status"] == "ready"
    _confirm(manager, path, previous)
