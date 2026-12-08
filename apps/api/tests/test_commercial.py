"""Tests for Commercial Accounting & Counterparties (ACC-03, ACC-04, ACC-05):
- ACC-03: Proforma invoice lifecycle, lines calculation, expiry, conversion to operation draft
- ACC-04: Counterparty management, credit limit control, outstanding exposure calculation
- ACC-05: Printable frozen commercial document PDF generation
- Commercial HTTP API endpoints
"""

from datetime import date, timedelta
from uuid import uuid4

import pytest

from didban import models as m
from didban.accounting_models import Account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.commercial_service import (
    add_counterparty,
    check_credit_limit,
    convert_proforma,
    create_proforma,
    delete_proforma,
    get_proforma,
    list_counterparties,
    pdf_commercial_document,
    update_counterparty,
    update_proforma,
)
from didban.errors import DomainError
from didban.inventory_service import add_item, add_warehouse, create_opening_stock_draft
from didban.posting_service import post_batch, preview


@pytest.fixture
def commercial_env(db_session):
    u = m.User(
        id=str(uuid4()),
        email="commercial_user@example.com",
        name="Commercial Tester",
        password_hash="fake",
    )
    c = m.Company(id=str(uuid4()), name="شرکت بازرگانی آزمایشی")
    membership = m.Membership(
        id=str(uuid4()),
        user_id=u.id,
        company_id=c.id,
        role="finance_manager",
        active=True,
    )
    cur_year = date.today().year
    period = m.Period(
        id=str(uuid4()),
        company_id=c.id,
        name=f"دوره مالی {cur_year}",
        start=date(cur_year, 1, 1),
        end=date(cur_year, 12, 29),
    )
    setup = CompanyAccountingSetup(company_id=c.id, mode="primary")

    cash_acc = Account(
        company_id=c.id,
        code="1010",
        name="موجودی نقد و بانک",
    )
    recv_acc = Account(
        company_id=c.id,
        code="1030",
        name="حساب‌های دریافتنی تجاری",
    )
    pay_acc = Account(
        company_id=c.id,
        code="2010",
        name="حساب‌های پرداختنی تجاری",
    )
    inv_acc = Account(
        company_id=c.id,
        code="1009",
        name="موجودی کالا",
    )
    sales_acc = Account(
        company_id=c.id,
        code="6010",
        name="فروش کالا و خدمات",
    )
    cogs_acc = Account(
        company_id=c.id,
        code="7010",
        name="بهای تمام‌شده کالای فروش‌رفته",
    )
    equity_acc = Account(
        company_id=c.id,
        code="3010",
        name="سرمایه اولیه",
    )

    db_session.add_all(
        [
            u,
            c,
            membership,
            period,
            setup,
            cash_acc,
            recv_acc,
            pay_acc,
            inv_acc,
            sales_acc,
            cogs_acc,
            equity_acc,
        ]
    )
    db_session.commit()

    wh = add_warehouse(db_session, c.id, u, {"code": "WH-COMM-1", "name": "انبار مرکزی بازرگانی"})
    it = add_item(
        db_session,
        c.id,
        u,
        {
            "code": "COMM-ITEM-01",
            "name": "کالای آزمایشی بازرگانی",
        },
    )

    return {
        "user": u,
        "company": c,
        "period": period,
        "warehouse": wh,
        "item": it,
        "accounts": {
            "cash": cash_acc,
            "receivable": recv_acc,
            "payable": pay_acc,
            "inventory": inv_acc,
            "sales": sales_acc,
            "cogs": cogs_acc,
            "equity": equity_acc,
        },
    }


