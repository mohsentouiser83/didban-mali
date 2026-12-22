"""Verify exact opening sources through workbook review and journal approval."""

from decimal import Decimal

from tests.test_fixed_assets_api import _category, _source
from tests.test_journals_api import (
    _OPENING_DATE,
    Books,
    _create_journal,
    _created,
    _ok,
    _post,
    books,
)
from tests.test_workbook_import_api import _confirm, _standard, _upload

__all__ = ["books"]


def test_foreign_opening_invoice_revalues_and_settles_against_the_stored_balance(books: Books):
    client, base = books.manager, books.base
    party = _created(client.post(f"{base}/master-data/counterparty", json={
        "code": "FX-LEGACY", "name": "Opening foreign customer",
    }))
    currency = {"name": "US dollar", "default_rate_source": "Cutover rates", "version": 0}
    _ok(client.put(f"{base}/master-data/currencies/USD", json=currency))
    for day, rate in ((_OPENING_DATE, "400"), ("2026-04-04", "500"), ("2026-04-05", "550")):
        _created(client.post(f"{base}/fx-rates/USD", json={
            "effective_date": day, "rate_irr": rate, "source": "Cutover rates",
            "source_evidence": "Synthetic approved rates",
        }))
    box = _created(client.post(f"{base}/master-data/cash_box", json={
        "code": "FX-LEGACY-CASH", "name": "Foreign cash", "currency_code": "USD",
    }))
    body = books.draft("mixed-currency opening", "80", opening=True)
    body["lines"][0] = {
        "account_id": books.chart["10301"], "side": "debit", "amount": "800",
        "unit": "rial", "detail1_id": party["id"],
    }
    source = _ok(_post(books, _created(_create_journal(client, base, body))))
    path = f"{base}/imports/opening-foreign-invoices"
    row = {
        "reference": "FOREIGN-OPEN", "direction": "receipt", "counterparty_id": party["id"],
        "invoice_date": "2026-03-15", "amount_irr": "800", "source_journal_id": source["id"],
        "source_position": "1", "evidence": "Reviewed legacy statement", "currency_code": "USD",
        "original_amount": "2", "rate_date": _OPENING_DATE, "rate_version": "1",
    }
    invalid = _upload(client, path, _standard(client, path, {**row, "original_amount": "3"}))
    assert invalid["rows"][0]["errors"] == [{"field": "amount_irr", "code": "invalid_value"}]
    ready = _upload(client, path, _standard(client, path, row))
    [effect] = _confirm(client, path, ready)["effects"]
    invoice = effect["id"]
    root = f"{base}/fx-rates/revaluation/invoices"
    closing = {"as_of": "2026-04-04"}
    preview = _ok(client.get(root, params=closing))
    [line] = preview["lines"]
    assert (line["invoice_id"], line["before_irr"], line["after_irr"]) == (invoice, "800", "1000")
    journal = _created(client.post(root, json={**closing, "digest": preview["digest"]}))["journal"]
    _ok(_post(books, journal))
    receipts = f"{base}/settlements/receipt"
    receipt = _created(client.post(receipts, json={
        "settlement_date": "2026-04-05", "counterparty_id": party["id"],
        "instrument_kind": "cash_box", "instrument_id": box["id"], "amount_irr": "550",
        "currency_code": "USD", "original_amount": "1", "reference": "Partial cutover receipt",
        "settlement_rate_effective_date": "2026-04-05", "settlement_rate_irr": "550",
        "settlement_rate_version": 1, "settlement_rate_source": "Cutover rates",
    }, headers={"Idempotency-Key": "legacy-fx-settlement"}))
    posting = f"{receipts}/{receipt['id']}/posting"
    draft = _ok(client.put(posting, json={
        "version": None, "evidence": "Synthetic receipt",
        "allocations": [{"invoice_id": invoice, "amount_irr": "500", "original_amount": "1"}],
    }))
    assert draft["allocations"][0]["exchange_difference_irr"] == "50"
    _ok(client.post(f"{posting}/post", json={key: draft[key] for key in ("version", "digest")}))
    [balance] = _ok(client.get(f"{receipts}/open-items", params={"as_of": "2026-04-05"}))
    assert (balance["open_irr"], balance["open_original_amount"]) == ("500", "1")
    report = _ok(client.get(
        f"{base}/reconciliation/counterparty-ledger/receipt",
        params={"through_date": "2026-04-05", "counterparty_id": party["id"]},
    ))
    assert report["subledger_irr"] == report["ledger_irr"] == "500"


