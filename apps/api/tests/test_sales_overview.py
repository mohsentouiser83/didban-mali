"""Tests for sales overview reporting across items, counterparties, and settlement types."""

from datetime import date
from uuid import uuid4

from didban import sales_overview_service
from didban.accounting_models import Account
from didban.commercial_doc_models import CommercialDocument, CommercialDocumentLine, CommercialReturn
from didban.commercial_models import CommercialCounterparty
from didban.inventory_models import InventoryItem, InventoryWarehouse


def _seed_sales_data(db_session, test_company_context):
    company_id = test_company_context["company"].id
    period_id = test_company_context["period"].id
    actor_id = test_company_context["users"]["finance_manager"].id

    acc_inv = Account(id=str(uuid4()), company_id=company_id, code="1104", name="موجودی کالا", nature="debit")
    cp1 = CommercialCounterparty(
        id=str(uuid4()), company_id=company_id, code="C-01", name="فروشگاه بهار", type="customer", entity_kind="legal_entity"
    )
    cp2 = CommercialCounterparty(
        id=str(uuid4()), company_id=company_id, code="C-02", name="شرکت پارس", type="customer", entity_kind="legal_entity"
    )
    item1 = InventoryItem(
        id=str(uuid4()),
        company_id=company_id,
        code="ITM-01",
        name="لپ‌تاپ صنعتی",
        base_unit="دستگاه",
        item_kind="goods",
        inventory_account_id=acc_inv.id,
    )
    item2 = InventoryItem(
        id=str(uuid4()),
        company_id=company_id,
        code="SRV-01",
        name="نصب و راه‌اندازی",
        base_unit="ساعت",
        item_kind="service",
        inventory_account_id=acc_inv.id,
    )
    wh1 = InventoryWarehouse(id=str(uuid4()), company_id=company_id, code="WH-01", name="انبار مرکزی")
    wh2 = InventoryWarehouse(id=str(uuid4()), company_id=company_id, code="WH-02", name="انبار شعبه غرب")
    db_session.add_all([acc_inv, cp1, cp2, item1, item2, wh1, wh2])
    db_session.flush()

    # 1. Cash sale to cp1 (2 x item1 = 20,000,000, cost 12,000,000)
    doc_cash = CommercialDocument(
        id=str(uuid4()),
        company_id=company_id,
        number="SL-101",
        direction="sale",
        status="posted",
        issue_date=date(2026, 4, 1),
        period_id=period_id,
        counterparty_id=cp1.id,
        party_snapshot={"name": cp1.name},
        warehouse_id=wh1.id,
        gross_amount_irr="20000000",
        line_discount_total_irr="0",
        invoice_discount_irr="0",
        vat_total_irr="0",
        net_amount_irr="20000000",
        settlement_type="cash",
        cash_amount_irr="20000000",
        cheque_amount_irr="0",
        on_account_amount_irr="0",
        applied_credit_irr="0",
        actor_id=actor_id,
    )
    line_cash = CommercialDocumentLine(
        id=str(uuid4()),
        company_id=company_id,
        document_id=doc_cash.id,
        line_index=1,
        line_kind="goods",
        item_id=item1.id,
        description="لپ‌تاپ صنعتی",
        unit="دستگاه",
        quantity=2,
        unit_price_irr="10000000",
        gross_amount_irr="20000000",
        line_discount_irr="0",
        net_before_inv_disc_irr="20000000",
        allocated_invoice_discount_irr="0",
        vat_rate_pct="0",
        vat_amount_irr="0",
        net_amount_irr="20000000",
        cost_irr="12000000",
        returned_healthy_qty=0,
        returned_defective_qty=0,
    )

    # 2. On-account (credit) sale to cp2 (1 x item1 + 10 x item2 = 15,000,000, with 1,000,000 discount)
    doc_credit = CommercialDocument(
        id=str(uuid4()),
        company_id=company_id,
        number="SL-102",
        direction="sale",
        status="partially_returned",
        issue_date=date(2026, 4, 5),
        period_id=period_id,
        counterparty_id=cp2.id,
        party_snapshot={"name": cp2.name},
        warehouse_id=wh2.id,
        gross_amount_irr="16000000",
        line_discount_total_irr="1000000",
        invoice_discount_irr="0",
        vat_total_irr="0",
        net_amount_irr="15000000",
        settlement_type="on_account",
        cash_amount_irr="0",
        cheque_amount_irr="0",
        on_account_amount_irr="15000000",
        applied_credit_irr="0",
        actor_id=actor_id,
    )
    line_credit_1 = CommercialDocumentLine(
        id=str(uuid4()),
        company_id=company_id,
        document_id=doc_credit.id,
        line_index=1,
        line_kind="goods",
        item_id=item1.id,
        description="لپ‌تاپ صنعتی",
        unit="دستگاه",
        quantity=1,
        unit_price_irr="11000000",
        gross_amount_irr="11000000",
        line_discount_irr="1000000",
        net_before_inv_disc_irr="10000000",
        allocated_invoice_discount_irr="0",
        vat_rate_pct="0",
        vat_amount_irr="0",
        net_amount_irr="10000000",
        cost_irr="6000000",
        returned_healthy_qty=1,
        returned_defective_qty=0,
    )
    line_credit_2 = CommercialDocumentLine(
        id=str(uuid4()),
        company_id=company_id,
        document_id=doc_credit.id,
        line_index=2,
        line_kind="service",
        item_id=item2.id,
        description="نصب و راه‌اندازی",
        unit="ساعت",
        quantity=10,
        unit_price_irr="500000",
        gross_amount_irr="5000000",
        line_discount_irr="0",
        net_before_inv_disc_irr="5000000",
        allocated_invoice_discount_irr="0",
        vat_rate_pct="0",
        vat_amount_irr="0",
        net_amount_irr="5000000",
        cost_irr="0",
        returned_healthy_qty=0,
        returned_defective_qty=0,
    )

    ret_credit = CommercialReturn(
        id=str(uuid4()),
        company_id=company_id,
        number="SR-1",
        document_id=doc_credit.id,
        direction="sale_return",
        status="posted",
        date=date(2026, 4, 6),
        period_id=period_id,
        reason="برگشت یک دستگاه",
        total_return_amount_irr="10000000",
        vat_total_irr="0",
        invoice_balance_reduced_irr="10000000",
        credit_created_irr="0",
        actor_id=actor_id,
    )

    # 3. Mixed sale to cp1 (cash 4M + cheque 6M = 10M)
    doc_mixed = CommercialDocument(
        id=str(uuid4()),
        company_id=company_id,
        number="SL-103",
        direction="sale",
        status="posted",
        issue_date=date(2026, 4, 10),
        period_id=period_id,
        counterparty_id=cp1.id,
        party_snapshot={"name": cp1.name},
        gross_amount_irr="10000000",
        line_discount_total_irr="0",
        invoice_discount_irr="0",
        vat_total_irr="0",
        net_amount_irr="10000000",
        settlement_type="mixed",
        cash_amount_irr="4000000",
        cheque_amount_irr="6000000",
        on_account_amount_irr="0",
        applied_credit_irr="0",
        actor_id=actor_id,
    )
    line_mixed = CommercialDocumentLine(
        id=str(uuid4()),
        company_id=company_id,
        document_id=doc_mixed.id,
        line_index=1,
        line_kind="service",
        item_id=item2.id,
        description="نصب و راه‌اندازی",
        unit="ساعت",
        quantity=20,
        unit_price_irr="500000",
        gross_amount_irr="10000000",
        line_discount_irr="0",
        net_before_inv_disc_irr="10000000",
        allocated_invoice_discount_irr="0",
        vat_rate_pct="0",
        vat_amount_irr="0",
        net_amount_irr="10000000",
        cost_irr="0",
        returned_healthy_qty=0,
        returned_defective_qty=0,
    )

    # 4. Draft sale + Purchase doc (both must be excluded)
    doc_draft = CommercialDocument(
        id=str(uuid4()),
        company_id=company_id,
        number="SL-DRAFT",
        direction="sale",
        status="draft",
        issue_date=date(2026, 4, 12),
        period_id=period_id,
        counterparty_id=cp1.id,
        party_snapshot={"name": cp1.name},
        gross_amount_irr="99000000",
        net_amount_irr="99000000",
        settlement_type="cash",
        cash_amount_irr="99000000",
        actor_id=actor_id,
    )
    doc_purchase = CommercialDocument(
        id=str(uuid4()),
        company_id=company_id,
        number="PR-1",
        direction="purchase",
        status="posted",
        issue_date=date(2026, 4, 12),
        period_id=period_id,
        counterparty_id=cp1.id,
        party_snapshot={"name": cp1.name},
        gross_amount_irr="50000000",
        net_amount_irr="50000000",
        settlement_type="cash",
        cash_amount_irr="50000000",
        actor_id=actor_id,
    )

    db_session.add_all(
        [
            doc_cash,
            line_cash,
            doc_credit,
            line_credit_1,
            line_credit_2,
            ret_credit,
            doc_mixed,
            line_mixed,
            doc_draft,
            doc_purchase,
        ]
    )
    db_session.flush()
    return {"company_id": company_id, "cp1": cp1, "cp2": cp2, "item1": item1, "item2": item2, "wh1": wh1, "wh2": wh2}


