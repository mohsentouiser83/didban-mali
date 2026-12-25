"""Saved captures survive later postings and require current permissions."""

from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from tests.access_helpers import change_access
from tests.journal_helpers import post_zero_opening
from tests.test_access_api import _login, _member, _user
from tests.test_journals_api import _created, _ok, _post, books  # noqa: F401
from tests.test_trade_orders_api import _branch
from tests.test_treasury_commitments_api import _commitment, _party


def test_persian_proposal_v1_keeps_the_period_and_needs_an_explicit_save(books):  # noqa: F811
    post_zero_opening(books)
    manager = books.manager
    base = f"{books.base}/report-studio"
    url = f"{base}/proposals"
    period = {"fiscal_year": 1405}
    expense = _created(
        manager.post(f"{books.base}/journals", json=books.draft("proposal evidence", "935"))
    )
    _ok(_post(books, expense))
    cases = (
        ("لطفاً گزارش سود و زیان را نشان بده؟", "profit-and-loss", "report", None),
        ("داشبورد فروش شناسایی‌شده بر اساس تاریخ", "sales", "dashboard", "document_date"),
        ("گزارش صورتحساب‌های ثبت‌شدهٔ خرید بر اساس شعبه", "purchase-invoices", "report", "branch_id"),
        ("گزارش صورت‌حساب‌های ثبت‌شدهٔ خرید بر اساس شعبه", "purchase-invoices", "report", "branch_id"),
    )
    for prompt, source, presentation, grouping in cases:
        body = {"text": prompt, "period": period}
        suggestion = _ok(manager.post(url, json=body))
        assert suggestion["interpretation_version"] == "1"
        definition = suggestion["definition"]
        assert definition["source"] == source and definition["presentation"] == presentation
        assert definition["period"]["fiscal_year"] == 1405
        assert definition["visibility"] == "personal" and definition["mode"] == "fixed"
        assert [widget["group_by"] for widget in definition["widgets"]] == (
            [grouping] if grouping else []
        )
        preview = _ok(manager.post(f"{base}/preview", json=definition))
        assert preview["source_version"] == suggestion["preview"]["source_version"]
        assert preview["sections"] == suggestion["preview"]["sections"]
        if source == "profit-and-loss":
            assert suggestion["preview"]["sections"][0]["rows"][-1]["change_irr"] == "-935"
    assert _ok(manager.get(base)) == []
    for prompt in (
        "سود و زیان یا جریان وجوه نقد",
        "ترازنامه بر اساس تاریخ",
        "صورتحساب‌های ثبت‌شدهٔ خرید را ثبت کن",
    ):
        assert manager.post(url, json={"text": prompt, "period": period}).status_code == 422
    payroll = {"text": "گردش ثبت‌شدهٔ حقوق و دستمزد", "period": period}
    _ok(
        change_access(
            books.admin,
            f"{books.base}/members/{books.manager_membership}/permissions/payroll/view",
            json={"version": 1, "effect": "deny"},
        )
    )
    assert manager.post(url, json=payroll).status_code == 403


def test_studio_captures_fixed_versions_and_recalculates_live_dashboards(books):  # noqa: F811
    post_zero_opening(books)
    manager, admin = books.manager, books.admin
    base = f"{books.base}/report-studio"
    payload = {
        "request_key": "test-versioned-dashboard",
        "definition": {
            "title": "Operating result",
            "source": "profit-and-loss",
            "period": {"fiscal_year": 1405},
            "presentation": "dashboard",
            "mode": "live",
            "widgets": [{"title": "Accounts", "columns": ["change_irr"]}],
        },
    }
    initial = _created(manager.post(base, json=payload))
    assert _created(manager.post(base, json=payload)) == initial
    path = f"{base}/{initial['id']}"
    assert _ok(manager.get(base))[0]["id"] == initial["id"]
    assert books.owner.get(path).status_code == 404

    posted = _created(
        manager.post(
            f"{books.base}/journals",
            json=books.draft("new expense", "200"),
        )
    )
    _ok(_post(books, posted))
    assert _ok(manager.get(f"{path}/versions/1"))["report"] == initial["report"]
    current = _ok(manager.get(path))
    assert current["report"]["sections"][0]["rows"][0]["change_irr"] == "-200"
    assert current["report"]["source_version"] != initial["report"]["source_version"]
    live_widget = _ok(manager.get(f"{path}/widgets/0/dataset"))
    assert live_widget["points"][0]["values_irr"]["change_irr"] == "-200"
    assert _ok(manager.get(f"{path}/versions/1/widgets/0/dataset"))["points"] == []
    assert manager.post(f"{path}/versions/1/approve", json={"digest": "0" * 64}).status_code == 409
    approved = _ok(manager.post(f"{path}/versions/1/approve", json={"digest": initial["digest"]}))
    assert approved["approved_by"]
    updated = _ok(manager.put(path, json={"version": 1, "definition": payload["definition"]}))
    assert updated["version"] == 2 and updated["approved_by"] is None
    evidence = _ok(manager.get(f"{path}/versions/2/widgets/0/evidence"))
    assert [row["change_irr"] for row in evidence] == ["-200"]
    assert _ok(manager.get(f"{path}/versions/1")) == approved

    permissions = f"{books.base}/members/{books.manager_membership}/permissions"
    _ok(change_access(admin, f"{permissions}/payroll/view", json={"version": 1, "effect": "deny"}))
    assert manager.get(f"{path}/versions/1/export").status_code == 403


