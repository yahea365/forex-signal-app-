"""Steps 71-85: conservative research-candidate integration and lifecycle.

This module composes the existing candidate engine with steps 61-70 diagnostics.
It is deliberately research-only: it never upgrades a candidate to an executable
signal, never places orders, and fails closed when broker-cost assumptions are absent.
All candle inputs must be completed bars in chronological order.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import hashlib
import json
import math

from opportunity_analysis_step53_60 import analyze_opportunity
from advanced_market_diagnostics_step61_70 import (
    validate_ohlc_rows, rsi_divergence, liquidity_sweep, supply_demand_zones,
    structure_shift, volatility_regime, net_reward_risk,
)

PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001}
BASE_TF = {"SCALP": "M15", "SWING": "H1"}
DEFAULT_TTL_MS = {"SCALP": 15 * 60_000, "SWING": 4 * 60 * 60_000}


def _wait(reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": "WAIT", "reason": reason, "candidate": None,
            "signal_eligible": False, "execution_enabled": False, **extra}


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _required_costs(config: Any, symbol: str, observed_spread: float) -> dict[str, float] | None:
    if not isinstance(config, dict):
        return None
    profiles = config.get("cost_profiles")
    profile = profiles.get(symbol) if isinstance(profiles, dict) else None
    if not isinstance(profile, dict):
        return None
    names = ("spread_pips", "commission_pips_round_turn", "slippage_pips_round_turn")
    if any(name not in profile or not _finite(profile[name]) for name in names):
        return None
    spread = float(profile["spread_pips"])
    commission = float(profile["commission_pips_round_turn"])
    slippage = float(profile["slippage_pips_round_turn"])
    if min(spread, commission, slippage) < 0:
        return None
    # Never understate the observed quote spread with a more optimistic profile.
    return {"spread_pips": max(spread, observed_spread),
            "commission_pips_round_turn": commission,
            "slippage_pips_round_turn": slippage}


def _zone_context(zones: dict[str, Any], side: str, price: float, atr: float) -> dict[str, Any]:
    key = "demand" if side == "BUY" else "supply"
    candidates = zones.get(key, []) if isinstance(zones, dict) else []
    if not candidates:
        return {"state": "NO_CONFIRMED_ZONE", "distance_atr": None, "zone": None}
    nearest = min(candidates, key=lambda z: abs(price - float(z["center"])))
    distance = abs(price - float(nearest["center"])) / atr
    return {"state": "NEAR_ZONE" if distance <= 1.0 else "FAR_FROM_ZONE",
            "distance_atr": round(distance, 4), "zone": nearest}


def evaluate_research_candidate(payload: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run base candidate engine, then apply steps 61-70 diagnostics and cost gate.

    Required config:
      {"cost_profiles": {"EURUSD"|"GBPUSD": {"spread_pips": number,
       "commission_pips_round_turn": number, "slippage_pips_round_turn": number}}}
    Missing cost inputs always return WAIT. Technical score remains non-probabilistic.
    """
    base = analyze_opportunity(payload)
    if base.get("status") != "CANDIDATE" or not isinstance(base.get("candidate"), dict):
        return {**base, "pipeline": "STEP71_85_RESEARCH_ONLY"}

    c = base["candidate"]
    symbol, mode, side = c.get("symbol"), c.get("mode"), c.get("side")
    if symbol not in PIP_SIZE or mode not in BASE_TF or side not in {"BUY", "SELL"}:
        return _wait("مشخصات کاندیدا معتبر نیست", pipeline="STEP71_85_RESEARCH_ONLY")
    bars_map = payload.get("bars")
    raw_rows = bars_map.get(BASE_TF[mode]) if isinstance(bars_map, dict) else None
    try:
        rows = validate_ohlc_rows(raw_rows, min_rows=80)
        atr = float(c["risk_plan"]["entry_reference"]) - float(c["risk_plan"]["stop_loss_reference"])
        atr = abs(atr) / 1.5
        if not _finite(atr) or atr <= 0:
            raise ValueError("invalid ATR reference")
        quote = payload["quote"]
        bid, ask = float(quote["bid"]), float(quote["ask"])
        now_ms = int(payload["now_ms"])
        quote_ts = int(quote["ts"])
        if ask < bid or quote_ts > now_ms or now_ms - quote_ts > 30_000:
            raise ValueError("invalid quote")
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return _wait("داده لازم برای تشخیص‌های تکمیلی معتبر نیست", detail=type(exc).__name__,
                     pipeline="STEP71_85_RESEARCH_ONLY")

    try:
        divergence = rsi_divergence(rows)
        sweep = liquidity_sweep(rows)
        zones = supply_demand_zones(rows)
        shift = structure_shift(rows, "BULLISH" if side == "BUY" else "BEARISH")
        volatility = volatility_regime(rows)
    except (ValueError, KeyError, TypeError) as exc:
        return _wait("تشخیص‌های تکمیلی قابل محاسبه نیستند", detail=type(exc).__name__,
                     pipeline="STEP71_85_RESEARCH_ONLY")

    opposite_divergence = (side == "BUY" and divergence["state"] == "BEARISH_REGULAR") or (
        side == "SELL" and divergence["state"] == "BULLISH_REGULAR")
    if divergence["state"] == "CONFLICTING" or opposite_divergence:
        return _wait("واگرایی تأییدشده با جهت کاندیدا تعارض دارد", diagnostics={
            "divergence": divergence, "sweep": sweep, "structure_shift": shift,
            "volatility": volatility}, pipeline="STEP71_85_RESEARCH_ONLY")

    opposing_sweep = (side == "BUY" and sweep["state"] == "BUY_SIDE_SWEEP") or (
        side == "SELL" and sweep["state"] == "SELL_SIDE_SWEEP")
    if opposing_sweep:
        return _wait("جاروب نقدینگی اخیر با جهت کاندیدا تعارض دارد", diagnostics={
            "divergence": divergence, "sweep": sweep, "structure_shift": shift,
            "volatility": volatility}, pipeline="STEP71_85_RESEARCH_ONLY")

    opposing_shift = (side == "BUY" and shift["state"] == "BEARISH_CHOCH") or (
        side == "SELL" and shift["state"] == "BULLISH_CHOCH")
    if opposing_shift or shift["state"] == "AMBIGUOUS":
        return _wait("تغییر ساختار بازار علیه جهت کاندیدا است", diagnostics={
            "divergence": divergence, "sweep": sweep, "structure_shift": shift,
            "volatility": volatility}, pipeline="STEP71_85_RESEARCH_ONLY")

    allowed_volatility = (config or {}).get("allowed_volatility", ["NORMAL"])
    if not isinstance(allowed_volatility, list) or volatility["state"] not in allowed_volatility:
        return _wait("رژیم نوسان در فهرست مجاز تنظیمات نیست", diagnostics={
            "divergence": divergence, "sweep": sweep, "structure_shift": shift,
            "volatility": volatility}, pipeline="STEP71_85_RESEARCH_ONLY")

    entry = ask if side == "BUY" else bid
    zone = _zone_context(zones, side, entry, atr)
    observed_spread = (ask - bid) / PIP_SIZE[symbol]
    costs = _required_costs(config, symbol, observed_spread)
    if costs is None:
        return _wait("پروفایل واقعی هزینه بروکر کامل نیست؛ RR خالص قابل تأیید نیست", diagnostics={
            "divergence": divergence, "sweep": sweep, "structure_shift": shift,
            "volatility": volatility, "zone": zone}, pipeline="STEP71_85_RESEARCH_ONLY")

    original_entry = float(c["risk_plan"]["entry_reference"])
    original_stop = float(c["risk_plan"]["stop_loss_reference"])
    risk_distance = abs(original_entry - original_stop)
    if risk_distance <= 0:
        return _wait("فاصله حد ضرر مرجع نامعتبر است", pipeline="STEP71_85_RESEARCH_ONLY")
    # Re-anchor the reference plan to the current validated executable side of quote.
    stop = entry - risk_distance if side == "BUY" else entry + risk_distance
    target_1r = entry + risk_distance if side == "BUY" else entry - risk_distance
    target_2r = entry + 2.0 * risk_distance if side == "BUY" else entry - 2.0 * risk_distance
    target_3r = entry + 3.0 * risk_distance if side == "BUY" else entry - 3.0 * risk_distance
    try:
        rr = net_reward_risk(entry=entry, stop=stop, target=target_2r, side=side,
                             pip_size=PIP_SIZE[symbol], **costs)
    except ValueError:
        return _wait("محاسبه نسبت سود به زیان خالص نامعتبر است", pipeline="STEP71_85_RESEARCH_ONLY")
    if not rr["passes_minimum"]:
        return _wait("نسبت سود به زیان خالص پس از هزینه‌ها به حداقل ۱٫۵ نمی‌رسد",
                     net_reward_risk=rr, pipeline="STEP71_85_RESEARCH_ONLY")

    fingerprint = candidate_fingerprint(symbol=symbol, mode=mode, side=side,
                                         entry=entry, quote_ts=quote_ts)
    ttl = DEFAULT_TTL_MS[mode]
    candidate = {**c,
        "candidate_id": fingerprint,
        "created_at_ms": now_ms,
        "expires_at_ms": now_ms + ttl,
        "risk_plan": {**c["risk_plan"], "entry_reference": round(entry, 8),
                      "stop_loss_reference": round(stop, 8),
                      "take_profit_references": [round(target_1r, 8), round(target_2r, 8), round(target_3r, 8)],
                      "net_rr_to_2r_target": rr["net_reward_risk"],
                      "net_rr_costs": costs},
        "advanced_diagnostics": {"rsi_divergence": divergence, "liquidity_sweep": sweep,
            "structure_shift": shift, "volatility_regime": volatility, "supply_demand_context": zone},
        "research_status": "RESEARCH_CANDIDATE_ONLY"}
    return {"status": "RESEARCH_CANDIDATE", "candidate": candidate,
            "signal_eligible": False, "execution_enabled": False,
            "warning": "این خروجی پژوهشی است؛ نه احتمال برد است، نه سیگنال قابل معامله. سودآوری OOS تأیید نشده است.",
            "pipeline": "STEP71_85_RESEARCH_ONLY"}