def test_counterparty_crud_and_credit_limit(commercial_env, db_session):
    c_id = commercial_env["company"].id
    user = commercial_env["user"]

    payload = {
        "code": "CUST-001",
        "name": "مشتری الف",
        "national_id": "10101010101",
        "economic_code": "411111111111",
        "phone": "02188888888",
        "credit_limit_irr": "50000000",
        "active": True,
    }
    cp = add_counterparty(db_session, c_id, user, payload)
    assert cp["id"] is not None
    assert cp["name"] == "مشتری الف"
    assert cp["credit_limit_irr"] == "50000000"

    # Client codes cannot override the configured sequence.
    second = add_counterparty(db_session, c_id, user, payload | {"name": "طرف دیگر"})
    assert cp["code"] == "001"
    assert second["code"] == "002"

    # Update
    update_payload = {"credit_limit_irr": "80000000", "phone": "02199999999"}
    updated = update_counterparty(db_session, c_id, user, cp["id"], update_payload, version=cp["version"])
    assert updated["credit_limit_irr"] == "80000000"
    assert updated["phone"] == "02199999999"

    # List
    parties = list_counterparties(db_session, c_id, user, search="مشتری")
    assert parties["total"] == 1
    assert parties["items"][0]["code"] == cp["code"]

    # Credit limit check (no outstanding invoices yet -> passes for 30M)
    check_credit_limit(db_session, c_id, user, cp["code"], "30000000")

    # Exceeding credit limit (80M limit vs 90M requested)
    with pytest.raises(DomainError) as exc:
        check_credit_limit(db_session, c_id, user, cp["code"], "90000000")
    assert exc.value.code == "credit_limit_exceeded"

    # With authorized override and reason, it succeeds
    check_credit_limit(
        db_session,
        c_id,
        user,
        cp["code"],
        "90000000",
        allow_override=True,
        override_reason="تاییدیه کتبی مدیریت مالی",
    )


    cleared = update_counterparty(
        db_session, c_id, user, cp["id"],
        {"credit_limit_irr": None, "phone": None},
        version=updated["version"],
    )
    assert cleared["credit_limit_irr"] is None
    assert cleared["phone"] is None
    assert cleared["national_id"] == payload["national_id"]


def test_direct_sales_recheck_credit_for_batch_and_unlinked_journal(commercial_env, db_session):
    from didban.operation_service import create

    company = commercial_env["company"].id
    user = commercial_env["user"]
    counterparty = add_counterparty(
        db_session, company, user, {"code": "CAP-TEST", "name": "مشتری", "credit_limit_irr": "1000"},
    )
    accounts = commercial_env["accounts"]
    payload = {
        "kind": "sale_service",
        "period_id": commercial_env["period"].id,
        "date": date.today(),
        "party_id": counterparty["code"],
        "description": "فروش آزمایشی",
        "unit": "IRR",
        "amounts": {"amount": "600"},
        "accounts": {"trade_receivable": accounts["receivable"].id, "service_revenue": accounts["sales"].id},
    }
    one = create(db_session, company, user, payload | {"source_reference": "SALE-1"})
    two = create(db_session, company, user, payload | {"source_reference": "SALE-2"})
    previews = [preview(db_session, company, user, row["draft"]["id"]) for row in (one, two)]
    with pytest.raises(DomainError, match="سقف") as exc:
        post_batch(db_session, company, user, previews)
    assert exc.value.code == "credit_limit_exceeded"
    post_batch(db_session, company, user, previews[:1])
    with pytest.raises(DomainError) as exc:
        post_batch(db_session, company, user, previews[1:])
    assert exc.value.code == "credit_limit_exceeded"
    unchanged = update_counterparty(
        db_session, company, user, counterparty["id"], {"code": "MOVED"}, counterparty["version"]
    )
    assert unchanged["code"] == counterparty["code"]