def test_dashboard_from_saved_report_preserves_the_exact_capture(books):  # noqa: F811
    post_zero_opening(books)
    manager = books.manager
    base = f"{books.base}/report-studio"
    saved = _created(manager.post(base, json={
        "request_key": "saved-dashboard",
        "definition": {
            "title": "Operating result", "source": "profit-and-loss",
            "period": {"fiscal_year": 1405}, "visibility": "shared",
            "widgets": [{"title": "Expenses", "columns": ["change_irr"]}],
        },
    }))
    path = f"{base}/{saved['id']}"
    action = f"{path}/versions/1/dashboard"
    confirmation = {"digest": saved["digest"]}
    assert saved["can_edit"] and _ok(manager.get(base))[0]["can_edit"]
    assert books.owner.post(action, json=confirmation).status_code == 403
    assert manager.post(action, json={"digest": "0" * 64}).status_code == 409
    approved = _ok(manager.post(f"{path}/versions/1/approve", json=confirmation))
    later = _created(manager.post(f"{books.base}/journals", json=books.draft("Later", "200")))
    _ok(_post(books, later))
    fixed = _ok(manager.post(action, json=confirmation))
    assert fixed["version"] == 2 and fixed["approved_by"] is None
    assert fixed["definition"]["presentation"] == "dashboard"
    assert fixed["definition"]["mode"] == "fixed"
    assert fixed["report"] == saved["report"] == _ok(manager.get(path))["report"]
    assert _ok(manager.get(f"{path}/versions/1")) == approved
    assert manager.post(action, json=confirmation).status_code == 409
    live = _ok(manager.post(f"{path}/versions/2/dashboard", json={
        "digest": fixed["digest"], "mode": "live", "default_for_profiles": ["finance_manager"],
    }))
    assert live["report"] == saved["report"]
    assert _ok(manager.get(path))["report"]["sections"][0]["rows"][0]["change_irr"] == "-200"
    assert not _ok(manager.get(base))[0]["access_default"]
    _ok(manager.post(f"{path}/versions/3/approve", json={"digest": live["digest"]}))
    assert _ok(manager.get(base))[0]["access_default"]


