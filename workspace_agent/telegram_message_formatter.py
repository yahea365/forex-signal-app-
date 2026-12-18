"""Canonical Telegram signal-card renderer for all worker signal paths."""
from __future__ import annotations
from datetime import datetime, timezone
from html import escape
import math
from typing import Any, Mapping

def _safe(value: Any, default: str = "—", limit: int = 160) -> str:
    if value is None:
        return default
    text = str(value).strip()
    return escape(text[:limit], quote=True) if text else default

def _price(value: Any, symbol: str) -> str:
    try:
        number = float(value)
        if not math.isfinite(number) or number <= 0:
            return "—"
        return f"{number:.{3 if symbol == 'USDJPY' else 5}f}"
    except (TypeError, ValueError, OverflowError):
        return "—"

def _timestamp(item: Mapping[str, Any]) -> str:
    raw = (item.get("created_at") or item.get("timestamp_utc") or item.get("generated_at")
           or item.get("generated_at_ms") or item.get("signal_created_ms") or item.get("created_ms"))
    if raw is None:
        return "زمان ثبت نشده"
    try:
        if isinstance(raw, (int, float)) or str(raw).strip().isdigit():
            stamp = float(raw)
            if stamp > 10**12:
                stamp /= 1000
            return datetime.fromtimestamp(stamp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except (TypeError, ValueError, OverflowError, OSError):
        return "زمان ثبت نشده"

def format_signal_message(item: Mapping[str, Any]) -> str:
    """Format without changing the source signal or its levels."""
    if not isinstance(item, Mapping):
        raise TypeError("signal must be a mapping")
    symbol_raw = str(item.get("symbol") or item.get("pair") or "UNKNOWN").upper()
    symbol = _safe(symbol_raw, limit=20)
    direction = str(item.get("direction") or item.get("side") or "UNKNOWN").upper()
    direction_icon = {"BUY": "🔵", "SELL": "🔴"}.get(direction, "⚪")
    horizon_source = str(item.get("horizon") or item.get("cycle") or item.get("timeframe") or "—")
    horizon_raw = horizon_source.upper() if horizon_source.upper() in {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"} else horizon_source
    is_reversal = item.get("alert_type") == "TYPE4_RESEARCH_CANDIDATE" or "REVERSAL" in horizon_raw
    if is_reversal:
        horizon_raw = "REVERSAL"
    horizon = _safe(horizon_raw, limit=24)
    label = ("نامزد پژوهشی نوع چهارم / برگشت احتمالی" if is_reversal
             else item.get("description") or item.get("label") or "فرصت آزمایشی")
    tier_index = item.get("tier_index")
    try:
        tier_index = int(tier_index) if tier_index is not None else None
    except (TypeError, ValueError):
        tier_index = None
    meta = item.get("meta_decision") if isinstance(item.get("meta_decision"), Mapping) else {}
    tier = _safe(item.get("tier") or item.get("status") or meta.get("state") or "RESEARCH_ONLY", limit=32)
    tier_label = f"رده {tier_index}" if tier_index is not None else "رده آزمایشی"
    entry_value = item.get("entry") if item.get("entry") is not None else item.get("entry_price")
    stop_value = item.get("stop_loss") if item.get("stop_loss") is not None else item.get("stop")
    targets = item.get("take_profits")
    if not isinstance(targets, (list, tuple)):
        targets = [item.get("tp1"), item.get("tp2"), item.get("tp3")]
    targets = [value for value in targets if value is not None][:3]
    lines = [
        "━━━━━━━━━━━━━━━━━━",
        f"{direction_icon} <b>{symbol}</b>  <b>{_safe(direction, limit=12)}</b>",
        f"🕒 {_safe(_timestamp(item), limit=48)}",
        f"<b>{horizon}  ·  {tier_label} {tier}</b>",
        f"<i>{_safe(label, 'فرصت آزمایشی', 100)}</i>",
        f"📍 <b>ENTRY</b>  <code>{_price(entry_value, symbol_raw)}</code>",
    ]
    for index, value in enumerate(targets):
        lines.append(f"{('🟩', '🟢', '💚')[index]} <b>TP{index + 1}</b>  <code>{_price(value, symbol_raw)}</code>")
    lines.extend([
        f"🔴 <b>STOP LOSS</b>  <code>{_price(stop_value, symbol_raw)}</code>",
        "<i>RESEARCH_ONLY · آزمایشی · بدون اجرای خودکار</i>",
        "━━━━━━━━━━━━━━━━━━",
    ])
    return "\n".join(lines)