def test_proforma_lifecycle_and_conversion(commercial_env, db_session):
    c_id = commercial_env["company"].id
    user = commercial_env["user"]
    item = commercial_env["item"]
    wh = commercial_env["warehouse"]
    period = commercial_env["period"]
    accs = commercial_env["accounts"]

    cp = add_counterparty(
        db_session,
        c_id,
        user,
        {"code": "CUST-002", "name": "مشتری ب", "credit_limit_irr": "200000000"},
    )

    today = date.today()
    proforma_payload = {
        "number": "PF-1403-001",
        "direction": "sale",
        "date": today,
        "expiry_date": today + timedelta(days=30),
        "party_id": cp["code"],
        "currency": "IRR",
        "lines": [
            {
                "item_id": item["id"],
                "description": "کالای شماره ۱",
                "quantity": 10,
                "unit_price": "1000000",
                "discount": "500000",
            }
        ],
        "terms": "نقدی یا اعتباری ۳۰ روزه",
    }

    pf = create_proforma(db_session, c_id, user, proforma_payload)
    assert pf["number"] == "001"
    assert pf["total_amount"] == "9500000"
    assert pf["status"] == "issued"

    # A repeated client number still receives the next server number.
    second = create_proforma(db_session, c_id, user, proforma_payload)
    assert second["number"] == "002"

    # Ensure warehouse has stock for sale
    opening = create_opening_stock_draft(
        db_session,
        c_id,
        user,
        {
            "item_id": item["id"],
            "warehouse_id": wh["id"],
            "quantity": 50,
            "unit_price": "600000",
            "unit": "IRR",
            "period_id": period.id,
            "source_reference": "OPEN-001",
            "equity_account_id": accs["equity"].id,
        },
    )
    draft_id = opening["draft"]["id"]
    prev = preview(db_session, c_id, user, draft_id)
    post_batch(
        db_session,
        c_id,
        user,
        [
            {
                "draft_id": prev["draft_id"],
                "expected_version": prev["expected_version"],
                "digest": prev["digest"],
            }
        ],
    )

    # Convert proforma to operation draft
    conv_payload = {
        "warehouse_id": wh["id"],
        "period_id": period.id,
        "source_reference": "CONV-001",
        "counterparty_account_id": accs["receivable"].id,
        "revenue_account_id": accs["sales"].id,
        "cost_account_id": accs["cogs"].id,
    }
    # Multi-line and discounted proforma converts to conversion_pending, restores to issued on discard,
    # and transitions to converted only on human draft posting.
    conv_result = convert_proforma(db_session, c_id, user, pf["id"], pf["version"], conv_payload)
    assert conv_result["operation_id"] is not None
    assert conv_result["proforma_id"] == pf["id"]

    refreshed_pf = get_proforma(db_session, c_id, pf["id"])
    assert refreshed_pf["status"] == "conversion_pending"
    assert refreshed_pf["converted_operation_id"] == conv_result["operation_id"]

    # Second conversion attempt while draft is pending must fail
    with pytest.raises(DomainError) as exc2:
        convert_proforma(db_session, c_id, user, pf["id"], refreshed_pf["version"], conv_payload)
    assert exc2.value.code == "proforma_not_convertible"

    # Discard draft restores issued state
    from didban.posting_service import discard_draft

    discard_draft(db_session, c_id, user, conv_result["draft"]["id"], "تست بازیابی", conv_result["draft"]["version"])
    restored_pf = get_proforma(db_session, c_id, pf["id"])
    assert restored_pf["status"] == "issued"
    assert restored_pf["converted_operation_id"] is None

    # Re-convert with 2 lines and post to reach converted
    second_line = {**proforma_payload["lines"][0], "discount": "0"}
    pf = update_proforma(
        db_session, c_id, user, pf["id"], {"lines": [second_line, second_line]}, restored_pf["version"],
    )
    conv_result = convert_proforma(db_session, c_id, user, pf["id"], pf["version"], conv_payload)
    conv_prev = preview(db_session, c_id, user, conv_result["draft"]["id"])
    post_batch(
        db_session,
        c_id,
        user,
        [{
            "draft_id": conv_result["draft"]["id"],
            "expected_version": conv_prev["expected_version"],
            "digest": conv_prev["digest"],
        }],
    )
    final_pf = get_proforma(db_session, c_id, pf["id"])
    assert final_pf["status"] == "converted"

    # Test expired proforma
    expired_payload = {
        "number": "PF-EXPIRED-001",
        "direction": "sale",
        "date": date(2025, 1, 1),
        "expiry_date": date(2025, 2, 1),
        "party_id": cp["code"],
        "currency": "IRR",
        "lines": [
            {
                "item_id": item["id"],
                "description": "کالای منقضی",
                "quantity": 1,
                "unit_price": "100000",
            }
        ],
    }
    exp_pf = create_proforma(db_session, c_id, user, expired_payload)
    with pytest.raises(DomainError) as exp_exc:
        convert_proforma(db_session, c_id, user, exp_pf["id"], exp_pf["version"], conv_payload)
    assert exp_exc.value.code == "proforma_expired"


