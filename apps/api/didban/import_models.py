"""Versioned template-free Excel/CSV import sessions, interpretations, questions and row evidence.

Original files are never modified. Every profile, interpretation, mapping, validation and
confirmation is an append-only version; corrections create a new version instead of editing
an earlier one. Domain records link back to the source sheet and row through ImportRowEvidence.
"""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity, Tenant, Versioned

IMPORT_SESSION_STATES = (
    "profiling",
    "classifying",
    "mapping",
    "waiting_for_question",
    "preview_ready",
    "waiting_for_confirmation",
    "preview_confirmed",
    "committing",
    "completed",
    "completed_limited",
    "failed",
    "cancelled",
)
TERMINAL_IMPORT_STATES = ("completed", "completed_limited", "failed", "cancelled")
INTERPRETATION_PROVENANCE = ("rule", "model", "human", "rule_plus_model", "model_plus_human")


def _session_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["company_id", "import_session_id"], ["import_sessions.company_id", "import_sessions.id"]
    )


def _file_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["company_id", "file_id"], ["import_files.company_id", "import_files.id"])


class ImportSession(Entity, Tenant, Versioned, Base):
    __tablename__ = "import_sessions"
    __table_args__ = (UniqueConstraint("company_id", "id"),)
    actor_id: Mapped[str] = mapped_column(String(36))
    entry_point: Mapped[str] = mapped_column(String(60))
    target_family: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(30), default="profiling")
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    error_code: Mapped[str | None] = mapped_column(String(60))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportFile(Entity, Tenant, Base):
    __tablename__ = "import_files"
    __table_args__ = (UniqueConstraint("company_id", "id"), _session_fk())
    import_session_id: Mapped[str] = mapped_column(String(36), index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    mime_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    sheet_count: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[str] = mapped_column(String(30), default="stored")


class ImportFileProfile(Entity, Tenant, Base):
    __tablename__ = "import_file_profiles"
    __table_args__ = (UniqueConstraint("company_id", "file_id", "version"), _file_fk())
    file_id: Mapped[str] = mapped_column(String(36), index=True)
    version: Mapped[int] = mapped_column(Integer)
    profile_json: Mapped[dict] = mapped_column(JSON)
    parser_version: Mapped[str] = mapped_column(String(30))


class ImportInterpretation(Entity, Tenant, Base):
    __tablename__ = "import_interpretations"
    __table_args__ = (UniqueConstraint("company_id", "file_id", "sheet_name", "version"), _file_fk())
    file_id: Mapped[str] = mapped_column(String(36), index=True)
    sheet_name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer)
    family: Mapped[str] = mapped_column(String(60))
    header_row: Mapped[int] = mapped_column(Integer, default=1)
    mapping_json: Mapped[dict] = mapped_column(JSON)
    field_confidence_json: Mapped[dict] = mapped_column(JSON)
    unit: Mapped[str | None] = mapped_column(String(20))
    calendar: Mapped[str | None] = mapped_column(String(20))
    model_name: Mapped[str | None] = mapped_column(String(80))
    model_version: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(80))
    model_request_id: Mapped[str | None] = mapped_column(String(36))
    input_digest: Mapped[str] = mapped_column(String(64))
    output_digest: Mapped[str] = mapped_column(String(64))
    provenance: Mapped[str] = mapped_column(String(30))
    actor_id: Mapped[str | None] = mapped_column(String(36))
    state: Mapped[str] = mapped_column(String(30), default="proposed")


class ImportValidation(Entity, Tenant, Base):
    __tablename__ = "import_validations"
    __table_args__ = (UniqueConstraint("company_id", "interpretation_id", "version"),)
    interpretation_id: Mapped[str] = mapped_column(String(36), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    warning_count: Mapped[int] = mapped_column(Integer, default=0)
    notice_count: Mapped[int] = mapped_column(Integer, default=0)
    valid_row_count: Mapped[int] = mapped_column(Integer, default=0)
    summary_json: Mapped[dict] = mapped_column(JSON)
    row_errors_json: Mapped[list] = mapped_column(JSON)
    digest: Mapped[str] = mapped_column(String(64))
    control_version: Mapped[str] = mapped_column(String(30))


class ImportQuestion(Entity, Tenant, Versioned, Base):
    __tablename__ = "import_questions"
    __table_args__ = (UniqueConstraint("company_id", "import_session_id", "question_key"), _session_fk())
    import_session_id: Mapped[str] = mapped_column(String(36), index=True)
    file_id: Mapped[str | None] = mapped_column(String(36))
    sheet_name: Mapped[str | None] = mapped_column(String(100))
    question_key: Mapped[str] = mapped_column(String(160))
    scope: Mapped[str] = mapped_column(String(20))
    question_type: Mapped[str] = mapped_column(String(30))
    prompt: Mapped[str] = mapped_column(Text)
    options_json: Mapped[list] = mapped_column(JSON)
    fields_json: Mapped[list] = mapped_column(JSON)
    blocks_session: Mapped[bool] = mapped_column(default=True)
    expected_version: Mapped[int] = mapped_column(Integer)
    answer_json: Mapped[dict | None] = mapped_column(JSON)
    answered_by: Mapped[str | None] = mapped_column(String(36))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(20), default="open")


class ImportConfirmation(Entity, Tenant, Base):
    __tablename__ = "import_confirmations"
    __table_args__ = (UniqueConstraint("company_id", "import_session_id", "preview_version"), _session_fk())
    import_session_id: Mapped[str] = mapped_column(String(36), index=True)
    preview_version: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[str] = mapped_column(String(36))
    mapping_digest: Mapped[str] = mapped_column(String(64))
    validation_digest: Mapped[str] = mapped_column(String(64))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ImportRowEvidence(Entity, Tenant, Base):
    __tablename__ = "import_row_evidence"
    __table_args__ = (
        UniqueConstraint("company_id", "import_file_id", "sheet_name", "source_row_number", "confirmation_id"),
    )
    import_file_id: Mapped[str] = mapped_column(String(36), index=True)
    confirmation_id: Mapped[str] = mapped_column(String(36), index=True)
    sheet_name: Mapped[str] = mapped_column(String(100))
    source_row_number: Mapped[int] = mapped_column(Integer)
    raw_values_json: Mapped[dict] = mapped_column(JSON)
    normalized_values_json: Mapped[dict] = mapped_column(JSON)
    domain_type: Mapped[str | None] = mapped_column(String(60))
    domain_record_id: Mapped[str | None] = mapped_column(String(36))