def candidate_fingerprint(*, symbol: str, mode: str, side: str, entry: float, quote_ts: int) -> str:
    if symbol not in PIP_SIZE or mode not in BASE_TF or side not in {"BUY", "SELL"}:
        raise ValueError("invalid candidate identity")
    if not _finite(entry) or float(entry) <= 0 or not isinstance(quote_ts, int) or quote_ts <= 0:
        raise ValueError("invalid candidate reference")
    # Price is rounded to half a pip; timestamp is bucketed to 30 seconds for dedupe.
    quantum = PIP_SIZE[symbol] / 2
    rounded = round(round(float(entry) / quantum) * quantum, 8)
    bucket = quote_ts // 30_000
    raw = f"{symbol}|{mode}|{side}|{rounded:.8f}|{bucket}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def assess_candidate_lifecycle(candidate: dict[str, Any], *, now_ms: int,
                               bid: float, ask: float) -> dict[str, Any]:
    """Check expiry, quote validity, and reference stop invalidation; never manage orders."""
    if not isinstance(candidate, dict) or not isinstance(now_ms, int) or now_ms <= 0:
        return {"status": "INVALID", "reason": "INVALID_INPUT"}
    try:
        side = candidate["side"]
        entry = float(candidate["risk_plan"]["entry_reference"])
        stop = float(candidate["risk_plan"]["stop_loss_reference"])
        expires = int(candidate["expires_at_ms"])
        bid, ask = float(bid), float(ask)
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"status": "INVALID", "reason": "MISSING_REFERENCE_FIELDS"}
    if side not in {"BUY", "SELL"} or not all(_finite(v) for v in (entry, stop, bid, ask)) or bid <= 0 or ask < bid:
        return {"status": "INVALID", "reason": "INVALID_PRICE_OR_SIDE"}
    if now_ms >= expires:
        return {"status": "EXPIRED", "reason": "CANDIDATE_TTL_ELAPSED"}
    if side == "BUY" and bid <= stop:
        return {"status": "INVALIDATED", "reason": "BUY_STOP_REFERENCE_BREACHED"}
    if side == "SELL" and ask >= stop:
        return {"status": "INVALIDATED", "reason": "SELL_STOP_REFERENCE_BREACHED"}
    return {"status": "ACTIVE_RESEARCH_ONLY", "reason": "REFERENCES_STILL_VALID",
            "candidate_id": candidate.get("candidate_id")}