def test_commercial_document_pdf(commercial_env, db_session):
    c_id = commercial_env["company"].id
    user = commercial_env["user"]
    item = commercial_env["item"]

    cp = add_counterparty(
        db_session,
        c_id,
        user,
        {"code": "CUST-003", "name": "شرکت خریدار نمونه"},
    )

    today = date(2024, 6, 1)
    proforma_payload = {
        "number": "PF-1403-002",
        "direction": "sale",
        "date": today,
        "party_id": cp["code"],
        "lines": [
            {
                "item_id": item["id"],
                "description": "ارائه کالای تستی",
                "quantity": 5,
                "unit_price": "2000000",
                "discount": "0",
            }
        ],
    }
    pf = create_proforma(db_session, c_id, user, proforma_payload)

    pdf_bytes = pdf_commercial_document(pf, company_name=commercial_env["company"].name)
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_catalogue_codes_follow_company_patterns_and_stay_fixed(commercial_env, db_session):
    from sqlalchemy import select

    from didban.inventory_service import update_item, update_warehouse
    from didban.numbering_models import NumberingSystem
    from didban.numbering_service import ensure_defaults

    company = commercial_env["company"].id
    user = commercial_env["user"]
    ensure_defaults(db_session, company)
    for entity in ("counterparty", "proforma_invoice", "inventory_item", "inventory_warehouse"):
        rule = db_session.scalar(select(NumberingSystem).where(
            NumberingSystem.company_id == company, NumberingSystem.entity_type == entity,
        ))
        rule.prefix = f"{entity}-"
        rule.current_number = 7
        rule.padding = 4
        rule.suffix = "-X"
    db_session.flush()

    cp = add_counterparty(db_session, company, user, {"name": "مشتری الگو"})
    assert cp["code"] == "counterparty-0007-X"
    item = add_item(db_session, company, user, {
        "name": "کالای الگو",
    })
    assert item["code"] == "inventory_item-0007-X"
    wh = add_warehouse(db_session, company, user, {"name": "انبار الگو"})
    assert wh["code"] == "inventory_warehouse-0007-X"
    pf = create_proforma(db_session, company, user, {
        "date": date.today(), "party_id": cp["id"],
        "lines": [{"description": "خدمت", "quantity": 1, "unit_price": "100"}],
    })
    assert pf["number"] == "proforma_invoice-0007-X"
    assert update_proforma(db_session, company, user, pf["id"], {"number": "MANUAL"})["number"] == pf["number"]
    assert update_item(db_session, company, user, item["id"], {"code": "MANUAL"})["code"] == item["code"]
    assert update_warehouse(db_session, company, user, wh["id"], {"code": "MANUAL"})["code"] == wh["code"]


@pytest.mark.parametrize("party_type", ["supplier", "customer", "employee", "other"])
def test_counterparty_type_persists(commercial_env, db_session, party_type):
    company = commercial_env["company"].id
    user = commercial_env["user"]
    row = add_counterparty(db_session, company, user, {"name": "طرف‌حساب", "type": party_type})
    assert row["type"] == party_type
    updated = update_counterparty(db_session, company, user, row["id"], {"type": "other"}, row["version"])
    assert updated["type"] == "other"
    assert list_counterparties(db_session, company, user)["items"][0]["type"] == "other"


@pytest.mark.parametrize("bad_type", ["", "vendor", "customer,supplier", None])
def test_counterparty_type_rejects_invalid_input(bad_type):
    from pydantic import ValidationError

    from didban.commercial_schemas import CounterpartyInput, UpdateCounterpartyInput

    with pytest.raises(ValidationError):
        CounterpartyInput(name="طرف‌حساب", type=bad_type)
    with pytest.raises(ValidationError):
        UpdateCounterpartyInput(type=bad_type)


def test_new_counterparty_requires_type():
    from pydantic import ValidationError

    from didban.commercial_schemas import CounterpartyInput, UpdateCounterpartyInput

    with pytest.raises(ValidationError):
        CounterpartyInput(name="طرف‌حساب")
    assert "type" not in UpdateCounterpartyInput(name="نام جدید").model_dump(exclude_unset=True)


