"""Financial follow-up, private bot paths, and non-sending integrations."""

from datetime import UTC, datetime, timedelta
from json import dumps, loads
from unittest.mock import patch
from urllib.parse import quote
from uuid import UUID

import pytest
from sqlalchemy import select

from didban.assistant import intake
from didban.integrations.contracts import InferenceResult, ProviderResult
from didban.persistence.database import transaction
from didban.persistence.models import OutboxMessage
from didban.reporting import delivery
from didban.worker.runner import run_once
from tests.access_helpers import change_access
from tests.journal_helpers import post_zero_opening, seed_account_role
from tests.test_journals_api import _created, _ok, _post, books  # noqa: F401


def test_private_bot_requires_pairing_and_cannot_bypass_an_essential_question(books, monkeypatch):  # noqa: F811
    key = "x" * 40
    monkeypatch.setenv("DIDBAN_TELEGRAM_GATEWAY_KEY", key)
    from didban.settings import get_settings

    get_settings.cache_clear()
    manager = books.manager
    bot = f"{books.base}/messengers/telegram"
    chat = {"chat_id": "123", "chat_type": "private"}
    headers = {"X-Didban-Messenger-Key": key}
    challenge = _created(manager.post(f"{bot}/pairings"))
    pairings_path = f"{books.base}/messengers/pairings"
    [pending_pairing] = _ok(manager.get(pairings_path))
    assert pending_pairing["id"] == challenge["id"]
    assert pending_pairing["confirmed_at"] is None and "token" not in pending_pairing
    assert _ok(books.owner.get(pairings_path)) == []
    assert (
        manager.post(f"{bot}/gateway/pair", json={**chat, "token": challenge["token"]}).status_code
        == 403
    )
    paired = _ok(
        manager.post(
            f"{bot}/gateway/pair",
            headers=headers,
            json={**chat, "token": challenge["token"]},
        )
    )
    [active_pairing] = _ok(manager.get(pairings_path))
    assert active_pairing["confirmed_at"] is not None and "chat_id" not in active_pairing
    thread = _created(manager.post(f"{bot}/gateway/threads", headers=headers, json=chat))["id"]
    path = f"{bot}/gateway/threads/{thread}/requests"
    data = {
        "request_key": "query-1",
        "intent": {"operation": "open_report", "kind": "profit-and-loss"},
    }
    waiting = _ok(manager.post(path, headers=headers, json={**chat, **data}))
    assert waiting["required_field"] == "period"
    assert (
        manager.post(
            path, headers=headers, json={**chat, **data, "request_key": "query-2"}
        ).status_code
        == 409
    )
    wrong = {"version": 1, "answer": {"period": {"fiscal_year": 1405, "start_date": "2026-03-21"}}}
    assert (
        manager.post(
            f"{path}/{waiting['id']}/answer",
            headers=headers,
            json={**chat, **wrong},
        ).status_code
        == 422
    )
    web = f"{books.base}/assistant/threads/{thread}"
    assert _ok(manager.get(web))[0]["id"] == waiting["id"]
    assert waiting["context"] == {"kind": "profit-and-loss"}
    assert _ok(manager.get(f"{books.base}/assistant/threads")) == [thread]
    assert _ok(books.owner.get(f"{books.base}/assistant/threads")) == []
    completed = _ok(
        manager.post(
            f"{web}/requests/{waiting['id']}/answer",
            json={
                "version": 1,
                "answer": {"period": {"fiscal_year": 1405}},
            },
        )
    )
    assert completed["status"] == "completed"
    assert manager.get(completed["result"]["path"]).status_code == 200
    assert _ok(manager.post(path, headers=headers, json={**chat, **data})) == completed
    assert books.owner.get(web).status_code == 404
    assert manager.delete(f"{books.base}/messengers/pairings/{paired['id']}").status_code == 204
    assert _ok(manager.get(pairings_path))[0]["revoked_at"] is not None
    assert manager.post(f"{bot}/gateway/threads", headers=headers, json=chat).status_code == 404


