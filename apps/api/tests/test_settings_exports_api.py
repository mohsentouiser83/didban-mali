"""Verify scope, permission overrides, and exact settings data in table exports."""

from __future__ import annotations

import uuid
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pytest import MonkeyPatch

from tests import test_access_api
from tests.access_helpers import change_access
from tests.test_access_api import PASSPHRASE, _client, _company, _login, _member, _user

admin = test_access_api.admin


def _rows(client: TestClient, path: str, **params: str | int) -> list[tuple]:
    result = client.get(path, params=params)
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "private, no-store"
    workbook = load_workbook(BytesIO(result.content), read_only=True)
    return list(workbook.worksheets[0].values)


def test_branch_export_is_independent_and_keeps_scope(admin: TestClient) -> None:
    _user(admin, "manager")
    _user(admin, "viewer")
    alpha = _company(admin, "Alpha")
    beta = _company(admin, "Beta")
    viewer_member = _member(admin, alpha, "viewer", "viewer")["member"]
    admin_alpha = f"/api/companies/{alpha}"
    north = admin.post(f"{admin_alpha}/branches", json={"code": "001", "name": "North"})
    assert north.status_code == 201, north.text
    assert (
        admin.post(f"{admin_alpha}/branches", json={"code": "002", "name": "South"}).status_code
        == 201
    )
    member = admin.post(
        f"{admin_alpha}/members",
        json={
            "email": "manager@example.com",
            "profile_ids": ["finance_manager"],
            "branch_scope": "selected",
            "branch_ids": [north.json()["id"]],
        },
    )
    assert member.status_code == 201, member.text
    manager = _login("manager@example.com")
    viewer = _login("viewer@example.com")
    export = f"{admin_alpha}/exports/branches"
    assert admin.get(export).status_code == 403
    assert viewer.get(export).status_code == 403
    assert viewer.get(f"{admin_alpha}/branches").status_code == 200
    assert manager.get(f"/api/companies/{beta}/exports/branches").status_code == 404
    assert _rows(manager, export)[1:] == [("001", "North", "فعال")]

    override = f"{admin_alpha}/members/{viewer_member['membership_id']}/permissions/branches"
    granted = change_access(admin, f"{override}/export", json={"version": 1, "effect": "allow"})
    assert granted.status_code == 200, granted.text
    denied = change_access(admin, f"{override}/view", json={"version": 2, "effect": "deny"})
    assert denied.status_code == 200, denied.text
    assert viewer.get(f"{admin_alpha}/branches").status_code == 403
    assert [row[0] for row in _rows(viewer, export)[1:]] == ["001", "002"]
    revoked = change_access(admin, f"{override}/export", json={"version": 3, "effect": "deny"})
    assert revoked.status_code == 200, revoked.text
    assert viewer.get(export).status_code == 403


def test_settings_exports_reuse_selected_year_and_membership(admin: TestClient) -> None:
    _user(admin, "manager")
    alpha = _company(admin, "Alpha")
    beta = _company(admin, "Beta")
    membership = _member(admin, alpha, "manager", "finance_manager")["member"]
    other_member = _member(admin, beta, "manager", "finance_manager")["member"]
    manager = _login("manager@example.com")
    base = f"/api/companies/{alpha}"
    exported = f"{base}/exports"
    created = manager.post(f"{base}/periods", json={"fiscal_year": 1405})
    assert created.status_code == 201, created.text
    for number in range(1, 13):
        month = manager.put(
            f"{base}/periods/1405/months/{number}/lock",
            json={"version": 1, "is_closed": True, "reason": "Month close"},
        )
        assert month.status_code == 200, month.text
    closed = manager.put(
        f"{base}/periods/1405/lock",
        json={"version": 1, "is_closed": True, "reason": "Reference close"},
    )
    assert closed.status_code == 200, closed.text
    assert _rows(manager, f"{exported}/periods")[1] == (1405, "بسته", "2026-03-21", "2027-03-20")
    history = _rows(manager, f"{exported}/period-history", fiscal_year=1405)
    assert [(row[1], row[3], row[4]) for row in history[1:]] == [
        ("بستن", "Reference close", 2),
        ("ایجاد", None, 1),
    ]
    assert (
        manager.get(f"{exported}/period-history", params={"fiscal_year": 1404}).status_code == 404
    )
    settings = _rows(manager, f"{exported}/number-series", fiscal_year=1407)
    assert all("-1407-" in row[1] for row in settings[1:])
    assert _rows(manager, f"{exported}/currencies")[1][0] == "IRR"
    assert manager.get(f"{exported}/document-templates").status_code == 422
    branch = manager.post(f"{base}/branches", json={"name": "North", "code": "001"})
    assert branch.status_code == 201, branch.text
    branch_id = branch.json()["id"]
    tax = manager.put(f"{base}/tax-units/{branch_id}", json={
        "version": 0, "tax_branch_code": "012", "postal_code": "1234567890", "address": "Tehran",
    })
    assert tax.status_code == 200, tax.text
    insurance = manager.put(f"{base}/insurance-units/{branch_id}", json={
        "version": 0, "insurance_code": "0045",
    })
    assert insurance.status_code == 200, insurance.text
    assert _rows(manager, f"{exported}/tax-units")[1:] == [("North", "001", "012", "Tehran")]
    assert _rows(manager, f"{exported}/insurance-units")[1:] == [("North", "001", "0045")]
    records = _rows(manager, f"{exported}/members")
    assert records[1][1] == "manager@example.com"
    permissions = _rows(
        manager, f"{exported}/member-permissions", membership_id=membership["membership_id"]
    )
    assert ("دوره‌های مالی", "خروجی", "بله", "بله", "مدیر مالی") in permissions
    profiles = _rows(manager, f"{exported}/access-profiles")
    assert {row[0] for row in profiles[1:]} == {"مدیر مالی", "مالک", "مشاور مالی", "مشاهده‌گر"}
    hidden = manager.get(
        f"{exported}/member-permissions", params={"membership_id": other_member["membership_id"]}
    )
    assert hidden.status_code == 404


