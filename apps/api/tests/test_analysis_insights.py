"""Derived insights: deterministic detectors, traceable numbers, idempotent and financially inert storage."""

from sqlalchemy import select

from didban import models as m
from didban.analysis_insight_detectors import (
    coverage_gaps,
    liquidity,
    narrative_matches,
    period_summary,
)
from didban.analysis_insight_models import AnalysisInsight
from didban.analysis_insight_service import current, generate_for_statement, list_insights
from didban.native_reporting_models import NativeStatementRun


def metric(key, value, status="available", reasons=None):
    return {"metric_key": key, "value": value, "status": status, "reason_codes": reasons or []}


def snapshot(period_id="test_period", **values):
    return {
        "period_id": period_id,
        "as_of": "2026-08-31",
        "metrics": [metric(k, v) for k, v in values.items()],
    }


def test_narrative_numbers_must_come_from_metrics():
    assert narrative_matches("درآمد ۱٬۰۰۰ ریال تا ۲۰۲۶-۰۸-۳۱", {"revenue": "1000", "as_of": "2026-08-31"})
    assert not narrative_matches("درآمد ۱٬۰۰۱ ریال", {"revenue": "1000"})


def test_period_summary_compares_previous_and_flags_profit_drop():
    item = period_summary(
        snapshot(revenue="1200", expense="1000", profit_before_tax="200"),
        snapshot(revenue="1000", expense="600", profit_before_tax="400"),
    )
    assert item["severity"] == "warning"
    assert item["metrics"]["change_pct_revenue"] == "20.0"
    assert item["metrics"]["change_pct_profit_before_tax"] == "-50.0"
    assert narrative_matches(item["narrative"], item["metrics"])
    assert period_summary({"metrics": []}) is None


def test_coverage_gaps_never_invents_values():
    item = coverage_gaps(
        {
            "metrics": [
                metric("revenue", None, "unavailable", ["native_metric_missing"]),
                metric("expense", "5"),
            ]
        }
    )
    keys = {row["metric_key"] for row in item["metrics"]["missing"]}
    assert "revenue" in keys and "expense" not in keys
    assert narrative_matches(item["narrative"], item["metrics"])


def test_limited_liquidity_uses_known_dated_fields_only():
    item = liquidity(
        {
            "status": "limited",
            "as_of": "2026-08-31",
            "minimum": None,
            "known_dated_minimum": {"balance": "-50", "date": "2026-09-05"},
            "known_dated_first_deficit": {"balance": "-50", "date": "2026-09-05"},
            "reason_codes": ["future_obligations_not_declared_complete"],
        }
    )
    assert item["severity"] == "alert"
    assert item["metrics"]["scope"] == "known_dated_flows"
    assert "محدود" in item["narrative"]
    assert narrative_matches(item["narrative"], item["metrics"])


def test_generation_is_idempotent_tenant_scoped_and_marks_stale(db_session, test_company_context):
    owner = test_company_context["users"]["owner"]
    first = NativeStatementRun(
        company_id="test_co",
        actor_id=owner.id,
        digest="a" * 64,
        snapshot=snapshot(revenue="1000", expense="400", profit_before_tax="600"),
    )
    db_session.add(first)
    db_session.flush()
    rows = generate_for_statement(db_session, "test_co", first)
    assert {row.kind for row in rows} == {"period_summary", "coverage_gaps"}
    assert generate_for_statement(db_session, "test_co", first) == []
    assert all(row.evidence["financial_effect"] is False for row in rows)
    assert list_insights(db_session, "other_co")["items"] == []

    view = current(db_session, "test_co", "test_period")
    assert view["statement"]["source_id"] == first.id and view["forecast"] is None
    assert not any(item["stale"] for item in view["statement"]["items"])

    second = NativeStatementRun(
        company_id="test_co",
        actor_id=owner.id,
        digest="b" * 64,
        snapshot=snapshot(revenue="1100", expense="400", profit_before_tax="700"),
    )
    db_session.add(second)
    db_session.flush()
    generate_for_statement(db_session, "test_co", second)
    listed = list_insights(db_session, "test_co", source_type="native_statement")["items"]
    stale = {item["source_id"]: item["stale"] for item in listed}
    assert stale[first.id] is True and stale[second.id] is False
    assert db_session.scalar(select(m.Company).where(m.Company.id == "test_co")) is not None
    assert len(db_session.scalars(select(AnalysisInsight)).all()) == 4
