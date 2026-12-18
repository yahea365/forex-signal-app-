from html.parser import HTMLParser

import pytest

from app.telegram_message_formatter import (
    format_agent_report,
    format_signal_batch,
    format_signal_message,
)


class _TelegramHtmlValidator(HTMLParser):
    ALLOWED = {"b", "strong", "i", "em", "code", "u", "s", "pre", "a"}

    def handle_starttag(self, tag, attrs):
        assert tag in self.ALLOWED
        if tag == "a":
            assert dict(attrs).get("href", "").startswith(("https://", "http://", "tg://"))


@pytest.mark.parametrize("direction,icon", [("BUY", "🔵"), ("SELL", "🔴")])
def test_signal_has_consistent_colored_levels_and_research_guard(direction, icon):
    message = format_signal_message({
        "symbol": "EURUSD",
        "direction": direction,
        "horizon": "SWING",
        "tier_index": 2,
        "status": "VALID",
        "created_at": "2026-12-18 01:00:37 UTC",
        "entry": 1.07296,
        "take_profits": [1.07328, 1.07359, 1.07390],
        "stop_loss": 1.07265,
        "execution_enabled": False,
    })
    assert f"{icon} <b>EURUSD" in message
    assert "🟩 <b>TP1</b>" in message
    assert "🟢 <b>TP2</b>" in message
    assert "💚 <b>TP3</b>" in message
    assert "🔴 <b>STOP LOSS</b>" in message
    assert "RESEARCH_ONLY" in message
    parser = _TelegramHtmlValidator()
    parser.feed(message)
    parser.close()


def test_signal_escapes_untrusted_text_and_supports_missing_optional_targets():
    message = format_signal_message({
        "symbol": "EURUSD<script>",
        "direction": "BUY",
        "horizon": "REVERSAL",
        "entry": 1.1,
        "stop_loss": 1.09,
        "take_profits": [1.11],
        "description": "<b>not trusted</b>",
    })
    assert "&lt;script&gt;" in message
    assert "&lt;b&gt;not trusted&lt;/b&gt;" in message
    assert "TP1" in message
    assert "TP2" not in message


def test_batch_keeps_each_signal_as_a_separate_message():
    messages = format_signal_batch([
        {"symbol": "EURUSD", "direction": "BUY", "entry": 1.1, "stop_loss": 1.0, "take_profits": [1.2]},
        {"symbol": "GBPUSD", "direction": "SELL", "entry": 1.3, "stop_loss": 1.4, "take_profits": [1.2]},
    ])
    assert len(messages) == 2
    assert "EURUSD" in messages[0]
    assert "GBPUSD" in messages[1]


def test_agent_report_has_readable_engine_sections():
    message = format_agent_report({
        "run_id": 667,
        "symbols": {
            "EURUSD": {
                "engines": {
                    "TECH_SCALP": {"trend": "UP"},
                    "FORECAST_AI": {"status": "NOT_CONFIGURED"},
                }
            }
        },
    })
    assert "ELIA FOREX RESEARCH AGENT" in message
    assert "EURUSD" in message
    assert "موتور تکنیکال اسکالپ" in message
    assert "NOT_CONFIGURED" in message
    assert "بدون معامله خودکار" in message


def test_non_mapping_payloads_are_rejected():
    with pytest.raises(TypeError):
        format_signal_message([])
    with pytest.raises(TypeError):
        format_agent_report([])
