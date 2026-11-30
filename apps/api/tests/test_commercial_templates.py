"""Tests for Discount Templates & Addition Templates and their application in proformas and commercial documents."""

from datetime import date
from uuid import uuid4

import pytest

from didban import models as m
from didban.accounting_models import Account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.commercial_doc_service import create_commercial_document_draft
from didban.commercial_service import (
    add_counterparty,
    convert_proforma,
    create_commercial_template,
    create_proforma,
    delete_commercial_template,
    list_commercial_templates,
    update_commercial_template,
)
from didban.errors import DomainError


@pytest.fixture
def tpl_env(db_session):
    u = m.User(id=str(uuid4()), email="tpl_user@example.com", name="Template Tester", password_hash="fake")
    c = m.Company(id=str(uuid4()), name="شرکت الگو آزمایشی")
    membership = m.Membership(id=str(uuid4()), user_id=u.id, company_id=c.id, role="finance_manager", active=True)
    cur_year = date.today().year
    period = m.Period(
        id=str(uuid4()),
        company_id=c.id,
        name=f"سال {cur_year}",
        start=date(cur_year, 1, 1),
        end=date(cur_year, 12, 29),
    )
    db_session.add_all([u, c, membership, period])
    db_session.flush()

    ar_acc = Account(company_id=c.id, code="1103", name="حساب‌های دریافتنی", active=True)
    rev_acc = Account(company_id=c.id, code="4101", name="درآمد خدمات", active=True)
    freight_acc = Account(company_id=c.id, code="4102", name="درآمد حمل", active=True)
    disc_acc = Account(company_id=c.id, code="4199", name="تخفیفات فروش", active=True)
    db_session.add_all([ar_acc, rev_acc, freight_acc, disc_acc])
    db_session.flush()
    db_session.add(CompanyAccountingSetup(company_id=c.id, mode="primary"))
    db_session.flush()

    cp = add_counterparty(
        db_session,
        c.id,
        u,
        {"code": "CUST-TPL", "name": "مشتری الگو", "roles": ["customer"]},
    )
    return {
        "db": db_session,
        "user": u,
        "company": c,
        "period": period,
        "cp": cp,
        "ar_acc": ar_acc,
        "rev_acc": rev_acc,
        "freight_acc": freight_acc,
        "disc_acc": disc_acc,
    }


def test_discount_and_addition_template_crud(tpl_env):
    db, company, user = tpl_env["db"], tpl_env["company"].id, tpl_env["user"]

    disc = create_commercial_template(
        db,
        company,
        user,
        "discount",
        {
            "title": "تخفیف نقدی ۵ درصد",
            "scope": "sale",
            "calc_type": "percent",
            "rate_pct": "5",
            "account_id": tpl_env["disc_acc"].id,
        },
    )
    assert disc["title"] == "تخفیف نقدی ۵ درصد"
    assert disc["calc_type"] == "percent"
    assert disc["rate_pct"] == "5"
    assert disc["account_name"] == "4199 — درآمد فروش" or "4199" in (disc["account_name"] or "")

    with pytest.raises(DomainError) as exc:
        create_commercial_template(
            db, company, user, "discount", {"title": "تخفیف نقدی ۵ درصد", "scope": "both", "calc_type": "fixed", "amount": 1000}
        )
    assert exc.value.code == "duplicate_template_title"

    add_tpl = create_commercial_template(
        db,
        company,
        user,
        "addition",
        {
            "title": "هزینه حمل ثابت",
            "scope": "both",
            "calc_type": "fixed",
            "amount": 250000,
            "account_id": tpl_env["freight_acc"].id,
        },
    )
    assert add_tpl["amount_irr"] == "250000"

    sale_adds = list_commercial_templates(db, company, user, "addition", scope="sale", active_only=True)
    assert sale_adds["total"] == 1

    updated = update_commercial_template(
        db, company, user, "addition", add_tpl["id"], {"amount": 300000, "active": False}, version=add_tpl["version"]
    )
    assert updated["amount_irr"] == "300000"
    assert updated["active"] is False

    active_adds = list_commercial_templates(db, company, user, "addition", active_only=True)
    assert active_adds["total"] == 0

    deleted = delete_commercial_template(db, company, user, "discount", disc["id"], version=disc["version"])
    assert deleted["deleted"] is True


def test_commercial_document_and_proforma_with_additions(tpl_env):
    db, company, user = tpl_env["db"], tpl_env["company"].id, tpl_env["user"]

    freight_tpl = create_commercial_template(
        db,
        company,
        user,
        "addition",
        {
            "title": "حمل و نقل",
            "scope": "sale",
            "calc_type": "fixed",
            "amount": 100000,
            "account_id": tpl_env["freight_acc"].id,
        },
    )
    pct_tpl = create_commercial_template(
        db,
        company,
        user,
        "addition",
        {
            "title": "بسته‌بندی ۵٪",
            "scope": "sale",
            "calc_type": "percent",
            "rate_pct": "5",
            "account_id": tpl_env["rev_acc"].id,
        },
    )

    pf = create_proforma(
        db,
        company,
        user,
        {
            "direction": "sale",
            "date": date.today(),
            "party_id": tpl_env["cp"]["code"],
            "currency": "IRR",
            "invoice_discount": 0,
            "lines": [{"line_kind": "service", "description": "خدمات مشاوره", "quantity": 1, "unit_price": 1000000}],
            "additions": [
                {"template_id": freight_tpl["id"], "title": "حمل و نقل", "calc_type": "fixed", "amount": 100000},
                {"template_id": pct_tpl["id"], "title": "بسته‌بندی ۵٪", "calc_type": "percent", "rate_pct": "5"},
            ],
        },
    )
    assert pf["additions_total_irr"] == "150000"
    assert pf["total_amount_irr"] == "1150000"

    converted = convert_proforma(
        db,
        company,
        user,
        pf["id"],
        pf["version"],
        {
            "period_id": tpl_env["period"].id,
            "issue_date": date.today(),
            "counterparty_account_id": tpl_env["ar_acc"].id,
            "service_revenue_account_id": tpl_env["rev_acc"].id,
        },
    )
    doc = converted["document"]
    assert doc["additions_total_irr"] == "150000"
    assert doc["on_account_amount_irr"] == "1150000"
    assert len(doc["additions"]) == 2

    # Also test direct commercial document with custom addition
    direct = create_commercial_document_draft(
        db,
        company,
        user,
        {
            "direction": "sale",
            "period_id": tpl_env["period"].id,
            "issue_date": date.today(),
            "party_id": tpl_env["cp"]["id"],
            "currency": "IRR",
            "invoice_discount": 0,
            "lines": [{"line_kind": "service", "description": "پشتیبانی", "quantity": 2, "unit_price": 500000}],
            "additions": [{"title": "کارمزد ویژه", "calc_type": "fixed", "amount": 50000}],
            "counterparty_account_id": tpl_env["ar_acc"].id,
            "service_revenue_account_id": tpl_env["rev_acc"].id,
        },
    )
    assert direct["document"]["additions_total_irr"] == "50000"
    assert direct["document"]["on_account_amount_irr"] == "1050000"