def test_finance_work_and_recurring_template_do_not_post(books):  # noqa: F811
    manager = books.manager
    draft = _created(manager.post(f"{books.base}/journals", json=books.draft("pending", "500")))
    work = f"{books.base}/finance-work"
    assignment = {"owner_membership_id": books.manager_membership, "due_on": "2026-12-20"}
    work_source = {"kind": "journal_draft", "source_id": draft["id"]}
    preview = _ok(manager.post(f"{work}/preview", json=work_source))
    assert preview["expected_irr"] == "500"
    assert preview["source_version"] == draft["digest"]
    assert (
        manager.post(
            work,
            json={
                **assignment,
                "request_key": "stale-evidence",
                "note": "Review",
                "source": work_source,
                "reviewed_source_version": "0" * 64,
            },
        ).status_code
        == 409
    )
    case = _created(
        manager.post(
            work,
            json={
                **assignment,
                "request_key": "review-draft",
                "note": "Review the bank entry",
                "source": work_source,
                "reviewed_source_version": preview["source_version"],
            },
        )
    )
    assert _ok(manager.get(f"{work}/{case['id']}")) == case
    assert _ok(manager.get(f"{work}?mine=true&status=open&kind=journal_draft")) == [case]
    assert _ok(manager.get(f"{work}?status=resolved")) == []
    assert _ok(manager.get(f"{books.base}/access"))["membership_id"] == books.manager_membership
    pending = _ok(manager.get(f"{books.base}/assistant/pending-work"))
    assert [item["id"] for item in pending] == [case["id"]]
    assert pending[0]["amount_irr"] == "500"
    assert manager.get(pending[0]["review_path"]).status_code == 200
    thread = _created(manager.post(f"{books.base}/assistant/threads"))["id"]
    response = _ok(
        manager.post(
            f"{books.base}/assistant/threads/{thread}/text",
            json={
                "request_key": "pending",
                "text": "چه کارهایی منتظر اقدام من است؟",
            },
        )
    )
    assert response["operation"] == "pending_work"
    assert _ok(manager.get(response["result"]["path"])) == pending
    corrected = _ok(
        manager.post(
            f"{books.base}/assistant/threads/{thread}/text",
            json={
                "request_key": "pending-spaced",
                "text": "چه کار‌هایی منتظر اقدام من است؟",
            },
        )
    )
    assert corrected["operation"] == "pending_work"
    assert _ok(manager.get(corrected["result"]["path"])) == pending
    payload = {
        **assignment,
        "version": 1,
        "status": "resolved",
        "note": "Reviewed against the same basis",
        "observed_irr": "450",
    }
    resolved = _ok(manager.put(f"{work}/{case['id']}", json=payload))
    assert resolved["current"]["difference_irr"] == "-50"
    assert _ok(manager.get(f"{books.base}/assistant/pending-work")) == []
    assert manager.put(f"{work}/{case['id']}", json=payload).status_code == 409
    assert _ok(manager.get(f"{books.base}/journals/{draft['id']}"))["status"] == "draft"

    post_zero_opening(books)
    source = _ok(_post(books, draft))
    automation = f"{books.base}/finance-automation"
    rule = _created(
        manager.post(
            automation,
            json={
                "request_key": "monthly-draft",
                "first_run_at": datetime.now(UTC).isoformat(),
                "interval_days": 30,
                "action": {"action": "journal_draft", "source_journal_id": source["id"]},
            },
        )
    )
    assert run_once(100) >= 1
    run = _ok(manager.get(f"{automation}/{rule['id']}/history"))[0]
    assert run["outcome"] == "draft_created"
    [listed] = _ok(manager.get(automation))
    assert listed["id"] == rule["id"] and listed["last_run"] == run
    assert _ok(books.owner.get(automation)) == []
    assert books.owner.get(f"{automation}/{rule['id']}").status_code == 404
    assert _ok(manager.get(f"{books.base}/journals/{run['record_id']}"))["status"] == "draft"
    assert not _ok(manager.post(f"{automation}/{rule['id']}/cancel", json={"version": 1}))[
        "enabled"
    ]


def test_case_automation_rechecks_impact_and_records_one_assignment(books):  # noqa: F811
    manager = books.manager
    draft = _created(manager.post(f"{books.base}/journals", json=books.draft("assign", "500")))
    work = f"{books.base}/finance-work"
    case = _created(
        manager.post(
            work,
            json={
                "request_key": "assign-case",
                "owner_membership_id": books.manager_membership,
                "due_on": "2026-12-20",
                "note": "Review",
                "source": {"kind": "journal_draft", "source_id": draft["id"]},
            },
        )
    )
    automation = f"{books.base}/finance-automation"
    now = datetime.now(UTC).isoformat()
    rules = {}
    for amount in ("600", "500"):
        rules[amount] = _created(
            manager.post(
                automation,
                json={
                    "request_key": f"assign-{amount}",
                    "first_run_at": now,
                    "action": {
                        "action": "case_assignment",
                        "case_id": case["id"],
                        "owner_membership_id": books.manager_membership,
                        "minimum_impact_irr": amount,
                    },
                },
            )
        )
    reminder = _created(
        manager.post(
            automation,
            json={
                "request_key": "reminder",
                "first_run_at": now,
                "action": {"action": "case_reminder", "case_id": case["id"]},
            },
        )
    )
    run_once(100)
    run_once(100)
    for amount, expected in (("600", "impact_condition_unmet"), ("500", "case_assigned")):
        [run] = _ok(manager.get(f"{automation}/{rules[amount]['id']}/history"))
        assert run["outcome"] == expected
    [run] = _ok(manager.get(f"{automation}/{reminder['id']}/history"))
    assert run["outcome"] == "case_reminder_due"
    saved = _ok(manager.get(f"{work}/{case['id']}"))
    assert saved["current"]["version"] == 2
    assert saved["current"]["status"] == "in_progress"
    assert saved["evidence"] == case["evidence"]
    assert _ok(manager.get(f"{books.base}/journals/{draft['id']}"))["status"] == "draft"