def test_company_pdf_uses_letterhead_with_export_permission(
    admin: TestClient, monkeypatch: MonkeyPatch
) -> None:
    from didban.workbooks import exports, pdf

    _user(admin, "owner")
    _user(admin, "viewer")
    company = _company(admin, "Alpha")
    _member(admin, company, "owner", "owner")
    viewer_member = _member(admin, company, "viewer", "viewer")["member"]
    owner = _login("owner@example.com")
    viewer = _login("viewer@example.com")
    base = f"/api/companies/{company}"
    path = f"{base}/company-settings"
    settings = owner.get(path).json()
    updated = owner.put(
        f"{path}/letterhead-footer", json={"version": settings["version"], "footer": "Alpha footer"}
    )
    assert updated.status_code == 200, updated.text
    permissions = f"{base}/members/{viewer_member['membership_id']}/permissions"
    override = f"{permissions}/branches/export"
    granted = change_access(admin, override, json={"version": 1, "effect": "allow"})
    assert granted.status_code == 200, granted.text
    settings_view = f"{permissions}/company_settings/view"
    denied = change_access(admin, settings_view, json={"version": 2, "effect": "deny"})
    assert denied.status_code == 200, denied.text
    assert viewer.get(path).status_code == 403

    def render(
        *, company: str, kind: str, table: exports.ExportTable, title: str,
        letterhead: pdf.Letterhead | None,
    ) -> bytes:
        assert company == "Alpha"
        assert kind == "branches"
        assert table.columns and title
        assert letterhead is not None
        assert letterhead.name == "Alpha"
        assert letterhead.footer == "Alpha footer"
        return b"%PDF-1.7"

    monkeypatch.setattr(pdf, "render_pdf", render)
    response = viewer.get(f"{base}/exports/branches", params={"format": "pdf"})
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF-")


def test_audit_export_reads_all_events_through_safe_projection(admin: TestClient) -> None:
    from sqlalchemy import insert

    from didban.persistence.database import transaction
    from didban.persistence.models import AccessAuditEvent

    _user(admin, "owner")
    company = _company(admin, "Alpha")
    _member(admin, company, "owner", "owner")
    owner = _login("owner@example.com")
    company_id = uuid.UUID(company)
    events = [
        {
            "id": uuid.uuid4(),
            "company_id": company_id,
            "event": "branch.created",
            "detail": {"name": f"Branch {index}", "internal": "PRIVATE"},
        }
        for index in range(205)
    ]
    with transaction(company_id) as session:
        session.execute(insert(AccessAuditEvent), events)
    preview = owner.get(f"/api/companies/{company}/access-audit", params={"limit": 200})
    assert len(preview.json()) == 200
    rows = _rows(owner, f"/api/companies/{company}/exports/access-audit")
    assert {row[4] for row in rows[1:] if row[1] == "ساخت شعبه"} == {
        f"Branch {index}" for index in range(205)
    }
    assert all("PRIVATE" not in str(row) for row in rows)


def test_installation_user_exports_follow_current_administrator_session(
    admin: TestClient, monkeypatch: MonkeyPatch
) -> None:
    from didban.http.security import SESSION_COOKIE
    from didban.workbooks import exports, pdf

    _user(admin, "owner")
    other_admin = admin.post(
        "/api/users",
        json={
            "email": "second-admin@example.com",
            "display_name": "Second admin",
            "passphrase": PASSPHRASE,
            "is_installation_admin": True,
        },
    )
    assert other_admin.status_code == 201, other_admin.text
    company = _company(admin, "Alpha")
    _member(admin, company, "owner", "owner")
    owner = _login("owner@example.com")
    second_admin = _login("second-admin@example.com")
    export = "/api/users/export"
    visible = admin.get("/api/users")
    assert visible.status_code == 200
    expected = [("نام", "ایمیل", "سطح")]
    expected.extend(
        (
            user["display_name"],
            user["email"],
            "مدیر نصب" if user["is_installation_admin"] else "کاربر",
        )
        for user in visible.json()
    )
    assert len(expected) == 4

    assert _rows(admin, export) == expected
    assert _rows(second_admin, export) == expected
    assert owner.get(export).status_code == 403
    assert owner.get(export, params={"format": "pdf"}).status_code == 403
    assert _client().get(export).status_code == 401

    def render(
        *, company: str, kind: str, table: exports.ExportTable, title: str,
        letterhead: pdf.Letterhead | None,
    ) -> bytes:
        assert letterhead is None
        assert company == "دیدبان مالی"
        assert kind == "users"
        assert title == "کاربران نصب"
        assert [table.columns, *table.rows] == expected
        return b"%PDF-1.7"

    monkeypatch.setattr(pdf, "render_pdf", render)
    pdf_response = second_admin.get(export, params={"format": "pdf"})
    assert pdf_response.status_code == 200
    assert pdf_response.headers["content-type"] == "application/pdf"
    assert pdf_response.headers["cache-control"] == "private, no-store"
    assert pdf_response.content.startswith(b"%PDF")

    previous_session = second_admin.cookies.get(SESSION_COOKIE)
    assert previous_session
    assert second_admin.post("/api/auth/logout").status_code == 204
    revoked = _client()
    revoked.cookies.set(SESSION_COOKIE, previous_session)
    assert revoked.get(export).status_code == 401
