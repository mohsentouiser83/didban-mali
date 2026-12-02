"""API routes for commercial counterparties and proforma documents."""

from urllib.parse import quote

from fastapi import APIRouter, Query, Request, Response

from .. import commercial_service as service
from ..commercial_schemas import (
    CommercialTemplateInput,
    CommercialTemplateUpdate,
    ConvertProformaInput,
    CounterpartyInput,
    DescriptionTemplateInput,
    ProformaCancelInput,
    ProformaInput,
    UpdateCounterpartyInput,
    UpdateDescriptionTemplateInput,
)
from ..http import C, access, expected, mutate

router = APIRouter()
P = C + "/commercial"


@router.post(P + "/counterparties", status_code=201)
def add_counterparty(company_id: str, data: CounterpartyInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.add_counterparty(db, company_id, user, payload),
    )


@router.get(P + "/counterparties")
def list_counterparties(
    company_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    active_only: bool = False,
    type: str | None = None,
    entity_kind: str | None = None,
    name: str | None = Query(None, max_length=150),
    code: str | None = Query(None, max_length=100),
):
    with access(request, company_id) as (db, user, _m):
        return service.list_counterparties(
            db, company_id, user, limit=limit, offset=offset, search=search, active_only=active_only,
            counterparty_type=type, entity_kind=entity_kind, name=name, code=code,
        )


@router.get(P + "/counterparties/{counterparty_id}")
def get_counterparty(company_id: str, counterparty_id: str, request: Request):
    with access(request, company_id) as (db, _user, _m):
        return service.get_counterparty(db, company_id, counterparty_id)


@router.patch(P + "/counterparties/{counterparty_id}")
def update_counterparty(
    company_id: str, counterparty_id: str, data: UpdateCounterpartyInput, request: Request
):
    payload = data.model_dump(exclude_unset=True)
    for field in ("code", "name", "active"):
        if payload.get(field) is None:
            payload.pop(field, None)
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.update_counterparty(
            db, company_id, user, counterparty_id, payload, expected(request)
        ),
    )


@router.post(P + "/proformas", status_code=201)
def create_proforma(company_id: str, data: ProformaInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_proforma(db, company_id, user, payload),
    )


@router.get(P + "/proformas")
def list_proformas(
    company_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    with access(request, company_id) as (db, user, _m):
        return service.list_proformas(db, company_id, user, limit=limit, offset=offset)


@router.get(P + "/proformas/{proforma_id}")
def get_proforma(company_id: str, proforma_id: str, request: Request):
    with access(request, company_id) as (db, _user, _m):
        return service.get_proforma(db, company_id, proforma_id)


@router.patch(P + "/proformas/{proforma_id}")
def update_proforma(company_id: str, proforma_id: str, data: ProformaInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.update_proforma(
            db, company_id, user, proforma_id, payload, expected(request)
        ),
    )


@router.post(P + "/proformas/{proforma_id}/convert", status_code=201)
def convert_proforma(company_id: str, proforma_id: str, data: ConvertProformaInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.convert_proforma(
            db, company_id, user, proforma_id, expected(request), payload
        ),
    )


@router.post(P + "/proformas/{proforma_id}/cancel")
def cancel_proforma(company_id: str, proforma_id: str, data: ProformaCancelInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.cancel_proforma(
            db, company_id, user, proforma_id, payload["reason"], expected(request)
        ),
    )


@router.delete(P + "/proformas/{proforma_id}")
def delete_proforma(company_id: str, proforma_id: str, request: Request):
    return mutate(
        request,
        company_id,
        {"proforma_id": proforma_id},
        "read",
        lambda db, user: service.delete_proforma(
            db, company_id, user, proforma_id, expected(request)
        ),
    )


@router.get(P + "/proformas/{proforma_id}/export")
def export_proforma_pdf(company_id: str, proforma_id: str, request: Request):
    with access(request, company_id) as (db, _user, _m):
        pf = service.get_proforma(db, company_id, proforma_id)
        from ..models import Company

        comp = db.get(Company, company_id)
        pdf_bytes = service.pdf_commercial_document(
            pf, company_name=comp.name if comp else "شرکت", doc_type="پیش‌فاکتور"
        )
        filename = quote(f"proforma_{pf['number']}.pdf", safe="")
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )


def _list_templates(company_id: str, request: Request, kind: str, scope: str | None, active_only: bool):
    with access(request, company_id) as (db, user, _m):
        return service.list_commercial_templates(db, company_id, user, kind, scope=scope, active_only=active_only)


@router.get(P + "/discount-templates")
def list_discount_templates(
    company_id: str,
    request: Request,
    scope: str | None = Query(None),
    active_only: bool = False,
):
    return _list_templates(company_id, request, "discount", scope, active_only)


@router.post(P + "/discount-templates", status_code=201)
def create_discount_template(company_id: str, data: CommercialTemplateInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_commercial_template(db, company_id, user, "discount", payload),
    )


@router.patch(P + "/discount-templates/{template_id}")
def update_discount_template(company_id: str, template_id: str, data: CommercialTemplateUpdate, request: Request):
    payload = data.model_dump(exclude_unset=True)
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.update_commercial_template(
            db, company_id, user, "discount", template_id, payload, expected(request)
        ),
    )


@router.delete(P + "/discount-templates/{template_id}")
def delete_discount_template(company_id: str, template_id: str, request: Request):
    return mutate(
        request,
        company_id,
        {"template_id": template_id},
        "read",
        lambda db, user: service.delete_commercial_template(
            db, company_id, user, "discount", template_id, expected(request)
        ),
    )


@router.get(P + "/addition-templates")
def list_addition_templates(
    company_id: str,
    request: Request,
    scope: str | None = Query(None),
    active_only: bool = False,
):
    return _list_templates(company_id, request, "addition", scope, active_only)


@router.post(P + "/addition-templates", status_code=201)
def create_addition_template(company_id: str, data: CommercialTemplateInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_commercial_template(db, company_id, user, "addition", payload),
    )


@router.patch(P + "/addition-templates/{template_id}")
def update_addition_template(company_id: str, template_id: str, data: CommercialTemplateUpdate, request: Request):
    payload = data.model_dump(exclude_unset=True)
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.update_commercial_template(
            db, company_id, user, "addition", template_id, payload, expected(request)
        ),
    )


@router.delete(P + "/addition-templates/{template_id}")
def delete_addition_template(company_id: str, template_id: str, request: Request):
    return mutate(
        request,
        company_id,
        {"template_id": template_id},
        "read",
        lambda db, user: service.delete_commercial_template(
            db, company_id, user, "addition", template_id, expected(request)
        ),
    )


@router.get(P + "/description-templates")
def list_description_templates(company_id: str, request: Request, active_only: bool = False):
    with access(request, company_id) as (db, user, _m):
        return service.list_description_templates(db, company_id, user, active_only=active_only)


@router.post(P + "/description-templates", status_code=201)
def create_description_template(company_id: str, data: DescriptionTemplateInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_description_template(db, company_id, user, payload),
    )


@router.patch(P + "/description-templates/{template_id}")
def update_description_template(
    company_id: str, template_id: str, data: UpdateDescriptionTemplateInput, request: Request
):
    payload = data.model_dump(exclude_unset=True)
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.update_description_template(
            db, company_id, user, template_id, payload, expected(request)
        ),
    )


@router.delete(P + "/description-templates/{template_id}")
def delete_description_template(company_id: str, template_id: str, request: Request):
    return mutate(
        request,
        company_id,
        {"template_id": template_id},
        "read",
        lambda db, user: service.delete_description_template(
            db, company_id, user, template_id, expected(request)
        ),
    )
