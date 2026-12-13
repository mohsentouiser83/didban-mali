"""Company settings through the HTTP API: fiscal year, errors, versions, access."""

from __future__ import annotations

from datetime import date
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
            json={"email": f"{name}@example.com", "role": name},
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


def test_number_series_and_templates(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}"
    series = owner.get(f"{base}/number-series").json()
    assert [(s["fiscal_year"], s["example"], s["locked"]) for s in series] == [
        (1405, "JV-1405-000001", False)
    ]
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
    template = owner.put(
        f"{base}/document-templates/journal",
        json={"version": 0, "title": "سند روزانه", "show_logo": True, "show_tax_identity": False},
    )
    assert template.status_code == 200, template.text
    assert owner.get(f"{base}/document-templates").json()[0]["version"] == 1


def test_tax_unit_for_a_branch(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    base = f"/api/companies/{company_id}"
    branch = owner.post(f"{base}/branches", json={"code": "TEH01", "name": "Tehran"})
    assert branch.status_code == 201, branch.text
    unit = owner.put(
        f"{base}/tax-units/{branch.json()['id']}", json={"version": 0, "tax_branch_code": "001"}
    )
    assert unit.status_code == 200, unit.text
    assert [u["tax_branch_code"] for u in owner.get(f"{base}/tax-units").json()] == ["001"]


def test_viewer_reads_and_outsider_sees_nothing(company: tuple[TestClient, str]) -> None:
    owner, company_id = company
    path = f"/api/companies/{company_id}/company-settings"
    body = _editable(owner.get(path).json())
    viewer = _login("viewer@example.com")
    assert viewer.get(path).status_code == 200
    assert viewer.put(path, json={**body, "version": 1}).status_code == 403
    outsider = _login("outsider@example.com")
    assert outsider.get(path).status_code == 404
