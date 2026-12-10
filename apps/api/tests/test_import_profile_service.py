"""Template-free import phase 1: raw grid reading, header detection, versioned profiles."""

from hashlib import sha256

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from didban import models as m
from didban.config import settings
from didban.errors import DomainError
from didban.import_models import ImportFile, ImportFileProfile
from didban.import_profile_service import (
    add_import_file,
    create_import_session,
    detect_header_row,
    import_session_access,
    latest_profile,
    profile_sheet,
    read_grid,
)

PREAMBLE_CSV = (
    "گزارش فروش شرکت نمونه\n"
    "\n"
    "تاریخ,شماره فاکتور,طرف حساب,مبلغ\n"
    "1405/01/02,F1,C1,1000\n"
    "1405/01/03,F2,C2,2000\n"
).encode()


def test_header_row_detected_below_preamble():
    [(title, grid)] = read_grid("sales.csv", PREAMBLE_CSV)
    assert title == "CSV"
    row, confidence = detect_header_row(grid)
    assert row == 3
    assert confidence >= 0.5
    profile = profile_sheet(title, grid)
    assert profile["row_count"] == 2
    assert profile["first_data_row"] == 4
    assert profile["preamble"][0][0] == "گزارش فروش شرکت نمونه"
    date_column = profile["columns"][0]
    assert date_column["dominant_kind"] == "date"
    assert date_column["calendar"] == "jalali"
    assert "date" in date_column["alias_fields"]
    assert profile["columns"][3]["dominant_kind"] == "number"
    assert profile["needs_header_question"] is False


def test_duplicate_and_blank_headers_are_kept_and_flagged():
    [(title, grid)] = read_grid("x.csv", "مبلغ,مبلغ,,تاریخ\n100,200,یادداشت,2026-01-01\n".encode())
    profile = profile_sheet(title, grid)
    keys = [c["key"] for c in profile["columns"]]
    assert keys == ["مبلغ", "مبلغ (2)", "ستون 3", "تاریخ"]
    assert profile["columns"][1]["duplicate_header"] is True
    assert profile["columns"][2]["blank_header"] is True
    assert profile["columns"][3]["calendar"] == "gregorian"
    assert profile["needs_header_question"] is True


@pytest.mark.parametrize(
    ("name", "content", "code"),
    [
        ("a.pdf", b"%PDF-1.4", "unsupported_format"),
        ("a.csv", b"MZ\x90\x00", "invalid_csv"),
        ("a.csv", b"", "file_size_limit"),
        ("a.csv", b"\n\n,,\n", "empty_file"),
        ("a.xlsx", b"not a zip", "invalid_file"),
        ("a.xls", b"not ole2!", "invalid_xls"),
    ],
)
def test_unsafe_or_empty_files_rejected(name, content, code):
    with pytest.raises(DomainError) as error:
        read_grid(name, content)
    assert error.value.code == code


@pytest.fixture
def db(tmp_path, monkeypatch):
    storage = tmp_path / "private"
    storage.mkdir()
    monkeypatch.setattr(settings, "storage", storage)
    engine = create_engine(f"sqlite:///{tmp_path / 'import.db'}")
    m.Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _company_and_user(db):
    company = m.Company(name="شرکت نمونه")
    user = m.User(email="u@example.com", name="کاربر", password_hash="x")
    db.add_all([company, user])
    db.flush()
    return company, user


def test_import_session_access_requires_owner_and_scopes_file_profile(db):
    company, user = _company_and_user(db)
    other_user = m.User(email="other@example.com", name="کاربر دیگر", password_hash="x")
    db.add(other_user)
    db.flush()
    session = create_import_session(db, company.id, user, "sales_invoices", "sales")
    other_session = create_import_session(db, company.id, user, "sales_invoices", "sales")
    record = add_import_file(db, company.id, user, session.id, "sales.csv", PREAMBLE_CSV, "development_unscanned")

    assert import_session_access(db, company.id, user, session.id) is session
    with pytest.raises(DomainError, match="نشست ورود یافت نشد"):
        import_session_access(db, company.id, other_user, session.id)
    assert latest_profile(db, company.id, record.id, session_id=session.id).file_id == record.id
    with pytest.raises(DomainError, match="پروفایل فایل یافت نشد"):
        latest_profile(db, company.id, record.id, session_id=other_session.id)


def test_add_file_stores_original_once_and_creates_versioned_profile(db):
    company, user = _company_and_user(db)
    session = create_import_session(db, company.id, user, "sales_invoices", "sales")
    record = add_import_file(db, company.id, user, session.id, "../فروش.csv", PREAMBLE_CSV, "development_unscanned")
    db.flush()
    assert record.original_name == "فروش.csv"
    assert record.sha256 == sha256(PREAMBLE_CSV).hexdigest()
    stored = settings.storage / record.storage_key
    assert stored.read_bytes() == PREAMBLE_CSV
    assert stored.stat().st_mode & 0o777 == 0o600
    profile = latest_profile(db, company.id, record.id)
    assert profile.version == 1
    assert profile.profile_json["sheets"][0]["header_row"] == 3
    assert session.state == "classifying"
    assert session.current_version == 2

    with pytest.raises(DomainError) as duplicate:
        add_import_file(db, company.id, user, session.id, "copy.csv", PREAMBLE_CSV, "development_unscanned")
    assert duplicate.value.code == "duplicate_file"

    other, _ = m.Company(name="دیگر"), None
    db.add(other)
    db.flush()
    with pytest.raises(DomainError) as isolated:
        latest_profile(db, other.id, record.id)
    assert isolated.value.status == 404 if hasattr(isolated.value, "status") else True
    assert db.scalar(select(ImportFile).where(ImportFile.company_id == other.id)) is None
    assert len(list(db.scalars(select(ImportFileProfile)))) == 1


def test_invalid_file_leaves_no_stored_bytes(db):
    company, user = _company_and_user(db)
    session = create_import_session(db, company.id, user, "bank", "bank")
    with pytest.raises(DomainError):
        add_import_file(db, company.id, user, session.id, "x.xlsx", b"broken", "development_unscanned")
    assert list(settings.storage.iterdir()) == []
