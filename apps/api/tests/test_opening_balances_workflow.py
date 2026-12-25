"""Verify that reviewed opening rows produce one draft and obey the posting lock."""

from __future__ import annotations

from collections.abc import Iterator
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Engine, text

from didban.http.app import create_app
from didban.persistence.migrator import MIGRATIONS_DIR
from didban.settings import get_settings
from didban.workbooks.workbook import MEDIA_TYPE
from didban.worker.runner import run_once

HEADERS = {"X-Didban-Request": "1"}
PASSPHRASE = "a local passphrase for opening balances"
YEAR = 1403
DEBIT_ACCOUNT = "10401"
CREDIT_ACCOUNT = "50402"
PERSIAN_DIGITS = str.maketrans("0123456789", "".join(chr(0x06F0 + n) for n in range(10)))


@pytest.fixture
def company(tmp_path, monkeypatch) -> Iterator[tuple[TestClient, str]]:
    monkeypatch.setenv("DIDBAN_PRIVATE_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    admin = TestClient(create_app(), headers=HEADERS)
    setup = admin.post("/api/setup", json={
        "organization_name": "Opening balances test",
        "email": "admin@example.test",
        "display_name": "Admin",
        "passphrase": PASSPHRASE,
    })
    assert setup.status_code == 201, setup.text
    identity = {"email": "manager@example.test", "passphrase": PASSPHRASE}
    assert admin.post("/api/users", json={**identity, "display_name": "Manager"}).status_code == 201
    created = admin.post("/api/companies", json={"name": "Opening", "profile": "commercial"})
    assert created.status_code == 201, created.text
    base = f"/api/companies/{created.json()['company_id']}"
    assert admin.post(
        f"{base}/members", json={"email": identity["email"], "profile_ids": ["finance_manager"]},
    ).status_code == 201
    manager = TestClient(create_app(), headers=HEADERS)
    assert manager.post("/api/auth/login", json=identity).status_code == 200
    assert manager.post(f"{base}/periods", json={"fiscal_year": YEAR}).status_code == 201
    built = manager.post(f"{base}/chart-of-accounts", json={"template_code": "commercial"})
    assert built.status_code == 201, built.text
    yield manager, base
    get_settings.cache_clear()


def _filled_template(
    client: TestClient, imports: str, *, duplicate: bool = False, external: bool = False,
    unbalanced: bool = False
) -> bytes:
    response = client.get(f"{imports}/template")
    assert response.status_code == 200, response.text
    book = load_workbook(BytesIO(response.content))
    sheet = book["Import"]
    keys = [cell.value for cell in sheet[1]]
    if external:
        sheet.title = "Legacy entries"
        sheet["A1"] = "Source date"
    common = {"date": "1403-01-01".translate(PERSIAN_DIGITS), "calendar": "jalali"}
    debit = {
        **common, "account_code": DEBIT_ACCOUNT, "side": "بدهکار",
        "amount": "100.2".translate(PERSIAN_DIGITS), "unit": "تومان",
    }
    credit = {
        **common, "account_code": CREDIT_ACCOUNT, "side": "بستانکار",
        "amount": ("1001" if unbalanced else "1002").translate(PERSIAN_DIGITS), "unit": "ریال",
    }
    for row in (debit, credit, debit) if duplicate else (debit, credit):
        sheet.append([row.get(key) for key in keys])
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def _upload(client: TestClient, imports: str, content: bytes, *, mode: str = "standard") -> str:
    response = client.post(
        imports, params={"filename": "opening.xlsx", "mode": mode}, content=content,
        headers={"Content-Type": MEDIA_TYPE},
    )
    assert response.status_code == 202, response.text
    assert run_once(batch_size=10) == 1
    return f"{imports}/{response.json()['id']}"


def _review_external_mapping(client: TestClient, entry: str) -> None:
    proposal = client.get(entry).json()
    assert proposal["status"] == "needs_mapping", proposal
    result = client.put(
        f"{entry}/mapping",
        json={
            "version": proposal["version"],
            "sheet": "Legacy entries",
            "header_row": 1,
            "columns": {field["key"]: i for i, field in enumerate(proposal["fields"], start=1)},
        },
    )
    assert result.status_code == 202, result.text
    assert run_once(batch_size=10) == 1


def _lock(client: TestClient, base: str, version: int, *, closed: bool) -> None:
    """Toggle the lock of the year's first month, where opening journals are dated (D30)."""
    response = client.put(
        f"{base}/periods/{YEAR}/months/1/lock",
        json={"version": version, "is_closed": closed, "reason": "Verified test transition"},
    )
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("mode", ["standard", "external"])
def test_confirming_opening_workbook_creates_one_draft_and_posting_rechecks_year(
    company: tuple[TestClient, str],
    mode: str,
) -> None:
    client, base = company
    imports = f"{base}/imports/opening-balances"
    content = _filled_template(client, imports, external=mode == "external")
    entry = _upload(client, imports, content, mode=mode)
    if mode == "external":
        _review_external_mapping(client, entry)
    ready = client.get(entry).json()
    assert ready["status"] == "ready", ready
    assert [row["errors"] for row in ready["rows"]] == [[], []]
    assert client.get(f"{base}/journals").json() == []
    confirmation = {"version": ready["version"]}

    # D30: a closed month blocks posting only, so the import still creates its draft.
    _lock(client, base, 1, closed=True)
    confirmed = client.post(f"{entry}/confirm", json=confirmation)
    assert confirmed.status_code == 200, confirmed.text
    _lock(client, base, 2, closed=False)
    result = confirmed.json()
    assert result["status"] == "confirmed"
    [effect] = result["effects"]
    assert (effect["resource"], effect["version"]) == ("journal", 1)
    journal_path = f"{base}/journals/{effect['id']}"
    draft = client.get(journal_path).json()
    assert draft["status"] == "draft"
    assert draft["kind"] == "opening"
    assert draft["source_kind"] == "opening-balances"
    assert draft["number"] is None
    assert draft["document_date"] == "2024-03-20"
    assert draft["total_debit_irr"] == draft["total_credit_irr"] == "1002"
    assert client.get(f"{entry}/source").content == content
    assert client.post(f"{entry}/confirm", json=confirmation).json()["effects"] == [effect]
    assert [journal["id"] for journal in client.get(f"{base}/journals").json()] == [effect["id"]]

    _lock(client, base, 3, closed=True)
    approval = {key: draft[key] for key in ("version", "digest")}
    denied = client.post(f"{journal_path}/post", json=approval)
    assert denied.status_code == 409
    assert denied.json()["error"]["message"] == "fiscal month is closed"
    assert client.get(journal_path).json()["number"] is None
    _lock(client, base, 4, closed=False)
    stale = client.post(f"{journal_path}/post", json={**approval, "digest": "0" * 64})
    assert stale.status_code == 409
    posted = client.post(f"{journal_path}/post", json=approval)
    assert posted.status_code == 200, posted.text
    assert posted.json()["status"] == "posted"
    assert posted.json()["number"] == "JV-1403-000001"
    repeated = client.post(f"{journal_path}/post", json=approval)
    assert repeated.json()["number"] == posted.json()["number"]


def test_opening_preview_marks_identical_source_rows(company: tuple[TestClient, str]) -> None:
    client, base = company
    imports = f"{base}/imports/opening-balances"
    entry = _upload(client, imports, _filled_template(client, imports, duplicate=True))
    ready = client.get(entry).json()
    assert ready["status"] == "ready", ready
    assert [row["duplicate"] for row in ready["rows"]] == [True, False, True]
    rejected = client.post(f"{entry}/confirm", json={"version": ready["version"]})
    assert rejected.status_code == 422
    assert client.get(f"{base}/journals").json() == []


def test_opening_preview_rejects_unbalanced_initial_balances(
    company: tuple[TestClient, str],
) -> None:
    client, base = company
    imports = f"{base}/imports/opening-balances"
    entry = _upload(client, imports, _filled_template(client, imports, unbalanced=True))
    ready = client.get(entry).json()
    assert ready["rows"][0]["errors"] == [{"field": None, "code": "unbalanced_opening"}]
    assert client.post(f"{entry}/confirm", json={"version": ready["version"]}).status_code == 422
    assert client.get(f"{base}/journals").json() == []


def test_migration_removes_only_monetary_opening_inputs(
    company: tuple[TestClient, str], owner_engine: Engine,
) -> None:
    client, base = company
    company_id = base.rsplit("/", 1)[-1]
    for kind in ("bank_account", "cash_box", "counterparty"):
        created = client.post(f"{base}/master-data/{kind}", json={"code": kind, "name": kind})
        assert created.status_code == 201, created.text

    migration = MIGRATIONS_DIR / "0164_remove_monetary_opening_inputs.sql"
    with owner_engine.connect() as conn:
        conn.exec_driver_sql("ALTER TABLE opening_balance_inputs ADD COLUMN balance_irr numeric")
        conn.execute(
            text("""
                INSERT INTO opening_balance_inputs
                    (company_id, fiscal_year, record_id, balance_irr, receivable_irr,
                     payable_irr, reference, updated_by)
                SELECT company_id, :year, id,
                    CASE kind WHEN 'bank_account' THEN -500 WHEN 'cash_box' THEN 0 END,
                    CASE WHEN kind = 'counterparty' THEN 120 END,
                    CASE WHEN kind = 'counterparty' THEN 50 END,
                    kind, updated_by
                FROM master_data_records WHERE company_id = :company
            """),
            {"company": company_id, "year": YEAR},
        )
        conn.exec_driver_sql(migration.read_text("utf-8"))
        remaining = conn.exec_driver_sql("SELECT * FROM opening_balance_inputs")
        assert "balance_irr" not in remaining.keys()
        row = remaining.mappings().one()
        assert (row["reference"], row["receivable_irr"], row["payable_irr"]) == (
            "counterparty", 120, 50,
        )


def _seed_legacy_opening_inputs(
    owner_engine: Engine, company_id: str, balances: list[tuple[str, int, str]],
) -> None:
    with owner_engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO opening_balance_inputs
                    (company_id, fiscal_year, record_id, receivable_irr, reference, updated_by)
                SELECT company_id, :year, id, :balance, :reference, updated_by
                FROM master_data_records WHERE company_id = :company AND id = :record
            """),
            [
                {
                    "company": company_id, "year": YEAR, "record": record_id,
                    "balance": amount, "reference": reference,
                }
                for record_id, amount, reference in balances
            ],
        )


def test_legacy_opening_inputs_are_reviewed_once_before_posting(
    company: tuple[TestClient, str], owner_engine: Engine,
) -> None:
    client, base = company
    master = f"{base}/master-data"
    party_path = f"{master}/counterparty"
    opening_path = f"{base}/journals/opening-balances/{YEAR}"
    created = client.post(party_path, json={"code": "P1", "name": "Party"})
    assert created.status_code == 201, created.text
    party = created.json()
    _seed_legacy_opening_inputs(
        owner_engine, base.rsplit("/", 1)[-1], [(party["id"], 500, "Legacy receivable")],
    )
    review = client.get(f"{opening_path}/inputs").json()
    assert [row["field"] for row in review["rows"]] == ["receivable_irr"]
    assert review["rows"][0]["issue"] is None

    zero = client.post(opening_path, json={
        "request_key": "zero", "lines": [], "zero_balance_confirmed": True,
    })
    assert zero.status_code == 409, zero.text
    accounts = client.get(f"{base}/chart-of-accounts/accounts").json()
    capital = next(a for a in accounts if a["code"] == CREDIT_ACCOUNT)["id"]
    payload = {
        "request_key": "from-records",
        "opening_inputs_token": review["token"],
        "opening_line_branches": [None],
        "lines": [
            {"account_id": capital, "side": "credit", "amount": "500", "unit": "rial"},
        ],
    }
    response = client.post(opening_path, json=payload)
    assert response.status_code == 201, response.text
    draft = response.json()
    assert draft["status"] == "draft" and draft["opening_from_records"]
    assert draft["total_debit_irr"] == draft["total_credit_irr"] == "500"
    party_line = next(line for line in draft["lines"] if line["detail1_id"] == party["id"])
    assert "Legacy receivable" in party_line["description"]
    assert client.post(opening_path, json=payload).json()["id"] == draft["id"]

    update = client.put(f"{party_path}/{party['id']}", json={
        "code": party["code"], "name": "Renamed party", "version": party["version"],
    })
    assert update.status_code == 200, update.text
    assert update.json()["version"] == party["version"] + 1
    approval = {key: draft[key] for key in ("version", "digest")}
    assert client.post(f"{base}/journals/{draft['id']}/post", json=approval).status_code == 409
    assert client.post(opening_path, json={**payload, "request_key": "stale"}).status_code == 409

    latest = client.get(f"{opening_path}/inputs").json()
    payload.update(request_key="fresh", opening_inputs_token=latest["token"])
    latest_draft = client.post(opening_path, json=payload)
    assert latest_draft.status_code == 201, latest_draft.text
    draft = latest_draft.json()
    approval = {key: draft[key] for key in ("version", "digest")}
    posted = client.post(f"{base}/journals/{draft['id']}/post", json=approval)
    assert posted.status_code == 200, posted.text
    assert posted.json()["status"] == "posted"
    assert client.get(f"{opening_path}/inputs").json()["editable"] is False


@pytest.mark.parametrize("kind", ["bank_account", "cash_box"])
def test_monetary_register_rejects_opening_inputs(
    company: tuple[TestClient, str], kind: str,
) -> None:
    client, base = company
    master = f"{base}/master-data"
    path = f"{master}/{kind}"
    data = {"code": "A1", "name": "Account"}
    opening = {"fiscal_year": YEAR, "balance_irr": "500", "reference": "Legacy"}
    assert client.post(path, json={**data, "opening_inputs": opening}).status_code == 422
    assert client.get(path).json() == []
    created = client.post(path, json=data)
    assert created.status_code == 201, created.text
    record = created.json()
    record_path = f"{path}/{record['id']}"
    update = {**data, "version": record["version"], "name": "Updated"}
    assert client.put(record_path, json={**update, "opening_inputs": opening}).status_code == 422
    assert client.get(path).json() == [record]
    assert client.put(record_path, json=update).status_code == 200
    assert client.get(f"{master}/opening-inputs/{YEAR}/{kind}").status_code == 404
    assert client.get(f"{base}/journals/opening-balances/{YEAR}/inputs").json()["rows"] == []


def test_counterparty_definition_excludes_opening_inputs(company: tuple[TestClient, str]) -> None:
    client, base = company
    master = f"{base}/master-data"
    path = f"{master}/counterparty"
    data = {
        "name": "Party", "code": "P1",
        "commercial_profile": {
            "version": 0, "role": "customer",
            "details": {
                "contacts": [{"name": "Contact"}],
                "addresses": [{"label": "Office", "address": "Street"}],
            },
        },
    }
    for field in ("receivable_irr", "payable_irr", "balance_irr"):
        result = client.post(
            path, json={**data, "opening_inputs": {"fiscal_year": YEAR, field: "50"}},
        )
        assert result.status_code == 422, result.text
    created = client.post(path, json=data)
    assert created.status_code == 201, created.text
    party = created.json()
    record_path = f"{path}/{party['id']}"
    profile = client.get(f"{record_path}/commercial-profile").json()
    assert profile["details"]["contacts"][0]["name"] == "Contact"
    assert profile["details"]["addresses"][0]["label"] == "Office"
    update = {
        **data, "version": party["version"], "commercial_profile": {**profile, "role": "supplier"},
    }
    invalid = client.put(record_path, json={**update, "opening_inputs": {"fiscal_year": YEAR}})
    assert invalid.status_code == 422, invalid.text
    assert client.put(record_path, json=update).status_code == 200
    assert client.get(f"{record_path}/commercial-profile").json()["role"] == "supplier"
    assert client.get(f"{base}/journals/opening-balances/{YEAR}/inputs").json()["rows"] == []
