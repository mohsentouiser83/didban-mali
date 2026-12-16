"""Specialized workbook imports through the HTTP and restricted-role worker entry points."""

from __future__ import annotations

from io import BytesIO
from urllib.parse import quote
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from didban.http.app import create_app
from didban.workbooks.workbook import MEDIA_TYPE
from didban.worker.runner import run_once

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
        member = admin.post(f"{base}/members", json={"email": f"{name}@example.com", "role": role})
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


def _bank_statement_fields(
    manager: TestClient, base: str, *, branch_id: str | None = None
) -> dict[str, str]:
    bank = manager.post(
        f"{base}/master-data/bank_account",
        json={
            "code": "TEST", "name": "Test bank", "currency_code": "IRR", "branch_id": branch_id
        },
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
        json={
            k: v for k, v in deposit.items() if k not in {"date", "calendar", "amount_irr"}
        } | {"value_date": "2026-04-04", "amount_irr": "1000"},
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
    base, _, manager, _, _ = companies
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


def test_opening_import_is_a_balanced_draft_with_exact_line_amounts_and_evidence(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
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
    assert manager.post(
        path, params={"filename": "items.xlsx"}, content=b"not a workbook",
        headers={"Content-Type": MEDIA_TYPE},
    ).status_code == 422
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


def test_reupload_retries_failed_worker_only_after_import_authority_returns(
    companies: tuple[str, str, TestClient, TestClient, TestClient],
) -> None:
    base, _, manager, _, _ = companies
    admin = _login("admin")
    member = next(
        row for row in admin.get(f"{base}/members").json() if row["email"] == "manager@example.com"
    )
    permission = f"{base}/members/{member['membership_id']}/permissions/items/import"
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
        admin.put(permission, json={"effect": "deny", "version": member["version"]}).status_code
        == 200
    )
    assert run_once(10) == 1
    assert manager.post(path, **upload).status_code == 403
    restored = admin.put(permission, json={"effect": "allow", "version": member["version"] + 1})
    assert restored.status_code == 200, restored.text
    failed = manager.get(f"{path}/{queued['id']}").json()
    assert failed["status"] == "failed" and failed["error"] == "access_revoked"
    replacement = _upload(manager, path, content)
    assert replacement["status"] == "ready" and replacement["id"] == queued["id"]
    assert replacement["version"] > failed["version"]
    assert manager.post(path, **upload).json() == replacement
