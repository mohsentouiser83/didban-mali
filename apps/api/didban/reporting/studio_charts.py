"""Chart-ready data from the same authorized rows and basis as studio tables."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import NotFoundError
from didban.ledger.ledger_reports import Basis
from didban.ledger.statement_rows import ReportRow
from didban.reporting import standard, studio

_TIME = frozenset({"line", "stacked-area", "range-band", "calendar", "bump", "small-multiples"})
_PAIR = frozenset({"matrix", "sankey", "sunburst", "funnel", "bump"})
_AXES = {"scatter": 2, "bubble": 3, "dumbbell": 2, "combo": 2, "bullet": 2, "range-band": 2}


@dataclass(frozen=True)
class ChartMeasure:
    key: studio.Amount
    label: str


@dataclass(frozen=True)
class ChartPoint:
    label: str
    series: str | None
    document_date: date | None
    values_irr: dict[studio.Amount, str | None]
    interval_end_date: date | None = None
    geographic_region: str | None = None
    source_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Dataset:
    chart: studio.Chart
    title: str
    status: Literal["ready", "partial", "empty", "incompatible"]
    basis: Basis
    source_version: str
    measures: tuple[ChartMeasure, ...]
    points: tuple[ChartPoint, ...]
    limitations: tuple[str, ...]


def _point(row: ReportRow, widget: studio.Widget) -> ChartPoint:
    stamp = row.document_date
    series = row.reference if widget.pivot_by else None
    if widget.group_by == "document_date" and row.label != "نامشخص":
        stamp = date.fromisoformat(row.label)
    if widget.pivot_by == "document_date" and row.reference is not None:
        stamp = date.fromisoformat(row.reference)
    region = None
    if widget.branch_regions:
        if row.branch_id is not None:
            region = widget.branch_regions.get(row.branch_id)
        elif widget.group_by == "branch_id" and row.label != "نامشخص":
            region = widget.branch_regions.get(uuid.UUID(row.label))
    return ChartPoint(
        row.label,
        series,
        stamp,
        {column: getattr(row, column) for column in widget.columns},
        interval_end_date=row.interval_end_date,
        geographic_region=region,
        source_id=row.source_id,
    )


def _configuration(widget: studio.Widget) -> str | None:
    if widget.chart == "map" and not widget.branch_regions:
        return "geographic_source_unavailable"
    if widget.chart == "timeline" and (widget.group_by or widget.pivot_by):
        return "timeline_requires_ungrouped_intervals"
    if len(widget.columns) < _AXES.get(widget.chart, 1):
        return "additional_measures_required"
    if widget.chart in _PAIR and not (widget.group_by and widget.pivot_by):
        return "two_distinct_dimensions_required"
    if (
        widget.chart in _TIME
        and widget.group_by is not None
        and "document_date" not in (widget.group_by, widget.pivot_by)
    ):
        return "date_dimension_required"
    return None


def build(source: standard.Report, widget: studio.Widget) -> Dataset:
    labels = dict(zip(("opening_irr", "change_irr", "closing_irr"), source.columns, strict=True))
    measures = tuple(ChartMeasure(column, labels[column]) for column in widget.columns)
    constraints = tuple(item.code for item in source.coverage)
    if widget.chart == "map" and widget.branch_regions:
        constraints += ("configured_branch_regions",)
    points: tuple[ChartPoint, ...] = ()
    if reason := _configuration(widget):
        status, limitations = "incompatible", (*constraints, reason)
    elif widget.section >= len(source.sections) or not source.sections[widget.section].rows:
        status, limitations = "empty", (*constraints, "no_source_rows")
    else:
        rows = studio.widget_rows(source.sections[widget.section].rows, widget)
        points = tuple(_point(row, widget) for row in rows)
        if not points:
            status, limitations = "empty", (*constraints, "no_filtered_rows")
        elif widget.chart == "map" and all(point.geographic_region is None for point in points):
            status, limitations = "incompatible", (*constraints, "geographic_source_unavailable")
        elif widget.chart == "timeline" and all(_missing_interval(point) for point in points):
            status, limitations = "incompatible", (*constraints, "interval_source_unavailable")
        elif widget.chart in _TIME and all(point.document_date is None for point in points):
            status, limitations = "incompatible", (*constraints, "date_values_unavailable")
        elif all(all(value is None for value in point.values_irr.values()) for point in points):
            status, limitations = "empty", (*constraints, "measure_values_unavailable")
        elif any(
            _missing_chart_values(point, widget.chart)
            for point in points
        ):
            status, limitations = "partial", (*constraints, "missing_chart_values")
        else:
            status, limitations = "ready", constraints
    return Dataset(
        widget.chart,
        widget.title,
        status,
        source.basis,
        source.source_version,
        measures,
        points,
        limitations,
    )


def _missing_interval(point: ChartPoint) -> bool:
    return (
        point.document_date is None or point.interval_end_date is None
        or point.interval_end_date < point.document_date
    )


def _missing_chart_values(point: ChartPoint, chart: studio.Chart) -> bool:
    return (
        (chart in _TIME and point.document_date is None)
        or (chart == "timeline" and _missing_interval(point))
        or (chart == "map" and point.geographic_region is None)
        or any(value is None for value in point.values_irr.values())
    )


def preview(
    session: Session,
    access: CompanyAccess,
    definition: studio.Definition,
    widget_index: int,
) -> Dataset:
    if widget_index >= len(definition.widgets):
        raise NotFoundError("report widget not found")
    widget = definition.widgets[widget_index]
    source = standard.run(
        session, access, widget.source or definition.source, definition.period.filters()
    )
    return build(source, widget)


def saved(
    session: Session,
    access: CompanyAccess,
    report_id: uuid.UUID,
    version: int | None,
    widget_index: int,
) -> Dataset:
    source, widget = studio.widget_source(session, access, report_id, version, widget_index)
    return build(source, widget)
