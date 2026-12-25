"""Parameterized reports and dashboards over the authorized standard-report sources."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from itertools import combinations
from typing import Annotated, Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    model_validator,
)
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, list_access_profiles
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.journal_inputs import digest
from didban.ledger.journal_references import require_branch
from didban.ledger.ledger_reports import Filters
from didban.ledger.statement_rows import ReportRow, Section
from didban.persistence.studio_models import StudioReport, StudioReportApproval, StudioReportVersion
from didban.reporting import operational, standard

Amount = Literal["opening_irr", "change_irr", "closing_irr"]
Dimension = Literal["label", "reference", "document_date", "status", "branch_id", "account_id"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Chart = Literal[
    "line",
    "stacked-area",
    "range-band",
    "grouped-bar",
    "combo",
    "column",
    "ranked-bar",
    "grouped-column",
    "stacked-bar",
    "percent-stacked",
    "waterfall",
    "pareto",
    "bump",
    "small-multiples",
    "matrix",
    "calendar",
    "scatter",
    "bubble",
    "histogram",
    "box",
    "dumbbell",
    "bullet",
    "treemap",
    "sunburst",
    "sankey",
    "funnel",
    "donut",
    "timeline",
    "map",
    "diverging-bar",
    "radar",
    "metric",
    "table",
]
_RESULT = TypeAdapter(standard.Report)


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Period(_Input):
    fiscal_year: int | None = Field(default=None, ge=1300, le=1700)
    start_date: date | None = None
    end_date: date | None = None
    branch_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def valid(self) -> Period:
        if self.fiscal_year is not None and self.start_date is None and self.end_date is None:
            return self
        if (
            self.fiscal_year is not None
            or self.start_date is None
            or self.end_date is None
            or self.start_date > self.end_date
        ):
            raise ValueError("use a fiscal year or an inclusive date range")
        return self

    def filters(self) -> Filters:
        return Filters(self.fiscal_year, self.start_date, self.end_date, self.branch_id)


class Formula(_Input):
    left: Amount
    right: Amount
    operation: Literal["add", "subtract"]
    output: Amount


class Placement(_Input):
    row: int = Field(strict=True, ge=0, le=255)
    column: int = Field(strict=True, ge=0, le=127)
    row_span: int = Field(strict=True, ge=1, le=256)
    column_span: int = Field(strict=True, ge=1, le=128)

    def overlaps(self, other: Placement) -> bool:
        return (
            self.row < other.row + other.row_span
            and other.row < self.row + self.row_span
            and self.column < other.column + other.column_span
            and other.column < self.column + self.column_span
        )


class Widget(_Input):
    title: Name
    chart: Chart = "table"
    section: int = Field(default=1, ge=0, le=250)
    columns: list[Amount] = Field(
        default=["opening_irr", "change_irr", "closing_irr"], min_length=1, max_length=3
    )
    branch_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    status: Name | None = None
    group_by: Dimension | None = None
    pivot_by: Dimension | None = None
    formula: Formula | None = None
    source: standard.Kind | None = None
    placement: Placement | None = None
    branch_regions: dict[uuid.UUID, Name] = Field(default_factory=dict, max_length=100)

    @model_validator(mode="after")
    def pivot_dimensions(self) -> Widget:
        if self.pivot_by and (self.group_by is None or self.group_by == self.pivot_by):
            raise ValueError("pivot and grouping require two distinct dimensions")
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("columns must be unique")
        if self.branch_regions and (
            self.chart != "map" or self.group_by not in (None, "branch_id")
        ):
            raise ValueError("branch regions require a map using branch data")
        return self


class Definition(_Input):
    title: Name
    source: standard.Kind
    period: Period
    visibility: Literal["personal", "shared"] = "personal"
    presentation: Literal["report", "dashboard"] = "report"
    mode: Literal["fixed", "live"] = "fixed"
    widgets: list[Widget] = Field(default_factory=list, max_length=32)
    default_for_profiles: list[str] = Field(
        default_factory=list,
        max_length=100,
        validation_alias=AliasChoices("default_for_profiles", "default_for_roles"),
    )

    @model_validator(mode="after")
    def shared_defaults(self) -> Definition:
        self.default_for_profiles = sorted(set(self.default_for_profiles))
        if self.default_for_profiles and (
            self.presentation != "dashboard" or self.visibility != "shared"
        ):
            raise ValueError("access defaults apply to shared dashboards")
        placed = [widget.placement for widget in self.widgets if widget.placement is not None]
        if any(left.overlaps(right) for left, right in combinations(placed, 2)):
            raise ValueError("widget placements must not overlap")
        if self.period.branch_id is not None and any(
            branch != self.period.branch_id
            for widget in self.widgets
            for branch in widget.branch_regions
        ):
            raise ValueError("map regions must cover only the selected branch")
        return self


@dataclass(frozen=True)
class Saved:
    id: uuid.UUID
    version: int
    digest: str
    definition: Definition
    report: standard.Report
    approved_by: uuid.UUID | None
    can_edit: bool


@dataclass(frozen=True)
class Summary:
    id: uuid.UUID
    version: int
    title: str
    presentation: str
    mode: str
    access_default: bool
    can_delete: bool
    can_edit: bool


def _matches(row: ReportRow, widget: Widget) -> bool:
    return (not widget.branch_ids or row.branch_id in widget.branch_ids) and (
        widget.status is None or row.status == widget.status
    )


def _dimension(row: ReportRow, field: Dimension) -> str | None:
    value = getattr(row, field)
    return str(value) if value is not None else None


def widget_rows(rows: list[ReportRow], widget: Widget) -> list[ReportRow]:
    details = []
    groups: dict[tuple[str, str | None], list[dict[str, str | None]]] = defaultdict(list)
    for row in rows:
        if not _matches(row, widget):
            continue
        values = {
            column: getattr(row, column) if column in widget.columns else None
            for column in _AMOUNTS
        }
        if (formula := widget.formula) is not None:
            left, right = getattr(row, formula.left), getattr(row, formula.right)
            sign = 1 if formula.operation == "add" else -1
            values[formula.output] = (
                str(int(left) + sign * int(right))
                if left is not None and right is not None
                else None
            )
        if widget.group_by:
            group = _dimension(row, widget.group_by) or "نامشخص"
            pivot = _dimension(row, widget.pivot_by) if widget.pivot_by else None
            groups[(group, pivot)].append(values)
        else:
            details.append(replace(row, **values))
    for (name, pivot), samples in groups.items():
        values = {column: [sample[column] for sample in samples] for column in _AMOUNTS}
        details.append(
            ReportRow(
                name,
                reference=pivot,
                **{
                    column: str(sum(int(amount) for amount in amounts if amount is not None))
                    if all(amount is not None for amount in amounts)
                    else None
                    for column, amounts in values.items()
                },
            )
        )
    return details


_AMOUNTS = ("opening_irr", "change_irr", "closing_irr")


def preview(
    session: Session,
    access: CompanyAccess,
    definition: Definition,
    *,
    permission: Literal["view", "export"] = "view",
) -> standard.Report:
    return _project(_load_sources(session, access, definition, permission), definition)


def _definition_payload(definition: Definition) -> dict[str, Any]:
    data = definition.model_dump(mode="json")
    for widget in data["widgets"]:
        for field in ("source", "placement"):
            if widget[field] is None:
                del widget[field]
        if not widget["branch_regions"]:
            del widget["branch_regions"]
    return data


def _sources(definition: Definition) -> set[standard.Kind]:
    return {definition.source} | {
        widget.source for widget in definition.widgets if widget.source is not None
    }


def _load_sources(
    session: Session,
    access: CompanyAccess,
    definition: Definition,
    permission: Literal["view", "export"] = "view",
) -> dict[standard.Kind, standard.Report]:
    filters = definition.period.filters()
    for branch in {key for widget in definition.widgets for key in widget.branch_regions}:
        require_branch(session, access, branch, allow_inactive=True)
    return {
        kind: standard.run(session, access, kind, filters, permission=permission)
        for kind in sorted(_sources(definition))
    }


def _project(
    sources: dict[standard.Kind, standard.Report],
    definition: Definition,
) -> standard.Report:
    report = sources[definition.source]
    widgets = definition.widgets
    if not widgets:
        return replace(report, title=definition.title)
    sections, widget_sources = [], []
    for widget in widgets:
        source = sources[widget.source or definition.source]
        rows = (
            widget_rows(source.sections[widget.section].rows, widget)
            if widget.section < len(source.sections)
            else []
        )
        sections.append(Section(widget.title, rows))
        widget_sources.append(
            standard.WidgetSource(widget.title, source.kind, source.source_version, source.columns)
        )
    payload = _definition_payload(definition)
    if len(sources) == 1:
        return replace(
            report,
            title=definition.title,
            sections=sections,
            source_version=digest((report.source_version, payload)),
        )
    versions = {kind: source.source_version for kind, source in sources.items()}
    coverage = dict.fromkeys(item for source in sources.values() for item in source.coverage)
    return replace(
        report,
        title=definition.title,
        sections=sections,
        source_version=digest((versions, payload)),
        columns=("ابتدای بازه", "تغییر در بازه", "پایان بازه"),
        coverage=list(coverage),
        widget_sources=tuple(widget_sources),
    )


def _lock(session: Session, key: str) -> None:
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )


def _version(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int | None,
) -> tuple[StudioReport, StudioReportVersion, Definition]:
    access.require("report_studio", "view")
    current = session.get(StudioReport, (access.company_id, report_id))
    if current is None or (current.archived_at is not None and version is None):
        raise NotFoundError("saved report not found")
    query = (
        select(StudioReportVersion)
        .where(
            StudioReportVersion.company_id == access.company_id,
            StudioReportVersion.report_id == report_id,
        )
        .order_by(StudioReportVersion.version.desc())
        .limit(1)
    )
    latest = session.scalar(query)
    if latest is None:
        raise NotFoundError("saved report not found")
    if current.owner_id != access.actor.user_id and latest.definition["visibility"] != "shared":
        raise NotFoundError("saved report not found")
    row = (
        latest
        if version is None
        else session.get(StudioReportVersion, (access.company_id, report_id, version))
    )
    if row is None:
        raise NotFoundError("saved report version not found")
    definition = Definition.model_validate(row.definition)
    if current.owner_id != access.actor.user_id and definition.visibility != "shared":
        raise NotFoundError("saved report version not found")
    return current, row, definition


def _authorize_capture(
    access: CompanyAccess,
    row: StudioReportVersion,
    definition: Definition,
    *,
    export: bool = False,
) -> None:
    if access.branch_scope != "all" and (
        row.captured_branches is None or not access.branch_ids.issuperset(row.captured_branches)
    ):
        raise PermissionDeniedError(
            "saved report includes branches outside the current access scope"
        )
    if row.captured_payroll:
        access.require("payroll", "view")
    sources = _sources(definition)
    for source in sources:
        for module in operational.MODULES.get(source, ()):
            access.require(module, "view")
    if export and "payroll" in sources:
        access.require("payroll", "export")


def _saved(
    session: Session,
    access: CompanyAccess,
    row: StudioReportVersion,
    definition: Definition,
    *,
    live: bool = False,
    export: bool = False,
) -> Saved:
    if export:
        access.require("report_studio", "export")
    _authorize_capture(access, row, definition, export=export)
    approval = session.get(StudioReportApproval, (access.company_id, row.report_id, row.version))
    report = (
        preview(session, access, definition, permission="export" if export else "view")
        if live
        else _RESULT.validate_python(row.snapshot.get("report", row.snapshot))
    )
    owner = session.get_one(StudioReport, (access.company_id, row.report_id))
    return Saved(
        row.report_id,
        row.version,
        row.digest,
        definition,
        report,
        approval.approved_by if approval else None,
        owner.owner_id == access.actor.user_id and access.can("report_studio", "edit"),
    )


def read(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    *,
    version: int | None = None,
    export: bool = False,
) -> Saved:
    _, row, definition = _version(session, access, report_id, version)
    return _saved(
        session,
        access,
        row,
        definition,
        live=(version is None and definition.mode == "live"),
        export=export,
    )


def _capture(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
    definition: Definition,
) -> Saved:
    sources = _load_sources(session, access, definition)
    report = _project(sources, definition)
    captured = {
        "report": _RESULT.dump_python(report, mode="json"),
        "source": _RESULT.dump_python(sources[definition.source], mode="json"),
    }
    if len(sources) > 1:
        captured["widget_sources"] = {
            kind: _RESULT.dump_python(source, mode="json")
            for kind, source in sources.items()
            if kind != definition.source
        }
    effective_branch = definition.period.branch_id
    branches = (
        [effective_branch]
        if effective_branch
        else (None if access.branch_scope == "all" else sorted(access.branch_ids))
    )
    has_payroll = access.can("payroll", "view")
    return _store(session, access, report_id, version, definition, captured, branches, has_payroll)


def _store(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
    definition: Definition,
    captured: dict[str, Any],
    branches: list[uuid.UUID] | None,
    has_payroll: bool,
) -> Saved:
    if definition.default_for_profiles:
        access.require("members", "edit")
        available = {profile.id for profile in list_access_profiles(session, access)}
        if not set(definition.default_for_profiles) <= available:
            raise InvalidInputError("unknown access profile", field_name="default_for_profiles")
    payload = _definition_payload(definition)
    row = StudioReportVersion(
        company_id=access.company_id,
        report_id=report_id,
        version=version,
        digest=digest((str(report_id), version, payload, captured, branches, has_payroll)),
        definition=payload,
        snapshot=captured,
        captured_branches=branches,
        captured_payroll=has_payroll,
    )
    session.add(row)
    session.flush()
    return _saved(session, access, row, definition)


def create(
    session: Session, access: CompanyAccess, request_key: str, definition: Definition
) -> Saved:
    access.require("report_studio", "create")
    _lock(session, f"studio:{access.company_id}:{access.actor.user_id}:{request_key}")
    previous = session.scalar(
        select(StudioReport).where(
            StudioReport.company_id == access.company_id,
            StudioReport.owner_id == access.actor.user_id,
            StudioReport.request_key == request_key,
        )
    )
    if previous:
        saved = read(session, access, previous.id, version=1)
        if saved.definition != definition:
            raise ConflictError(
                "the report request key is already in use", field_name="request_key"
            )
        return saved
    report_id = uuid.uuid4()
    session.add(
        StudioReport(
            company_id=access.company_id,
            id=report_id,
            owner_id=access.actor.user_id,
            request_key=request_key,
        )
    )
    session.flush()
    return _capture(session, access, report_id, 1, definition)


def _editable_version(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
) -> tuple[StudioReportVersion, Definition]:
    access.require("report_studio", "edit")
    _lock(session, f"studio:{access.company_id}:{report_id}")
    current, latest, definition = _version(session, access, report_id, None)
    if current.owner_id != access.actor.user_id:
        raise PermissionDeniedError("only the report owner can revise its definition")
    if latest.version != version:
        raise ConflictError("review the current report version", field_name="version")
    return latest, definition


def revise(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
    definition: Definition,
) -> Saved:
    _editable_version(session, access, report_id, version)
    return _capture(session, access, report_id, version + 1, definition)


def set_dashboard(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
    confirmation: str,
    mode: Literal["fixed", "live"],
    profiles: list[str],
) -> Saved:
    row, previous = _editable_version(session, access, report_id, version)
    if row.digest != confirmation:
        raise ConflictError("review the current report version", field_name="version")
    _authorize_capture(access, row, previous)
    if profiles and previous.visibility != "shared":
        raise InvalidInputError(
            "access defaults apply to shared dashboards", field_name="default_for_profiles"
        )
    definition = Definition.model_validate({
        **previous.model_dump(),
        "presentation": "dashboard",
        "mode": mode,
        "default_for_profiles": profiles,
    })
    if definition == previous:
        return _saved(session, access, row, previous)
    # Dashboard settings change the version, never the captured data or its access scope.
    return _store(
        session, access, report_id, version + 1, definition,
        row.snapshot, row.captured_branches, row.captured_payroll,
    )


def approve(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
    confirmation: str,
) -> Saved:
    access.require("report_studio", "approve")
    if access.membership_id is None:
        raise PermissionDeniedError("report approval requires company membership")
    _lock(session, f"studio:{access.company_id}:{report_id}")
    _, row, definition = _version(session, access, report_id, None)
    if row.version != version or row.digest != confirmation:
        raise ConflictError("approve the exact current capture", field_name="digest")
    saved = _saved(session, access, row, definition)
    if saved.approved_by is not None:
        return saved
    session.add(
        StudioReportApproval(
            company_id=access.company_id,
            report_id=report_id,
            version=version,
            digest=row.digest,
            approved_by=access.actor.user_id,
            membership_id=access.membership_id,
        )
    )
    return replace(saved, approved_by=access.actor.user_id)


def archive(session: Session, access: CompanyAccess, report_id: uuid.UUID, version: int) -> bool:
    access.require("report_studio", "delete")
    _lock(session, f"studio:{access.company_id}:{report_id}")
    current, row, definition = _version(session, access, report_id, version)
    if current.owner_id != access.actor.user_id:
        raise PermissionDeniedError("only the report owner can archive its definition")
    _authorize_capture(access, row, definition)
    if current.archived_at is not None:
        return True
    _, latest, _ = _version(session, access, report_id, None)
    if latest.version != version:
        raise ConflictError("review the current report version", field_name="version")
    current.archived_at = datetime.now(UTC)
    current.archived_by = access.actor.user_id
    return True


def list_reports(session: Session, access: CompanyAccess) -> list[Summary]:
    access.require("report_studio", "view")
    latest = (
        select(StudioReportVersion)
        .where(StudioReportVersion.company_id == access.company_id)
        .distinct(StudioReportVersion.report_id)
        .order_by(StudioReportVersion.report_id, StudioReportVersion.version.desc())
        .subquery()
    )
    query = (
        select(
            StudioReport.id,
            StudioReport.owner_id,
            latest.c.version,
            latest.c.definition,
            latest.c.captured_branches,
            latest.c.captured_payroll,
            StudioReportApproval.approved_by,
        )
        .join(
            latest,
            (latest.c.company_id == StudioReport.company_id)
            & (latest.c.report_id == StudioReport.id),
        )
        .outerjoin(
            StudioReportApproval,
            (
                (StudioReportApproval.company_id == StudioReport.company_id)
                & (StudioReportApproval.report_id == StudioReport.id)
                & (StudioReportApproval.version == latest.c.version)
            ),
        )
        .where(
            StudioReport.company_id == access.company_id,
            StudioReport.archived_at.is_(None),
            (StudioReport.owner_id == access.actor.user_id)
            | (latest.c.definition["visibility"].astext == "shared"),
        )
        .order_by(StudioReport.created_at.desc(), StudioReport.id)
    )
    visible = []
    for result in session.execute(query):
        report_id, owner_id, version, data, branches, payroll, approved_by = result
        if access.branch_scope != "all" and (
            branches is None or not access.branch_ids.issuperset(branches)
        ):
            continue
        if payroll and not access.can("payroll", "view"):
            continue
        kinds = _sources(Definition.model_validate(data))
        if not all(
            access.can(module, "view")
            for kind in kinds
            for module in operational.MODULES.get(kind, ())
        ):
            continue
        visible.append(
            Summary(
                report_id,
                version,
                data["title"],
                data["presentation"],
                data["mode"],
                approved_by is not None
                and bool(
                    set(access.profile_ids)
                    & set(data.get("default_for_profiles", data.get("default_for_roles", [])))
                ),
                owner_id == access.actor.user_id and access.can("report_studio", "delete"),
                owner_id == access.actor.user_id and access.can("report_studio", "edit"),
            )
        )
    return visible


def widget_source(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int | None,
    widget_index: int,
) -> tuple[standard.Report, Widget]:
    _, row, definition = _version(session, access, report_id, version)
    _authorize_capture(access, row, definition)
    if widget_index >= len(definition.widgets):
        raise NotFoundError("report widget evidence not found")
    widget = definition.widgets[widget_index]
    kind = widget.source or definition.source
    if version is None and definition.mode == "live":
        source = standard.run(session, access, kind, definition.period.filters())
        return source, widget
    captured = (
        row.snapshot.get("source")
        if kind == definition.source
        else row.snapshot.get("widget_sources", {}).get(kind)
    )
    if captured is None:
        raise NotFoundError("report widget evidence not found")
    return _RESULT.validate_python(captured), widget


def drill(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int,
    *,
    widget_index: int,
    group: str | None,
    pivot: str | None,
    offset: int,
    limit: int,
) -> list[ReportRow]:
    source, widget = widget_source(session, access, report_id, version, widget_index)
    if widget.section >= len(source.sections):
        return []
    if (group is not None and widget.group_by is None) or (
        pivot is not None and widget.pivot_by is None
    ):
        raise InvalidInputError("the widget does not group by the selected dimension")
    return [
        item
        for item in source.sections[widget.section].rows
        if _matches(item, widget)
        and (
            group is None
            or (widget.group_by and (_dimension(item, widget.group_by) or "نامشخص") == group)
        )
        and (pivot is None or (widget.pivot_by and _dimension(item, widget.pivot_by) == pivot))
    ][offset : offset + limit]
