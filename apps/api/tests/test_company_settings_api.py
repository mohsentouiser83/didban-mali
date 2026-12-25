"""Company settings through the HTTP API: fiscal year, errors, versions, access."""

from __future__ import annotations

import hashlib
import stat
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from didban.http import company_routes

PASSPHRASE = "correct horse battery staple"
HEADERS = {"X-Didban-Request": "1"}
TIR = 4


def _client() -> TestClient:
    from didban.http.app import create_app

    return TestClient(create_app(), headers=HEADERS)


def _login(email: str) -> TestClient:
    client = _client()
    response = client.post("/api/auth/login", json={"email": email, "passphrase": PASSPHRASE})
    assert response.status_code == 200, response.text
    return client


def _editable(current: dict[str, Any]) -> dict[str, Any]:
    return {k: current[k] for k in company_routes.SettingsRequest.model_fields if k != "version"}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(company_routes, "today", lambda: date(2026, 12, 13))  # 22 Azar 1405


@pytest.fixture
def company() -> tuple[TestClient, str]:
    admin = _client()
    response = admin.post(
        "/api/setup",
        json={
            "organization_name": "Didban Test",
            "email": "admin@example.com",
            "display_name": "Admin",
            "passphrase": PASSPHRASE,
        },
    )
    assert response.status_code == 201, response.text
    for name in ("owner", "viewer", "outsider"):
        created = admin.post(
            "/api/users",
            json={"email": f"{name}@example.com", "display_name": name, "passphrase": PASSPHRASE},
        )
        assert created.status_code == 201, created.text
    created_company = admin.post("/api/companies", json={"name": "Alpha", "profile": "commercial"})
    company_id = created_company.json()["company_id"]
    for name in ("owner", "viewer"):
        added = admin.post(
            f"/api/companies/{company_id}/members",
            json={"email": f"{name}@example.com", "profile_ids": [name]},
        )
        assert added.status_code == 201, added.text
    return _login("owner@example.com"), company_id