def test_sales_overview_aggregates_items_counterparties_and_settlements(db_session, test_company_context):
    ctx = _seed_sales_data(db_session, test_company_context)
    report = sales_overview_service.get_sales_overview(db_session, ctx["company_id"])

    summary = report["summary"]
    assert summary["invoice_count"] == 3
    assert summary["cash_invoice_count"] == 1
    assert summary["on_account_invoice_count"] == 1
    assert summary["mixed_invoice_count"] == 1
    assert summary["gross_sales_irr"] == "46000000"
    assert summary["discount_total_irr"] == "1000000"
    assert summary["net_sales_irr"] == "45000000"
    assert summary["returns_total_irr"] == "10000000"
    assert summary["effective_net_sales_irr"] == "35000000"
    assert summary["cash_amount_irr"] == "24000000"
    assert summary["non_cash_amount_irr"] == "21000000"
    assert summary["cheque_amount_irr"] == "6000000"
    assert summary["on_account_amount_irr"] == "15000000"
    assert summary["cost_total_irr"] == "18000000"
    assert summary["gross_profit_irr"] == "27000000"

    by_item = {row["item_id"]: row for row in report["by_item"]}
    assert by_item[ctx["item1"].id]["quantity_sold"] == 3
    assert by_item[ctx["item1"].id]["quantity_returned"] == 1
    assert by_item[ctx["item1"].id]["net_quantity"] == 2
    assert by_item[ctx["item1"].id]["net_amount_irr"] == "30000000"
    assert by_item[ctx["item2"].id]["quantity_sold"] == 30
    assert by_item[ctx["item2"].id]["net_amount_irr"] == "15000000"

    by_cp = {row["counterparty_id"]: row for row in report["by_counterparty"]}
    assert by_cp[ctx["cp1"].id]["invoice_count"] == 2
    assert by_cp[ctx["cp1"].id]["net_amount_irr"] == "30000000"
    assert by_cp[ctx["cp1"].id]["cash_amount_irr"] == "24000000"
    assert by_cp[ctx["cp1"].id]["non_cash_amount_irr"] == "6000000"
    assert by_cp[ctx["cp2"].id]["returns_total_irr"] == "10000000"
    assert by_cp[ctx["cp2"].id]["open_balance_irr"] == "5000000"

    by_wh = {row["warehouse_id"]: row for row in report["by_warehouse"]}
    assert by_wh[ctx["wh1"].id]["warehouse_name"] == "انبار مرکزی"
    assert by_wh[ctx["wh1"].id]["net_amount_irr"] == "20000000"
    assert by_wh[ctx["wh2"].id]["net_amount_irr"] == "15000000"
    assert by_wh[None]["warehouse_name"] == "بدون انبار"
    assert by_wh[None]["net_amount_irr"] == "10000000"