def test_delivery_uses_fixed_capture_and_scheduled_revocation(books):  # noqa: F811
    manager = books.manager
    report = _created(
        manager.post(
            f"{books.base}/report-studio",
            json={
                "request_key": "delivery-report",
                "definition": {
                    "title": "Profit",
                    "source": "profit-and-loss",
                    "period": {"fiscal_year": 1405},
                },
            },
        )
    )
    path = f"{books.base}/report-deliveries"
    data = {
        "report_id": report["id"],
        "report_version": report["version"],
        "digest": report["digest"],
        "recipient_membership_id": books.manager_membership,
        "channel": "email",
        "request_key": "one",
    }
    filters = {"report_id": report["id"], "report_version": report["version"]}
    [recipient] = _ok(manager.get(f"{path}/recipients", params=filters))
    assert recipient["membership_id"] == books.manager_membership
    assert recipient["channels"] == ["email"]
    assert books.owner.get(f"{path}/recipients", params=filters).status_code in {403, 404}
    queued = _created(manager.post(path, json=data))
    assert _ok(manager.get(path, params=filters)) == [queued]
    assert books.owner.get(path, params=filters).status_code in {403, 404}
    assert _created(manager.post(path, json=data)) == queued

    class Recorder:
        def __init__(self):
            self.messages = []

        def send(self, context, payload):
            self.messages.append((context, loads(payload)))
            return ProviderResult("accepted", reference="synthetic-delivery")

    recorder = Recorder()
    with patch.object(delivery, "provider_for", return_value=recorder):
        assert run_once(100) >= 1
        status = _ok(manager.get(f"{path}/{queued['id']}"))
        assert status["status"] == "accepted"
        assert len(recorder.messages) == 1
        assert recorder.messages[0][1]["link"].endswith(f"/{report['id']}/versions/1")
        assert "/report-links/" in recorder.messages[0][1]["link"]
        assert _ok(manager.get(path, params=filters))[0]["status"] == "accepted"
        events = _ok(manager.get(f"{path}/{queued['id']}/events"))
        assert [event["status"] for event in events] == ["accepted", "in_flight", "queued"]
        assert books.owner.get(f"{path}/{queued['id']}/events").status_code in {403, 404}
        later = _created(
            manager.post(
                path,
                json={
                    **data,
                    "request_key": "later",
                    "scheduled_for": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
                },
            )
        )
        revoke_path = f"{path}/{later['id']}/revoke"
        assert manager.post(revoke_path, params={"version": later["provider_version"] + 1}).status_code == 409
        assert not _ok(manager.get(f"{path}/{later['id']}"))["revoked"]
        assert _ok(manager.post(revoke_path, params={"version": later["provider_version"]}))["revoked"] is True
        assert _ok(manager.post(revoke_path))["revoked"] is True
        assert run_once(100) == 0
    assert len(recorder.messages) == 1
    automation = f"{books.base}/finance-automation"
    recurring = _created(
        manager.post(
            automation,
            json={
                "request_key": "recurring-report",
                "first_run_at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
                "interval_days": 7,
                "action": {
                    "action": "report_delivery",
                    "report_id": report["id"],
                    "version": report["version"],
                    "digest": report["digest"],
                    "recipient_membership_id": books.manager_membership,
                    "channel": "email",
                },
            },
        )
    )
    assert _ok(manager.get(f"{path}/schedules", params=filters)) == [recurring]
    assert _ok(manager.get(f"{automation}/{recurring['id']}/history")) == []
    stopped = _ok(manager.post(f"{automation}/{recurring['id']}/cancel", json={"version": 1}))
    assert not stopped["enabled"]
    assert _ok(manager.get(f"{path}/schedules", params=filters)) == [stopped]


def test_delivery_retry_can_renew_after_unconfigured_checks(books):  # noqa: F811
    manager = books.manager
    report = _created(
        manager.post(
            f"{books.base}/report-studio",
            json={
                "request_key": "retry-report",
                "definition": {
                    "title": "Retry report",
                    "source": "profit-and-loss",
                    "period": {"fiscal_year": 1405},
                },
            },
        )
    )
    path = f"{books.base}/report-deliveries"
    data = {
        "report_id": report["id"],
        "report_version": report["version"],
        "digest": report["digest"],
        "recipient_membership_id": books.manager_membership,
        "channel": "email",
    }

    class Recorder:
        def __init__(self):
            self.messages = []

        def send(self, context, payload):
            self.messages.append((context, loads(payload)))
            return ProviderResult("accepted", reference="synthetic-delivery")

    recorder = Recorder()
    retryable = _created(manager.post(path, json={**data, "request_key": "retry-check"}))
    with patch.object(delivery, "provider_for", return_value=None):
        assert run_once(100) >= 1
        current = _ok(manager.get(f"{path}/{retryable['id']}"))
        assert current["status"] == "renewal_required" and not current["retry_pending"]
        retry_path = f"{path}/{retryable['id']}/retry"
        review = {"version": current["provider_version"]}
        waiting = _ok(manager.post(retry_path, json=review))
        assert waiting["retry_pending"]
        assert _ok(manager.post(retry_path, json=review)) == waiting
        assert run_once(100) >= 1
        assert not _ok(manager.get(f"{path}/{retryable['id']}"))["retry_pending"]
    assert _ok(manager.post(retry_path, json=review))["retry_pending"]
    with patch.object(delivery, "provider_for", return_value=recorder):
        assert run_once(100) >= 1
    assert _ok(manager.get(f"{path}/{retryable['id']}"))["status"] == "accepted"
    assert manager.post(retry_path, json=review).status_code == 409
    assert len(recorder.messages) == 1