def test_counterparty_type_upgrade_preserves_existing_rows(tmp_path, monkeypatch):
    from sqlalchemy import MetaData, create_engine, select

    from didban import db as database
    from didban.commercial_models import CommercialCounterparty

    engine = create_engine(f"sqlite:///{tmp_path / 'upgrade.db'}")
    old_metadata = MetaData()
    for table in m.Base.metadata.sorted_tables:
        table.to_metadata(old_metadata)
    old_parties = old_metadata.tables["commercial_counterparties"]
    old_parties._columns.remove(old_parties.c.type)
    old_parties.constraints = {
        constraint for constraint in old_parties.constraints
        if constraint.name != "counterparty_type_valid"
    }
    old_metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(old_parties.insert().values(
            id="existing-party", company_id="existing-company", code="001", name="طرف قبلی",
        ))
    monkeypatch.setattr(database, "engine", engine)
    database.migrate_schema()
    database.initialize()  # The additive upgrade is safe on restart.
    with engine.begin() as connection:
        row = connection.execute(select(CommercialCounterparty.__table__)).mappings().one()
        assert row["name"] == "طرف قبلی"
        assert row["code"] == "001"
        assert row["type"] == "other"
    engine.dispose()


def test_acc03_multiline_discounted_mixed_proforma_conversion_and_failure_preservation(commercial_env, db_session):
    """ACC-03: two lines (goods+service), line+invoice discount, discount_account_id, mixed settlement, and failure preservation."""
    c_id = commercial_env["company"].id
    user = commercial_env["user"]
    period = commercial_env["period"]
    wh = commercial_env["warehouse"]
    item = commercial_env["item"]
    accs = commercial_env["accounts"]

    cheque_acc = Account(company_id=c_id, code="1040", name="اسناد دریافتنی")
    disc_acc = Account(company_id=c_id, code="6020", name="تخفیفات فروش")
    db_session.add_all([cheque_acc, disc_acc])
    db_session.commit()

    # Opening stock for item
    from didban.inventory_service import create_opening_stock_draft

    op_draft = create_opening_stock_draft(
        db_session,
        c_id,
        user,
        {
            "period_id": period.id,
            "date": date.today(),
            "warehouse_id": wh["id"],
            "item_id": item["id"],
            "quantity": 10,
            "unit_price": "100000",
            "equity_account_id": accs["equity"].id,
        },
    )
    op_prev = preview(db_session, c_id, user, op_draft["draft"]["id"])
    post_batch(
        db_session,
        c_id,
        user,
        [{"draft_id": op_draft["draft"]["id"], "expected_version": op_prev["expected_version"], "digest": op_prev["digest"]}],
    )

    cp = add_counterparty(
        db_session,
        c_id,
        user,
        {"name": "مشتری چندقلمی", "type": "customer", "credit_limit_irr": "200000"},
    )

    # Line 1: 2 * 200,000 - 50,000 = 350,000 (goods)
    # Line 2: 1 * 150,000 - 0 = 150,000 (service)
    # Invoice discount: 50,000 -> net total = 450,000
    pf = create_proforma(
        db_session,
        c_id,
        user,
        {
            "direction": "sale",
            "date": date.today(),
            "party_id": cp["id"],
            "currency": "IRR",
            "invoice_discount": "50000",
            "lines": [
                {
                    "line_kind": "goods",
                    "item_id": item["id"],
                    "description": "کالای اول",
                    "quantity": 2,
                    "unit_price": "200000",
                    "discount": "50000",
                },
                {
                    "line_kind": "service",
                    "description": "نصب و راه‌اندازی",
                    "quantity": 1,
                    "unit_price": "150000",
                    "discount": "0",
                },
            ],
        },
    )
    assert pf["total_amount"] == "450000"

    # Failed conversion (on_account 300,000 > credit_limit 200,000) must preserve issued status
    bad_payload = {
        "period_id": period.id,
        "warehouse_id": wh["id"],
        "settlement_type": "mixed",
        "cash_amount": "150000",
        "cheque_amount": "0",
        "on_account_amount": "300000",
        "counterparty_account_id": accs["receivable"].id,
        "revenue_account_id": accs["sales"].id,
        "service_revenue_account_id": accs["sales"].id,
        "discount_account_id": disc_acc.id,
        "cost_account_id": accs["cogs"].id,
        "cash_account_id": accs["cash"].id,
    }
    with pytest.raises(DomainError) as credit_exc:
        convert_proforma(db_session, c_id, user, pf["id"], pf["version"], bad_payload)
    assert credit_exc.value.code == "credit_limit_exceeded"
    still_issued = get_proforma(db_session, c_id, pf["id"])
    assert still_issued["status"] == "issued"
    assert still_issued["converted_operation_id"] is None

    # Valid mixed conversion: 150,000 cash + 100,000 cheque + 200,000 on_account = 450,000
    good_payload = {
        **bad_payload,
        "cash_amount": "150000",
        "cheque_amount": "100000",
        "on_account_amount": "200000",
        "cheque_account_id": cheque_acc.id,
        "cheque_number": "CHQ-ACC03-1",
        "cheque_due_date": (date.today() + timedelta(days=15)).isoformat(),
    }
    conv = convert_proforma(db_session, c_id, user, still_issued["id"], still_issued["version"], good_payload)
    assert conv["proforma_status"] == "conversion_pending"
    assert conv["document"]["net_amount_irr"] == "450000"
    assert conv["document"]["invoice_discount_irr"] == "50000"
    assert len(conv["document"]["lines"]) == 2
    assert any(line["account_id"] == disc_acc.id for line in conv["draft"]["lines"])

    # Post the converted draft and confirm status becomes converted
    prev = preview(db_session, c_id, user, conv["draft"]["id"])
    post_batch(
        db_session,
        c_id,
        user,
        [{"draft_id": conv["draft"]["id"], "expected_version": prev["expected_version"], "digest": prev["digest"]}],
    )
    assert get_proforma(db_session, c_id, pf["id"])["status"] == "converted"


