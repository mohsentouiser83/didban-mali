"""Fiscal-period lifecycle through the HTTP API and restricted database role."""

from __future__ import annotations

from itertools import pairwise

import pytest
from fastapi.testclient import TestClient

from didban.http.app import create_app

PASSPHRASE = "a local passphrase for period tests"
HEADERS = {"X-Didban-Request": "1"}


def _client() -> TestClient:
    return TestClient(create_app(), headers=HEADERS)


@pytest.fixture
def companies() -> tuple[str, str, TestClient, TestClient]:
    admin = _client()
    setup = admin.post(
        "/api/setup",
        json={
            "organization_name": "Accounting",
            "email": "admin@example.com",
            "display_name": "Admin",
            "passphrase": PASSPHRASE,
        },
    )
    assert setup.status_code == 201, setup.text
    for name in ("manager", "owner"):
        response = admin.post(
            "/api/users",
            json={"email": f"{name}@example.com", "display_name": name, "passphrase": PASSPHRASE},
        )
        assert response.status_code == 201, response.text
    company_ids = []
    for name in ("First", "Second"):
        company = admin.post("/api/companies", json={"name": name, "profile": "commercial"})
        assert company.status_code == 201, company.text
        company_ids.append(company.json()["company_id"])
    first, second = company_ids
    clients = []
    for name, role in (("manager", "finance_manager"), ("owner", "owner")):
        added = admin.post(
            f"/api/companies/{first}/members",
            json={"email": f"{name}@example.com", "profile_ids": [role]},
        )
        assert added.status_code == 201, added.text
        client = _client()
        login = client.post(
            "/api/auth/login", json={"email": f"{name}@example.com", "passphrase": PASSPHRASE}
        )
        assert login.status_code == 200, login.text
        clients.append(client)
    return first, second, clients[0], clients[1]


def _close_months(client: TestClient, base: str, year: int) -> None:
    for number in range(1, 13):
        response = client.put(
            f"{base}/{year}/months/{number}/lock",
            json={"version": 1, "is_closed": True, "reason": "Month reconciled"},
        )
        assert response.status_code == 200, response.text


def test_annual_period_lifecycle_is_versioned_and_isolated(
    companies: tuple[str, str, TestClient, TestClient],
) -> None:
    first, second, manager, owner = companies
    company_path = f"/api/companies/{first}"
    base = f"{company_path}/periods"
    settings_path = f"{company_path}/company-settings"
    assert owner.get(base).json()["periods"] == []
    assert manager.get(f"/api/companies/{second}/periods").status_code == 404

    before = manager.get(settings_path).json()
    assert before["fiscal_calendar_locked"] is False
    rejected = manager.post(base, json={"fiscal_year": 1633})
    assert rejected.status_code == 422
    assert manager.get(settings_path).json()["fiscal_calendar_locked"] is False
    created = manager.post(base, json={"fiscal_year": 1403})
    assert created.status_code == 201, created.text
    assert created.json() == {
        "fiscal_year": 1403,
        "start_date": "2024-03-20",
        "end_date": "2025-03-20",
        "is_closed": False,
        "version": 1,
    }
    assert manager.get(settings_path).json()["fiscal_calendar_locked"] is True
    assert manager.post(base, json={"fiscal_year": 1403}).json()["error"]["field"] == "fiscal_year"

    lock_url = f"{base}/1403/lock"
    lock = {"version": 1, "is_closed": True, "reason": "  Reviewed the year  "}
    assert owner.put(lock_url, json=lock).status_code == 403
    bad_reason = manager.put(lock_url, json={**lock, "reason": " "})
    assert bad_reason.status_code == 422
    assert bad_reason.json()["error"]["field"] == "reason"

    _close_months(manager, base, 1403)
    closed = manager.put(lock_url, json=lock)
    assert closed.status_code == 200, closed.text
    assert closed.json() == {**created.json(), "version": 2, "is_closed": True}
    assert manager.put(lock_url, json=lock).status_code == 409
    assert manager.put(lock_url, json={**lock, "version": 2}).status_code == 409

    reopened = manager.put(
        lock_url, json={"version": 2, "is_closed": False, "reason": "Approved adjustment"}
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json() == {**created.json(), "version": 3}
    history = owner.get(f"{base}/1403/history").json()
    actions = [
        (item["action"], item["version"], item["reason"], item["actor_name"])
        for item in history
    ]
    assert actions == [
        ("reopened", 3, "Approved adjustment", "manager"),
        ("closed", 2, "Reviewed the year", "manager"),
        ("created", 1, None, "manager"),
    ]


def test_monthly_locks_follow_the_fiscal_calendar_and_gate_the_annual_lock(
    companies: tuple[str, str, TestClient, TestClient],
) -> None:
    """D30: twelve independently audited month locks inside each fiscal year."""
    first, second, manager, owner = companies
    base = f"/api/companies/{first}/periods"
    assert manager.post(base, json={"fiscal_year": 1403}).status_code == 201
    months = owner.get(f"{base}/1403/months").json()
    assert [month["month"] for month in months] == list(range(1, 13))
    assert months[0] == {
        "fiscal_year": 1403,
        "month": 1,
        "start_date": "2024-03-20",
        "end_date": "2024-04-19",
        "is_closed": False,
        "version": 1,
    }
    assert (months[11]["start_date"], months[11]["end_date"]) == ("2025-02-19", "2025-03-20")
    assert all(
        later["start_date"] > earlier["end_date"] for earlier, later in pairwise(months)
    )
    assert manager.get(f"/api/companies/{second}/periods/1403/months").status_code == 404

    year_lock = {"version": 1, "is_closed": True, "reason": "Reviewed the year"}
    open_months = manager.put(f"{base}/1403/lock", json=year_lock)
    assert open_months.status_code == 409
    assert "every month" in open_months.json()["error"]["message"]

    month_lock = {"version": 1, "is_closed": True, "reason": "Month reconciled"}
    assert owner.put(f"{base}/1403/months/1/lock", json=month_lock).status_code == 403
    assert manager.put(f"{base}/1403/months/13/lock", json=month_lock).status_code == 422
    bad_reason = manager.put(f"{base}/1403/months/1/lock", json={**month_lock, "reason": " "})
    assert bad_reason.json()["error"]["field"] == "reason"
    _close_months(manager, base, 1403)
    assert manager.put(f"{base}/1403/months/1/lock", json=month_lock).status_code == 409
    assert manager.put(f"{base}/1403/lock", json=year_lock).status_code == 200

    month_reopen = {"version": 2, "is_closed": False, "reason": "Late invoice"}
    blocked = manager.put(f"{base}/1403/months/12/lock", json=month_reopen)
    assert blocked.status_code == 409
    assert "reopen the fiscal year" in blocked.json()["error"]["message"]
    year_reopen = {"version": 2, "is_closed": False, "reason": "Approved adjustment"}
    assert manager.put(f"{base}/1403/lock", json=year_reopen).status_code == 200
    month_reopened = manager.put(f"{base}/1403/months/12/lock", json=month_reopen)
    assert month_reopened.status_code == 200, month_reopened.text
    assert (month_reopened.json()["is_closed"], month_reopened.json()["version"]) == (False, 3)
    month_actions = [
        (item["action"], item["version"], item["reason"], item["actor_name"])
        for item in owner.get(f"{base}/1403/months/12/history").json()
    ]
    assert month_actions == [
        ("reopened", 3, "Late invoice", "manager"),
        ("closed", 2, "Month reconciled", "manager"),
        ("created", 1, None, "manager"),
    ]
