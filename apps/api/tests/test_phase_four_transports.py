"""Tests for explicitly configured transports without sending data externally."""

from __future__ import annotations

import json
from smtplib import SMTPDataError, SMTPServerDisconnected
from unittest.mock import MagicMock
from uuid import uuid4

from didban.integrations import mail, model_gateway
from didban.integrations.contracts import RequestContext
from didban.settings import Settings


def test_model_gateway_rejects_plaintext_and_uses_stable_identity(monkeypatch) -> None:
    def unconfigured(url: str) -> Settings:
        return Settings(model_gateway_url=url, model_gateway_token="synthetic-gateway-token")  # noqa: S106

    assert model_gateway.configured(unconfigured("http://gateway.example/infer")) is None
    assert model_gateway.configured(unconfigured("https://user@gateway.example/infer")) is None
    config = model_gateway.configured(unconfigured("https://gateway.example/infer"))
    assert config is not None
    assert "synthetic-gateway-token" not in repr(config)
    context = RequestContext(uuid4(), uuid4(), uuid4(), "a" * 64)
    body = {"task": "assistant_voice_fa_v1", "audio_base64": "AA=="}
    fake_opener = MagicMock()
    fake_opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(
        {
            "model_version": "synthetic-1",
            "content": {"transcript": "صورت سود و زیان"},
        }
    ).encode()
    opener = MagicMock(return_value=fake_opener)
    monkeypatch.setattr(model_gateway, "build_opener", opener)

    result = config.infer(context, json.dumps(body).encode())
    assert result.result.outcome == "accepted"
    assert result.model_version == "synthetic-1"
    assert json.loads(result.content)["transcript"] == "صورت سود و زیان"
    sent = fake_opener.open.call_args.args[0]
    assert sent.get_header("Authorization") == "Bearer synthetic-gateway-token"
    assert sent.get_header("Idempotency-key") == str(context.request_id)
    assert sent.get_header("X-didban-payload-digest") == context.payload_digest
    assert json.loads(sent.data) == body
    assert isinstance(opener.call_args.args[0], model_gateway.NoRedirect)


def test_email_tls_and_retry_outcomes_do_not_require_live_recipients(monkeypatch) -> None:
    settings = Settings(
        email_smtp_host="relay.example",
        email_smtp_from="reports@example.net",
        email_smtp_username="synthetic-user",
        email_smtp_password="synthetic-secret",  # noqa: S106
        email_smtp_tls="starttls",
    )
    configured = mail.configured(settings)
    assert configured is not None
    assert "synthetic-secret" not in repr(configured)
    context = RequestContext(uuid4(), uuid4(), uuid4(), "f" * 64)
    body = json.dumps(
        {
            "recipient": "reviewer@example.net",
            "title": "گزارش\nمالی",  # noqa: RUF001
            "link": "https://didban.example/report-studio/versions/1",
        }
    ).encode()
    relay = MagicMock()
    relay.send_message.return_value = {}
    connection = MagicMock(return_value=relay)
    monkeypatch.setattr(mail.smtplib, "SMTP", connection)
    assert configured.send(context, body).outcome == "accepted"
    assert connection.call_args.args == ("relay.example", 587)
    assert relay.starttls.call_args.kwargs["context"].check_hostname is True
    assert [call[0] for call in relay.method_calls[:3]] == ["starttls", "login", "send_message"]
    message = relay.send_message.call_args.args[0]
    assert str(message["To"]) == "reviewer@example.net"
    assert str(message["Subject"]) == "گزارش مالی"
    assert str(context.request_id) in str(message["Message-ID"])
    assert "https://didban.example/report-studio/versions/1" in message.get_content()

    relay.send_message.side_effect = SMTPDataError(451, b"temporary rejection")
    assert configured.send(context, body).outcome == "retryable"
    relay.send_message.side_effect = SMTPServerDisconnected("unconfirmed submission")
    assert configured.send(context, body).outcome == "inquiry_required"


def test_gapgpt_adapts_model_contract_without_live_requests(monkeypatch) -> None:
    import httpx

    from didban.integrations import gapgpt

    settings = Settings(
        ai_provider="gapgpt",
        ai_base_url="https://model.example/v1",
        ai_api_key="synthetic-key",
        ai_model="gpt-6-luna",
        ai_transcription_model="gapgpt/whisper-1",
    )
    provider = gapgpt.configured(settings)
    assert provider is not None
    assert (
        gapgpt.configured(settings.model_copy(update={"ai_base_url": "http://model.example"}))
        is None
    )
    context = RequestContext(uuid4(), uuid4(), uuid4(), "a" * 64)
    requests = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": "test transcript"})
        return httpx.Response(
            200,
            json={
                "model": "synthetic-model-version",
                "choices": [{"message": {"content": '{"fields": [], "questions": []}'}}],
            },
        )

    client = httpx.Client
    monkeypatch.setattr(
        gapgpt.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(reply), **kw)
    )
    result = provider.infer(
        context,
        json.dumps(
            {
                "task": "invoice_extraction_v1",
                "media_type": "image/png",
                "content_base64": "AA==",
                "response_schema": {},
            }
        ).encode(),
    )
    assert result.result.outcome == "accepted"
    assert result.model_version == "synthetic-model-version"
    assert json.loads(result.content) == {"fields": [], "questions": []}
    chat = json.loads(requests[0].content)
    assert chat["model"] == "gpt-6-luna"
    assert chat["messages"][1]["content"][1]["image_url"]["url"] == "data:image/png;base64,AA=="
    assert requests[0].headers["idempotency-key"] == str(context.request_id)
    result = provider.infer(
        context,
        json.dumps(
            {
                "task": "assistant_voice_fa_v1",
                "media_type": "audio/ogg",
                "audio_base64": "AA==",
            }
        ).encode(),
    )
    assert result.result.outcome == "accepted"
    assert result.model_version == "gapgpt/whisper-1"
    assert json.loads(result.content) == {"transcript": "test transcript"}
    assert b"gapgpt/whisper-1" in requests[1].content