def test_proforma_optional_description_deletion_rules_and_pdf(commercial_env, db_session):
    c_id = commercial_env["company"].id
    user = commercial_env["user"]
    period_id = commercial_env["period"].id
    cp = add_counterparty(db_session, c_id, user, {"name": "خریدار نمونه", "type": "customer"})
    rev_acc = commercial_env["accounts"]["sales"]

    pf = create_proforma(
        db_session,
        c_id,
        user,
        {
            "date": date.today(),
            "expiry_date": date.today() + timedelta(days=5),
            "party_id": cp["code"],
            "currency": "IRR",
            "invoice_discount": "10000",
            "terms": "پرداخت نقدی",
            "lines": [{"line_kind": "service", "description": "", "quantity": 2, "unit_price": "50000", "discount": "0"}],
        },
    )
    assert pf["lines"][0]["description"] == ""

    pdf_bytes = pdf_commercial_document(
        get_proforma(db_session, c_id, pf["id"]),
        company_name="شرکت نمونه",
        doc_type="پیش‌فاکتور",
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000

    deleted = delete_proforma(db_session, c_id, user, pf["id"], pf["version"])
    assert deleted == {"deleted": True, "id": pf["id"]}
    with pytest.raises(DomainError) as not_found:
        get_proforma(db_session, c_id, pf["id"])
    assert not_found.value.status == 404

    pf2 = create_proforma(
        db_session,
        c_id,
        user,
        {
            "date": date.today(),
            "party_id": cp["code"],
            "currency": "IRR",
            "lines": [{"line_kind": "service", "description": "", "quantity": 1, "unit_price": "25000", "discount": "0"}],
        },
    )
    convert_proforma(
        db_session,
        c_id,
        user,
        pf2["id"],
        pf2["version"],
        {
            "period_id": period_id,
            "counterparty_account_id": commercial_env["accounts"]["receivable"].id,
            "service_revenue_account_id": rev_acc.id,
        },
    )
    pending_pf = get_proforma(db_session, c_id, pf2["id"])
    assert pending_pf["status"] == "conversion_pending"
    with pytest.raises(DomainError) as exc:
        delete_proforma(db_session, c_id, user, pending_pf["id"], pending_pf["version"])
    assert exc.value.code == "proforma_not_deletable"
    assert exc.value.status == 409


def test_item_vat_subject_defaults_and_override_on_sales_invoice(commercial_env, db_session):
    from didban.commercial_doc_service import create_commercial_document_draft
    from didban.native_reporting_models import NativeAccountRole

    c_id = commercial_env["company"].id
    user = commercial_env["user"]
    period_id = commercial_env["period"].id
    wh_id = commercial_env["warehouse"]["id"]
    accs = commercial_env["accounts"]

    vat_sale_acc = Account(company_id=c_id, code="2150", name="مالیات بر ارزش افزوده فروش")
    db_session.add(vat_sale_acc)
    db_session.flush()
    db_session.add(NativeAccountRole(company_id=c_id, role="vat_sale_payable", account_id=vat_sale_acc.id, actor_id=user.id))
    db_session.flush()

    vat_item = add_item(
        db_session,
        c_id,
        user,
        {"name": "کالای مشمول ارزش افزوده", "item_kind": "goods", "base_unit": "عدد", "is_vat_subject": True},
    )
    non_vat_item = add_item(
        db_session,
        c_id,
        user,
        {"name": "کالای معاف از ارزش افزوده", "item_kind": "goods", "base_unit": "عدد", "is_vat_subject": False},
    )
    cp = add_counterparty(db_session, c_id, user, {"code": "CUST-VAT", "name": "مشتری ارزش افزوده"})
    today = date.today()
    for it in (vat_item, non_vat_item):
        op = create_opening_stock_draft(
            db_session,
            c_id,
            user,
            {
                "period_id": period_id,
                "date": today,
                "item_id": it["id"],
                "warehouse_id": wh_id,
                "quantity": 10,
                "unit_price": "5000",
                "equity_account_id": accs["equity"].id,
            },
        )
        post_batch(db_session, c_id, user, [preview(db_session, c_id, user, op["draft"]["id"])])

    # Omit vat_rate_pct: vat_item defaults to 10%, non_vat_item defaults to 0%
    sale_default = create_commercial_document_draft(
        db_session,
        c_id,
        user,
        {
            "direction": "sale",
            "period_id": period_id,
            "issue_date": today,
            "party_id": cp["id"],
            "warehouse_id": wh_id,
            "currency": "IRR",
            "counterparty_account_id": accs["receivable"].id,
            "revenue_account_id": accs["sales"].id,
            "cost_account_id": accs["cogs"].id,
            "lines": [
                {"line_kind": "goods", "item_id": vat_item["id"], "description": "ردیف مشمول", "quantity": 1, "unit_price": "10000"},
                {"line_kind": "goods", "item_id": non_vat_item["id"], "description": "ردیف معاف", "quantity": 1, "unit_price": "10000"},
            ],
        },
    )
    assert sale_default["document"]["lines"][0]["vat_rate_pct"] == "10"
    assert sale_default["document"]["lines"][1]["vat_rate_pct"] == "0"
    assert sale_default["document"]["vat_total_irr"] == "1000"
    assert any(line["account_id"] == vat_sale_acc.id and line["credit"] == "1000" for line in sale_default["draft"]["lines"])

    # Explicit override: 5% on vat_item and 12% on non_vat_item
    sale_override = create_commercial_document_draft(
        db_session,
        c_id,
        user,
        {
            "direction": "sale",
            "period_id": period_id,
            "issue_date": today,
            "party_id": cp["id"],
            "warehouse_id": wh_id,
            "currency": "IRR",
            "counterparty_account_id": accs["receivable"].id,
            "revenue_account_id": accs["sales"].id,
            "cost_account_id": accs["cogs"].id,
            "lines": [
                {"line_kind": "goods", "item_id": vat_item["id"], "description": "ردیف اصلاح‌شده ۱", "quantity": 1, "unit_price": "10000", "vat_rate_pct": "5"},
                {"line_kind": "goods", "item_id": non_vat_item["id"], "description": "ردیف اصلاح‌شده ۲", "quantity": 1, "unit_price": "10000", "vat_rate_pct": "12"},
            ],
        },
    )
    assert sale_override["document"]["lines"][0]["vat_rate_pct"] == "5"
    assert sale_override["document"]["lines"][1]["vat_rate_pct"] == "12"
    assert sale_override["document"]["vat_total_irr"] == "1700"
