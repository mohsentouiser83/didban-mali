from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from didban.cheque_service import create as create_cheque
from didban.commercial_models import CommercialCounterparty
from didban.errors import DomainError
from didban.models import Base, Company, Membership, Period, User
from didban.accounting_models import Account
from didban.treasury_models import TreasuryAccount
from didban.treasury_service import create_chequebook, list_chequebooks, update_chequebook


def _setup(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'cb.db'}")
    Base.metadata.create_all(engine)
    db = Session(engine)
    user = User(id="u1", name="Owner", email="owner@example.com", password_hash="x", active=True)
    company = Company(id="c1", name="Co", business_mode="trading", version=1)
    member = Membership(company_id="c1", user_id="u1", role="owner", active=True)
    ledger = Account(
        id="acc-bank",
        company_id="c1",
        code="11010101",
        name="بانک ملت",
        nature="debit",
        active=True,
        version=1,
    )
    ledger_cash = Account(
        id="acc-cash",
        company_id="c1",
        code="11010201",
        name="صندوق",
        nature="debit",
        active=True,
        version=1,
    )
    bank = TreasuryAccount(
        id="ta-bank",
        company_id="c1",
        kind="bank",
        name="بانک ملت",
        account_id="acc-bank",
        bank_name="ملت",
        active=True,
        version=1,
    )
    cash = TreasuryAccount(
        id="ta-cash",
        company_id="c1",
        kind="cash",
        name="صندوق",
        account_id="acc-cash",
        active=True,
        version=1,
    )
    db.add_all([user, company, member, ledger, ledger_cash, bank, cash])
    db.commit()
    return db, SimpleNamespace(id="u1")


def test_chequebook_create_overlap_and_update(tmp_path: Path):
    db, user = _setup(tmp_path)
    try:
        created = create_chequebook(
            db,
            "c1",
            user,
            {
                "treasury_account_id": "ta-bank",
                "title": "دسته چک اول",
                "series": "الف/۱۲",
                "start_number": "۱۰۱۰۰۱",
                "end_number": "۱۰۱۰۵۰",
                "active": True,
            },
        )
        assert created["start_number"] == "101001"
        assert created["end_number"] == "101050"
        assert created["leaf_count"] == 50

        with pytest.raises(DomainError) as overlap_err:
            create_chequebook(
                db,
                "c1",
                user,
                {
                    "treasury_account_id": "ta-bank",
                    "title": "دسته چک تکراری",
                    "series": "الف/۱۲",
                    "start_number": "101040",
                    "end_number": "101060",
                },
            )
        assert overlap_err.value.code == "chequebook_range_overlap"

        with pytest.raises(DomainError) as rev_err:
            create_chequebook(
                db,
                "c1",
                user,
                {
                    "treasury_account_id": "ta-bank",
                    "title": "بازه معکوس",
                    "start_number": "200050",
                    "end_number": "200010",
                },
            )
        assert rev_err.value.code == "chequebook_range_invalid"

        updated = update_chequebook(
            db,
            "c1",
            user,
            created["id"],
            {"end_number": "101025", "active": False},
            created["version"],
        )
        assert updated["leaf_count"] == 25
        assert updated["active"] is False
        assert len(list_chequebooks(db, "c1", user)["items"]) == 1
    finally:
        db.close()


def test_issued_cheque_validates_chequebook_range(tmp_path: Path):
    db, user = _setup(tmp_path)
    try:
        db.add(
            Period(
                id="p1",
                company_id="c1",
                name="1405",
                start=date(2026, 3, 21),
                end=date(2027, 3, 20),
                version=1,
            )
        )
        db.add(
            CommercialCounterparty(
                id="cp1",
                company_id="c1",
                code="SUP-1",
                name="تأمین‌کننده نمونه",
                type="supplier",
                active=True,
                version=1,
            )
        )
        db.commit()

        book = create_chequebook(
            db,
            "c1",
            user,
            {
                "treasury_account_id": "ta-bank",
                "title": "دسته چک جاری",
                "start_number": "101001",
                "end_number": "101010",
                "active": True,
            },
        )

        with pytest.raises(DomainError) as out_err:
            create_cheque(
                db,
                "c1",
                user,
                {
                    "period_id": "p1",
                    "direction": "issued",
                    "number": "101050",
                    "chequebook_id": book["id"],
                    "party_id": "SUP-1",
                    "bank_name": "ملت",
                    "bank_account": "123",
                    "amount": "500000",
                    "unit": "IRR",
                    "issue_date": date(2026, 4, 1),
                    "due_date": date(2026, 5, 1),
                },
            )
        assert out_err.value.code == "cheque_leaf_out_of_range"

        issued = create_cheque(
            db,
            "c1",
            user,
            {
                "period_id": "p1",
                "direction": "issued",
                "number": "101005",
                "chequebook_id": book["id"],
                "party_id": "SUP-1",
                "bank_name": "ملت",
                "bank_account": "123",
                "amount": "500000",
                "unit": "IRR",
                "issue_date": date(2026, 4, 1),
                "due_date": date(2026, 5, 1),
            },
        )
        assert issued["chequebook_id"] == book["id"]
        assert issued["treasury_account_id"] == "ta-bank"
    finally:
        db.close()
