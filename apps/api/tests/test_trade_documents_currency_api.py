from tests import test_trade_documents_api
from tests.test_trade_documents_api import TradeDrafts, _created, _submit

admin = test_trade_documents_api.admin
drafts = test_trade_documents_api.drafts


def test_foreign_invoice_draft_preserves_currency_rate_and_irr_equivalent(
    drafts: TradeDrafts,
) -> None:
    manager = drafts.manager
    currency = f"{drafts.base}/master-data/currencies/USD"
    configured = manager.put(
        currency,
        json={"name": "US dollar", "default_rate_source": "test-source", "version": 0},
    )
    assert configured.status_code == 200, configured.text
    rate = manager.post(
        f"{drafts.base}/fx-rates/USD",
        json={
            "effective_date": "2026-04-04",
            "rate_irr": "500000",
            "source": "test-source",
            "source_evidence": "test rate sheet",
        },
    )
    assert rate.status_code == 201, rate.text
    source = drafts.order_lines[0]
    invoice = f"{drafts.documents}/invoice"
    response = _submit(
        manager,
        invoice,
        {
            "document_date": "2026-04-04",
            "warehouse_id": drafts.warehouse,
            "currency_code": "USD",
            "rate_effective_date": "2026-04-04",
            "rate_version": 1,
            "rate_irr": rate.json()["rate_irr"],
            "rate_source": "test-source",
            "lines": [
                {
                    "order_line_id": source,
                    "quantity": "2",
                    "unit_price_currency": "3.5",
                }
            ],
        },
        "foreign-invoice",
    )
    document = _created(response)
    assert {
        document["currency_code"],
        document["rate_effective_date"],
        document["rate_version"],
        document["rate_irr"],
        document["rate_source"],
        document["original_currency_amount"],
    } == {"USD", "2026-04-04", 1, "500000", "test-source", "7"}
    assert document["lines"][0]["unit_price_currency"] == "3.5"
    assert document["lines"][0]["unit_price_irr"] == "1750000"
    assert (
        _submit(
            manager,
            invoice,
            {
                "document_date": "2026-04-04",
                "warehouse_id": drafts.warehouse,
                "currency_code": "USD",
                "rate_effective_date": "2026-04-04",
                "rate_version": 1,
                "rate_irr": "600000",
                "rate_source": "test-source",
                "lines": [{"order_line_id": source, "quantity": "1", "unit_price_currency": "3.5"}],
            },
            "foreign-invoice-fake-rate",
        ).status_code
        == 422
    )
