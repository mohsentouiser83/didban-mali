from datetime import date

import pytest
from didban import models as m
from didban.accounting_models import Account
from didban.accounting_service import save_account, save_draft
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.errors import DomainError
from didban.journal_lock_service import create_range_lock, list_range_locks, unlock_range_lock
from didban.posting_service import create_reversal, post_batch, preview
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


@pytest.fixture
def book():
    engine = create_engine("sqlite://")
    m.Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        db.add(m.Company(id="c", name="شرکت"))
        for role in ("owner", "finance_manager", "viewer"):
            db.add(m.User(id=role, email=role + "@example.test", name=role, password_hash="unused"))
        db.flush()
        for role in ("owner", "finance_manager", "viewer"):
            db.add(m.Membership(id=role, company_id="c", user_id=role, role=role))
        period = m.Period(id="p", company_id="c", name="سال", start=date(2026, 1, 1), end=date(2026, 12, 31))
        db.add(period)
        db.add(CompanyAccountingSetup(company_id="c", mode="primary"))
        db.flush()
        owner = db.get(m.User, "owner")
        for code in ("001", "002"):
            save_account(db, "c", owner, {"code": code, "name": code, "active": True})
        db.flush()
        accounts = list(db.scalars(select(Account).where(Account.company_id == "c").order_by(Account.code)))
        yield db, "c", owner, db.get(m.User, "finance_manager"), db.get(m.User, "viewer"), period, accounts[0].id, accounts[1].id


def _make_draft(db, company: str, user, period, acc_a: str, acc_b: str, stamp: date, desc: str = "سند آزمایشی"):
    return save_draft(
        db,
        company,
        user,
        {
            "period_id": period.id,
            "date": stamp,
            "description": desc,
            "unit": "IRR",
            "lines": [
                {"account_id": acc_a, "party_id": "p1", "debit": "1000", "credit": "0"},
                {"account_id": acc_b, "party_id": "p1", "debit": "0", "credit": "1000"},
            ],
        },
    )


def _post(db, company: str, user, draft_id: str):
    checked = preview(db, company, user, draft_id)
    return post_batch(
        db,
        company,
        user,
        [{key: checked[key] for key in ("draft_id", "expected_version", "digest")}],
    )["items"][0]


def test_date_range_lock_blocks_drafts_edits_deletes_and_corrections(book):
    db, company, _owner, manager, _viewer, period, acc_a, acc_b = book
    draft = _make_draft(db, company, manager, period, acc_a, acc_b, date(2026, 5, 10))

    # Cannot lock a date range while an unposted draft exists in it
    with pytest.raises(DomainError) as err:
        create_range_lock(
            db,
            company,
            manager,
            period.id,
            {
                "kind": "date_range",
                "from_date": date(2026, 5, 1),
                "to_date": date(2026, 5, 15),
                "reason": "دائم کردن اسناد اردیبهشت",
            },
        )
    assert err.value.code == "unposted_drafts_in_range"

    # Post the draft and lock the date range
    journal = _post(db, company, manager, draft["id"])
    lock = create_range_lock(
        db,
        company,
        manager,
        period.id,
        {
            "kind": "date_range",
            "from_date": date(2026, 5, 1),
            "to_date": date(2026, 5, 15),
            "reason": "دائم کردن نیمه اول",
        },
    )
    assert lock["active"] is True

    # Cannot create a new draft in the locked date range
    with pytest.raises(DomainError) as err2:
        _make_draft(db, company, manager, period, acc_a, acc_b, date(2026, 5, 12), "سند میانی")
    assert err2.value.code == "journal_date_locked"

    # Cannot create a draft outside and move it into the locked date range
    outside = _make_draft(db, company, manager, period, acc_a, acc_b, date(2026, 5, 20), "سند بیرونی")
    with pytest.raises(DomainError) as err3:
        save_draft(
            db,
            company,
            manager,
            {
                "period_id": period.id,
                "date": date(2026, 5, 5),
                "description": "انتقال به بازه قفل",
                "unit": "IRR",
                "lines": [
                    {"account_id": acc_a, "party_id": "p1", "debit": "1000", "credit": "0"},
                    {"account_id": acc_b, "party_id": "p1", "debit": "0", "credit": "1000"},
                ],
            },
            draft_id=outside["id"],
            version=outside["version"],
        )
    assert err3.value.code == "journal_date_locked"

    # Cannot reverse a journal inside the locked date range
    with pytest.raises(DomainError) as err4:
        create_reversal(
            db,
            company,
            manager,
            journal["id"],
            {"period_id": period.id, "date": date(2026, 5, 21), "reason": "اصلاح"},
        )
    assert err4.value.code == "journal_date_locked"

    # Owner without explicit reopen_period permission cannot unlock; finance_manager can unlock
    with pytest.raises(DomainError) as err5:
        unlock_range_lock(db, company, _owner, period.id, lock["id"], "بازگشایی", lock["version"])
    assert err5.value.code == "permission_denied"

    unlocked = unlock_range_lock(db, company, manager, period.id, lock["id"], "نیاز به اصلاح", lock["version"])
    assert unlocked["active"] is False

    # After unlock, creating a draft and reversing the journal succeed
    created_after = _make_draft(db, company, manager, period, acc_a, acc_b, date(2026, 5, 12), "سند جدید")
    assert created_after["id"]
    rev = create_reversal(
        db,
        company,
        manager,
        journal["id"],
        {"period_id": period.id, "date": date(2026, 5, 21), "reason": "اصلاح پس از بازگشایی"},
    )
    assert rev["id"]


