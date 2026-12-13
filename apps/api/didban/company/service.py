"""Company settings and document numbering (D24).

Settings are created with defaults on first use, so creating a company does
not depend on this domain. Every change bumps the version and appends a
snapshot that documents and reports reference.

Numbers are issued inside the caller's transaction. The series row is locked
by the update, so concurrent requests are serialized, and a rollback leaves no
gap.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, InvalidInputError
from didban.company.fiscal import fiscal_year_of
from didban.persistence.models import Company, CompanySettings, CompanySettingsVersion


@dataclass(frozen=True)
class DocumentType:
    code: str
    label: str
    default_prefix: str


# Document types register here with their work packages.
DOCUMENT_TYPES: Final[dict[str, DocumentType]] = {
    "journal": DocumentType("journal", "سند حسابداری", "JV"),
}
DEFAULT_DIGITS: Final = 6

_SNAPSHOT_FIELDS: Final = (
    "entity_type",
    "legal_name",
    "national_id",
    "registration_number",
    "owner_national_code",
    "economic_code",
    "postal_code",
    "address",
    "phone",
    "display_unit",
    "fiscal_year_start_month",
    "fiscal_calendar_locked",
    "letterhead_footer",
    "logo_sha256",
    "logo_content_type",
)


@dataclass(frozen=True)
class IssuedNumber:
    document_type: str
    fiscal_year: int
    sequence: int
    text: str


def _snapshot(settings: CompanySettings) -> dict[str, Any]:
    return {field: getattr(settings, field) for field in _SNAPSHOT_FIELDS}


def ensure_settings(session: Session, access: CompanyAccess) -> CompanySettings:
    """Return the company's settings, creating the defaults on first use."""
    settings = session.get(CompanySettings, access.company_id)
    if settings is not None:
        return settings
    company = session.get(Company, access.company_id)
    if company is None:
        raise InvalidInputError("company not found")
    session.execute(
        text(
            "INSERT INTO company_settings (company_id, legal_name, updated_by)"
            " VALUES (:company_id, :legal_name, :actor) ON CONFLICT (company_id) DO NOTHING"
        ),
        {
            "company_id": access.company_id,
            "legal_name": company.name,
            "actor": access.actor.user_id,
        },
    )
    settings = session.get(CompanySettings, access.company_id, populate_existing=True)
    if settings is None:
        raise RuntimeError("company settings were not created")
    if session.get(CompanySettingsVersion, (access.company_id, settings.version)) is None:
        session.add(
            CompanySettingsVersion(
                company_id=access.company_id,
                version=settings.version,
                snapshot=_snapshot(settings),
                created_by=access.actor.user_id,
            )
        )
        session.flush()
    return settings


def _document_type(code: str) -> DocumentType:
    try:
        return DOCUMENT_TYPES[code]
    except KeyError:
        raise InvalidInputError("unknown document type", field_name="document_type") from None


def _ensure_series(session: Session, access: CompanyAccess, kind: DocumentType, year: int) -> None:
    """Create the year's series from the latest earlier settings, or the defaults."""
    session.execute(
        text(
            """
            INSERT INTO document_number_series
                (company_id, document_type, fiscal_year, prefix, digits, updated_by)
            SELECT :company_id, :document_type, :fiscal_year,
                   COALESCE(latest.prefix, :prefix), COALESCE(latest.digits, :digits), :actor
            FROM (SELECT 1) AS one
            LEFT JOIN LATERAL (
                SELECT prefix, digits FROM document_number_series
                WHERE company_id = :company_id AND document_type = :document_type
                  AND fiscal_year < :fiscal_year
                ORDER BY fiscal_year DESC LIMIT 1
            ) AS latest ON true
            ON CONFLICT (company_id, document_type, fiscal_year) DO NOTHING
            """
        ),
        {
            "company_id": access.company_id,
            "document_type": kind.code,
            "fiscal_year": year,
            "prefix": kind.default_prefix,
            "digits": DEFAULT_DIGITS,
            "actor": access.actor.user_id,
        },
    )


def issue_number(
    session: Session, access: CompanyAccess, document_type: str, on: date
) -> IssuedNumber:
    """Issue the next gapless number for a document dated ``on``.

    The calling document service checks its own permission and runs this in
    the same transaction as the document it numbers.
    """
    kind = _document_type(document_type)
    settings = ensure_settings(session, access)
    year = fiscal_year_of(on, settings.fiscal_year_start_month).name
    _ensure_series(session, access, kind, year)
    row = session.execute(
        text(
            """
            UPDATE document_number_series
            SET last_number = last_number + 1
            WHERE company_id = :company_id AND document_type = :document_type
              AND fiscal_year = :fiscal_year
            RETURNING last_number, prefix, digits
            """
        ),
        {"company_id": access.company_id, "document_type": kind.code, "fiscal_year": year},
    ).one()
    sequence = int(row.last_number)
    return IssuedNumber(
        document_type=kind.code,
        fiscal_year=year,
        sequence=sequence,
        text=f"{row.prefix}-{year}-{sequence:0{row.digits}d}",
    )


def current_settings(session: Session, access: CompanyAccess) -> CompanySettings:
    access.require("company_settings", "view")
    return ensure_settings(session, access)


def settings_version(session: Session, access: CompanyAccess, version: int) -> dict[str, Any]:
    access.require("company_settings", "view")
    row = session.scalar(
        select(CompanySettingsVersion).where(
            CompanySettingsVersion.company_id == access.company_id,
            CompanySettingsVersion.version == version,
        )
    )
    if row is None:
        raise InvalidInputError("settings version not found", field_name="version")
    return row.snapshot
