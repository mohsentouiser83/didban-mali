"""Company-specific custom journal templates."""

from datetime import date

from test_accounting import workspace as workspace

from didban import models as m
from didban.accounting_models import Account
from didban.errors import DomainError
from didban.journal_template_service import (
    create_draft_from_template,
    create_template,
    delete_template,
    list_templates,
    update_template,
)


def test_company_journal_template_crud_and_draft_creation(workspace):
    db = workspace
    ar = Account(company_id="c", code="1201", name="حساب‌های دریافتنی")
    rev = Account(company_id="c", code="4101", name="درآمد خدمات")
    vat = Account(company_id="c", code="2201", name="مالیات بر ارزش افزوده فروش")
    db.add_all([ar, rev, vat])
    db.flush()

    advisor = db.get(m.User, "advisor")
    created = create_template(
        db,
        "c",
        advisor,
        {
            "name": "فروش خدمات با ارزش افزوده ۱۰٪",
            "description": "الگوی فروش خدمات مشمول ارزش افزوده",
            "active": True,
            "lines": [
                {"account_id": ar.id, "side": "debit", "amount_mode": "balance"},
                {"account_id": rev.id, "side": "credit", "amount_mode": "base"},
                {"account_id": vat.id, "side": "credit", "amount_mode": "percent_of_base", "rate_pct": "10"},
            ],
        },
    )
    assert created["name"] == "فروش خدمات با ارزش افزوده ۱۰٪"
    assert created["version"] == 1
    assert len(list_templates(db, "c", active_only=True)["items"]) == 1

    # Draft creation calculates base + 10% VAT = 1100 on debit balance line.
    draft_res = create_draft_from_template(
        db,
        "c",
        advisor,
        created["id"],
        {
            "period_id": "p",
            "date": date(2026, 11, 2),
            "description": "",
            "unit": "IRR",
            "party_id": "cust-1",
            "base_amount": "1000",
        },
    )
    lines = draft_res["draft"]["lines"]
    assert [(l["account_id"], l["debit"], l["credit"]) for l in lines] == [
        (rev.id, "0", "1000"),
        (vat.id, "0", "100"),
        (ar.id, "1100", "0"),
    ]

    updated = update_template(
        db,
        "c",
        advisor,
        created["id"],
        {"expected_version": 1, "active": False},
    )
    assert updated["version"] == 2
    assert updated["active"] is False
    assert list_templates(db, "c", active_only=True)["items"] == []

    try:
        create_draft_from_template(
            db,
            "c",
            advisor,
            created["id"],
            {
                "period_id": "p",
                "date": date(2026, 11, 2),
                "description": "",
                "unit": "IRR",
                "party_id": "",
                "base_amount": "1000",
            },
        )
        raise AssertionError("Expected inactive template error")
    except DomainError as exc:
        assert exc.code == "journal_template_inactive"

    deleted = delete_template(db, "c", advisor, created["id"])
    assert deleted == {"deleted": True, "id": created["id"]}
    assert list_templates(db, "c")["items"] == []
