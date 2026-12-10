import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from didban import models as m
from didban.errors import DomainError
from didban.import_models import ImportFile, ImportInterpretation, ImportQuestion, ImportValidation
from didban.import_profile_service import create_import_session
from didban.import_question_service import answer_question, confirm_preview, open_question


def _db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'questions.db'}")
    m.Base.metadata.create_all(engine)
    return engine


def test_question_answer_is_versioned_and_updates_interpretation(tmp_path):
    engine = _db(tmp_path)
    with Session(engine) as db:
        company = m.Company(name="شرکت")
        user = m.User(email="question@example.com", name="کاربر", password_hash="x")
        db.add_all([company, user])
        db.flush()
        session = create_import_session(db, company.id, user, "sales", "commercial_invoices")
        file = ImportFile(company_id=company.id, import_session_id=session.id, original_name="sales.csv", storage_key="file-1", sha256="s" * 64, mime_type="text/csv", size=1, row_count=1, sheet_count=1, state="profiled")
        db.add(file)
        db.flush()
        interpretation = ImportInterpretation(company_id=company.id, file_id=file.id, sheet_name="فروش", version=1, family="commercial_invoices", header_row=1, mapping_json={"issue_date": "تاریخ", "amount": "مبلغ"}, field_confidence_json={"issue_date": 0.99}, calendar=None, unit=None, input_digest="i" * 64, output_digest="o" * 64, provenance="rule", actor_id=user.id, state="needs_review")
        db.add(interpretation)
        db.flush()
        question = open_question(db, company.id, user, session, question_key=f"unit:{file.id}:فروش", file_id=file.id, sheet_name="فروش", question_type="unit", prompt="واحد؟", options=[{"key": "IRR", "label": "ریال"}, {"key": "TOMAN", "label": "تومان"}])
        expected = session.version
        result = answer_question(db, company.id, user, session.id, question.id, "TOMAN", expected)
        assert result["question"]["state"] == "answered"
        assert session.state == "mapping"
        revisions = list(db.scalars(select(ImportInterpretation).where(ImportInterpretation.file_id == file.id).order_by(ImportInterpretation.version)))
        assert [item.version for item in revisions] == [1, 2]
        assert revisions[-1].unit == "TOMAN"
        assert revisions[-1].provenance == "model_plus_human"
        assert db.get(ImportQuestion, question.id).answered_by == user.id
    engine.dispose()


def test_stale_question_answer_is_rejected(tmp_path):
    engine = _db(tmp_path)
    with Session(engine) as db:
        company = m.Company(name="شرکت")
        user = m.User(email="stale@example.com", name="کاربر", password_hash="x")
        db.add_all([company, user])
        db.flush()
        session = create_import_session(db, company.id, user, "sales", "sales")
        question = open_question(db, company.id, user, session, question_key="family:file:sheet", file_id="file", sheet_name="sheet", question_type="family", prompt="نوع؟", options=[{"key": "sales", "label": "فروش"}])
        with pytest.raises(DomainError) as error:
            answer_question(db, company.id, user, session.id, question.id, "sales", session.version - 1)
        assert error.value.code == "stale_version"
    engine.dispose()


def test_preview_confirmation_requires_exact_digests(tmp_path):
    engine = _db(tmp_path)
    with Session(engine) as db:
        company = m.Company(name="شرکت")
        user = m.User(email="confirm@example.com", name="کاربر", password_hash="x")
        db.add_all([company, user])
        db.flush()
        session = create_import_session(db, company.id, user, "sales", "sales")
        file = ImportFile(company_id=company.id, import_session_id=session.id, original_name="sales.csv", storage_key="file-1", sha256="s" * 64, mime_type="text/csv", size=1, row_count=1, sheet_count=1, state="profiled")
        db.add(file)
        db.flush()
        interpretation = ImportInterpretation(company_id=company.id, file_id=file.id, sheet_name="CSV", version=1, family="sales", header_row=1, mapping_json={"date": "تاریخ"}, field_confidence_json={"date": 0.99}, input_digest="i" * 64, output_digest="m" * 64, provenance="rule", actor_id=user.id, state="proposed")
        db.add(interpretation)
        db.flush()
        validation = ImportValidation(company_id=company.id, interpretation_id=interpretation.id, version=1, status="valid", error_count=0, warning_count=0, valid_row_count=1, summary_json={"status": "valid"}, row_errors_json=[], digest="v" * 64, control_version="deterministic-v1")
        db.add(validation)
        db.flush()
        result = confirm_preview(db, company.id, user, session.id, 1, "m" * 64, "v" * 64, session.version)
        assert result["state"] == "preview_confirmed"
        assert result["confirmation_id"]
        with pytest.raises(DomainError) as error:
            confirm_preview(db, company.id, user, session.id, 1, "m" * 64, "v" * 64, session.version - 1)
        assert error.value.code == "stale_version"
    engine.dispose()
