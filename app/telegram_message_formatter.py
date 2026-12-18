"""Centralized Telegram HTML formatting for ELIA QUANT signal notifications.

This module only renders messages. The delivery worker must call
format_signal_message(...), then send with Telegram parse_mode="HTML".
It deliberately does not send messages, read credentials, or enable execution.
"""
from __future__ import annotations

from html import escape
from typing import Any, Iterable
import math

MAX_TELEGRAM_MESSAGE_LENGTH = 4096
_SYMBOLS = {"EURUSD", "GBPUSD", "USDJPY", "DXY"}
_HORIZONS = {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}
_STATE_LABELS = {
    "STRONG": "STRONG", "VALID": "VALID", "FORMING": "FORMING",
    "ACTIVE": "ACTIVE", "WATCHLIST": "WATCHLIST", "RESEARCH_ONLY": "RESEARCH_ONLY",
    "REJECTED": "REJECTED", "BLOCKED": "BLOCKED", "OBSERVE_ONLY": "OBSERVE_ONLY",
}
_ENGINE_LABELS = {
    "TECH_SCALP": "موتور تکنیکال اسکالپ",
    "TECH_SWING": "موتور تکنیکال سوئینگ",
    "TECH_MULTI_DAY": "موتور تکنیکال چندروزه",
    "TECH_REVERSAL": "موتور تکنیکال بازگشت",
    "FORECAST_STATISTICAL": "پیش‌بینی آماری",
    "FORECAST_AI": "پیش‌بینی هوش مصنوعی",
    "CONTEXT_DXY": "زمینه شاخص دلار",
    "CONTEXT_NEWS_MACRO": "زمینه اخبار و اقتصاد کلان",
}


def _text(value: Any, default: str = "—", limit: int = 180) -> str:
    if value is None:
        return default
    rendered = str(value).strip()
    if not rendered:
        return default
    return escape(rendered[:limit], quote=True)


def _number(value: Any) -> str:
    try:
        number = float(value)
        if not math.isfinite(number) or number <= 0:
            return "—"
        return f"{number:.6f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError, OverflowError):
        return "—"


def _direction(value: Any) -> tuple[str, str]:
    direction = str(value or "").upper()
    if direction == "BUY":
        return "🔵", "🟦"
    if direction == "SELL":
        return "🔴", "🟥"
    return "⚪", "⬜"


def _targets(signal: dict[str, Any]) -> list[Any]:
    values = signal.get("take_profits")
    if not isinstance(values, (list, tuple)):
        values = [signal.get("tp1"), signal.get("tp2"), signal.get("tp3")]
    return [value for value in values if value is not None][:3]


def format_signal_message(signal: dict[str, Any], *, include_research_disclaimer: bool = True) -> str:
    """Render any ELIA QUANT signal (core, forecast-derived, or research candidate)."""
    if not isinstance(signal, dict):
        raise TypeError("signal must be a mapping")
    symbol = str(signal.get("symbol") or signal.get("pair") or "UNKNOWN").upper()
    direction = str(signal.get("direction") or signal.get("side") or "UNKNOWN").upper()
    icon, _ = _direction(direction)
    status = str(signal.get("status") or signal.get("tier") or signal.get("meta_state") or "RESEARCH_ONLY").upper()
    status = _STATE_LABELS.get(status, status[:32])
    horizon = str(signal.get("horizon") or signal.get("cycle") or signal.get("timeframe") or "—").upper()
    if horizon not in _HORIZONS:
        horizon = _text(horizon, limit=32)
    tier = signal.get("tier_index")
    tier_text = f"رده {int(tier)}" if str(tier or "").isdigit() else _text(signal.get("tier"), "رده آزمایشی", 32)
    timestamp = signal.get("created_at") or signal.get("timestamp_utc") or signal.get("generated_at")
    if not timestamp and signal.get("created_ms"):
        try:
            from datetime import datetime, timezone
            timestamp = datetime.fromtimestamp(float(signal["created_ms"]) / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        except (TypeError, ValueError, OverflowError, OSError):
            timestamp = None
    timestamp = _text(timestamp, "زمان ثبت نشده", 48)
    entry = _number(signal.get("entry") or signal.get("entry_price"))
    stop = _number(signal.get("stop_loss") or signal.get("stop"))
    targets = _targets(signal)
    lines = [
        "━━━━━━━━━━━━━━━━━━",
        f"{icon} <b>{_text(symbol, limit=16)}  { _text(direction, limit=8) }</b>",
        f"🕒 {timestamp}",
        f"<b>{_text(horizon, limit=32)} · {tier_text} { _text(status, limit=32) }</b>",
        _text(signal.get("description") or signal.get("label"), "فرصت آزمایشی", 100),
        f"📍 <b>ENTRY</b>  <code>{entry}</code>",
    ]
    target_icons = ("🟩", "🟢", "💚")
    for index, target in enumerate(targets):
        lines.append(f"{target_icons[index]} <b>TP{index + 1}</b>  <code>{_number(target)}</code>")
    lines.append(f"🔴 <b>STOP LOSS</b>  <code>{stop}</code>")
    if include_research_disclaimer or signal.get("execution_enabled") is not True:
        lines.append("<i>RESEARCH_ONLY · آزمایشی · بدون اجرای خودکار</i>")
    lines.append("━━━━━━━━━━━━━━━━━━")
    return "\n".join(lines)


def format_signal_batch(signals: Iterable[dict[str, Any]]) -> list[str]:
    """Format a batch as separate Telegram messages, never exceeding Telegram's limit."""
    messages: list[str] = []
    for signal in signals:
        message = format_signal_message(signal)
        if len(message) > MAX_TELEGRAM_MESSAGE_LENGTH:
            raise ValueError("formatted signal exceeds Telegram message limit")
        messages.append(message)
    return messages


def format_agent_report(report: dict[str, Any]) -> str:
    """Format the Workspace/Research Agent report with readable section headings."""
    if not isinstance(report, dict):
        raise TypeError("report must be a mapping")
    run_id = _text(report.get("run_id"), "—", 32)
    lines = [
        "━━━━━━━━━━━━━━━━━━",
        f"🧠 <b>ELIA FOREX RESEARCH AGENT</b> · Run #{run_id}",
        "<i>حالت: پژوهش و مشاهده؛ بدون معامله خودکار</i>",
    ]
    symbols = report.get("symbols") or {}
    if isinstance(symbols, dict):
        for symbol, data in symbols.items():
            lines.append("")
            lines.append(f"🔷 <b>{_text(symbol, limit=16)}</b>")
            engines = data.get("engines") if isinstance(data, dict) else None
            if isinstance(engines, dict):
                for engine, result in engines.items():
                    label = _ENGINE_LABELS.get(str(engine), _text(engine, limit=40))
                    if isinstance(result, dict):
                        detail = result.get("summary") or result.get("status") or result.get("trend") or "داده ثبت شد"
                    else:
                        detail = result
                    lines.append(f"• <b>{label}:</b> {_text(detail, limit=180)}")
    if report.get("summary"):
        lines.extend(["", f"📊 {_text(report['summary'], limit=300)}"])
    lines.append("━━━━━━━━━━━━━━━━━━")
    rendered = "\n".join(lines)
    if len(rendered) > MAX_TELEGRAM_MESSAGE_LENGTH:
        rendered = rendered[:MAX_TELEGRAM_MESSAGE_LENGTH - 24] + "\n… گزارش کوتاه شد"
    return rendered
