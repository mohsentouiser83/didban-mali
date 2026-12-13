"""Gapless document numbering under D24, on the restricted application role."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, InternalError

from didban.access import service as access_service
from didban.access.service import Actor
from didban.company import service
from didban.company.jalali import JalaliDate, to_gregorian
from didban.persistence.database import transaction

PASSPHRASE = "correct horse battery staple"
TODAY = date(2026, 12, 13)  # 22 Azar 1405
WORKERS = 2
PER_WORKER = 20


@dataclass
class Setup:
    admin: Actor
    company_id: uuid.UUID


@pytest.fixture
def setup() -> Setup:
    with transaction() as session:
        admin = access_service.bootstrap(
            session,
            organization_name="Didban Test",
            email="admin@example.com",
            display_name="Admin",
            passphrase=PASSPHRASE,
        )
    with transaction() as session:
        company = access_service.create_company(session, admin, name="Alpha", profile="commercial")
    return Setup(admin=admin, company_id=company.company_id)


def _issue(setup: Setup, on: date = TODAY, document_type: str = "journal") -> service.IssuedNumber:
    with transaction() as session:
        access = access_service.load_access(session, setup.admin, setup.company_id)
        return service.issue_number(session, access, document_type, on)


def test_defaults_and_format(setup: Setup) -> None:
    with transaction() as session:
        access = access_service.load_access(session, setup.admin, setup.company_id)
        settings = service.current_settings(session, access)
        assert (settings.legal_name, settings.display_unit, settings.fiscal_year_start_month) == (
            "Alpha",
            "IRR",
            1,
        )
        assert service.settings_version(session, access, 1)["display_unit"] == "IRR"
    first = _issue(setup)
    assert (first.fiscal_year, first.sequence, first.text) == (1405, 1, "JV-1405-000001")
    assert _issue(setup).text == "JV-1405-000002"


def test_each_fiscal_year_restarts_from_the_latest_settings(setup: Setup) -> None:
    # Configure 1405 before its first number, then let 1406 inherit it.
    with transaction(setup.company_id) as session:
        session.execute(
            text(
                "INSERT INTO document_number_series"
                " (company_id, document_type, fiscal_year, prefix, digits, updated_by)"
                " VALUES (:company_id, 'journal', 1405, 'SJ', 4, :actor)"
            ),
            {"company_id": setup.company_id, "actor": setup.admin.user_id},
        )
    assert _issue(setup).text == "SJ-1405-0001"
    next_year = to_gregorian(JalaliDate(1406, 1, 1))
    assert _issue(setup, next_year).text == "SJ-1406-0001"
    assert _issue(setup).text == "SJ-1405-0002"


def test_rollback_leaves_no_gap(setup: Setup) -> None:
    assert _issue(setup).sequence == 1
    with pytest.raises(RuntimeError), transaction() as session:
        access = access_service.load_access(session, setup.admin, setup.company_id)
        assert service.issue_number(session, access, "journal", TODAY).sequence == 2
        raise RuntimeError("document failed")
    assert _issue(setup).sequence == 2


def test_concurrent_issuance_is_unique_and_gapless(setup: Setup) -> None:
    issued: list[int] = []
    lock = threading.Lock()
    errors: list[BaseException] = []
    start = threading.Barrier(WORKERS)

    def work() -> None:
        try:
            start.wait()
            for _ in range(PER_WORKER):
                number = _issue(setup)
                with lock:
                    issued.append(number.sequence)
        except BaseException as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(WORKERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(issued) == list(range(1, WORKERS * PER_WORKER + 1))


def test_settings_lock_after_first_number_and_numbers_never_decrease(setup: Setup) -> None:
    _issue(setup)
    with pytest.raises((IntegrityError, InternalError)), transaction(setup.company_id) as session:
        session.execute(
            text("UPDATE document_number_series SET prefix = 'XX' WHERE fiscal_year = 1405")
        )
    with pytest.raises((IntegrityError, InternalError)), transaction(setup.company_id) as session:
        session.execute(text("UPDATE document_number_series SET last_number = 0"))


def test_unknown_document_type_is_rejected(setup: Setup) -> None:
    with pytest.raises(access_service.InvalidInputError):
        _issue(setup, document_type="invoice")


def test_other_company_cannot_see_the_series(setup: Setup) -> None:
    _issue(setup)
    with transaction(uuid.uuid4()) as session:
        count = session.execute(text("SELECT count(*) FROM document_number_series")).scalar_one()
    assert count == 0