def test_sequence_range_lock_blocks_corrections_and_allows_subsequent_postings(book):
    db, company, owner, manager, _viewer, period, acc_a, acc_b = book
    d1 = _make_draft(db, company, manager, period, acc_a, acc_b, date(2026, 6, 1), "سند ۱")
    d2 = _make_draft(db, company, manager, period, acc_a, acc_b, date(2026, 6, 2), "سند ۲")
    j1 = _post(db, company, manager, d1["id"])
    j2 = _post(db, company, manager, d2["id"])
    assert j1["sequence"] == 1
    assert j2["sequence"] == 2

    # Cannot lock future sequence numbers
    with pytest.raises(DomainError) as err:
        create_range_lock(
            db,
            company,
            manager,
            period.id,
            {"kind": "sequence_range", "from_sequence": 1, "to_sequence": 5, "reason": "قفل"},
        )
    assert err.value.code == "sequence_range_exceeds_posted"

    lock = create_range_lock(
        db,
        company,
        manager,
        period.id,
        {"kind": "sequence_range", "from_sequence": 1, "to_sequence": 2, "reason": "دائم کردن اسناد ۱ تا ۲"},
    )
    assert lock["from_sequence"] == 1
    assert lock["to_sequence"] == 2

    # Reversal of locked sequence is blocked
    with pytest.raises(DomainError) as err2:
        create_reversal(
            db,
            company,
            manager,
            j1["id"],
            {"period_id": period.id, "date": date(2026, 6, 10), "reason": "تلاش برگشت"},
        )
    assert err2.value.code == "journal_sequence_locked"

    # Posting a new draft (sequence 3) still works!
    d3 = _make_draft(db, company, manager, period, acc_a, acc_b, date(2026, 6, 10), "سند ۳")
    j3 = _post(db, company, manager, d3["id"])
    assert j3["sequence"] == 3

    listing = list_range_locks(db, company, period.id, owner)
    assert listing["max_sequence"] == 3
    assert len(listing["items"]) == 1

    # Unlocking allows reversal again
    unlock_range_lock(db, company, manager, period.id, lock["id"], "بازگشایی مجاز", lock["version"])
    rev = create_reversal(
        db,
        company,
        manager,
        j1["id"],
        {"period_id": period.id, "date": date(2026, 6, 11), "reason": "برگشت مجاز"},
    )
    assert rev["id"]


def test_http_journal_locks_lifecycle(tmp_path):
    from test_api_delivery import scenario

    scenario(
        tmp_path,
        r"""
manager = client_for("finance_manager")
owner = client_for("owner")
viewer = client_for("viewer")
path = base + "/accounting"
p_path = base + "/financial-periods/" + period_id

a1 = command(owner, "POST", path + "/accounts", {"code": "101", "name": "بانک", "active": True}).json()["id"]
a2 = command(owner, "POST", path + "/accounts", {"code": "401", "name": "درآمد", "active": True}).json()["id"]

draft = command(manager, "POST", path + "/drafts", {
    "period_id": period_id,
    "date": "2026-09-05",
    "description": "فروش",
    "unit": "IRR",
    "lines": [
        {"account_id": a1, "party_id": "c1", "debit": "5000", "credit": "0"},
        {"account_id": a2, "party_id": "c1", "debit": "0", "credit": "5000"},
    ],
}).json()
checked = manager.get(path + "/drafts/" + draft["id"] + "/posting-preview").json()
posted = command(manager, "POST", path + "/postings", {"items": [{k: checked[k] for k in ("draft_id", "expected_version", "digest")}]}).json()["items"][0]

assert command(viewer, "POST", p_path + "/journal-locks", {
    "kind": "date_range", "from_date": "2026-09-01", "to_date": "2026-09-10", "reason": "قفل"
}).status_code == 403

locked = command(manager, "POST", p_path + "/journal-locks", {
    "kind": "date_range", "from_date": "2026-09-01", "to_date": "2026-09-10", "reason": "دائم کردن"
})
assert locked.status_code == 201, locked.text
lock_item = locked.json()

# Draft inside locked date range returns 409
blocked = command(manager, "POST", path + "/drafts", {
    "period_id": period_id,
    "date": "2026-09-07",
    "description": "مسدود",
    "unit": "IRR",
    "lines": [
        {"account_id": a1, "party_id": "c1", "debit": "100", "credit": "0"},
        {"account_id": a2, "party_id": "c1", "debit": "0", "credit": "100"},
    ],
})
assert blocked.status_code == 409

# Unlock requires finance_manager or explicit reopen_period permission and version
assert command(owner, "POST", p_path + "/journal-locks/" + lock_item["id"] + "/unlock", {"reason": "باز"}, version=lock_item["version"]).status_code == 403
unlocked = command(manager, "POST", p_path + "/journal-locks/" + lock_item["id"] + "/unlock", {"reason": "اصلاح مجاز"}, version=lock_item["version"])
assert unlocked.status_code == 200, unlocked.text
assert unlocked.json()["active"] is False

# Listing works
listing = owner.get(p_path + "/journal-locks")
assert listing.status_code == 200
assert len(listing.json()["items"]) == 1
assert listing.json()["max_sequence"] == posted["sequence"]
""",
    )