@dataclass
class CandidateDeduplicator:
    """Small in-memory duplicate suppressor; persistence is intentionally external."""
    max_items: int = 500
    _seen: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.max_items, int) or self.max_items < 1:
            raise ValueError("max_items must be positive")

    def accept(self, candidate: dict[str, Any], *, now_ms: int) -> bool:
        if not isinstance(candidate, dict) or not isinstance(now_ms, int) or now_ms <= 0:
            return False
        candidate_id = candidate.get("candidate_id")
        expiry = candidate.get("expires_at_ms")
        if not isinstance(candidate_id, str) or not candidate_id or not isinstance(expiry, int) or expiry <= now_ms:
            return False
        self._seen = {key: value for key, value in self._seen.items() if value > now_ms}
        if candidate_id in self._seen:
            return False
        self._seen[candidate_id] = expiry
        if len(self._seen) > self.max_items:
            oldest = sorted(self._seen.items(), key=lambda item: item[1])
            for key, _ in oldest[:len(self._seen) - self.max_items]:
                self._seen.pop(key, None)
        return True


def safe_candidate_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe, minimal summary; never serialize credentials or raw payloads."""
    if not isinstance(result, dict):
        return {"status": "WAIT", "reason": "INVALID_RESULT", "signal_eligible": False}
    candidate = result.get("candidate")
    if not isinstance(candidate, dict):
        return {"status": result.get("status", "WAIT"), "reason": result.get("reason"),
                "signal_eligible": False, "execution_enabled": False}
    summary = {key: candidate.get(key) for key in (
        "candidate_id", "symbol", "mode", "side", "score", "created_at_ms", "expires_at_ms",
        "risk_plan", "advanced_diagnostics", "research_status")}
    # Enforce JSON serializability before returning.
    json.dumps(summary, allow_nan=False)
    return {"status": result.get("status"), "candidate": summary,
            "signal_eligible": False, "execution_enabled": False}
