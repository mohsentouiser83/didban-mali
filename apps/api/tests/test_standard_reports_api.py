"""Posted ledger reports, exact exports, and disclosure boundaries."""

from io import BytesIO

from openpyxl import load_workbook

from tests.access_helpers import change_access
from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import _created, _ok, _post, books  # noqa: F401
from tests.test_period_close_packages_api import _setup_closed_books


def _report(accounting, kind):
    return _ok(
        accounting.manager.get(
            f"{accounting.base}/standard-reports/{kind}",
            params={"fiscal_year": 1405},
        )
    )


def test_statements_reconcile_after_a_posted_close_and_export_the_same_version(books):  # noqa: F811
    source, close, _ = _setup_closed_books(books)
    position = _report(books, "financial-position")
    profit = _report(books, "profit-and-loss")
    equity = _report(books, "equity-changes")
    cash = _report(books, "cash-flow")

    assert position["sections"][0]["rows"][2]["closing_irr"] == "1500"
    assert position["sections"][0]["rows"][-1]["closing_irr"] == "1500"
    assert profit["sections"][0]["rows"][-1]["change_irr"] == "500"
    assert equity["sections"][0]["rows"][2]["change_irr"] == "500"
    assert equity["sections"][0]["rows"][-1]["change_irr"] == "0"
    assert cash["sections"][0]["rows"][-1]["closing_irr"] == "1500"
    assert {item["code"] for item in cash["coverage"]} >= {
        "cash_equivalents_unverified",
        "unclassified_cash_flows",
    }

    report_path = f"{books.base}/standard-reports/profit-and-loss"
    filters = {"fiscal_year": 1405, "source_version": profit["source_version"]}
    evidence = _ok(
        books.manager.get(
            f"{report_path}/accounts/{books.chart['80207']}/evidence",
            params=filters,
        )
    )
    assert [(row["journal_id"], row["amount_irr"]) for row in evidence] == [(source["id"], "100")]
    assert evidence[0]["journal_digest"] == source["digest"]
    assert evidence[0]["journal_id"] != close["id"]
    response = books.manager.get(f"{report_path}/export", params=filters)
    assert response.status_code == 200
    output = load_workbook(BytesIO(response.content), read_only=True)
    assert [row[3] for row in output.worksheets[0].values][1:6] == [
        "600",
        "0",
        "600",
        "-100",
        "500",
    ]
    metadata_values = {row[1] for row in output.worksheets[1].values if len(row) > 1}
    assert profit["source_version"] in metadata_values
    csv = books.manager.get(f"{report_path}/export", params={**filters, "format": "csv"})
    assert csv.status_code == 200
    assert '"-100"' in csv.content.decode("utf-8-sig")
    assert (
        books.manager.get(
            f"{report_path}/export",
            params={**filters, "source_version": "0" * 64},
        ).status_code
        == 409
    )
    assert (
        books.manager.get(
            f"{books.other}/standard-reports/profit-and-loss",
            params=filters,
        ).status_code
        == 404
    )


def test_standard_catalog_and_workflows_recheck_permissions_and_report_drafts(books):  # noqa: F811
    post_zero_opening(books)
    base = f"{books.base}/standard-reports"
    _created(books.manager.post(f"{books.base}/journals", json=books.draft("pending", "100")))
    before = _report(books, "profit-and-loss")
    assert before["sections"][0]["rows"][-1]["change_irr"] == "0"
    catalog = _ok(books.manager.get(base))
    for kind in catalog:
        response = books.manager.get(f"{base}/{kind}", params={"fiscal_year": 1405})
        assert response.status_code == 200, (kind, response.text)
    posted = _created(
        books.manager.post(
            f"{books.base}/journals",
            json=books.draft("ready", "200"),
        )
    )
    _ok(_post(books, posted))
    after = _report(books, "profit-and-loss")
    assert after["sections"][0]["rows"][-1]["change_irr"] == "-200"
    assert before["source_version"] != after["source_version"]

    permissions = f"{books.base}/members/{books.manager_membership}/permissions"
    denied = _ok(
        change_access(
            books.admin,
            f"{permissions}/payroll/view",
            json={"version": 1, "effect": "deny"},
        )
    )
    assert "payroll" not in _ok(books.manager.get(base))
    assert books.manager.get(f"{base}/payroll", params={"fiscal_year": 1405}).status_code == 403
    _ok(
        change_access(
            books.admin,
            f"{permissions}/reports/export",
            json={"version": denied["member"]["version"], "effect": "deny"},
        )
    )
    assert (
        books.manager.get(
            f"{base}/financial-position/export",
            params={"fiscal_year": 1405},
        ).status_code
        == 403
    )
