"""Reconcile delivery changes, booked adjustments, and drill-through evidence."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from didban.reporting import delivery_margin, margin_variance
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.access_helpers import change_access
from tests.journal_helpers import post_zero_opening
from tests.test_access_api import _login, _member, _user
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_trade_documents_api import TradeDrafts, _created, _order, _register, _submit

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books


def _receive(source: TradeDrafts, key: str, day: str, quantity: str, value: str) -> None:
    path, _, draft = dispatch_api._receipt(
        source, key, day, (source.order_lines[0], quantity, value)
    )
    _ok(source.manager.post(f"{path}/post", json=_approval(draft)))


def _deliver(
    source: TradeDrafts,
    item: str,
    customer: str,
    key: str,
    day: str,
    quantity: str,
    price: str,
    channel: str | None = None,
) -> tuple[str, str]:
    base = f"{source.base}/trade/sale/orders"
    order = _created(
        _submit(
            source.manager,
            base,
            {
                "order_date": "2026-12-13",
                "branch_id": source.north,
                "counterparty_id": customer,
                "sales_channel_id": channel,
                "lines": [{"item_id": item, "quantity": quantity, "unit_price_irr": price}],
            },
            f"variance-order-{key}",
        )
    )
    documents = f"{base}/{order['id']}/documents/movement"
    path, document = dispatch_api._dispatch(
        source, documents, order["lines"][0]["id"], quantity, key, day=day
    )
    review = _ok(source.manager.put(path, json=dispatch_api._evidence()))
    posted = _ok(source.manager.post(f"{path}/post", json=_approval(review)))
    return document["lines"][0]["id"], posted["journal_id"]


def _book_adjustments(source: TradeDrafts) -> str:
    manager = source.manager
    accounts = {
        row["code"]: row["id"]
        for row in _ok(manager.get(f"{source.base}/chart-of-accounts/accounts"))
    }
    box = _created(
        manager.post(
            f"{source.base}/master-data/cash_box",
            json={"name": "Variance verification cashbox", "code": "VC", "currency_code": "IRR"},
        )
    )
    journal = _created(
        manager.post(
            f"{source.base}/journals",
            json={
                "request_key": "book-variance-adjustments",
                "kind": "manual",
                "document_date": "2026-12-17",
                "branch_id": source.north,
                "description": "Review discount and cost adjustment",
                "lines": [
                    {
                        "account_id": accounts["60103"],
                        "amount": "20",
                        "side": "debit",
                        "unit": "rial",
                    },
                    {
                        "account_id": accounts["70101"],
                        "amount": "7",
                        "side": "debit",
                        "unit": "rial",
                    },
                    {
                        "account_id": accounts["10101"],
                        "amount": "27",
                        "side": "credit",
                        "unit": "rial",
                        "detail1_id": box["id"],
                    },
                ],
            },
        )
    )
    posted = _ok(
        manager.post(f"{source.base}/journals/{journal['id']}/post", json=_approval(journal))
    )
    return posted["id"]


def test_variance_separates_price_volume_mix_fifo_and_booked_adjustments(
    admin: TestClient, sales_books: TradeDrafts, tmp_path: Path
) -> None:
    post_zero_opening(sales_books)
    source = sales_books
    manager, company = source.manager, source.base
    second_docs, second_lines = _order(manager, company, "purchase", source.north, "Variance B")
    second = replace(source, documents=second_docs, order_lines=second_lines)
    a, b = [
        _ok(manager.get(item.documents.removesuffix("/documents")))["lines"][0]["item_id"]
        for item in (source, second)
    ]
    _receive(source, "prior-a", "2026-12-13", "2", "200")
    _receive(second, "prior-b", "2026-12-13", "1", "200")
    _receive(source, "current-a", "2026-12-16", "3", "360")
    _receive(second, "current-b", "2026-12-16", "2", "380")
    customer = _register(manager, company, "counterparty", "Variance customer")
    channel = _register(manager, company, "sales_channel", "Retail")
    _deliver(source, a, customer, "variance-a-prior", "2026-12-15", "2", "400")
    _deliver(source, b, customer, "variance-b-prior", "2026-12-15", "1", "550")
    dispatch_line, delivery_journal = _deliver(
        source, a, customer, "variance-a-current", "2026-12-17", "3", "450", channel
    )
    _deliver(source, b, customer, "variance-b-current", "2026-12-17", "2", "520")
    adjustment_journal = _book_adjustments(source)
    params = {
        "start_date": "2026-12-17",
        "end_date": "2026-12-17",
        "comparison_start_date": "2026-12-15",
        "comparison_end_date": "2026-12-15",
        "branch_id": source.north,
    }
    ledger = _ok(manager.get(f"{company}/financial-review/margin-comparison", params=params))
    result = _ok(manager.get(ledger["delivery_variance_path"]))
    assert result["comparison"]["ledger_margin_irr"] == "950"
    assert result["current"]["delivery_margin_irr"] == "1650"
    assert result["delivery_effects_irr"] == {
        "price": "90",
        "volume": "633",
        "mix": "17",
        "unit_cost": "-40",
        "assortment": "0",
    }
    assert result["delivery_margin_change_irr"] == "700"
    assert result["booked_discount_change_irr"] == "-20"
    assert result["other_ledger_change_irr"] == "-7"
    assert result["ledger_margin_change_irr"] == ledger["gross_profit_change_irr"] == "673"
    rows = {row["item_id"]: row for row in result["items"]}
    assert rows[b]["effects"]["volume"] == {
        "irr": "233",
        "exact_numerator": "700",
        "exact_denominator": "3",
    }
    assert rows[b]["effects"]["mix"]["irr"] == "117"
    for row in rows.values():
        assert sum(
            Fraction(int(value["exact_numerator"]), int(value["exact_denominator"]))
            for value in row["effects"].values()
        ) == int(row["margin_change_irr"])
    snapshot = result["evidence_path"]
    details = _ok(manager.get(f"{snapshot}&item_id={a}&limit=1"))
    [line] = details["rows"]
    assert details["total"] == 1
    assert (line["dispatch_line_id"], line["journal_id"]) == (dispatch_line, delivery_journal)
    [posted_line] = _ok(manager.get(line["cost_path"]))["lines"]
    assert posted_line["cost_irr"] == line["cost_irr"] == "360"
    assert posted_line["layers"][0]["cost_irr"] == "360"
    previous = _ok(manager.get(f"{snapshot}&period=comparison&limit=1&offset=1"))
    assert previous["total"] == 2 and len(previous["rows"]) == 1
    sourced = _ok(manager.get(snapshot))
    assert {
        (row["kind"], row["amount_irr"])
        for row in sourced["rows"]
        if row["journal_id"] == adjustment_journal
    } == {
        ("booked_discount", "-20"),
        ("other_ledger", "-7"),
    }
    assert manager.get(snapshot.replace(result["source_version"], "0" * 64)).status_code == 409
    _check_export(manager, result, b, tmp_path)
    _check_permissions(admin, source, ledger["delivery_variance_path"], result)
    _check_profitability(source, customer, channel, dispatch_line, tmp_path)


def _check_profitability(
    source: TradeDrafts, customer: str, channel: str, dispatch_line: str, tmp_path: Path
) -> None:
    base = f"{source.base}/financial-review/profitability"
    dates = {"start_date": "2026-12-17", "end_date": "2026-12-17", "branch_id": source.north}
    grouped = _ok(source.manager.get(f"{base}/channel", params=dates))
    assert {
        row["id"]: (row["net_revenue_irr"], row["gross_profit_irr"]) for row in grouped["groups"]
    } == {channel: ("1350", "990"), None: ("1040", "660")}
    assert grouped["allocated_margin_irr"] == "1650"
    assert grouped["unallocated_ledger_irr"] == "-27"
    assert "unassigned_sales_channels" in grouped["coverage_limits"]
    retail = next(row for row in grouped["groups"] if row["id"] == channel)
    evidence = _ok(source.manager.get(retail["evidence_path"]))
    [line] = evidence["rows"]
    assert line["dispatch_line_id"] == dispatch_line and line["sales_channel_id"] == channel
    customers = _ok(source.manager.get(f"{base}/customer", params=dates))
    [row] = customers["groups"]
    assert row["id"] == customer and row["net_revenue_irr"] == "2390"
    assert row["collection"]["open_irr"] == "0"
    response = source.manager.get(grouped["export_path"])
    assert response.status_code == 200, response.text
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        _, *rows = list(workbook.worksheets[0].values)
        assert {row[1]: row[4] for row in rows} == {channel: "990", None: "660"}
        assert dict(workbook.worksheets[1].values)["ماندهٔ تخصیص‌نیافتهٔ دفتر"] == "-27"
    finally:
        workbook.close()
    pdf = source.manager.get(f"{customers['export_path']}&format=pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    (tmp_path / "customer-profitability.pdf").write_bytes(pdf.content)


def _check_permissions(admin: TestClient, source: TradeDrafts, path: str, result: dict) -> None:
    _user(admin, "margin-scope")
    membership = _member(admin, source.company, "margin-scope", "finance_manager")["member"]
    permissions = f"{source.base}/members/{membership['membership_id']}/permissions"
    denied = _ok(
        change_access(
            admin,
            f"{permissions}/inventory/view",
            json={"version": membership["version"], "effect": "deny"},
        )
    )
    restricted = _login("margin-scope@example.com")
    assert restricted.get(path).status_code == 403
    assert restricted.get(result["evidence_path"]).status_code == 403
    assert restricted.get(result["export_path"]).status_code == 403
    restored = _ok(
        change_access(
            admin,
            f"{permissions}/inventory/view",
            json={"version": denied["member"]["version"], "effect": "inherit"},
        )
    )
    _ok(
        change_access(
            admin,
            f"{permissions}/reports/export",
            json={"version": restored["member"]["version"], "effect": "deny"},
        )
    )
    assert restricted.get(path).status_code == 200
    assert restricted.get(result["export_path"]).status_code == 403


def _check_export(manager: TestClient, result: dict, fractional_item: str, tmp_path: Path) -> None:
    export = result["export_path"]
    response = manager.get(export)
    assert response.status_code == 200, response.text
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        rows, basis = [list(sheet.values) for sheet in workbook.worksheets]
    finally:
        workbook.close()
    headers, *items = rows
    assert len(items) == 2
    [item] = [row for row in items if row[1] == fractional_item]
    assert item[headers.index("اثر حجم")] == "233"
    assert item[headers.index("مقدار دقیق اثر حجم")] == "700/3"
    assert dict(basis)["تغییر سود ناخالص دفتر"] == "673"
    assert dict(basis)["اثر انگشت نسخه"] == result["source_version"]
    stale = export.replace(result["source_version"], "0" * 64)
    assert manager.get(stale).status_code == 409
    pdf = manager.get(f"{export}&format=pdf")
    assert pdf.status_code == 200, pdf.text[:150]
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")
    (tmp_path / "margin-variance.pdf").write_bytes(pdf.content)


def test_fractional_quantities_and_different_units_keep_separate_mix_cohorts() -> None:
    line = delivery_margin.Delivery(
        item_id=uuid4(),
        item_name="First item",
        unit="kg",
        quantity="0.7",
        revenue_irr="7",
        cost_irr="3",
        dispatch_id=uuid4(),
        dispatch_line_id=uuid4(),
        order_id=uuid4(),
        document_date=date(2026, 12, 15),
        journal_id=uuid4(),
        journal_version=1,
        journal_digest="0" * 64,
        document_path="/document",
        cost_path="/document/posting",
    )
    second = replace(
        line,
        item_id=uuid4(),
        item_name="Second item",
        unit="pieces",
        quantity="5",
        revenue_irr="30",
        cost_irr="20",
    )
    current = (
        replace(line, quantity="1.5", revenue_irr="18", cost_irr="6"),
        replace(second, quantity="1", revenue_irr="6", cost_irr="4"),
        replace(line, unit="packs", quantity="0.5", revenue_irr="5", cost_irr="2"),
    )
    items = {item.unit: item for item in margin_variance._items((line, second), current)}
    for unit in ("kg", "pieces"):
        assert items[unit].effects["mix"].irr == "0"
    volume = items["kg"].effects["volume"]
    assert (volume.exact_numerator, volume.exact_denominator) == ("32", "7")
    assert (items["kg"].comparison_quantity, items["kg"].current_quantity) == ("0.7", "1.5")
    assert items["packs"].state == "current_only"
    assert items["packs"].effects["price"] is None
    assert items["packs"].effects["assortment"].irr == "3"
