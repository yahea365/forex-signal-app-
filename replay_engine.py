"""Chronological, future-safe replay of ELIA QUANT technical signal engines.

Research only: never places orders and never claims PnL. Historical news/DXY must
be supplied by a timestamp-aware context_provider; absent context remains UNKNOWN.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable
import math

TF_MS = {"M5": 300_000, "M15": 900_000, "M30": 1_800_000,
         "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}
PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001}
BASE_TF = {"SCALP": "M15", "SWING": "H1"}
Engine = Any
ContextProvider = Callable[[str, str, int], dict[str, Any]]


@dataclass
class DecisionRecord:
    ts_ms: int
    symbol: str
    cycle: str
    engine: str
    status: str
    reason: str | None = None
    side: str | None = None
    score: float | None = None
    confidence: str | None = None
    entry: float | None = None
    stop_loss: float | None = None
    take_profits: list[float] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ReplayResult:
    symbol: str
    cycle: str
    decisions: list[DecisionRecord] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)


def _closed_visible(rows: list[dict], tf: str, now_ms: int) -> list[dict]:
    step = TF_MS[tf]
    visible = []
    previous_ts = None
    parsed = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        try:
            parsed.append((int(row["ts"]), row))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    for ts, row in sorted(parsed, key=lambda item: item[0]):
        try:
            if row.get("complete") is not True or ts + step > now_ms:
                continue
            values = {k: float(row[k]) for k in ("open", "high", "low", "close")}
            if not all(math.isfinite(v) and v > 0 for v in values.values()):
                continue
            if values["high"] < max(values["open"], values["low"], values["close"]):
                continue
            if values["low"] > min(values["open"], values["high"], values["close"]):
                continue
            if previous_ts is not None and ts <= previous_ts:
                continue
            visible.append({"ts": ts, **values, "complete": True})
            previous_ts = ts
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return visible


def replay_pair_cycle(
    bars_by_tf: dict[str, list[dict]], symbol: str, cycle: str, engine: Engine,
    *, engine_name: str = "engine", spread_pips: float = 1.0,
    warmup_bars: int = 60, decision_step: int = 1,
    context_provider: ContextProvider | None = None,
) -> ReplayResult:
    symbol, cycle = symbol.upper().replace("/", ""), cycle.upper()
    if symbol not in PIP:
        raise ValueError("unsupported symbol")
    if cycle not in BASE_TF:
        return ReplayResult(symbol, cycle, config={"state": "UNSUPPORTED_CYCLE",
                           "reason": "The v1/v2 technical engines support SCALP and SWING only."})
    if not math.isfinite(spread_pips) or spread_pips < 0:
        raise ValueError("spread_pips must be finite and non-negative")
    if warmup_bars < 50 or decision_step < 1:
        raise ValueError("warmup_bars must be >= 50 and decision_step >= 1")

    base_tf = BASE_TF[cycle]
    base = _closed_visible(bars_by_tf.get(base_tf, []), base_tf, 2**63 - 1)
    result = ReplayResult(symbol, cycle, config={
        "base_tf": base_tf, "spread_pips": spread_pips,
        "warmup_bars": warmup_bars, "decision_step": decision_step,
        "context": "timestamped provider" if context_provider else "UNKNOWN (not fabricated)",
        "execution_enabled": False,
    })
    if len(base) < warmup_bars + 1:
        result.config["state"] = "INSUFFICIENT_BARS"
        result.config["have"] = len(base)
        return result

    for idx in range(warmup_bars - 1, len(base), decision_step):
        now_ms = int(base[idx]["ts"]) + TF_MS[base_tf]
        snapshot_bars = {
            tf: _closed_visible(rows, tf, now_ms)
            for tf, rows in bars_by_tf.items() if tf in TF_MS
        }
        if len(snapshot_bars.get(base_tf, [])) < warmup_bars:
            continue
        last_close = float(snapshot_bars[base_tf][-1]["close"])
        half_spread = spread_pips * PIP[symbol] / 2.0
        try:
            context = context_provider(symbol, cycle, now_ms) if context_provider else {}
        except Exception:
            context = {}
        if not isinstance(context, dict):
            context = {}
        payload = {
            "symbol": symbol, "mode": cycle, "now_ms": now_ms,
            "quote": {"bid": last_close - half_spread,
                      "ask": last_close + half_spread, "ts": now_ms - 1},
            "bars": snapshot_bars,
            "news_status": context.get("news_status", "unknown"),
            "dxy_trend": context.get("dxy_trend", "unknown"),
        }
        try:
            decision = engine.analyze(payload) or {}
        except Exception as exc:
            decision = {"status": "ERROR", "reason": f"ENGINE_EXCEPTION:{type(exc).__name__}"}
        result.decisions.append(DecisionRecord(
            ts_ms=now_ms, symbol=symbol, cycle=cycle, engine=engine_name,
            status=str(decision.get("status", "WAIT")),
            reason=decision.get("reason"),
            side=decision.get("side"), score=decision.get("score"),
            confidence=decision.get("confidence"), entry=decision.get("entry"),
            stop_loss=decision.get("stop_loss"),
            take_profits=list(decision.get("take_profits") or []),
            warnings=list(decision.get("warnings") or []),
        ))
    result.config["state"] = "OK"
    return result


def summarize_replay(result: ReplayResult) -> dict[str, Any]:
    total = len(result.decisions)
    signals = [d for d in result.decisions if d.status == "SIGNAL"]
    waits: dict[str, int] = {}
    for d in result.decisions:
        if d.status != "SIGNAL":
            key = d.reason or d.status
            waits[key] = waits.get(key, 0) + 1
    return {
        "state": result.config.get("state", "OK"),
        "symbol": result.symbol, "cycle": result.cycle,
        "total_decisions": total, "signals": len(signals),
        "signal_rate_pct": round(100 * len(signals) / total, 2) if total else None,
        "by_side": {side: sum(d.side == side for d in signals) for side in ("BUY", "SELL")},
        "top_wait_reasons": sorted(waits.items(), key=lambda item: (-item[1], item[0]))[:10],
        "execution_enabled": False,
        "pnl_claim": False,
    }


def export_replay(result: ReplayResult) -> dict[str, Any]:
    return {"summary": summarize_replay(result), "config": result.config,
            "decisions": [asdict(item) for item in result.decisions],
            "execution_enabled": False}
