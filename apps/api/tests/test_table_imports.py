import asyncio
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from didban.accounting_setup_service import parse_chart
from didban.errors import DomainError
from didban.model_gateway import GatewayConfig, ModelGateway, validate_proposal
from didban.table_import_service import map_table_columns_with_ai
from test_api_delivery import scenario


def test_validate_proposal_map_table_columns():
    evidence = {
        "target_fields": ["name", "kind"],
        "headers": ["عنوان", "دسته"],
        "source_refs": ["table:headers"],
    }
    valid = validate_proposal(
        "map_table_columns",
        {
            "mappings": [
                {"field": "name", "header": "عنوان"},
                {"field": "kind", "header": "دسته"},
            ],
            "evidence_refs": ["table:headers"],
        },
        evidence,
    )
    assert len(valid["mappings"]) == 2

    with pytest.raises(DomainError) as unknown_col:
        validate_proposal(
            "map_table_columns",
            {
                "mappings": [{"field": "name", "header": "ستون ناموجود"}],
                "evidence_refs": ["table:headers"],
            },
            evidence,
        )
    assert unknown_col.value.code == "model_unknown_column"

    with pytest.raises(DomainError) as duplicate_field:
        validate_proposal(
            "map_table_columns",
            {
                "mappings": [
                    {"field": "name", "header": "عنوان"},
                    {"field": "name", "header": "دسته"},
                ],
                "evidence_refs": ["table:headers"],
            },
            evidence,
        )
    assert duplicate_field.value.code == "model_duplicate_mapping"


def test_parse_chart_accepts_arbitrary_headers_with_ai_mapping():
    csv_bytes = "شماره,عنوان سرفصل,بالادست\n101,بانک ملی,10\n".encode("utf-8")
    parsed = parse_chart(
        "custom-chart.csv",
        csv_bytes,
        column_mapping={"code": "شماره", "name": "عنوان سرفصل", "parent_code": "بالادست"},
    )
    assert parsed["row_count"] == 1
    assert parsed["rows"][0]["code"] == "101"
    assert parsed["rows"][0]["name"] == "بانک ملی"
    assert parsed["rows"][0]["parent_code"] == "10"


def test_map_table_columns_with_ai_and_endpoint(tmp_path):
    scenario(
        tmp_path,
        r"""
import asyncio
import json
from datetime import timedelta
from zoneinfo import ZoneInfo
import httpx
from fastapi.testclient import TestClient
from didban.api import app
from didban.model_gateway import GatewayConfig, ModelGateway
from didban.models import now
from didban.table_import_service import map_table_columns_with_ai

period = now().astimezone(ZoneInfo("Asia/Tehran")).strftime("%Y-%m")
with transaction("company-a") as db:
    db.add(m.BudgetPolicy(company_id="company-a", cap="1", currency="USD", period=period, actor_id=users["owner"]))
    db.add(m.InstallationModelBudget(period=period, cap="1", per_session_cap="1", used="0", reserved="0", actor_id=users["owner"]))
    db.add(m.ModelTariff(
        company_id="company-a",
        model="gpt-5.6-luna",
        price_version="synthetic-test-1",
        currency="USD",
        input_per_million="1",
        cached_input_per_million="0.1",
        cache_write_per_million="1.25",
        output_per_million="2",
        max_input_tokens=30000,
        max_output_tokens=1024,
        effective_from=now() - timedelta(days=1),
    ))

proposal = {
    "mappings": [
        {"field": "name", "header": "پروژه یا واحد"},
        {"field": "kind", "header": "دسته‌بندی"},
    ],
    "evidence_refs": ["table:headers"],
}
envelope = {
    "id": "resp-tbl-1",
    "model": "gpt-5.6-luna",
    "service_tier": "default",
    "status": "completed",
    "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(proposal)}]}],
    "usage": {"input_tokens": 80, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0}, "output_tokens": 12, "total_tokens": 92},
}
gateway = ModelGateway(
    GatewayConfig(enabled=True, api_key="mock-key"),
    transport=httpx.MockTransport(lambda req: httpx.Response(200, json=envelope)),
)

ai_result = asyncio.run(
    map_table_columns_with_ai(
        company_id="company-a",
        actor_id=users["owner"],
        target_type="dimensions",
        headers=["کد ردیف", "پروژه یا واحد", "دسته‌بندی"],
        sample_rows=[["1", "ساختمان مرکزی", "پروژه"]],
        gateway=gateway,
    )
)
assert ai_result["source"] == "ai", ai_result
assert ai_result["model_state"] == "completed", ai_result
assert ai_result["mapping"] == {"name": "پروژه یا واحد", "kind": "دسته‌بندی"}, ai_result

fallback_result = asyncio.run(
    map_table_columns_with_ai(
        company_id="company-a",
        actor_id=users["owner"],
        target_type="dimensions",
        headers=["نام", "نوع"],
        sample_rows=[["شعبه غرب", "شعبه"]],
        gateway=ModelGateway(GatewayConfig(enabled=False)),
    )
)
assert fallback_result["source"] == "heuristic_fallback"
assert fallback_result["mapping"] == {"name": "نام", "kind": "نوع"}

owner = client_for("owner")
resp = owner.post(
    "/api/v1/companies/company-a/imports/map-columns",
    json={
        "target_type": "employees",
        "headers": ["کد پرسنلی", "نام کامل", "کد ملی"],
        "sample_rows": [["101", "علی رضایی", "0012345678"]],
    },
    headers={"origin": "http://testserver"},
)
assert resp.status_code == 200, resp.text
body = resp.json()
assert body["mapping"]["employee_code"] == "کد پرسنلی"
assert body["mapping"]["full_name"] == "نام کامل"
assert body["mapping"]["national_id"] == "کد ملی"
""",
    )
