"""Verify that the shared model attempt budget is scoped and race-safe."""

from concurrent.futures import ThreadPoolExecutor
from json import loads

from didban.integrations.contracts import InferenceResult, ProviderResult
from didban.settings import get_settings
from didban.worker.runner import run_once
from tests.test_journals_api import _created, _ok, books  # noqa: F401


def test_invoice_and_voice_share_a_reserved_attempt_limit(books, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DIDBAN_AI_DAILY_INFERENCE_ATTEMPT_LIMIT", "1")
    get_settings.cache_clear()
    manager = books.manager
    assistant = f"{books.base}/assistant"
    thread_id = _created(manager.post(f"{assistant}/threads"))["id"]
    voice = _created(
        manager.post(
            f"{assistant}/threads/{thread_id}/voice",
            headers={"Content-Type": "audio/ogg", "Idempotency-Key": "quota-voice"},
            content=b"OggS\x00\x02OpusHead\x01\x01synthetic audio",
        )
    )
    invoice = _created(
        manager.post(
            f"{books.base}/invoice-intake/sources/purchase",
            headers={"Content-Type": "application/pdf"},
            content=b"%PDF-1.7\nSynthetic quota evidence",
        )
    )
    calls = []

    class Model:
        def infer(self, context, payload):
            task = loads(payload)["task"]
            calls.append((context.request_id, task))
            content = (
                b'{"transcript":"trial balance"}'
                if task == "assistant_voice_fa_v1"
                else (
                    b'{"fields":[{"field":"total","value":"500",'
                    b'"evidence":"printed total","page":1}],"questions":[]}'
                )
            )
            return InferenceResult(ProviderResult("accepted"), content, "synthetic-v1")

    provider = Model()
    with ThreadPoolExecutor(max_workers=2) as pool:
        work = [pool.submit(run_once, 1, model_provider=provider) for _ in range(2)]
        assert sum(task.result() for task in work) == 2
    assert len(calls) == 1
    voice_view = _ok(manager.get(voice["path"]))
    invoice_view = _ok(manager.get(f"{books.base}/invoice-intake/{invoice['id']}"))
    assert {voice_view["status"], invoice_view["status"]} == {"review", "model_unavailable"}
    assert "model_daily_attempt_limit" in (
        voice_view["reason"],
        invoice_view["snapshot"].get("reason"),
    )
    assert manager.get(f"{assistant}/model-usage").status_code == 403
    report = _ok(books.admin.get(f"{assistant}/model-usage"))
    assert {key: report[key] for key in ("reserved_attempts", "limit", "remaining_attempts")} == {
        "reserved_attempts": 1,
        "limit": 1,
        "remaining_attempts": 0,
    }
    _created(
        books.admin.post(
            f"{books.other}/members",
            json={
                "email": "manager@example.com",
                "profile_ids": ["finance_manager"],
            },
        )
    )
    unrelated = _ok(books.admin.get(f"{books.other}/assistant/model-usage"))
    assert unrelated["reserved_attempts"] == 0 and unrelated["remaining_attempts"] == 1
    assert (
        manager.get(
            f"{books.base}/standard-reports/profit-and-loss", params={"fiscal_year": 1405}
        ).status_code
        == 200
    )
    get_settings.cache_clear()
