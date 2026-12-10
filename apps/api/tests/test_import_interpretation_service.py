"""Phase 2 tests: rule classification, mappings, revisions and question barrier."""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from didban import models as m
from didban.config import settings
from didban.import_interpretation_service import (
    classify_and_map_file,
    classify_sheet,
    map_profile,
)
from didban.import_models import ImportInterpretation
from didban.import_profile_service import add_import_file, create_import_session

PROFILE = {
    "sheet": "فروش",
    "header_row": 3,
    "columns": [
        {"header": "شماره فاکتور", "alias_fields": ["invoice_id"], "filled": 2},
        {"header": "طرف حساب", "alias_fields": ["party_id"], "filled": 2},
        {"header": "تاریخ", "alias_fields": ["date"], "filled": 2},
        {"header": "مبلغ", "alias_fields": ["amount"], "filled": 2},
    ],
}


def test_sales_profile_is_rule_candidate_and_mapping_is_exact():
    result = classify_sheet(PROFILE, "commercial_invoices")
    assert result["decision"] == "rule_candidate"
    assert result["selected_family"] == "commercial_invoices"
    mapped = map_profile(PROFILE, "commercial_invoices")
    assert mapped["mapping"]["issue_date"] == "تاریخ"
    assert mapped["mapping"]["party_name"] == "طرف حساب"
    assert mapped["mapping"]["vendor_reference"] == "شماره فاکتور"
    assert mapped["requires_review"] is True
    assert "item_description" in mapped["missing_required"]


def test_ambiguous_profile_does_not_select_family():
    profile = {
        "sheet": "مبالغ",
        "header_row": 1,
        "columns": [
            {"header": "شماره", "alias_fields": ["reference"], "filled": 2},
            {"header": "شرح", "alias_fields": [], "filled": 2},
            {"header": "مبلغ", "alias_fields": ["amount"], "filled": 2},
            {"header": "تاریخ", "alias_fields": ["date"], "filled": 2},
        ],
    }
    result = classify_sheet(profile)
    assert result["decision"] in {"needs_question", "unknown"}
    assert result["selected_family"] is None


def test_interpretation_revision_is_append_only_and_session_stops_for_question(tmp_path, monkeypatch):
    storage = tmp_path / "private"
    storage.mkdir()
    monkeypatch.setattr(settings, "storage", storage)
    engine = create_engine(f"sqlite:///{tmp_path / 'revision.db'}")
    m.Base.metadata.create_all(engine)
    csv = "شماره فاکتور,طرف حساب,تاریخ,مبلغ,شرح کالا\nF1,C1,1405/01/01,1000,خدمت\n".encode()
    with Session(engine) as db:
        company = m.Company(name="شرکت")
        user = m.User(email="import@example.com", name="کاربر", password_hash="x")
        db.add_all([company, user])
        db.flush()
        session = create_import_session(db, company.id, user, "sales_table", "commercial_invoices")
        file = add_import_file(db, company.id, user, session.id, "sales.csv", csv, "development_unscanned")
        first = classify_and_map_file(db, company.id, user, session.id, file.id, "commercial_invoices")
        first_id = first["sheets"][0]["interpretation_id"]
        assert first_id is not None
        second = classify_and_map_file(db, company.id, user, session.id, file.id, "commercial_invoices")
        assert second["sheets"][0]["interpretation_id"] != first_id
        versions = list(
            db.scalars(
                select(ImportInterpretation)
                .where(ImportInterpretation.company_id == company.id, ImportInterpretation.file_id == file.id)
                .order_by(ImportInterpretation.version)
            )
        )
        assert [item.version for item in versions] == [1, 2]
        assert all(item.state == "needs_review" for item in versions)

        uncertain = "شرح,مبلغ,تاریخ\nX,100,1405/01/01\n".encode()
        other = add_import_file(db, company.id, user, session.id, "uncertain.csv", uncertain, "development_unscanned")
        result = classify_and_map_file(db, company.id, user, session.id, other.id, None)
        assert session.state == "waiting_for_question"
        assert result["sheets"][0]["interpretation_id"] is None

    engine.dispose()
