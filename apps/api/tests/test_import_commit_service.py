from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from didban import models as m
from didban.dimensions_models import Dimension
from didban.import_commit_service import commit_confirmed_import
from didban.import_models import (
    ImportConfirmation,
    ImportFile,
    ImportInterpretation,
    ImportRowEvidence,
    ImportSession,
    ImportValidation,
)


def test_confirmed_dimension_commit_creates_domain_record_and_row_evidence(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'commit.db'}")
    m.Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = m.Company(name="شرکت")
        user = m.User(email="commit@example.com", name="کاربر", password_hash="x")
        db.add_all([company, user])
        db.flush()
        db.add(m.Membership(company_id=company.id, user_id=user.id, role="owner", active=True))
        db.flush()
        session = ImportSession(company_id=company.id, actor_id=user.id, entry_point="dimensions", target_family="dimensions", state="preview_confirmed", version=2, current_version=4)
        db.add(session)
        db.flush()
        file = ImportFile(company_id=company.id, import_session_id=session.id, original_name="dimensions.csv", storage_key="x", sha256="s" * 64, mime_type="text/csv", size=1, row_count=1, sheet_count=1, state="profiled")
        db.add(file)
        db.flush()
        interpretation = ImportInterpretation(company_id=company.id, file_id=file.id, sheet_name="CSV", version=1, family="dimensions", header_row=1, mapping_json={"name": "نام", "kind": "نوع"}, field_confidence_json={"name": 1, "kind": 1}, input_digest="i" * 64, output_digest="m" * 64, provenance="rule", actor_id=user.id, state="proposed")
        db.add(interpretation)
        db.flush()
        validation = ImportValidation(company_id=company.id, interpretation_id=interpretation.id, version=1, status="valid", error_count=0, warning_count=0, valid_row_count=1, summary_json={"status": "valid"}, row_errors_json={"rows": [{"source_row": 2, "values": {"name": "مرکز غرب", "kind": "project"}, "cells": {"name": {"raw": "مرکز غرب"}, "kind": {"raw": "پروژه"}}}]}, digest="v" * 64, control_version="deterministic-v1")
        db.add(validation)
        confirmation = ImportConfirmation(company_id=company.id, import_session_id=session.id, preview_version=1, actor_id=user.id, mapping_digest="m" * 64, validation_digest="v" * 64, confirmed_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc))
        db.add(confirmation)
        db.flush()
        result = commit_confirmed_import(db, company.id, user, session.id, confirmation.id)
        assert result["state"] == "completed"
        assert result["evidence_count"] == 1
        assert db.scalar(select(Dimension).where(Dimension.company_id == company.id)).name == "مرکز غرب"
        evidence = db.scalar(select(ImportRowEvidence).where(ImportRowEvidence.company_id == company.id))
        assert evidence.source_row_number == 2
        assert evidence.domain_record_id == result["records"][0]["record_id"]
    engine.dispose()