def test_sales_overview_filters(db_session, test_company_context):
    ctx = _seed_sales_data(db_session, test_company_context)

    cash_only = sales_overview_service.get_sales_overview(db_session, ctx["company_id"], payment_mode="cash")
    assert cash_only["summary"]["invoice_count"] == 2  # cash + mixed
    assert cash_only["summary"]["cash_amount_irr"] == "24000000"

    non_cash_only = sales_overview_service.get_sales_overview(db_session, ctx["company_id"], payment_mode="non_cash")
    assert non_cash_only["summary"]["invoice_count"] == 2  # on_account + mixed
    assert non_cash_only["summary"]["non_cash_amount_irr"] == "21000000"

    item_filtered = sales_overview_service.get_sales_overview(
        db_session, ctx["company_id"], item_id=ctx["item2"].id
    )
    assert item_filtered["summary"]["invoice_count"] == 2
    assert len(item_filtered["by_item"]) == 1
    assert item_filtered["by_item"][0]["item_id"] == ctx["item2"].id

    date_filtered = sales_overview_service.get_sales_overview(
        db_session, ctx["company_id"], date_from=date(2026, 4, 5), date_to=date(2026, 4, 10)
    )
    assert date_filtered["summary"]["invoice_count"] == 2

    wh_filtered = sales_overview_service.get_sales_overview(
        db_session, ctx["company_id"], warehouse_id=ctx["wh1"].id
    )
    assert wh_filtered["summary"]["invoice_count"] == 1
    assert wh_filtered["summary"]["net_sales_irr"] == "20000000"
