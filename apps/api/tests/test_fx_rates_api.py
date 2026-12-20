"""D20 effective-dated rates, proposals, confirmations, and immutability."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.test_access_api import _client, _company, _login, _member, _user
from tests.test_trade_documents_api import _created


@pytest.fixture
def admin() -> TestClient:
    client = _client()
    response = client.post(
        "/api/setup",
        json={
            "organization_name": "D20 test",
            "email": "admin@example.com",
            "display_name": "Admin",
            "passphrase": "correct horse battery staple",
        },
    )
    assert response.status_code == 201, response.text
    return client


def _setup(admin: TestClient) -> tuple[TestClient, TestClient, str]:
    _user(admin, "fx-manager")
    _user(admin, "fx-viewer")
    company = _company(admin, "FX company")
    _member(admin, company, "fx-manager", "finance_manager")
    _member(admin, company, "fx-viewer", "viewer")
    manager = _login("fx-manager@example.com")
    viewer = _login("fx-viewer@example.com")
    base = f"/api/companies/{company}/fx-rates"
    assert (
        admin.put(
            f"/api/companies/{company}/master-data/currencies/USD",
            json={
                "name": "US dollar",
                "default_rate_source": "approved-source",
                "version": 0,
            },
        ).status_code
        == 200
    )
    return manager, viewer, base


def _rate(manager: TestClient, base: str, day: str, value: str) -> dict:
    response = manager.post(
        f"{base}/USD",
        json={
            "effective_date": day,
            "rate_irr": value,
            "source": "approved-source",
            "source_evidence": f"Source evidence {day}",
        },
    )
    return _created(response)


def test_rates_are_versioned_and_missing_dates_propose_latest_earlier_rate(
    admin: TestClient,
) -> None:
    manager, viewer, base = _setup(admin)
    first = _rate(manager, base, "2026-04-01", "500000")
    second = _rate(manager, base, "2026-04-10", "510000")
    assert (first["version"], second["version"]) == (1, 1)

    proposal = manager.get(f"{base}/USD/proposal", params={"target_date": "2026-04-08"})
    assert proposal.status_code == 200, proposal.text
    assert proposal.json() == {
        "currency_code": "USD",
        "target_date": "2026-04-08",
        "proposed_effective_date": "2026-04-01",
        "proposed_version": 1,
        "proposed_rate_irr": "500000.0000000000",
        "proposed_source": "approved-source",
        "needs_confirmation": True,
    }

    confirmed = manager.post(
        f"{base}/USD/confirm",
        json={
            "target_date": "2026-04-08",
            "rate_effective_date": "2026-04-01",
            "rate_version": 1,
            "source": "approved-source",
            "evidence": "Authorized confirmation of the proposed earlier rate",
            "reason": "No source rate was available on the document date",
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["version"] == 1
    outdated = manager.post(
        f"{base}/USD/confirm",
        json={
            "target_date": "2026-04-12",
            "rate_effective_date": "2026-04-01",
            "rate_version": 1,
            "source": "approved-source",
            "evidence": "A later rate exists",
            "reason": "Check stale proposals",
        },
    )
    assert outdated.status_code == 422

    manual = manager.post(
        f"{base}/USD/confirm",
        json={
            "target_date": "2026-04-12",
            "rate_irr": "515000.125",
            "source": "manual-approved",
            "evidence": "Signed rate sheet",
            "reason": "Approved manual rate for missing provider coverage",
        },
    )
    assert manual.status_code == 200, manual.text
    assert manual.json()["is_manual"] is True
    assert manual.json()["rate_irr"] == "515000.1250000000"

    rates = manager.get(f"{base}/USD")
    assert rates.status_code == 200, rates.text
    assert len(rates.json()) == 3
    assert manager.get(base).json() == rates.json()
    assert manager.get(f"{base}/IRR").status_code == 422
    assert manager.get(f"{base}/EUR").status_code == 422
    assert (
        viewer.post(
            f"{base}/USD",
            json={
                "effective_date": "2026-04-20",
                "rate_irr": "520000",
                "source": "approved-source",
                "source_evidence": "not allowed",
            },
        ).status_code
        == 403
    )


def test_same_effective_date_gets_new_immutable_version(admin: TestClient) -> None:
    manager, _, base = _setup(admin)
    first = _rate(manager, base, "2026-05-01", "600000")
    second = _rate(manager, base, "2026-05-01", "610000")
    assert (first["version"], second["version"]) == (1, 2)
    rows = manager.get(f"{base}/USD").json()
    assert [(row["effective_date"], row["version"], row["rate_irr"]) for row in rows] == [
        ("2026-05-01", 2, "610000.0000000000"),
        ("2026-05-01", 1, "600000.0000000000"),
    ]