def test_dashboard_captures_widget_sources_placement_and_approved_access_default(
    books,  # noqa: F811
    tmp_path: Path,
):
    post_zero_opening(books)
    manager = books.manager
    path = f"{books.base}/report-studio"
    first = {"row": 0, "column": 0, "row_span": 1, "column_span": 6}
    second = first | {"column": 6}
    definition = {
        "title": "Mixed-source dashboard",
        "source": "profit-and-loss",
        "period": {"fiscal_year": 1405},
        "visibility": "shared",
        "presentation": "dashboard",
        "mode": "live",
        "default_for_profiles": ["finance_manager"],
        "widgets": [
            {"title": "Operating result", "placement": first, "section": 0},
            {"title": "Assets", "placement": second, "source": "financial-position", "section": 0},
            {"title": "Invoices", "source": "purchase-invoices", "section": 0},
        ],
    }
    overlapping = definition | {
        "widgets": [
            definition["widgets"][0],
            definition["widgets"][1] | {"placement": first},
        ]
    }
    assert manager.post(f"{path}/preview", json=overlapping).status_code == 422
    draft = _created(manager.post(f"{books.base}/journals", json=books.draft("mixed", "321")))
    _ok(_post(books, draft))
    payload = {"request_key": "mixed-dashboard", "definition": definition}
    capture = _created(manager.post(path, json=payload))
    detail = f"{path}/{capture['id']}"
    assert _created(manager.post(path, json=payload)) == capture
    assert capture["definition"]["widgets"][1]["placement"] == second
    assert [item["kind"] for item in capture["report"]["widget_sources"]] == [
        "profit-and-loss",
        "financial-position",
        "purchase-invoices",
    ]
    assert _ok(manager.get(path))[0]["access_default"] is False
    approved = _ok(manager.post(f"{detail}/versions/1/approve", json={"digest": capture["digest"]}))
    assert _ok(manager.get(path))[0]["access_default"] is True
    pinned = _ok(manager.get(f"{detail}/versions/1/widgets/1/evidence"))
    assert pinned and any(item["closing_irr"] == "-321" for item in pinned)
    _check_widget_export(manager, detail, tmp_path)

    next_post = _created(manager.post(f"{books.base}/journals", json=books.draft("later", "100")))
    _ok(_post(books, next_post))
    live = _ok(manager.get(detail))
    assert (
        live["report"]["widget_sources"][1]["source_version"]
        != (capture["report"]["widget_sources"][1]["source_version"])
    )
    assert _ok(manager.get(f"{detail}/versions/1")) == approved
    assert _ok(manager.get(f"{detail}/versions/1/widgets/1/evidence")) == pinned

    permissions = f"{books.base}/members/{books.manager_membership}/permissions"
    _ok(
        change_access(
            books.admin, f"{permissions}/purchasing/view", json={"version": 1, "effect": "deny"}
        )
    )
    assert _ok(manager.get(path)) == []
    assert manager.get(detail).status_code == 403
    assert manager.get(f"{detail}/versions/1/export").status_code == 403
    assert manager.get(f"{detail}/versions/1/widgets/1/evidence").status_code == 403


def _check_widget_export(manager, detail: str, tmp_path: Path) -> None:
    response = manager.get(f"{detail}/versions/1/export")
    assert response.status_code == 200
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        basis = dict(workbook.worksheets[1].values)
        assert "منبع Assets" in basis and "منبع Invoices" in basis
    finally:
        workbook.close()
    pdf = manager.get(f"{detail}/versions/1/export", params={"format": "pdf"})
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF-")
    (tmp_path / "mixed-dashboard.pdf").write_bytes(pdf.content)


def test_timeline_and_map_widgets_use_dated_commitments_and_configured_branch_regions(
    books,  # noqa: F811
    tmp_path: Path,
):
    manager = books.manager
    branch = _branch(books.admin, books.base.rsplit("/", 1)[-1], "Chart branch")
    commitment = _commitment(books, _party(books), "guarantee_received", branch_id=branch)
    path = f"{books.base}/report-studio"
    definition = {
        "title": "Commitments by date and province",
        "source": "treasury-commitments",
        "presentation": "dashboard",
        "period": {"fiscal_year": 1405},
        "widgets": [
            {"title": "Maturity", "chart": "timeline", "section": 0, "columns": ["change_irr"]},
            {
                "title": "Branch exposure",
                "chart": "map",
                "section": 0,
                "columns": ["change_irr"],
                "group_by": "branch_id",
                "branch_regions": {branch: "configured-province"},
            },
            {
                "title": "Dated range",
                "chart": "range-band",
                "section": 0,
                "columns": ["change_irr", "closing_irr"],
                "formula": {
                    "left": "change_irr",
                    "right": "change_irr",
                    "operation": "add",
                    "output": "closing_irr",
                },
            },
        ],
    }
    report = _created(
        manager.post(path, json={"request_key": "geo-and-timeline", "definition": definition})
    )
    saved = f"{path}/{report['id']}/versions/1"
    timeline = _ok(manager.get(f"{saved}/widgets/0/dataset"))
    assert timeline["status"] == "ready"
    [point] = timeline["points"]
    assert point["document_date"] == commitment["document_date"]
    assert point["interval_end_date"] == commitment["maturity_date"]
    assert point["source_id"] == commitment["id"] and point["values_irr"]["change_irr"] == "1000"
    [underlying] = _ok(manager.get(f"{saved}/widgets/0/evidence"))
    assert underlying["interval_end_date"] == commitment["maturity_date"]
    geo = _ok(manager.get(f"{saved}/widgets/1/dataset"))
    assert geo["status"] == "ready" and "configured_branch_regions" in geo["limitations"]
    assert geo["points"][0]["geographic_region"] == "configured-province"
    assert geo["points"][0]["values_irr"]["change_irr"] == "1000"
    range_band = _ok(manager.get(f"{saved}/widgets/2/dataset"))
    assert range_band["status"] == "ready"
    assert range_band["points"][0]["document_date"] == commitment["document_date"]
    assert range_band["points"][0]["values_irr"] == {"change_irr": "1000", "closing_irr": "2000"}
    pdf = manager.get(f"{saved}/export", params={"format": "pdf"})
    assert pdf.status_code == 200, pdf.text
    (tmp_path / "commitment-timeline.pdf").write_bytes(pdf.content)


