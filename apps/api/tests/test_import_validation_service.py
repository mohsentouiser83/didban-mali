from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from didban import models as m
from didban.config import settings
from didban.import_interpretation_service import classify_and_map_file
from didban.import_profile_service import add_import_file, create_import_session
from didban.import_validation_service import validate_interpretation, validate_rows


def test_validation_preserves_raw_and_converts_toman_without_rounding():
    result = validate_rows(
        ["کد", "مبلغ", "تاریخ"],
        [(2, {"کد": "۰۰۱", "مبلغ": "۱٬۲۵۰٬۰۰۰", "تاریخ": "۱۴۰۵/۰۱/۰۱"})],
        {"code": "کد", "amount": "مبلغ", "date": "تاریخ"},
        {"code": "identifier", "amount": "amount", "date": "date"},
        unit="TOMAN", calendar="jalali", required={"code", "amount"},
    )
    assert result["summary"]["status"] == "valid"
    cell = result["rows"][0]["cells"]["amount"]
    assert cell["raw"] == "۱٬۲۵۰٬۰۰۰"
    assert cell["normalized"] == "12500000"
    assert cell["conversion"] == "toman_to_irr_x10"
    assert result["rows"][0]["values"]["code"] == "001"


def test_validation_distinguishes_zero_missing_and_duplicates():
    result = validate_rows(
        ["کد", "مبلغ"],
        [(2, {"کد": "1", "مبلغ": "0"}), (3, {"کد": "1", "مبلغ": "0"}), (4, {"کد": "2", "مبلغ": ""})],
        {"code": "کد", "amount": "مبلغ"},
        {"code": "identifier", "amount": "amount"},
        unit="IRR", required={"code", "amount"},
    )
    assert result["summary"] == {"row_count": 3, "valid_row_count": 2, "error_count": 1, "warning_count": 1, "status": "error"}
    assert result["rows"][0]["values"]["amount"] == "0"
    assert result["warnings"] == [{"row": 3, "code": "duplicate_row"}]
    assert result["errors"][0]["issues"][0]["code"] == "required_value"


def test_persisted_validation_reads_all_source_rows_and_versions(tmp_path, monkeypatch):
    storage = tmp_path / "private"
    storage.mkdir()
    monkeypatch.setattr(settings, "storage", storage)
    engine = create_engine(f"sqlite:///{tmp_path / 'validation.db'}")
    m.Base.metadata.create_all(engine)
    csv = "کد پرسنلی,نام کارمند,تاریخ\n001,الف,1405/01/01\n002,ب,1405/01/02\n".encode()
    with Session(engine) as db:
        company = m.Company(name="شرکت")
        user = m.User(email="validate@example.com", name="کاربر", password_hash="x")
        db.add_all([company, user])
        db.flush()
        session = create_import_session(db, company.id, user, "employees_table", "employees")
        file = add_import_file(db, company.id, user, session.id, "employees.csv", csv, "development_unscanned")
        result = classify_and_map_file(db, company.id, user, session.id, file.id, "employees")
        assert result["sheets"][0]["interpretation_id"] is not None
        preview = validate_interpretation(db, company.id, user, session.id, file.id)
        assert preview["summary"]["row_count"] == 2
        assert preview["summary"]["valid_row_count"] == 2
        assert preview["status"] == "valid"
        assert session.state == "preview_ready"
        again = validate_interpretation(db, company.id, user, session.id, file.id)
        assert again["version"] == 2
    engine.dispose()
