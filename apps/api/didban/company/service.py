"""Company settings and document numbering (D24).

Settings are created with defaults on first use, so creating a company does
not depend on this domain. Every change bumps the version and appends a
snapshot that documents and reports reference.

Numbers are issued inside the caller's transaction. The series row is locked
by the update, so concurrent requests are serialized, and a rollback leaves no
gap.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, fields
from datetime import date
from typing import Any, Final, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from didban import storage
from didban.access.service import CompanyAccess, record_audit
from didban.company.fiscal import FARVARDIN, fiscal_year_of
from didban.company.jalali import MONTHS
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.persistence.models import (
    Branch,
    BranchTaxUnit,
    Company,
    CompanySettings,
    CompanySettingsVersion,
    DocumentNumberSeries,
    DocumentTemplate,
)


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
    "separate_posting_approval",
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


# --- Settings changes --------------------------------------------------------

EntityType = Literal["legal", "natural"]
DisplayUnit = Literal["IRR", "IRT"]

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
# Technical shapes only; statutory formats and check digits are verified under D10.
_IDENTIFIER_SHAPES: Final[dict[str, tuple[re.Pattern[str], str]]] = {
    "national_id": (re.compile(r"^[0-9]{11}$"), "national ID must be 11 digits"),
    "registration_number": (
        re.compile(r"^[0-9]{1,20}$"),
        "registration number must be up to 20 digits",
    ),
    "owner_national_code": (re.compile(r"^[0-9]{10}$"), "national code must be 10 digits"),
    "economic_code": (re.compile(r"^[0-9]{11,14}$"), "economic code must be 11 to 14 digits"),
    "postal_code": (re.compile(r"^[0-9]{10}$"), "postal code must be 10 digits"),
}
_TEXT_LIMITS: Final[dict[str, int]] = {
    "legal_name": 200,
    "address": 500,
    "phone": 30,
    "letterhead_footer": 500,
}


@dataclass(frozen=True)
class SettingsInput:
    entity_type: EntityType
    legal_name: str
    national_id: str | None
    registration_number: str | None
    owner_national_code: str | None
    economic_code: str | None
    postal_code: str | None
    address: str | None
    phone: str | None
    display_unit: DisplayUnit
    fiscal_year_start_month: int
    letterhead_footer: str | None
    separate_posting_approval: bool = False  # D27


def _optional_text(value: str | None, *, field_name: str) -> str | None:
    if value is None or not value.strip():
        return None
    cleaned = value.strip()
    if len(cleaned) > _TEXT_LIMITS[field_name]:
        raise InvalidInputError(
            f"{field_name} must be at most {_TEXT_LIMITS[field_name]} characters",
            field_name=field_name,
        )
    return cleaned


def _identifier(value: str | None, *, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[\s-]", "", value.translate(_DIGITS))
    if not cleaned:
        return None
    pattern, message = _IDENTIFIER_SHAPES[field_name]
    if not pattern.fullmatch(cleaned):
        raise InvalidInputError(message, field_name=field_name)
    return cleaned


def _validated(data: SettingsInput) -> dict[str, Any]:
    if data.entity_type not in ("legal", "natural"):
        raise InvalidInputError("unsupported entity type", field_name="entity_type")
    if data.display_unit not in ("IRR", "IRT"):
        raise InvalidInputError("unsupported display unit", field_name="display_unit")
    if not FARVARDIN <= data.fiscal_year_start_month <= MONTHS:
        raise InvalidInputError(
            "fiscal year start month must be between 1 and 12",
            field_name="fiscal_year_start_month",
        )
    legal_name = _optional_text(data.legal_name, field_name="legal_name")
    if legal_name is None:
        raise InvalidInputError("legal name is required", field_name="legal_name")
    values: dict[str, Any] = {
        "entity_type": data.entity_type,
        "legal_name": legal_name,
        "display_unit": data.display_unit,
        "fiscal_year_start_month": data.fiscal_year_start_month,
        "address": _optional_text(data.address, field_name="address"),
        "phone": _optional_text(data.phone, field_name="phone"),
        "letterhead_footer": _optional_text(data.letterhead_footer, field_name="letterhead_footer"),
        "separate_posting_approval": bool(data.separate_posting_approval),
    }
    for name in _IDENTIFIER_SHAPES:
        values[name] = _identifier(getattr(data, name), field_name=name)
    # Each entity type keeps only its own identifiers.
    if data.entity_type == "legal":
        values["owner_national_code"] = None
    else:
        values["national_id"] = None
        values["registration_number"] = None
    return values


def update_settings(
    session: Session, access: CompanyAccess, *, version: int, data: SettingsInput
) -> CompanySettings:
    """Apply a settings change at the given version and snapshot the result."""
    access.require("company_settings", "edit")
    ensure_settings(session, access)
    settings = session.get(
        CompanySettings, access.company_id, with_for_update=True, populate_existing=True
    )
    if settings is None:
        raise RuntimeError("company settings were not created")
    if settings.version != version:
        raise ConflictError("settings were changed by someone else")
    values = _validated(data)
    if (
        settings.fiscal_calendar_locked
        and values["fiscal_year_start_month"] != settings.fiscal_year_start_month
    ):
        raise ConflictError(
            "fiscal year start cannot change after the first fiscal period",
            field_name="fiscal_year_start_month",
        )
    changed = sorted(name for name, value in values.items() if getattr(settings, name) != value)
    if not changed:
        return settings
    for name, value in values.items():
        setattr(settings, name, value)
    settings.version += 1
    settings.updated_by = access.actor.user_id
    settings.updated_at = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(settings)
    session.add(
        CompanySettingsVersion(
            company_id=access.company_id,
            version=settings.version,
            snapshot=_snapshot(settings),
            created_by=access.actor.user_id,
        )
    )
    record_audit(
        session,
        access,
        event="company_settings.changed",
        detail={"version": settings.version, "fields": changed},
    )
    session.flush()
    return settings


def lock_fiscal_calendar(session: Session, access: CompanyAccess) -> CompanySettings:
    """Freeze the fiscal-year start. Called when the first fiscal period is created."""
    ensure_settings(session, access)
    settings = session.get(
        CompanySettings, access.company_id, with_for_update=True, populate_existing=True
    )
    if settings is None:
        raise RuntimeError("company settings were not created")
    if settings.fiscal_calendar_locked:
        return settings
    settings.fiscal_calendar_locked = True
    settings.version += 1
    settings.updated_by = access.actor.user_id
    settings.updated_at = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(settings)
    session.add(
        CompanySettingsVersion(
            company_id=access.company_id,
            version=settings.version,
            snapshot=_snapshot(settings),
            created_by=access.actor.user_id,
        )
    )
    record_audit(
        session,
        access,
        event="company_settings.fiscal_calendar_locked",
        detail={"version": settings.version},
    )
    session.flush()
    return settings


def settings_input(settings: CompanySettings) -> SettingsInput:
    """The editable values of the current settings."""
    return SettingsInput(**{f.name: getattr(settings, f.name) for f in fields(SettingsInput)})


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


# --- Letterhead logo ----------------------------------------------------------

LOGO_MAX_BYTES: Final = 1024 * 1024
_LOGO_SIGNATURES: Final = {
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}


def _logo_type(content: bytes) -> str:
    """The logo's content type, taken from its bytes rather than the client's claim."""
    if not content:
        raise InvalidInputError("logo file is empty", field_name="logo")
    if len(content) > LOGO_MAX_BYTES:
        raise InvalidInputError("logo exceeds 1 MB", field_name="logo")
    for content_type, signature in _LOGO_SIGNATURES.items():
        if content.startswith(signature):
            return content_type
    raise InvalidInputError("logo must be a PNG or JPEG image", field_name="logo")


def _apply_logo(
    session: Session,
    access: CompanyAccess,
    *,
    version: int,
    stored: storage.StoredFile | None,
    content_type: str | None,
) -> CompanySettings:
    access.require("company_settings", "edit")
    ensure_settings(session, access)
    settings = session.get(
        CompanySettings, access.company_id, with_for_update=True, populate_existing=True
    )
    if settings is None:
        raise RuntimeError("company settings were not created")
    if settings.version != version:
        raise ConflictError("settings were changed by someone else")
    new_sha = stored.sha256 if stored else None
    if settings.logo_sha256 == new_sha:
        return settings
    settings.logo_storage_key = stored.key if stored else None
    settings.logo_sha256 = new_sha
    settings.logo_content_type = content_type
    settings.version += 1
    settings.updated_by = access.actor.user_id
    settings.updated_at = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(settings)
    session.add(
        CompanySettingsVersion(
            company_id=access.company_id,
            version=settings.version,
            snapshot=_snapshot(settings),
            created_by=access.actor.user_id,
        )
    )
    record_audit(
        session,
        access,
        event="company_settings.logo_set" if stored else "company_settings.logo_removed",
        detail={"version": settings.version, "sha256": new_sha},
    )
    session.flush()
    return settings


def set_logo(
    session: Session, access: CompanyAccess, *, version: int, content: bytes
) -> CompanySettings:
    """Store a new letterhead logo and record it as a settings version."""
    access.require("company_settings", "edit")
    content_type = _logo_type(content)
    stored = storage.put(access.company_id, "logo", content)
    return _apply_logo(session, access, version=version, stored=stored, content_type=content_type)


def remove_logo(session: Session, access: CompanyAccess, *, version: int) -> CompanySettings:
    """Remove the logo from current settings. Earlier versions keep their reference."""
    return _apply_logo(session, access, version=version, stored=None, content_type=None)


def logo(session: Session, access: CompanyAccess) -> tuple[bytes, str, str]:
    """The current logo's content, content type, and checksum."""
    settings = current_settings(session, access)
    if not (settings.logo_storage_key and settings.logo_sha256 and settings.logo_content_type):
        raise NotFoundError("company has no logo")
    content = storage.read(settings.logo_storage_key, settings.logo_sha256)
    return content, settings.logo_content_type, settings.logo_sha256


