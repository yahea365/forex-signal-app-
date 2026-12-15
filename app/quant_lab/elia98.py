"""ELIA 98 isolated research runtime.

Consumes a validated read-only market snapshot, runs the existing eight-core
research adapter independently, and records SHADOW-only observations. It does
not publish to ELIA QUANT signal history or execute broker orders.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from threading import RLock
from typing import Any, Callable

SYMBOLS = ("EURUSD", "GBPUSD")
HORIZONS = ("SCALP", "SWING", "MULTI_DAY")
HORIZON_MAP = {
    "SCALP": ("30m", "SCALP"),
    "SWING": ("4h", "SWING"),
    "MULTI_DAY": ("24h", "MULTI_DAY"),
}
CORE_IDS = (
    "scalp", "swing", "multi_day", "reversal",
    "probabilistic_forecast", "predictive_ai", "dxy_context",
    "economic_news_context",
)
CORE_LABELS = {
    "scalp": "SCALP",
    "swing": "SWING",
    "multi_day": "MULTI-DAY",
    "reversal": "REVERSAL",
    "probabilistic_forecast": "STATISTICAL_FORECAST",
    "predictive_ai": "PREDICTIVE_AI",
    "dxy_context": "DXY_CONTEXT",
    "economic_news_context": "NEWS_CONTEXT",
}
_LEDGER_PATH = Path(os.environ.get("ELIA98_LEDGER_PATH", "/data/elia98_shadow_ledger.json"))
_LOCK = RLock()
_MAX_LEDGER_ROWS = 5000
_latest: dict[str, Any] = {
    "state": "WAITING_FOR_VALIDATED_MARKET_DATA",
    "execution_enabled": False,
    "signals_published_to_elia_quant": False,
    "updated_at_ms": None,
    "results": [],
}


def _safe_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _status(core: dict[str, Any]) -> str:
    value = str(core.get("status") or core.get("state") or "WAIT").upper()
    return value[:64]


def _forecast_detail(core: dict[str, Any], horizon_key: str) -> tuple[str, dict[str, Any]]:
    horizons = _safe_dict(core.get("horizons"))
    item = _safe_dict(horizons.get(horizon_key))
    if not item:
        return _status(core), {"reason": core.get("reason") or "NO_HORIZON_OUTPUT"}
    state = str(item.get("state") or core.get("status") or "WAIT").upper()
    return state[:64], item


def _build_slots(analysis: dict[str, Any], snapshot: dict[str, Any], run_id: str) -> list[dict[str, Any]]:
    symbols = _safe_dict(analysis.get("symbols"))
    now_ms = int(time.time() * 1000)
    slots: list[dict[str, Any]] = []
    for symbol in SYMBOLS:
        item = _safe_dict(symbols.get(symbol))
        eight = _safe_dict(item.get("eight_core"))
        cores = {
            str(core.get("id") or "").lower(): _safe_dict(core)
            for core in (eight.get("cores") or []) if isinstance(core, dict)
        }
        research = _safe_dict(item.get("research_forecasts"))
        for horizon in HORIZONS:
            forecast_key, _cycle = HORIZON_MAP[horizon]
            for core_id in CORE_IDS:
                core = cores.get(core_id, {})
                details: dict[str, Any] = {}
                state = "NOT_AVAILABLE"
                if core_id in {"probabilistic_forecast", "predictive_ai"}:
                    state, details = _forecast_detail(core, forecast_key)
                    if not details:
                        fallback_key = "probabilistic" if core_id == "probabilistic_forecast" else "predictive_ai"
                        fallback = _safe_dict(research.get(fallback_key))
                        state, details = _forecast_detail(fallback, forecast_key)
                elif core_id in {"dxy_context", "economic_news_context"}:
                    state = _status(core)
                    details = {k: core.get(k) for k in ("trend", "source", "reason", "calendar_status") if core.get(k) is not None}
                    details["context_only"] = True
                else:
                    # A technical engine is associated only with its matching horizon.
                    matching = {"scalp": "SCALP", "swing": "SWING", "multi_day": "MULTI_DAY", "reversal": "SWING"}[core_id]
                    if horizon == matching:
                        state = _status(core)
                        details = {"type": core.get("type"), "details": core.get("details", [])}
                    else:
                        state = "NOT_APPLICABLE"
                        details = {"reason": "ENGINE_HORIZON_NOT_APPLICABLE"}
                slots.append({
                    "slot_id": f"{symbol}:{horizon}:{core_id}",
                    "symbol": symbol,
                    "horizon": horizon,
                    "engine_id": core_id,
                    "engine": CORE_LABELS[core_id],
                    "state": state,
                    "details": details,
                    "run_id": run_id,
                    "observed_at_ms": now_ms,
                    "source": "ELIA_QUANT_READ_ONLY_VALIDATED_SNAPSHOT",
                    "mode": "SHADOW_RESEARCH_ONLY",
                    "execution_enabled": False,
                    "signal_published_to_elia_quant": False,
                })
    return slots


def _read_ledger() -> list[dict[str, Any]]:
    try:
        raw = json.loads(_LEDGER_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except (OSError, ValueError, TypeError):
        return []


def _append_ledger(slots: list[dict[str, Any]]) -> int:
    with _LOCK:
        rows = _read_ledger()
        rows.extend(slots)
        rows = rows[-_MAX_LEDGER_ROWS:]
        _LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _LEDGER_PATH.with_suffix(_LEDGER_PATH.suffix + ".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(_LEDGER_PATH)
        return len(rows)


def run_shadow_research(snapshot: dict[str, Any], runner: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
    """Run the existing adapter on EURUSD/GBPUSD only; keep results isolated."""
    global _latest
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("bars"), dict):
        raise ValueError("VALIDATED_MARKET_SNAPSHOT_REQUIRED")
    filtered = dict(snapshot)
    filtered["bars"] = {symbol: _safe_dict(snapshot["bars"].get(symbol)) for symbol in SYMBOLS}
    filtered["quotes"] = {symbol: _safe_dict(snapshot.get("quotes", {}).get(symbol)) for symbol in SYMBOLS}
    for symbol in SYMBOLS:
        frames = _safe_dict(filtered["bars"].get(symbol))
        valid_count = sum(len(rows) for rows in frames.values() if isinstance(rows, list))
        if valid_count < 20:
            raise ValueError(f"INSUFFICIENT_VALIDATED_BARS:{symbol}:{valid_count}")
    run_id = f"elia98-{int(time.time() * 1000)}"
    analysis = runner(filtered)
    if not isinstance(analysis, dict):
        raise RuntimeError("RESEARCH_ADAPTER_RETURNED_INVALID_RESULT")
    slots = _build_slots(analysis, filtered, run_id)
    ledger_count = _append_ledger(slots)
    counts: dict[str, int] = {}
    for slot in slots:
        counts[slot["state"]] = counts.get(slot["state"], 0) + 1
    result = {
        "state": "READY" if len(slots) == 48 else "PARTIAL",
        "run_id": run_id,
        "updated_at_ms": int(time.time() * 1000),
        "symbols": list(SYMBOLS),
        "horizons": list(HORIZONS),
        "engine_count": 8,
        "slot_count": len(slots),
        "slots": slots,
        "state_counts": counts,
        "ledger_rows": ledger_count,
        "source": "ELIA_QUANT_READ_ONLY_VALIDATED_SNAPSHOT",
        "mode": "SHADOW_RESEARCH_ONLY",
        "execution_enabled": False,
        "signals_published_to_elia_quant": False,
        "note": "The eight engine identifiers are the existing audited ELIA eight-core stack. NOT_APPLICABLE and NOT_AVAILABLE are explicit states, not fabricated outputs.",
    }
    with _LOCK:
        _latest = result
    return result


# Historical method register: only recovered titles are named. Unknown/conflicting
# entries remain explicitly unresolved; no inferred titles are written here.
_METHODS = []
_KNOWN_METHOD_TITLES = {
    1: "Log Returns",
    2: "Velocity",
    3: "Acceleration",
    4: "Jerk",
    5: "Integral of Motion",
    6: "Area Deviation",
    7: "Curvature",
    48: "Neural State-Space / Multiscale (title reported; historical placement conflicts)",
}
for _method_id in range(1, 71):
    if _method_id <= 7:
        _state = "RECOVERED"
    elif 8 <= _method_id <= 12:
        _state = "UNRESOLVED_TITLE"
    elif 13 <= _method_id <= 36:
        _state = "PARTIAL_RECORD"
    elif 37 <= _method_id <= 48:
        _state = "HISTORICAL_CONFLICT"
    else:
        _state = "THEORETICAL_UNVALIDATED"
    _METHODS.append({
        "method_id": f"METHOD-{_method_id:03d}",
        "title": _KNOWN_METHOD_TITLES.get(_method_id),
        "status": _state,
        "operational": False,
        "scientifically_approved": False,
    })

_ACCEPTANCE_GATES = [
    {"gate": "MATHEMATICAL", "label": "صحت ریاضی و تعریف دقیق", "state": "NOT_VERIFIED"},
    {"gate": "STATISTICAL", "label": "اعتبار آماری و توان آزمون", "state": "NOT_VERIFIED"},
    {"gate": "OOS_INFORMATION", "label": "اطلاعات خارج از نمونه و بدون نشت", "state": "NOT_VERIFIED"},
    {"gate": "TEMPORAL", "label": "اعتبارسنجی زمانی و پایداری رژیم", "state": "NOT_VERIFIED"},
    {"gate": "ECONOMIC", "label": "سودآوری خالص پس از اسپرد، کمیسیون، لغزش و سوآپ", "state": "NOT_VERIFIED"},
]


def get_method_register() -> dict[str, Any]:
    return {
        "state": "RESEARCH_LEDGER_INCOMPLETE",
        "total_methods": len(_METHODS),
        "items": [dict(item) for item in _METHODS],
        "acceptance_gates": [dict(item) for item in _ACCEPTANCE_GATES],
        "promotion_allowed": False,
        "rule": "No method is operational until all five acceptance gates are independently passed and scientific approval is recorded.",
    }


def get_latest() -> dict[str, Any]:
    with _LOCK:
        return dict(_latest)


def get_ledger(limit: int = 200) -> dict[str, Any]:
    bounded = max(1, min(int(limit), 500))
    with _LOCK:
        rows = _read_ledger()
    return {
        "state": "READY" if rows else "EMPTY",
        "total_rows": len(rows),
        "items": rows[-bounded:],
        "execution_enabled": False,
        "signals_published_to_elia_quant": False,
    }
