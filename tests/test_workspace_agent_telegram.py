import json
from io import BytesIO

import pytest

from workspace_agent.telegram_delivery import (
    TelegramDeliveryError,
    send_research_report,
    verify_telegram_destination,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, *args):
        return json.dumps(self.payload).encode("utf-8")


def test_delivery_is_disabled_by_default():
    assert send_research_report("EURUSD research") == {"status": "disabled"}


def test_enabled_delivery_posts_to_telegram_without_exposing_token():
    captured = {}

    def opener(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"ok": True, "result": {"message_id": 42}})

    result = send_research_report(
        "EURUSD: research-only update",
        environ={
            "TELEGRAM_ENABLED": "true",
            "TELEGRAM_BOT_TOKEN": "test-secret-token",
            "TELEGRAM_CHAT_ID": "123456",
        },
        opener=opener,
    )

    assert result == {"status": "sent"}
    assert captured["url"] == "https://api.telegram.org/bottest-secret-token/sendMessage"
    assert captured["timeout"] == 10
    assert captured["payload"] == {
        "chat_id": "123456",
        "text": "EURUSD: research-only update",
    }


def test_enabled_delivery_requires_both_credentials():
    with pytest.raises(TelegramDeliveryError, match="credentials are missing"):
        send_research_report(
            "research",
            environ={"TELEGRAM_ENABLED": "true", "TELEGRAM_CHAT_ID": "123"},
        )


def test_telegram_rejection_is_reported_without_response_details():
    def opener(request, timeout):
        return FakeResponse({"ok": False, "description": "unauthorized"})

    with pytest.raises(TelegramDeliveryError, match="Telegram rejected"):
        send_research_report(
            "research",
            environ={
                "TELEGRAM_ENABLED": "true",
                "TELEGRAM_BOT_TOKEN": "test-secret-token",
                "TELEGRAM_CHAT_ID": "123",
            },
            opener=opener,
        )


def test_empty_reports_are_rejected_and_oversized_reports_are_split():
    env = {
        "TELEGRAM_ENABLED": "true",
        "TELEGRAM_BOT_TOKEN": "test-secret-token",
        "TELEGRAM_CHAT_ID": "123",
    }

    def no_network(*args, **kwargs):
        pytest.fail("network must not be called")

    with pytest.raises(ValueError, match="non-empty"):
        send_research_report(" ", environ=env, opener=no_network)

    sent=[]
    def capture(request, timeout):
        sent.append(json.loads(request.data.decode("utf-8"))["text"])
        assert len(sent[-1]) <= 4096
        return FakeResponse({"ok": True, "result": {"message_id": len(sent)}})

    long_message="x" * 9000
    assert send_research_report(long_message, environ=env, opener=capture)=={"status":"sent"}
    assert len(sent)>=3
    assert "".join(sent)==long_message



def test_formatted_signal_cards_enable_html_parse_mode_only_when_needed():
    env={"TELEGRAM_ENABLED":"true","TELEGRAM_BOT_TOKEN":"test-secret-token","TELEGRAM_CHAT_ID":"123"}
    captured=[]
    def capture(request, timeout):
        captured.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse({"ok":True,"result":{"message_id":1}})
    assert send_research_report("<b>EURUSD</b> <code>1.06815</code>",environ=env,opener=capture)=={"status":"sent"}
    assert captured[0]["parse_mode"]=="HTML"
    assert captured[0]["text"]=="<b>EURUSD</b> <code>1.06815</code>"


def test_telegram_destination_preflight_verifies_chat_without_sending_message():
    captured = {}
    def opener(request, timeout):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["timeout"] = timeout
        return FakeResponse({"ok": True, "result": {"id": 123456, "type": "private"}})
    result = verify_telegram_destination(
        environ={"TELEGRAM_ENABLED":"true","TELEGRAM_BOT_TOKEN":"test-secret-token","TELEGRAM_CHAT_ID":"123456"},
        opener=opener,
    )
    assert result == {"status":"verified"}
    assert captured["method"] == "GET"
    assert "getChat" in captured["url"]
    assert "chat_id=123456" in captured["url"]
    assert captured["timeout"] == 10


def test_telegram_destination_preflight_reports_chat_not_found_without_token_leak():
    def opener(request, timeout):
        return FakeResponse({"ok":False,"description":"Bad Request: chat not found"})
    with pytest.raises(TelegramDeliveryError, match="chat not found") as error:
        verify_telegram_destination(
            environ={"TELEGRAM_ENABLED":"true","TELEGRAM_BOT_TOKEN":"private-token","TELEGRAM_CHAT_ID":"123456"},
            opener=opener,
        )
    assert "private-token" not in str(error.value)
