from html.parser import HTMLParser
import pytest
from workspace_agent.telegram_message_formatter import format_signal_message

class TelegramHtmlValidator(HTMLParser):
    allowed = {"b", "i", "code"}
    def handle_starttag(self, tag, attrs):
        assert tag in self.allowed

@pytest.mark.parametrize(("direction", "icon"), [("BUY", "🔵"), ("SELL", "🔴")])
def test_standard_colored_signal_card(direction, icon):
    message = format_signal_message({
        "symbol": "EURUSD", "direction": direction, "horizon": "SWING",
        "tier_index": 2, "tier": "VALID", "generated_at_ms": 1797555637000,
        "entry": 1.07296, "take_profits": [1.07328, 1.07359, 1.07390],
        "stop_loss": 1.07265, "execution_enabled": False,
    })
    assert f"{icon} <b>EURUSD</b>  <b>{direction}</b>" in message
    assert "🟩 <b>TP1</b>" in message
    assert "🟢 <b>TP2</b>" in message
    assert "💚 <b>TP3</b>" in message
    assert "🔴 <b>STOP LOSS</b>" in message
    assert "2026-12-18" in message
    assert "RESEARCH_ONLY" in message
    parser = TelegramHtmlValidator()
    parser.feed(message)
    parser.close()

def test_reversal_candidate_keeps_missing_prices_blank():
    message = format_signal_message({
        "symbol": "GBPUSD", "direction": "SELL", "horizon": "SCALP",
        "alert_type": "TYPE4_RESEARCH_CANDIDATE", "entry": None,
        "stop_loss": None, "take_profits": [],
    })
    assert "REVERSAL" in message
    assert "نامزد پژوهشی نوع چهارم" in message
    assert "<code>—</code>" in message
    assert "SELL" in message

def test_dynamic_html_is_escaped_and_unknown_direction_is_not_sell():
    message = format_signal_message({
        "symbol": "EURUSD<script>", "direction": "PENDING",
        "horizon": "<b>HACK</b>", "entry": 1.1, "stop_loss": 1.0,
        "take_profits": [1.2], "label": "<script>bad</script>",
    })
    assert "&lt;script&gt;" in message
    assert "&lt;b&gt;HACK&lt;/b&gt;" in message
    assert "⚪ <b>EURUSD" in message
    assert "SELL" not in message

def test_non_mapping_signal_is_rejected():
    with pytest.raises(TypeError):
        format_signal_message([])