# --- Branch tax units ---------------------------------------------------------

_TAX_BRANCH_CODE = re.compile(r"^[0-9]{1,10}$")


@dataclass(frozen=True)
class TaxUnitInput:
    tax_branch_code: str
    postal_code: str | None
    address: str | None


def _branch(session: Session, access: CompanyAccess, branch_id: uuid.UUID) -> Branch:
    branch = session.scalar(
        select(Branch).where(Branch.company_id == access.company_id, Branch.id == branch_id)
    )
    if branch is None or not access.can_see_branch(branch_id):
        raise NotFoundError("branch not found")
    return branch


def list_tax_units(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[BranchTaxUnit]:
    access.require("company_settings", permission)
    rows = session.scalars(
        select(BranchTaxUnit)
        .where(BranchTaxUnit.company_id == access.company_id)
        .order_by(BranchTaxUnit.tax_branch_code)
    ).all()
    return [row for row in rows if access.can_see_branch(row.branch_id)]


def list_tax_units_with_branches(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[tuple[BranchTaxUnit, Branch]]:
    """Tax units with their branch code and name, within the caller's branch scope.

    Reading a tax unit needs only company settings access; the branch identity
    shown with it comes from the unit's own branch, not the branch list.
    """
    units = list_tax_units(session, access, permission=permission)
    branches = {
        b.id: b
        for b in session.scalars(
            select(Branch).where(
                Branch.company_id == access.company_id,
                Branch.id.in_([u.branch_id for u in units]),
            )
        )
    }
    return [(u, branches[u.branch_id]) for u in units]


def tax_unit_branch(session: Session, access: CompanyAccess, branch_id: uuid.UUID) -> Branch:
    return _branch(session, access, branch_id)


def set_tax_unit(
    session: Session,
    access: CompanyAccess,
    branch_id: uuid.UUID,
    *,
    version: int,
    data: TaxUnitInput,
) -> BranchTaxUnit:
    """Create (version 0) or change a branch's tax unit."""
    access.require("company_settings", "edit")
    _branch(session, access, branch_id)
    code = re.sub(r"\s", "", (data.tax_branch_code or "").translate(_DIGITS))
    if not _TAX_BRANCH_CODE.fullmatch(code):
        raise InvalidInputError(
            "tax branch code must be up to 10 digits", field_name="tax_branch_code"
        )
    postal_code = _identifier(data.postal_code, field_name="postal_code")
    address = _optional_text(data.address, field_name="address")
    clash = session.scalar(
        select(BranchTaxUnit.branch_id).where(
            BranchTaxUnit.company_id == access.company_id,
            BranchTaxUnit.tax_branch_code == code,
            BranchTaxUnit.branch_id != branch_id,
        )
    )
    if clash is not None:
        raise ConflictError("tax branch code is already used", field_name="tax_branch_code")
    unit = session.get(
        BranchTaxUnit, (access.company_id, branch_id), with_for_update=True, populate_existing=True
    )
    current = unit.version if unit is not None else 0
    if current != version:
        raise ConflictError("tax unit was changed by someone else")
    if unit is None:
        unit = BranchTaxUnit(
            company_id=access.company_id,
            branch_id=branch_id,
            tax_branch_code=code,
            postal_code=postal_code,
            address=address,
            version=1,
            updated_by=access.actor.user_id,
        )
        session.add(unit)
    elif (unit.tax_branch_code, unit.postal_code, unit.address) == (code, postal_code, address):
        return unit
    else:
        unit.tax_branch_code, unit.postal_code, unit.address = code, postal_code, address
        unit.version += 1
        unit.updated_by = access.actor.user_id
        unit.updated_at = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(unit)
    record_audit(
        session,
        access,
        event="branch_tax_unit.changed",
        detail={"branch_id": str(branch_id), "version": unit.version},
    )
    return unit


# --- Number series -------------------------------------------------------------

_PREFIX = re.compile(r"^[A-Z][A-Z0-9]{0,9}$")
MIN_DIGITS: Final = 3
MAX_DIGITS: Final = 10


@dataclass(frozen=True)
class SeriesView:
    document_type: str
    label: str
    fiscal_year: int
    prefix: str
    digits: int
    last_number: int
    version: int

    @property
    def locked(self) -> bool:
        return self.last_number > 0

    @property
    def example(self) -> str:
        next_number = self.last_number + 1
        return f"{self.prefix}-{self.fiscal_year}-{next_number:0{self.digits}d}"


def _series_view(kind: DocumentType, year: int, row: DocumentNumberSeries | None) -> SeriesView:
    if row is not None:
        return SeriesView(
            kind.code, kind.label, year, row.prefix, row.digits, row.last_number, row.version
        )
    return SeriesView(kind.code, kind.label, year, kind.default_prefix, DEFAULT_DIGITS, 0, 0)


def _latest_series(
    session: Session, access: CompanyAccess, kind: DocumentType, year: int
) -> DocumentNumberSeries | None:
    return session.scalar(
        select(DocumentNumberSeries)
        .where(
            DocumentNumberSeries.company_id == access.company_id,
            DocumentNumberSeries.document_type == kind.code,
            DocumentNumberSeries.fiscal_year <= year,
        )
        .order_by(DocumentNumberSeries.fiscal_year.desc())
        .limit(1)
    )


def list_series(
    session: Session, access: CompanyAccess, fiscal_year: int, *,
    permission: Literal["view", "export"] = "view",
) -> list[SeriesView]:
    """Each document type's numbering for a fiscal year, without creating rows."""
    access.require("company_settings", permission)
    views = []
    for kind in DOCUMENT_TYPES.values():
        row = _latest_series(session, access, kind, fiscal_year)
        if row is not None and row.fiscal_year != fiscal_year:
            # Inherited settings for a year that has no series yet.
            views.append(
                SeriesView(kind.code, kind.label, fiscal_year, row.prefix, row.digits, 0, 0)
            )
        else:
            views.append(_series_view(kind, fiscal_year, row))
    return views


def update_series(
    session: Session,
    access: CompanyAccess,
    document_type: str,
    fiscal_year: int,
    *,
    version: int,
    prefix: str,
    digits: int,
) -> SeriesView:
    """Change a year's numbering before its first number (D24)."""
    access.require("company_settings", "edit")
    kind = _document_type(document_type)
    cleaned = prefix.strip().upper()
    if not _PREFIX.fullmatch(cleaned):
        raise InvalidInputError(
            "prefix must start with a letter and use up to 10 Latin letters or digits",
            field_name="prefix",
        )
    if not MIN_DIGITS <= digits <= MAX_DIGITS:
        raise InvalidInputError("digits must be between 3 and 10", field_name="digits")
    clash = session.scalar(
        select(DocumentNumberSeries.document_type).where(
            DocumentNumberSeries.company_id == access.company_id,
            DocumentNumberSeries.fiscal_year == fiscal_year,
            DocumentNumberSeries.prefix == cleaned,
            DocumentNumberSeries.document_type != kind.code,
        )
    )
    if clash is not None:
        raise ConflictError("prefix is already used this fiscal year", field_name="prefix")
    _ensure_series(session, access, kind, fiscal_year)
    row = session.get(
        DocumentNumberSeries,
        (access.company_id, kind.code, fiscal_year),
        with_for_update=True,
        populate_existing=True,
    )
    if row is None:
        raise RuntimeError("number series was not created")
    # A series created just now for this request counts as the version shown.
    if row.version != version and not (version == 0 and row.version == 1):
        raise ConflictError("numbering was changed by someone else")
    if (row.prefix, row.digits) == (cleaned, digits):
        return _series_view(kind, fiscal_year, row)
    if row.last_number > 0:
        raise ConflictError(
            "numbering already issued for this fiscal year", field_name="prefix"
        )
    row.prefix, row.digits = cleaned, digits
    row.version += 1
    row.updated_by = access.actor.user_id
    row.updated_at = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(row)
    record_audit(
        session,
        access,
        event="number_series.changed",
        detail={
            "document_type": kind.code,
            "fiscal_year": fiscal_year,
            "prefix": cleaned,
            "digits": digits,
            "version": row.version,
        },
    )
    return _series_view(kind, fiscal_year, row)


# --- Document templates --------------------------------------------------------

_TEMPLATE_TITLE_LIMIT: Final = 120


@dataclass(frozen=True)
class TemplateInput:
    title: str
    show_logo: bool
    show_tax_identity: bool
    footer: str | None


@dataclass(frozen=True)
class TemplateView:
    document_type: str
    label: str
    title: str
    show_logo: bool
    show_tax_identity: bool
    footer: str | None
    version: int


def _template_view(kind: DocumentType, row: DocumentTemplate | None) -> TemplateView:
    if row is None:
        return TemplateView(kind.code, kind.label, kind.label, True, True, None, 0)
    return TemplateView(
        kind.code, kind.label, row.title, row.show_logo, row.show_tax_identity, row.footer,
        row.version,
    )


def list_templates(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[TemplateView]:
    access.require("company_settings", permission)
    rows = {
        row.document_type: row
        for row in session.scalars(
            select(DocumentTemplate).where(DocumentTemplate.company_id == access.company_id)
        )
    }
    return [_template_view(kind, rows.get(kind.code)) for kind in DOCUMENT_TYPES.values()]


def update_template(
    session: Session,
    access: CompanyAccess,
    document_type: str,
    *,
    version: int,
    data: TemplateInput,
) -> TemplateView:
    access.require("company_settings", "edit")
    kind = _document_type(document_type)
    title = (data.title or "").strip()
    if not title or len(title) > _TEMPLATE_TITLE_LIMIT:
        raise InvalidInputError("title must be 1 to 120 characters", field_name="title")
    footer = _optional_text(data.footer, field_name="letterhead_footer")
    row = session.get(
        DocumentTemplate,
        (access.company_id, kind.code),
        with_for_update=True,
        populate_existing=True,
    )
    if (row.version if row is not None else 0) != version:
        raise ConflictError("template was changed by someone else")
    values = (title, data.show_logo, data.show_tax_identity, footer)
    if row is None:
        row = DocumentTemplate(
            company_id=access.company_id,
            document_type=kind.code,
            title=title,
            show_logo=data.show_logo,
            show_tax_identity=data.show_tax_identity,
            footer=footer,
            version=1,
            updated_by=access.actor.user_id,
        )
        session.add(row)
    elif (row.title, row.show_logo, row.show_tax_identity, row.footer) == values:
        return _template_view(kind, row)
    else:
        row.title, row.show_logo, row.show_tax_identity, row.footer = values
        row.version += 1
        row.updated_by = access.actor.user_id
        row.updated_at = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(row)
    record_audit(
        session,
        access,
        event="document_template.changed",
        detail={"document_type": kind.code, "version": row.version},
    )
    return _template_view(kind, row)