def test_opening_inventory_posts_and_reverses_the_exact_layer(books: Books) -> None:
    client, base = books.manager, books.base
    item = _created(
        client.post(
            f"{base}/master-data/item",
            json={
                "code": "SKU",
                "name": "Opening stock",
                "unit": "each",
            },
        )
    )
    warehouse = _created(
        client.post(
            f"{base}/master-data/warehouse",
            json={
                "code": "WH",
                "name": "Opening warehouse",
            },
        )
    )
    path = f"{base}/imports/opening-inventory"
    common = {"date": _OPENING_DATE, "amount": "1250", "unit": "rial"}
    content = _standard(
        client,
        path,
        {
            **common,
            "side": "debit",
            "account_code": "10501",
            "stock_item_id": item["id"],
            "stock_warehouse_id": warehouse["id"],
            "stock_quantity": "2.5",
        },
        {**common, "side": "credit", "account_code": "50402"},
    )
    preview = _upload(client, path, content)
    assert [row["errors"] for row in preview["rows"]] == [[], []]
    [effect] = _confirm(client, path, preview)["effects"]
    journal_path = f"{base}/journals/{effect['id']}"
    draft = _ok(client.get(journal_path))
    stock_path = f"{base}/inventory/balances"
    assert _ok(client.get(stock_path)) == []
    [review] = _ok(client.get(f"{journal_path}/opening-stock", params={"version": 1}))
    assert (review["quantity"], review["value_irr"]) == ("2.5", "1250")
    assert _post(books, {**draft, "digest": "0" * 64}).status_code == 409
    posted = _ok(_post(books, draft))
    assert _ok(_post(books, draft)) == posted
    [stock] = _ok(client.get(stock_path))
    assert (Decimal(stock["quantity"]), Decimal(stock["value_irr"])) == (Decimal("2.5"), 1250)
    reversal = _created(
        client.post(
            f"{journal_path}/corrections",
            json={
                "request_key": "reverse-opening-stock",
                "version": posted["version"],
                "digest": posted["digest"],
                "reason": "Incorrect source stock count",
            },
        )
    )
    _ok(_post(books, reversal))
    assert all(Decimal(row["quantity"]) == 0 for row in _ok(client.get(stock_path)))
    assert [row["direction"] for row in _ok(client.get(f"{base}/inventory/cardex"))] == [
        "in",
        "out",
    ]


def test_opening_assets_preview_and_confirmation_claim_posted_source_once(books: Books) -> None:
    client, base = books.manager, books.base
    category = _category(books)
    source = _source(books, "opening assets", opening=True)
    path = f"{base}/imports/opening-assets"
    row = {
        "code": "EQ-01",
        "name": "Equipment",
        "location": "Warehouse",
        "category_id": category["id"],
        "source_journal_id": source["id"],
        "acquired_on": "2025-01-01",
        "cost_position": "\u06f1",
        "cost_irr": "10000",
        "accumulated_position": "2",
        "opening_accumulated_irr": "2000",
        "in_service_on": "2025-01-02",
        "method": "straight_line",
        "life_days": "365",
        "residual_irr": "1000",
        "evidence": "Opening register",
    }
    preview = _upload(client, path, _standard(client, path, row))
    assert preview["rows"][0]["errors"] == []
    assert _ok(client.get(f"{base}/fixed-assets")) == []
    confirmed = _confirm(client, path, preview)
    assert _confirm(client, path, preview) == confirmed
    [record] = _ok(client.get(f"{base}/fixed-assets"))
    assert record["id"] == confirmed["effects"][0]["id"]
    detail = _ok(client.get(f"{base}/fixed-assets/{record['id']}"))
    assert detail["carrying_irr"] == "8000"
    duplicate = _upload(client, path, _standard(client, path, {**row, "code": "EQ-02"}))
    assert duplicate["rows"][0]["errors"] == [{"field": "cost_position", "code": "invalid_value"}]


