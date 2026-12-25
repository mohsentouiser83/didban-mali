"""Verify exact-version approval routing and private company selection."""

from datetime import UTC, datetime, timedelta

import pytest

from didban.worker.runner import run_once
from tests.access_helpers import change_access
from tests.test_access_api import _login, _member, _user
from tests.test_journals_api import _created, _ok, _post, books  # noqa: F401


@pytest.mark.parametrize("channel", ("telegram", "bale"))
def test_bot_company_choices_require_same_active_identity_and_pairing(books, monkeypatch, channel):  # noqa: F811
    from didban.settings import get_settings

    secret = "selection-test-" * 3
    monkeypatch.setenv(f"DIDBAN_{channel.upper()}_GATEWAY_KEY", secret)
    get_settings.cache_clear()
    headers = {"X-Didban-Messenger-Key": secret}
    chat = {"chat_id": "62436", "chat_type": "private"}
    first, second = books.base, books.other
    _created(
        books.admin.post(
            f"{second}/members",
            json={
                "email": "manager@example.com",
                "profile_ids": ["finance_manager"],
            },
        )
    )
    third = _created(
        books.admin.post(
            "/api/companies",
            json={
                "name": "Separate identity",
                "profile": "commercial",
            },
        )
    )
    third_base = f"/api/companies/{third['company_id']}"
    _created(
        books.admin.post(
            f"{third_base}/members",
            json={
                "email": "owner@example.com",
                "profile_ids": ["owner"],
            },
        )
    )

    def pair(client, company):
        root = f"{company}/messengers/{channel}"
        challenge = _created(client.post(f"{root}/pairings"))
        return _ok(
            client.post(
                f"{root}/gateway/pair",
                headers=headers,
                json={
                    **chat,
                    "token": challenge["token"],
                },
            )
        )

    pair(books.manager, first)
    second_pairing = pair(books.manager, second)
    pair(books.owner, third_base)
    path = f"{first}/messengers/{channel}/gateway/companies"
    assert books.manager.post(path, json=chat).status_code == 403
    companies = _ok(books.manager.post(path, json=chat, headers=headers))
    assert {row["company_id"] for row in companies} == {first.split("/")[-1], second.split("/")[-1]}
    selected = f"{second}/messengers/{channel}/gateway/threads"
    thread = _created(books.manager.post(selected, json=chat, headers=headers))
    text = {**chat, "request_key": "selected-company", "text": "صورت سود و زیان"}
    request_path = f"{selected}/{thread['id']}/text"
    assert _ok(books.manager.post(request_path, json=text, headers=headers))["status"] == "waiting"
    assert (
        books.manager.post(
            request_path.replace(second, first), json=text, headers=headers
        ).status_code
        == 404
    )
    assert (
        books.manager.delete(f"{second}/messengers/pairings/{second_pairing['id']}").status_code
        == 204
    )
    assert len(_ok(books.manager.post(path, json=chat, headers=headers))) == 1
    assert books.manager.post(request_path, json=text, headers=headers).status_code == 404

    logs = _ok(
        books.admin.get(
            "/api/system-logs",
            params={"channel": channel, "actor_email": "manager@example.com", "operation": "/text"},
        )
    )["rows"]
    assert {row["status_code"] for row in logs} == {200, 404}
    assert all(row["operation"].endswith("/threads/{thread_id}/text") for row in logs)


def _routing_payload(draft, due, tiers):
    return {
        "request_key": f"approval-{draft['id']}",
        "first_run_at": due.isoformat(),
        "action": {
            "action": "journal_approval_routing",
            "journal_id": draft["id"],
            "version": draft["version"],
            "digest": draft["digest"],
            "review_due_on": due.date().isoformat(),
            "tiers": tiers,
        },
    }


def test_approval_routing_applies_the_amount_tier_and_rechecks_permissions_without_posting(books):  # noqa: F811
    manager = books.manager
    _user(books.admin, "routing-reviewer")
    reviewer_id = _member(
        books.admin,
        books.base.rsplit("/", 1)[-1],
        "routing-reviewer",
        "finance_manager",
    )["member"]["membership_id"]
    reviewer = _login("routing-reviewer@example.com")
    tiers = [
        {
            "minimum_debit_irr": "0",
            "approver_membership_id": books.manager_membership,
        },
        {
            "minimum_debit_irr": "750",
            "approver_membership_id": reviewer_id,
        },
    ]
    journals, automation = f"{books.base}/journals", f"{books.base}/finance-automation"
    draft = _created(manager.post(journals, json=books.draft("Routing amount", "1000")))
    now = datetime.now(UTC)
    payload = _routing_payload(draft, now, tiers)
    stale = {**payload, "action": {**payload["action"], "digest": "0" * 64}}
    assert manager.post(automation, json=stale).status_code == 409
    rule = _created(manager.post(automation, json=payload))
    assert _created(manager.post(automation, json=payload)) == rule
    assert run_once(100) >= 1
    [run] = _ok(manager.get(f"{automation}/{rule['id']}/history"))
    assert run["outcome"] == "approval_routed"
    pending = _ok(reviewer.get(f"{books.base}/assistant/pending-work"))
    assert [row["id"] for row in pending] == [run["record_id"]]
    assert pending[0]["amount_irr"] == "1000"
    assert _ok(reviewer.get(pending[0]["source_path"]))["digest"] == draft["digest"]
    assert _ok(manager.get(f"{journals}/{draft['id']}"))["status"] == "draft"
    run_once(100)
    assert _ok(manager.get(f"{automation}/{rule['id']}/history")) == [run]

    other = _created(manager.post(journals, json=books.draft("Revoked approver", "900")))
    future = _routing_payload(other, now - timedelta(seconds=1), tiers)
    blocked = _created(manager.post(automation, json=future))
    permission = f"{books.base}/members/{reviewer_id}/permissions/journals/approve"
    _ok(change_access(books.admin, permission, json={"version": 1, "effect": "deny"}))
    assert run_once(100) >= 1
    [result] = _ok(manager.get(f"{automation}/{blocked['id']}/history"))
    assert result["status"] == "blocked" and result["record_id"] is None
    assert _post(books, draft, reviewer).status_code == 403