def test_chat_attachments_are_private_idempotent_and_download_only(books, tmp_path, monkeypatch):  # noqa: F811
    from didban.settings import get_settings

    monkeypatch.setenv("DIDBAN_PRIVATE_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    manager = books.manager
    threads = f"{books.base}/assistant/threads"
    thread = f"{threads}/{_created(manager.post(threads))['id']}"
    path = f"{thread}/attachments"
    filename = quote("گزارش نمونه.html")
    headers = {"Idempotency-Key": "file-1", "X-Didban-Source-Name": filename}
    content = b"<html>test</html>\x00"
    uploaded = _created(manager.post(path, headers=headers, content=content))
    assert _created(manager.post(path, headers=headers, content=content)) == uploaded
    assert manager.post(path, headers=headers, content=b"other").status_code == 409
    assert _ok(manager.get(thread)) == [uploaded]
    assert uploaded["result"]["title"] == "گزارش نمونه.html"
    assert uploaded["context"] == {"size_bytes": str(len(content))}
    assert "storage_key" not in dumps(uploaded)
    url = uploaded["result"]["path"]
    response = manager.get(url)
    assert response.content == content
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"] == f"attachment; filename*=UTF-8''{filename}"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert books.owner.get(url).status_code == 404
    assert books.owner.post(path, headers=headers, content=content).status_code == 404
    other = _created(manager.post(threads))["id"]
    assert manager.get(f"{threads}/{other}/attachments/{uploaded['id']}").status_code == 404
    profile = _created(
        books.admin.post(
            f"{books.base}/access-profiles",
            json={"name": "Limited", "permissions": [["periods", "view"]]},
        )
    )
    _ok(
        books.admin.put(
            f"{books.base}/members/{books.manager_membership}/access-profiles",
            json={"version": 1, "profile_ids": [profile["id"]]},
        )
    )
    assert _ok(manager.get(thread)) == []
    assert manager.get(url).status_code == 403
    assert manager.post(path, headers=headers, content=content).status_code == 403


def test_chat_attachments_enforce_size_name_and_waiting_question(books):  # noqa: F811
    manager = books.manager
    threads = f"{books.base}/assistant/threads"
    thread = f"{threads}/{_created(manager.post(threads))['id']}"
    path = f"{thread}/attachments"
    headers = {"Idempotency-Key": "file-2", "X-Didban-Source-Name": "sample.bin"}
    assert manager.post(path, headers=headers, content=b"x" * (5 * 1024**2 + 1)).status_code == 413
    invalid = {**headers, "X-Didban-Source-Name": "..%2Ftest.bin"}
    assert manager.post(path, headers=invalid, content=b"x").status_code == 422
    _ok(manager.post(f"{thread}/text", json={"text": "گزارش سود و زیان", "request_key": "report"}))
    assert manager.post(path, headers=headers, content=b"x").status_code == 409
    assert len(_ok(manager.get(thread))) == 1


def test_specialized_invoice_intake_is_private_idempotent_and_validates_model_output(books):  # noqa: F811
    manager = books.manager
    path = f"{books.base}/invoice-intake"
    file = b"%PDF-1.7\nSynthetic test evidence"
    headers = {"Content-Type": "application/pdf"}
    source = _created(manager.post(f"{path}/sources/purchase", headers=headers, content=file))
    assert (
        _created(manager.post(f"{path}/sources/purchase", headers=headers, content=file)) == source
    )
    assert books.owner.get(f"{path}/{source['id']}/source").status_code == 404
    assert manager.get(f"{path}/{source['id']}/source").content == file
    company_id = UUID(books.base.rsplit("/", 1)[-1])
    with transaction(company_id) as session:
        payload = session.scalar(
            select(OutboxMessage.payload).where(
                OutboxMessage.company_id == company_id,
                OutboxMessage.topic == intake.TOPIC,
            )
        )

    class Extractor:
        def infer(self, context, payload):
            assert context.company_id == company_id
            assert loads(payload)["sha256"] == source["sha256"]
            return InferenceResult(
                ProviderResult("accepted"),
                b'{"fields":[{"field":"total","value":"500",'
                b'"evidence":"printed total","page":1}],"questions":[]}',
                "synthetic-model-v1",
            )

    assert intake.process(company_id, payload, provider=Extractor()) == "accepted"
    reviewed = _ok(manager.get(f"{path}/{source['id']}"))
    assert reviewed["version"] == 2 and reviewed["status"] == "review"
    assert reviewed["snapshot"]["extraction"]["fields"][0]["value"] == "500"
    invalid = {
        "version": 1,
        "digest": source["digest"],
        "invoice": {"kind": "purchase", "operation": "draft_invoice"},
    }
    assert manager.post(f"{path}/{source['id']}/confirm", json=invalid).status_code == 409


def test_assisted_reconciliation_abstains_and_prepares_only_reviewed_bank_fee(books):  # noqa: F811
    from tests.test_bank_reconciliation_api import _bank, _line

    bank = _bank(books)
    manager = books.manager
    _created(
        manager.post(
            f"{books.base}/liquidity/balances/{bank}/verify",
            json={
                "balance_date": "2026-04-04",
                "version": 0,
                "balance_irr": "0",
                "restricted_irr": "0",
                "evidence": "Verified opening before statement arrival",
            },
        )
    )
    unknown = _created(_line(books, bank, "no-evidence", "-150", "X-1"))
    path = f"{books.base}/reconciliation/assisted/bank-lines"
    readiness = _ok(
        manager.get(
            f"{books.base}/financial-review/readiness",
            params={"as_of": "2026-04-04"},
        )
    )
    bank_finding = next(row for row in readiness["findings"] if row["source_id"] == bank)
    assert bank_finding["status"] == "unreconciled_bank_activity"
    assert bank_finding["verified_through"] == "2026-04-04"
    assert bank_finding["relevant_amount_irr"] is None
    assert [row["id"] for row in _ok(manager.get(bank_finding["source_path"]))] == [unknown["id"]]
    finding = _ok(manager.get(f"{path}/{unknown['id']}"))
    assert finding["likely_cause"] is None
    assert finding["proposal"] is None
    fee = _created(
        manager.post(
            f"{books.base}/reconciliation/bank-lines",
            headers={"Idempotency-Key": "fee-driver"},
            json={
                "bank_account_id": bank,
                "value_date": "2026-04-04",
                "amount_irr": "-50",
                "external_id": "X-2",
                "description": "کارمزد بانکی",
            },
        )
    )
    fee_path = f"{path}/{fee['id']}"
    finding = _ok(manager.get(fee_path))
    assert finding["likely_cause"] == "possible_bank_fee"
    assert manager.post(f"{fee_path}/prepare", json={"digest": "0" * 64}).status_code == 409
    draft = _ok(manager.post(f"{fee_path}/prepare", json={"digest": finding["proposal_digest"]}))
    assert draft["status"] == "draft"
    assert draft["total_debit_irr"] == "50"
    replay = _ok(manager.post(f"{fee_path}/prepare", json={"digest": finding["proposal_digest"]}))
    assert replay["id"] == draft["id"]


@pytest.mark.parametrize(
    ("transcript", "field"),
    [("گزارش سود و زیان را نشان بده", "period"), ("پیش‌نویس فاکتور فروش را بساز", "order_id")],
)
def test_voice_is_private_and_requires_review_before_forwarding_an_intent(
    books,  # noqa: F811
    monkeypatch,
    transcript,
    field,
):
    from didban.settings import get_settings

    key = "a" * 40
    monkeypatch.setenv("DIDBAN_TELEGRAM_GATEWAY_KEY", key)
    get_settings.cache_clear()
    manager = books.manager
    bot = f"{books.base}/messengers/telegram"
    chat = {"chat_id": "718", "chat_type": "private"}
    headers = {"X-Didban-Messenger-Key": key}
    challenge = _created(manager.post(f"{bot}/pairings"))
    _ok(
        manager.post(
            f"{bot}/gateway/pair", headers=headers, json={**chat, "token": challenge["token"]}
        )
    )
    thread = _created(manager.post(f"{bot}/gateway/threads", headers=headers, json=chat))["id"]
    path = f"{bot}/gateway/threads/{thread}/voice"
    upload_headers = {
        **headers,
        "X-Didban-Chat-Id": "718",
        "X-Didban-Chat-Type": "private",
        "Content-Type": "audio/ogg",
        "Idempotency-Key": "private-voice-report",
    }
    assert manager.post(path, headers=upload_headers, content=b"invalid").status_code == 422
    audio = b"OggS\x00\x02OpusHead\x01\x01synthetic audio"
    created = _created(manager.post(path, headers=upload_headers, content=audio))
    assert created["status"] == "queued"
    assert created["source_channel"] == "telegram"
    company_id = books.base.rsplit("/", 1)[-1]
    assert created["continuation_path"] == f"/companies/{company_id}?assistant_thread={thread}"
    assert _created(manager.post(path, headers=upload_headers, content=audio)) == created
    web = created["path"]
    assert books.owner.get(f"{web}/source").status_code == 404
    assert manager.get(f"{web}/source").content == audio
    app_thread = f"{books.base}/assistant/threads/{thread}"
    assert _ok(manager.get(app_thread)) == []
    assert (
        manager.post(
            f"{app_thread}/text",
            json={
                "request_key": "must-wait",
                "text": "صورت سود و زیان",
            },
        ).status_code
        == 409
    )

    class Transcriber:
        def infer(self, context, payload):
            request = loads(payload)
            assert request["task"] == "assistant_voice_fa_v1"
            assert request["sha256"] == created["audio_sha256"]
            return InferenceResult(
                ProviderResult("accepted"),
                dumps({"transcript": transcript}, ensure_ascii=False).encode(),
                "synthetic-transcriber-v1",
            )

    assert run_once(50, model_provider=Transcriber()) == 1
    reviewed = _ok(manager.post(f"{path}/{created['id']}/read", headers=headers, json=chat))
    assert reviewed["status"] == "review"
    assert reviewed["transcript"] == transcript
    assert _ok(manager.get(f"{app_thread}/voice")) == [reviewed]
    assert _ok(manager.get(app_thread)) == []
    decision = {
        "version": reviewed["version"],
        "digest": reviewed["digest"],
        "transcript": reviewed["transcript"],
    }
    assert manager.post(f"{web}/confirm", json={**decision, "digest": "0" * 64}).status_code == 409
    accepted = _ok(manager.post(f"{web}/confirm", json=decision))
    assert _ok(manager.post(f"{web}/confirm", json=decision)) == accepted
    assert accepted["status"] == "forwarded"
    [request] = _ok(manager.get(app_thread))
    assert request["id"] == accepted["linked_request_id"]
    assert request["required_field"] == field
    if field == "order_id":
        assert request["operation"] == "draft_invoice" and request["status"] == "waiting"
        return
    linked = _ok(
        manager.post(
            f"{app_thread}/requests/{request['id']}/answer",
            json={
                "version": request["version"],
                "answer": {"period": {"fiscal_year": 1405}},
            },
        )
    )
    assert _ok(manager.get(linked["result"]["path"]))["kind"] == "profit-and-loss"


def test_commercial_review_connects_month_to_date_margin_to_ledger_evidence(books):  # noqa: F811
    post_zero_opening(books)
    manager = books.manager
    draft = books.draft("Recognize commercial sale", "1000")
    draft["lines"][0]["side"] = "debit"
    draft["lines"][1].update(account_id=books.chart["60101"], side="credit")
    _ok(_post(books, _created(manager.post(f"{books.base}/journals", json=draft))))
    review = _ok(
        manager.get(
            f"{books.base}/financial-review/monthly",
            params={"as_of": "2026-04-04"},
        )
    )
    assert review["income"]["basis"]["end_date"] == "2026-04-04"
    margin = review["commercial"]["margin"]
    assert margin["revenue_irr"] == "1000"
    assert margin["gross_profit_irr"] == "1000"
    [driver] = margin["drivers"]
    assert driver["account_code"] == "60101"
    [entry] = _ok(manager.get(driver["evidence_path"]))
    assert entry["amount_irr"] == "1000"
    amounts = {row["key"]: row["amount_irr"] for row in review["commercial"]["working_capital"]}
    assert amounts["open_receivables"] == "0"
    assert amounts["open_payables"] == "0"


def test_margin_comparison_reconciles_accounts_to_gross_profit_change(books):  # noqa: F811
    post_zero_opening(books)
    manager = books.manager
    for day, side, code, value in (
        ("2026-04-04", "credit", "60101", "1000"),
        ("2026-04-04", "debit", "70101", "400"),
        ("2026-04-11", "credit", "60101", "1600"),
        ("2026-04-11", "debit", "70101", "500"),
        ("2026-04-11", "debit", "60102", "150"),
    ):
        draft = books.draft(f"Margin evidence {day} {code}", value)
        draft["document_date"] = day
        draft["lines"][0]["side"] = "debit" if side == "credit" else "credit"
        draft["lines"][1].update(account_id=books.chart[code], side=side)
        _ok(_post(books, _created(manager.post(f"{books.base}/journals", json=draft))))
    url = f"{books.base}/financial-review/margin-comparison"
    params = {
        "start_date": "2026-04-08",
        "end_date": "2026-04-14",
        "comparison_start_date": "2026-04-01",
        "comparison_end_date": "2026-04-07",
    }
    result = _ok(manager.get(url, params=params))
    assert (result["revenue_change_irr"], result["cost_of_sales_change_irr"]) == ("450", "100")
    assert result["gross_profit_change_irr"] == "350"
    changes = {row["account_code"]: row for row in result["changes"]}
    assert {code: row["contribution_irr"] for code, row in changes.items()} == {
        "60101": "600",
        "60102": "-150",
        "70101": "-100",
    }
    [original] = _ok(manager.get(changes["70101"]["comparison_evidence"]))
    [updated] = _ok(manager.get(changes["70101"]["current_evidence"]))
    assert [original["amount_irr"], updated["amount_irr"]] == ["400", "500"]
    assert (
        _ok(manager.get(result["current"]["source_path"]))["source_version"]
        == (result["current"]["margin"]["report_source_version"])
    )
    missing = _ok(
        manager.get(
            url,
            params={
                **params,
                "comparison_start_date": "2020-04-01",
                "comparison_end_date": "2020-04-07",
            },
        )
    )
    assert missing["gross_profit_change_irr"] is None
    assert all(row["contribution_irr"] is None for row in missing["changes"])
    assert "missing_period" in missing["coverage_limits"]


def test_persian_financial_explanation_uses_reviewed_cutoff_and_current_evidence(books):  # noqa: F811
    post_zero_opening(books)
    manager = books.manager
    base = f"{books.base}/financial-review/explanations"
    thread_id = _created(manager.post(f"{books.base}/assistant/threads"))["id"]
    thread = f"{books.base}/assistant/threads/{thread_id}"
    pending = _ok(
        manager.post(
            f"{thread}/text",
            json={
                "request_key": "analysis-v1-margin",
                "text": "لطفاً حاشیهٔ سود را توضیح بده؟",
            },
        )
    )
    assert pending["required_field"] == "as_of"
    request_path = f"{thread}/requests/{pending['id']}"
    assert manager.get(f"{request_path}/analysis").status_code == 409
    assert (
        manager.post(
            f"{request_path}/answer",
            json={
                "version": 1,
                "answer": {"as_of": "2099-01-01"},
            },
        ).status_code
        == 422
    )
    ready = _ok(
        manager.post(
            f"{request_path}/answer",
            json={
                "version": 1,
                "answer": {"as_of": "2026-04-04"},
            },
        )
    )
    url = ready["result"]["path"]
    assert books.owner.get(url).status_code == 404
    before = _ok(manager.get(url))
    assert (
        before["source_version"]
        == _ok(
            manager.get(
                f"{base}/margin",
                params={"as_of": "2026-04-04"},
            )
        )["source_version"]
    )
    assert before["policy_version"] == 1
    assert {row["key"]: row["amount_irr"] for row in before["facts"]}["gross_profit"] == "0"
    unavailable = _ok(manager.get(f"{base}/margin", params={"as_of": "2020-01-01"}))
    assert unavailable["status"] == "unavailable" and not unavailable["facts"]
    draft = books.draft("Recognize analysis sale", "1000")
    draft["lines"][0]["side"] = "debit"
    draft["lines"][1].update(account_id=books.chart["60101"], side="credit")
    _ok(_post(books, _created(manager.post(f"{books.base}/journals", json=draft))))
    assert manager.get(url, params={"source_version": before["source_version"]}).status_code == 409
    answer = _ok(manager.get(url))
    assert {row["key"]: row["amount_irr"] for row in answer["facts"]}["gross_profit"] == "1000"
    assert "price_volume_mix_not_attributed" in answer["coverage_limits"]
    [line] = [row for row in answer["facts"] if row["key"] == "margin_account"]
    [entry] = _ok(manager.get(line["source_path"]))
    assert entry["amount_irr"] == "1000"


@pytest.mark.parametrize("channel", ("telegram", "bale"))
def test_private_bot_financial_answer_rechecks_source_access(books, monkeypatch, channel):  # noqa: F811
    from didban.settings import get_settings

    secret = "a" * 40
    monkeypatch.setenv(f"DIDBAN_{channel.upper()}_GATEWAY_KEY", secret)
    get_settings.cache_clear()
    manager = books.manager
    bot = f"{books.base}/messengers/{channel}"
    headers = {"X-Didban-Messenger-Key": secret}
    chat = {"chat_id": "678", "chat_type": "private"}
    challenge = _created(manager.post(f"{bot}/pairings"))
    pairing = _ok(
        manager.post(
            f"{bot}/gateway/pair",
            headers=headers,
            json={**chat, "token": challenge["token"]},
        )
    )
    thread_id = _created(manager.post(f"{bot}/gateway/threads", headers=headers, json=chat))["id"]
    thread = f"{bot}/gateway/threads/{thread_id}"
    payload = {**chat, "request_key": "analysis-v1-collections", "text": "ریسک وصول مطالبات"}
    pending = _ok(manager.post(f"{thread}/text", headers=headers, json=payload))
    request = f"{thread}/requests/{pending['id']}"
    ready = _ok(
        manager.post(
            f"{request}/answer",
            headers=headers,
            json={
                **chat,
                "version": 1,
                "answer": {"as_of": "2026-04-04"},
            },
        )
    )
    assert _ok(manager.post(f"{thread}/text", headers=headers, json=payload)) == ready
    path = f"{request}/analysis"
    assert manager.post(path, json=chat).status_code == 403
    assert manager.post(path, headers=headers, json={**chat, "chat_id": "679"}).status_code == 404
    report = _ok(manager.post(path, headers=headers, json=chat))
    assert report == _ok(manager.get(ready["result"]["path"]))
    assert report["topic"] == "collections" and report["status"] == "available"
    assert report["facts"][0]["amount_irr"] == "0"
    pending_invoice = _ok(
        manager.post(
            f"{thread}/text",
            headers=headers,
            json={
                **chat,
                "request_key": "invoice-text",
                "text": "پیش‌نویس فاکتور فروش",
            },
        )
    )
    assert pending_invoice["operation"] == "draft_invoice"
    assert pending_invoice["required_field"] == "order_id"
    app_thread = f"{books.base}/assistant/threads/{thread_id}"
    assert _ok(manager.get(app_thread))[-1] == pending_invoice
    _ok(
        change_access(
            books.admin,
            f"{books.base}/members/{books.manager_membership}/permissions/sales/view",
            json={"version": 1, "effect": "deny"},
        )
    )
    assert manager.post(path, headers=headers, json=chat).status_code == 403
    assert manager.get(ready["result"]["path"]).status_code == 403
    assert manager.delete(f"{books.base}/messengers/pairings/{pairing['id']}").status_code == 204
    assert manager.post(path, headers=headers, json=chat).status_code == 404


def test_manufacturing_explanation_preserves_verified_zero_with_missing_production_data(books):  # noqa: F811
    company = _created(
        books.admin.post(
            "/api/companies",
            json={
                "name": "Manufacturing review fixture",
                "profile": "manufacturing",
            },
        )
    )
    base = f"/api/companies/{company['company_id']}"
    _created(
        books.admin.post(
            f"{base}/members",
            json={
                "email": "manager@example.com",
                "profile_ids": ["finance_manager"],
            },
        )
    )
    manager = books.manager
    _created(manager.post(f"{base}/periods", json={"fiscal_year": 1405}))
    chart = f"{base}/chart-of-accounts"
    group = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "level": "group",
                "code": "1",
                "title": "Current assets",
            },
        )
    )
    general = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "level": "general",
                "code": "101",
                "title": "Cash",
                "parent_id": group["id"],
            },
        )
    )
    cash_account = _created(
        manager.post(
            f"{chart}/accounts",
            json={
                "level": "subsidiary",
                "code": "10101",
                "title": "Till",
                "parent_id": general["id"],
                "normal_balance": "debit",
                "detail1": {"type": "cash_box", "required": True},
            },
        )
    )
    seed_account_role(base, cash_account["id"], "cash")
    box = _created(
        manager.post(
            f"{base}/master-data/cash_box",
            json={
                "code": "001",
                "name": "Verified empty cashbox",
                "currency_code": "IRR",
            },
        )
    )
    _created(
        manager.post(
            f"{base}/liquidity/balances/{box['id']}/verify",
            json={
                "balance_date": "2026-04-04",
                "version": 0,
                "balance_irr": "0",
                "restricted_irr": "0",
                "evidence": "Reviewed zero balance",
            },
        )
    )
    params = {"as_of": "2026-04-04"}
    answer = _ok(manager.get(f"{base}/financial-review/explanations/cash", params=params))
    amounts = {row["key"]: row["amount_irr"] for row in answer["facts"]}
    assert amounts["usable_cash"] == "0" and amounts["projected_close"] is None
    assert {"manufacturing_cash_drivers_unavailable", "production_cash_schedule"}.issubset(
        answer["coverage_limits"]
    )
    monthly = _ok(manager.get(f"{base}/financial-review/monthly", params=params))
    assert monthly["profile"] == "manufacturing"
    assert {"production_cost_variance", "work_in_progress", "waste_and_capacity"}.issubset(
        monthly["unavailable_sources"]
    )


def test_unconfigured_messenger_cannot_start_pairing(books, monkeypatch):  # noqa: F811
    from didban.settings import get_settings

    monkeypatch.delenv("DIDBAN_TELEGRAM_GATEWAY_KEY", raising=False)
    monkeypatch.delenv("DIDBAN_BALE_GATEWAY_KEY", raising=False)
    get_settings.cache_clear()
    try:
        root = f"{books.base}/messengers"
        assert _ok(books.manager.get(f"{root}/channels")) == []
        assert books.manager.post(f"{root}/telegram/pairings").status_code == 403
        monkeypatch.setenv("DIDBAN_TELEGRAM_GATEWAY_KEY", "t" * 40)
        get_settings.cache_clear()
        assert _ok(books.manager.get(f"{root}/channels")) == ["telegram"]
        assert books.manager.post(f"{root}/telegram/pairings").status_code == 201
        assert books.manager.post(f"{root}/bale/pairings").status_code == 403
    finally:
        get_settings.cache_clear()