def test_opening_check_clears_its_share_of_a_posted_line(books: Books) -> None:
    client, base = books.manager, books.base
    party = _created(
        client.post(
            f"{base}/master-data/counterparty",
            json={
                "code": "PARTY",
                "name": "Opening customer",
            },
        )
    )
    bank = _created(
        client.post(
            f"{base}/master-data/bank_account",
            json={
                "code": "BANK",
                "name": "Bank",
                "currency_code": "IRR",
            },
        )
    )
    body = books.draft("opening check evidence", "1000", opening=True)
    body["lines"][0] = {
        "account_id": books.chart["10302"],
        "side": "debit",
        "amount": "10000",
        "unit": "rial",
        "detail1_id": party["id"],
    }
    source = _ok(_post(books, _created(_create_journal(client, base, body))))
    imports = f"{base}/imports/opening-checks"
    row = {
        "reference": "LEGACY-CHECK",
        "direction": "receipt",
        "counterparty_id": party["id"],
        "instrument_date": "2026-03-19",
        "due_date": "2026-04-04",
        "amount_irr": "2500",
        "source_journal_id": source["id"],
        "source_position": "1",
        "evidence": "Check copy",
    }
    preview = _upload(client, imports, _standard(client, imports, row))
    assert preview["rows"][0]["errors"] == []
    assert _ok(client.get(f"{base}/treasury/checks")) == []
    [effect] = _confirm(client, imports, preview)["effects"]
    checks = f"{base}/treasury/checks/{effect['id']}"
    assert _ok(client.get(checks))["status"] == "outstanding"
    documents = f"{base}/treasury/documents"
    created = _created(
        client.post(
            documents,
            json={
                "kind": "check_clearance",
                "scope_id": effect["id"],
                "instrument_id": bank["id"],
                "document_date": "2026-04-04",
                "amount_irr": "2500",
                "evidence": "Bank evidence",
                "reference": "check-clearance",
            },
            headers={"Idempotency-Key": "legacy-check-clearance"},
        )
    )
    path = f"{documents}/{created['id']}"
    prepared = _ok(client.put(f"{path}/prepare", json={}))
    posted = _ok(
        client.post(
            f"{path}/post",
            json={
                "version": prepared["journal_version"],
                "digest": prepared["journal_digest"],
            },
        )
    )
    assert {(entry["account_code"], entry["amount_irr"]) for entry in posted["entries"]} == {
        ("10103", "2500"),
        ("10302", "2500"),
    }
    assert _ok(client.get(checks))["status"] == "cleared"
    reversal = client.post(
        f"{base}/journals/{source['id']}/corrections",
        json={
            "request_key": "reverse-opening-check",
            "version": source["version"],
            "digest": source["digest"],
            "reason": "Attempt to reverse after clearance",
        },
    )
    assert reversal.status_code == 409


def test_opening_invoice_ages_from_cutover_and_settles_without_a_new_sale(books: Books) -> None:
    client, base = books.manager, books.base
    party = _created(
        client.post(
            f"{base}/master-data/counterparty",
            json={
                "code": "LEGACY-CUSTOMER",
                "name": "Opening customer",
            },
        )
    )
    body = books.draft("opening receivables", "1000", opening=True)
    body["lines"][0] = {
        "account_id": books.chart["10301"],
        "side": "debit",
        "amount": "10000",
        "unit": "rial",
        "detail1_id": party["id"],
    }
    source = _ok(_post(books, _created(_create_journal(client, base, body))))
    imports = f"{base}/imports/opening-invoices"
    row = {
        "reference": "OLD-INVOICE",
        "direction": "receipt",
        "counterparty_id": party["id"],
        "invoice_date": "2026-03-15",
        "due_date": "2026-04-04",
        "amount_irr": "9500",
        "source_journal_id": source["id"],
        "source_position": "1",
        "evidence": "Invoice copy",
    }
    preview = _upload(client, imports, _standard(client, imports, row))
    assert preview["rows"][0]["errors"] == []
    [effect] = _confirm(client, imports, preview)["effects"]
    root = f"{base}/settlements/receipt"
    open_items = f"{root}/open-items"
    assert _ok(client.get(open_items, params={"as_of": "2026-03-19"})) == []
    [opened] = _ok(client.get(open_items, params={"as_of": "2026-04-04"}))
    assert (opened["invoice_id"], opened["order_id"], opened["open_irr"]) == (
        effect["id"],
        None,
        "9500",
    )
    created = _created(
        client.post(
            root,
            json={
                "settlement_date": "2026-04-05",
                "counterparty_id": party["id"],
                "instrument_kind": "cash_box",
                "instrument_id": books.cash_box_id,
                "amount_irr": "3000",
                "reference": "Receipt against migrated invoice",
            },
            headers={"Idempotency-Key": "legacy-invoice-receipt"},
        )
    )
    path = f"{root}/{created['id']}"
    draft = _ok(
        client.put(
            f"{path}/posting",
            json={
                "version": None,
                "evidence": "Cash receipt",
                "allocations": [{"invoice_id": effect["id"], "amount_irr": "3000"}],
            },
        )
    )
    assert draft["allocations"][0]["opening_invoice"] is True
    posted = _ok(
        client.post(
            f"{path}/posting/post",
            json={
                "version": draft["version"],
                "digest": draft["digest"],
            },
        )
    )
    assert posted["allocated_irr"] == "3000"
    [remaining] = _ok(client.get(open_items, params={"as_of": "2026-04-06"}))
    assert remaining["open_irr"] == "6500"
    correction = client.post(
        f"{base}/journals/{source['id']}/corrections",
        json={
            "request_key": "reverse-opening-invoice",
            "version": source["version"],
            "digest": source["digest"],
            "reason": "Attempt to reverse a settled opening item",
        },
    )
    assert correction.status_code == 409
