"""Verify durable provider identity and inquiry with a non-sending connector."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from didban.access import service
from didban.integrations import requests
from didban.integrations.contracts import ProviderResult, RequestContext
from didban.integrations.models import ProviderRequest, ProviderRequestEvent
from didban.persistence.database import transaction

PASSPHRASE = "a local passphrase for provider tests"


class FixtureFiscalProvider:
    def __init__(self) -> None:
        self.calls: list[tuple[str, RequestContext]] = []

    def submit(self, context: RequestContext, _payload: bytes) -> ProviderResult:
        self.calls.append(("submit", context))
        if len(self.calls) == 1:
            return ProviderResult("renewal_required", reason="connection_expired")
        return ProviderResult("accepted", reference="fixture-receipt")

    def inquire(self, context: RequestContext) -> ProviderResult:
        self.calls.append(("inquire", context))
        return ProviderResult("accepted", reference="fixture-receipt")


@pytest.fixture
def actors() -> tuple[service.Actor, service.Actor, uuid.UUID, uuid.UUID, uuid.UUID]:
    with transaction() as session:
        admin = service.bootstrap(
            session,
            organization_name="Provider test",
            email="admin@example.com",
            display_name="Admin",
            passphrase=PASSPHRASE,
        )
        finance = service.create_user(
            session,
            admin,
            email="finance@example.com",
            display_name="Finance",
            passphrase=PASSPHRASE,
        )
        company = service.create_company(
            session, admin, name="Provider company", profile="commercial"
        )
        other = service.create_company(session, admin, name="Other company", profile="commercial")
    with transaction(company.company_id) as session:
        owner_access = service.load_access(session, admin, company.company_id)
        member = service.add_member(
            session, owner_access, email=finance.email, profile_ids=["finance_manager"]
        ).member
    return admin, finance, company.company_id, other.company_id, member.membership_id


def test_fiscal_receipt_requires_inquiry_and_keeps_same_identity_through_renewal(
    actors: tuple[service.Actor, service.Actor, uuid.UUID, uuid.UUID, uuid.UUID],
) -> None:
    admin, finance, company_id, other_id, member_id = actors
    kwargs = {
        "family": "fiscal",
        "operation": "submit",
        "connection_id": uuid.uuid4(),
        "intent_key": "invoice:fixture:1",
        "payload_digest": "a" * 64,
        "module": "journals",
        "action": "post",
    }
    with transaction(company_id) as session:
        access = service.load_access(session, finance, company_id)
        queued = requests.reserve(session, access, **kwargs)
        assert requests.reserve(session, access, **kwargs) == queued
        with pytest.raises(service.ConflictError):
            requests.reserve(session, access, **{**kwargs, "payload_digest": "b" * 64})
    connector = FixtureFiscalProvider()
    with transaction(company_id) as session:
        first = requests.begin_attempt(session, queued.context, expected_version=queued.version)
    failed = connector.submit(first.context, b"fixture")
    with transaction(company_id) as session:
        renew = requests.finish_attempt(
            session, first.context, expected_version=first.version, result=failed
        )
        assert renew.state == "renewal_required"
        with pytest.raises(service.ConflictError):
            requests.begin_attempt(session, renew.context, expected_version=renew.version)
    with transaction(company_id) as session:
        second = requests.begin_attempt(
            session, renew.context, expected_version=renew.version, renewed=True
        )
    receipt = connector.submit(second.context, b"fixture")
    with transaction(company_id) as session:
        waiting = requests.finish_attempt(
            session, second.context, expected_version=second.version, result=receipt
        )
        assert waiting.state == "inquiry_required"
        with pytest.raises(service.ConflictError):
            requests.begin_attempt(session, waiting.context, expected_version=waiting.version)
        investigation = requests.authorize_inquiry(
            session, waiting.context, expected_version=waiting.version
        )
    evidence = connector.inquire(investigation.context)
    with transaction(company_id) as session:
        with pytest.raises(service.InvalidInputError):
            requests.finish_attempt(
                session,
                investigation.context,
                expected_version=investigation.version,
                result=ProviderResult("accepted", reference="different-receipt"),
                inquiry=True,
            )
        accepted = requests.finish_attempt(
            session,
            investigation.context,
            expected_version=investigation.version,
            result=evidence,
            inquiry=True,
        )
        assert accepted.state == "accepted"
        states = session.scalars(
            select(ProviderRequestEvent.state)
            .where(ProviderRequestEvent.request_id == queued.context.request_id)
            .order_by(ProviderRequestEvent.version)
        ).all()
        assert states == [
            "queued",
            "in_flight",
            "renewal_required",
            "in_flight",
            "inquiry_required",
            "accepted",
        ]
    assert connector.calls == [
        ("submit", queued.context),
        ("submit", queued.context),
        ("inquire", queued.context),
    ]
    with transaction(other_id) as session:
        assert session.get(ProviderRequest, queued.context.request_id) is None
    with transaction(company_id) as session:
        access = service.load_access(session, finance, company_id)
        revoked = requests.reserve(session, access, **{**kwargs, "intent_key": "invoice:fixture:2"})
    with transaction(company_id) as session:
        owner_access = service.load_access(session, admin, company_id)
        service.update_member(session, owner_access, member_id, version=1, is_active=False)
    with transaction(company_id) as session, pytest.raises(service.NotFoundError):
        requests.begin_attempt(session, revoked.context, expected_version=revoked.version)