def test_settings_round_trip_with_fiscal_year_and_versions(
    company: tuple[TestClient, str],
) -> None:
    owner, company_id = company
    path = f"/api/companies/{company_id}/company-settings"
    current = owner.get(path).json()
    assert (current["legal_name"], current["display_unit"], current["version"]) == (
        "Alpha",
        "IRR",
        1,
    )
    assert current["current_fiscal_year"] == {
        "name": 1405,
        "start": "2026-03-21",
        "end": "2027-03-20",
    }
    body = _editable(current)
    moved = owner.put(path, json={**body, "version": 1, "fiscal_year_start_month": TIR})
    assert moved.status_code == 200, moved.text
    assert moved.json()["current_fiscal_year"]["name"] == 1406
    stale = owner.put(path, json={**body, "version": 1, "phone": "021"})
    assert stale.status_code == 409
    invalid = owner.put(path, json={**body, "version": 2, "national_id": "123"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["field"] == "national_id"
    snapshot = owner.get(f"{path}/versions/1").json()
    assert snapshot["snapshot"]["fiscal_year_start_month"] == 1


def test_branch_insurance_unit_versions(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}"
    branch = owner.post(f"{base}/branches", json={"code": "TEH", "name": "Tehran"})
    assert branch.status_code == 201, branch.text
    path = f"{base}/insurance-units/{branch.json()['id']}"
    created = owner.put(path, json={"insurance_code": "۱۲۳", "version": 0})
    assert created.status_code == 200, created.text
    assert created.json()["insurance_code"] == "123"
    assert created.json()["version"] == 1
    stale = owner.put(path, json={"insurance_code": "456", "version": 0})
    assert stale.status_code == 409
    assert owner.get(f"{base}/insurance-units").json() == [created.json()]
    tax_path = f"{base}/tax-units/{branch.json()['id']}"
    tax = owner.put(tax_path, json={"tax_branch_code": "123", "version": 0})
    assert tax.status_code == 200, tax.text
    assert owner.put(path, json={"insurance_code": "456", "version": 1}).status_code == 200
    assert owner.get(tax_path).json() == tax.json()


def test_number_series(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}"
    series = owner.get(f"{base}/number-series").json()
    assert [(s["fiscal_year"], s["example"], s["locked"]) for s in series if s["configured"]] == [
        (1405, "JV-1405-000001", False)
    ]
    assert any(s["document_type"] == "sales_invoice" and not s["configured"] for s in series)
    added = owner.put(
        f"{base}/number-series/sales_invoice/1405",
        json={"version": 0, "prefix": "INV", "digits": 4},
    )
    assert added.status_code == 200, added.text
    assert added.json()["configured"] and added.json()["example"] == "INV-1405-0001"
    changed = owner.put(
        f"{base}/number-series/journal/1405", json={"version": 0, "prefix": "sj", "digits": 4}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["example"] == "SJ-1405-0001"
    unknown = owner.put(
        f"{base}/number-series/invoice/1405", json={"version": 0, "prefix": "IN", "digits": 4}
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["field"] == "document_type"
    assert owner.get(f"{base}/document-templates").status_code == 404


def test_letterhead_footer_is_versioned_and_requires_edit_access(
    company: tuple[TestClient, str]
) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}/company-settings"
    path = f"{base}/letterhead-footer"
    initial = owner.get(base).json()
    viewer = _login("viewer@example.com")
    body = {"version": initial["version"], "footer": "  پاورقی شرکت  "}
    assert viewer.put(path, json=body).status_code == 403
    response = owner.put(path, json=body)
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["letterhead_footer"] == "پاورقی شرکت"
    assert changed["legal_name"] == initial["legal_name"]
    assert owner.put(path, json=body).status_code == 409
    version = owner.get(f"{base}/versions/{changed['version']}").json()
    assert version["snapshot"]["letterhead_footer"] == "پاورقی شرکت"
    cleared = owner.put(path, json={"version": changed["version"], "footer": None})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["letterhead_footer"] is None


def test_tax_unit_for_a_branch(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}"
    branch = owner.post(f"{base}/branches", json={"code": "TEH01", "name": "Tehran"})
    assert branch.status_code == 201, branch.text
    unit = owner.put(
        f"{base}/tax-units/{branch.json()['id']}", json={"version": 0, "tax_branch_code": "001"}
    )
    assert unit.status_code == 200, unit.text
    assert (unit.json()["branch_code"], unit.json()["branch_name"]) == ("TEH01", "Tehran")
    listed = owner.get(f"{base}/tax-units").json()
    assert [(u["tax_branch_code"], u["branch_name"]) for u in listed] == [("001", "Tehran")]


def test_branch_form_saves_tax_unit_atomically(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}"
    branches = f"{base}/branches"
    tax = {
        "tax_branch_code": "\u06f0\u06f0\u06f1", "postal_code": "1234567890", "address": "Tehran",
    }
    created = owner.post(branches, json={"code": "TEH", "name": "Tehran", "tax_unit": tax})
    assert created.status_code == 201, created.text
    branch_id = created.json()["id"]
    unit_url = f"{base}/tax-units/{branch_id}"
    unit = owner.get(unit_url).json()
    assert (unit["tax_branch_code"], unit["postal_code"], unit["address"], unit["version"]) == (
        "001", "1234567890", "Tehran", 1,
    )
    duplicate = owner.post(branches, json={"code": "DUP", "name": "Duplicate", "tax_unit": tax})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["field"] == "tax_branch_code"
    assert [row["code"] for row in owner.get(branches).json()] == ["TEH"]

    updated = owner.patch(f"{branches}/{branch_id}", json={
        "version": 1, "name": "Tehran Central",
        "tax_unit": {"version": 1, **tax, "tax_branch_code": "002"},
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    assert owner.get(unit_url).json()["tax_branch_code"] == "002"
    stale = owner.patch(f"{branches}/{branch_id}", json={
        "version": 2, "name": "Stale", "tax_unit": {"version": 1, **tax},
    })
    assert stale.status_code == 409
    assert owner.get(branches).json()[0]["name"] == "Tehran Central"
    assert owner.get(unit_url).json()["version"] == 2
    changed = owner.put(unit_url, json={
        "version": 2, "tax_branch_code": "002", "address": "New address",
    })
    assert changed.status_code == 200, changed.text
    assert changed.json()["postal_code"] == "1234567890"


def test_branch_form_keeps_tax_permissions_independent(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}"
    branches = f"{base}/branches"
    profile = owner.post(f"{base}/access-profiles", json={
        "name": "Branch editor", "permissions": [
            ["branches", "view"], ["branches", "create"], ["branches", "edit"],
        ],
    })
    assert profile.status_code == 201, profile.text
    added = owner.post(f"{base}/members", json={
        "email": "outsider@example.com", "profile_ids": [profile.json()["id"]],
    })
    assert added.status_code == 201, added.text
    editor = _login("outsider@example.com")
    tax = {"tax_branch_code": "001"}
    denied = editor.post(branches, json={"code": "TEH", "name": "Tehran", "tax_unit": tax})
    assert denied.status_code == 403
    created = editor.post(branches, json={"code": "TEH", "name": "Tehran"})
    assert created.status_code == 201, created.text
    branch_id = created.json()["id"]
    unit_url = f"{base}/tax-units/{branch_id}"
    assert owner.get(unit_url).status_code == 200
    assert owner.get(unit_url).json() is None
    assert owner.put(unit_url, json={"version": 0, **tax}).status_code == 200
    assert editor.get(unit_url).status_code == 403
    assert "tax_unit" not in editor.get(branches).json()[0]
    denied = editor.patch(f"{branches}/{branch_id}", json={
        "version": 1, "name": "Renamed", "tax_unit": {"version": 1, **tax},
    })
    assert denied.status_code == 403
    assert editor.get(branches).json()[0]["name"] == "Tehran"
    renamed = editor.patch(f"{branches}/{branch_id}", json={"version": 1, "name": "Renamed"})
    assert renamed.status_code == 200, renamed.text
    assert owner.get(unit_url).json()["version"] == 1


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def private_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    from didban.settings import get_settings

    monkeypatch.setenv("DIDBAN_PRIVATE_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_logo_upload_read_and_removal(
    company: tuple[TestClient, str], private_storage: Path
) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}/company-settings"
    logo = f"{base}/logo"
    png = {"Content-Type": "image/png"}
    assert owner.get(logo).status_code == 404

    # The type comes from the bytes, the size is capped, and the version must be current.
    fake = owner.put(f"{logo}?version=1", content=b"<svg></svg>", headers=png)
    assert (fake.status_code, fake.json()["error"]["field"]) == (422, "logo")
    large = owner.put(f"{logo}?version=1", content=PNG + b"\x00" * (1024 * 1024), headers=png)
    assert (large.status_code, large.json()["error"]["field"]) == (422, "logo")
    assert owner.put(f"{logo}?version=0", content=PNG, headers=png).status_code == 409

    uploaded = owner.put(f"{logo}?version=1", content=PNG, headers=png)
    assert uploaded.status_code == 200, uploaded.text
    assert (uploaded.json()["has_logo"], uploaded.json()["version"]) == (True, 2)
    digest = hashlib.sha256(PNG).hexdigest()
    stored = private_storage / company_id / "logo" / digest
    assert stored.read_bytes() == PNG
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600

    read = owner.get(logo)
    assert (read.status_code, read.content, read.headers["content-type"]) == (200, PNG, "image/png")
    assert read.headers["cache-control"] == "private, no-cache"
    assert owner.get(logo, headers={"If-None-Match": read.headers["etag"]}).status_code == 304

    viewer = _login("viewer@example.com")
    assert viewer.get(logo).status_code == 200
    assert viewer.put(f"{logo}?version=2", content=PNG, headers=png).status_code == 403
    assert viewer.delete(f"{logo}?version=2").status_code == 403
    assert _login("outsider@example.com").get(logo).status_code == 404

    removed = owner.delete(f"{logo}?version=2")
    assert removed.status_code == 200, removed.text
    assert (removed.json()["has_logo"], removed.json()["version"]) == (False, 3)
    assert owner.get(logo).status_code == 404
    snapshot = owner.get(f"{base}/versions/2").json()["snapshot"]
    assert (snapshot["logo_sha256"], snapshot["logo_content_type"]) == (digest, "image/png")
    assert stored.exists()


def test_viewer_reads_and_outsider_sees_nothing(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    path = f"/api/companies/{company_id}/company-settings"
    body = _editable(owner.get(path).json())
    viewer = _login("viewer@example.com")
    assert viewer.get(path).status_code == 200
    assert viewer.put(path, json={**body, "version": 1}).status_code == 403
    outsider = _login("outsider@example.com")
    assert outsider.get(path).status_code == 404
