"""AI column mapping route for Excel/CSV table imports."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from ..http import C, access
from ..table_import_service import TargetFieldDef, map_table_columns_with_ai

router = APIRouter()


class CustomImportFieldInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=120)
    required: bool = False
    description: str = Field(default="", max_length=300)


class MapTableColumnsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: str = Field(min_length=1, max_length=60)
    headers: list[str] = Field(min_length=1, max_length=60)
    sample_rows: list[list[Any]] = Field(default_factory=list, max_length=5)
    fields: list[CustomImportFieldInput] | None = Field(default=None, max_length=50)


@router.post(C + "/imports/map-columns")
async def map_columns(company_id: str, data: MapTableColumnsInput, request: Request):
    with access(request, company_id) as (_db, user, _m):
        actor_id = user.id

    custom_fields = (
        [
            TargetFieldDef(
                key=f.key,
                label=f.label,
                required=f.required,
                description=f.description,
            )
            for f in data.fields
        ]
        if data.fields
        else None
    )
    return await map_table_columns_with_ai(
        company_id=company_id,
        actor_id=actor_id,
        target_type=data.target_type,
        headers=data.headers,
        sample_rows=data.sample_rows,
        custom_fields=custom_fields,
    )