def test_widget_datasets_keep_zero_missing_values_and_check_chart_sources(books):  # noqa: F811
    post_zero_opening(books)
    manager = books.manager
    draft = _created(
        manager.post(
            f"{books.base}/journals",
            json=books.draft("expense for chart review", "200"),
        )
    )
    _ok(_post(books, draft))
    base = f"{books.base}/report-studio"
    definition = {
        "title": "Chart data",
        "source": "profit-and-loss",
        "period": {"fiscal_year": 1405},
        "widgets": [
            {
                "title": "Amounts",
                "chart": "column",
                "section": 0,
                "columns": ["opening_irr", "change_irr"],
            },
            {"title": "Unknown provinces", "chart": "map", "section": 0},
            {
                "title": "Missing second measure",
                "chart": "scatter",
                "section": 0,
                "columns": ["change_irr"],
            },
            {
                "title": "Range without dates",
                "chart": "range-band",
                "section": 0,
                "columns": ["opening_irr", "change_irr"],
            },
            {
                "title": "Range without second measure",
                "chart": "range-band",
                "section": 0,
                "columns": ["change_irr"],
            },
        ],
    }
    preview = _ok(manager.post(f"{base}/preview/widgets/0/dataset", json=definition))
    assert preview["status"] == "partial"
    assert preview["points"][0]["values_irr"] == {"opening_irr": None, "change_irr": "0"}
    assert preview["points"][-1]["values_irr"]["change_irr"] == "-200"
    assert (
        _ok(manager.post(f"{base}/preview/widgets/1/dataset", json=definition))["status"]
        == "incompatible"
    )
    assert (
        "additional_measures_required"
        in _ok(
            manager.post(
                f"{base}/preview/widgets/2/dataset",
                json=definition,
            )
        )["limitations"]
    )
    range_without_dates = _ok(manager.post(f"{base}/preview/widgets/3/dataset", json=definition))
    assert range_without_dates["status"] == "incompatible"
    assert "date_values_unavailable" in range_without_dates["limitations"]
    missing_range_measure = _ok(manager.post(f"{base}/preview/widgets/4/dataset", json=definition))
    assert missing_range_measure["status"] == "incompatible"
    assert "additional_measures_required" in missing_range_measure["limitations"]
    created = _created(
        manager.post(base, json={"request_key": "chart-data", "definition": definition})
    )
    later = _created(
        manager.post(f"{books.base}/journals", json=books.draft("later expense", "300"))
    )
    _ok(_post(books, later))
    path = f"{base}/{created['id']}/versions/{created['version']}/widgets/0/dataset"
    captured = _ok(manager.get(path))
    assert captured["points"] == preview["points"]
    assert captured["source_version"] == preview["source_version"]


def test_archive_report_preserves_capture_and_requires_owner_permission(books):  # noqa: F811
    base = f"{books.base}/report-studio"
    manager, owner = books.manager, books.owner
    _user(books.admin, "other-manager")
    _member(books.admin, books.base.rsplit("/", 1)[-1], "other-manager", "finance_manager")
    other = _login("other-manager@example.com")
    assert manager.delete(f"{books.base}/standard-reports/profit-and-loss").status_code == 405
    saved = _created(
        manager.post(
            base,
            json={
                "request_key": "archive-report",
                "definition": {
                    "title": "Shared report",
                    "source": "profit-and-loss",
                    "period": {"fiscal_year": 1405},
                    "visibility": "shared",
                },
            },
        )
    )
    path = f"{base}/{saved['id']}"
    assert _ok(manager.get(base))[0]["can_delete"] is True
    assert _ok(other.get(base))[0]["can_delete"] is False
    assert other.delete(f"{path}?version=1").status_code == 403
    assert owner.delete(f"{path}?version=1").status_code == 403
    revised = _ok(manager.put(path, json={"version": 1, "definition": saved["definition"]}))
    assert manager.delete(f"{path}?version=1").status_code == 409
    assert _ok(manager.delete(f"{path}?version=2")) is True
    assert _ok(manager.delete(f"{path}?version=2")) is True
    assert _ok(manager.get(base)) == []
    assert manager.get(path).status_code == 404
    assert _ok(manager.get(f"{path}/versions/1")) == saved
    assert _ok(manager.get(f"{path}/versions/2")) == revised
