"""ELIA QUANT 1.3.7 additive scalping research engine.

The module is self-contained apart from numpy/pandas. It is advisory only:
it never places broker orders and never vetoes the established signal engines.
All prices are evaluated on executable bid/ask sides and all state is persisted
atomically under ELIA_QUANT_SCALP_STATE (default /data/elia_quant_scalp.json).
"""
from __future__ import annotations

import json
import math
import os
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

UTC = timezone.utc
PIP = 0.0001
PIP_JPY = 0.01


def pip_size(pair: str) -> float:
    return PIP_JPY if str(pair).upper().endswith("JPY") else PIP


@dataclass(frozen=True)
class ScalpConfig:
    enabled_pairs: tuple[str, ...] = ("EURUSD", "GBPUSD", "USDJPY")
    timeframes: tuple[str, ...] = ("M15", "H1")
    log_every_tick: bool = False
    min_candles_m15: int = 160
    min_candles_h1: int = 90
    max_nan_ratio: float = 0.01
    max_gap_minutes: int = 30
    sessions_utc: tuple[tuple[str, str], ...] = (("06:00", "21:00"),)
    news_blackout_minutes: int = 30
    max_spread_pips: float = 1.8
    min_tp_to_spread_ratio: float = 4.0
    # Balanced volatility envelope: avoid only dead/extreme markets, not normal sessions.
    atr_percentile_min: float = 3.0
    atr_percentile_max: float = 97.0
    atr_period: int = 14
    atr_lookback: int = 200
    tp_min_pips: float = 5.0
    tp_max_pips: float = 12.0
    sl_min_pips: float = 4.5
    sl_max_pips: float = 8.0
    tp_atr_mult: float = 1.2
    sl_atr_mult: float = 1.0
    min_tp_to_sl_ratio: float = 1.0
    breakeven_at_mfe_pips: float = 3.0
    trail_at_mfe_pips: float = 6.0
    trail_gap_pips: float = 2.0
    min_probability: float = 0.53
    max_probability: float = 0.47
    min_confirmations: int = 1
    timeout_minutes: int = 90
    max_concurrent: int = 3
    model_min_oos: int = 500
    model_max_brier: float = 0.18
    model_min_auc: float = 0.58
    model_min_win_rate: float = 0.55
    model_min_class_presence: int = 100


@dataclass
class ScalpContext:
    pair: str
    now_utc: datetime
    m15: pd.DataFrame
    h1: pd.DataFrame
    bid: float
    ask: float
    upcoming_events: list[dict] = field(default_factory=list)
    model_probability_up: Optional[float] = None
    scalp_score: Optional[float] = None
    model_probability_down: Optional[float] = None
    model_probability_flat: Optional[float] = None

    @property
    def spread_pips(self) -> float:
        return (float(self.ask) - float(self.bid)) / pip_size(self.pair)


@dataclass
class ScalpTarget:
    tp_pips: float
    sl_pips: float
    entry: float
    direction: str
    tp_price: float
    sl_price: float


@dataclass
class ScalpDecision:
    action: str
    pair: str
    confidence: float
    reason_codes: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    target: Optional[ScalpTarget] = None
    ctx_snapshot: dict = field(default_factory=dict)
    decision_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def to_dict(self) -> dict:
        return {
            "action": self.action, "pair": self.pair, "confidence": self.confidence,
            "reason_codes": list(self.reason_codes), "reasons": list(self.reasons),
            "target": asdict(self.target) if self.target else None,
            "ctx_snapshot": dict(self.ctx_snapshot), "decision_id": self.decision_id,
            "execution_enabled": False,
        }


@dataclass
class ScalpCandidate:
    id: str
    pair: str
    direction: str
    entry: float
    tp_pips: float
    sl_pips: float
    tp_price: float
    sl_price: float
    opened_at: datetime
    status: str = "OPEN"
    closed_at: Optional[datetime] = None
    close_price: Optional[float] = None
    pnl_pips: Optional[float] = None
    mfe_pips: float = 0.0
    mae_pips: float = 0.0
    breakeven_armed: bool = False
    trailing_active: bool = False
    confidence: float = 0.0
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        row = asdict(self)
        row["opened_at"] = self.opened_at.isoformat()
        row["closed_at"] = self.closed_at.isoformat() if self.closed_at else None
        return row

    @classmethod
    def from_dict(cls, row: dict) -> "ScalpCandidate":
        data = dict(row)
        data["opened_at"] = _datetime(data["opened_at"])
        data["closed_at"] = _datetime(data["closed_at"]) if data.get("closed_at") else None
        return cls(**data)


def _datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    prev = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(),
                    (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(period, min_periods=period).mean()


def atr_percentile(df: pd.DataFrame, period: int = 14, lookback: int = 200) -> float:
    values = atr(df, period).dropna().iloc[-lookback:]
    if len(values) < 20:
        return 50.0
    return float((values <= values.iloc[-1]).mean() * 100.0)


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ema20"] = ema(out["close"], 20)
    out["ema50"] = ema(out["close"], 50)
    out["atr"] = atr(out, 14)
    return out


def _parse_hhmm(value: str) -> dtime:
    h, m = value.split(":")
    return dtime(int(h), int(m))


def gate_session(cfg: ScalpConfig, now: datetime) -> tuple[bool, str]:
    t = _datetime(now).time()
    return (True, "") if any(_parse_hhmm(a) <= t < _parse_hhmm(b)
                             for a, b in cfg.sessions_utc) else (False, "OUT_OF_SESSION")


PAIR_CURRENCIES = {
    "EURUSD": {"EUR", "USD"},
    "GBPUSD": {"GBP", "USD"},
    "USDJPY": {"USD", "JPY"},
}
COUNTRY_CURRENCY = {
    "UNITED STATES": "USD", "US": "USD", "USA": "USD",
    "EURO AREA": "EUR", "EUROZONE": "EUR", "EU": "EUR",
    "UNITED KINGDOM": "GBP", "UK": "GBP", "JAPAN": "JPY", "JP": "JPY",
}


def events_for_pair(events: list, pair: str) -> list[dict]:
    currencies = PAIR_CURRENCIES.get(str(pair).upper(), set())
    selected = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        raw = str(event.get("currency") or event.get("country_currency") or event.get("country") or "").upper()
        currency = COUNTRY_CURRENCY.get(raw, raw)
        if currency in currencies:
            selected.append(event)
    return selected


def gate_news(cfg: ScalpConfig, now: datetime, events: list) -> tuple[bool, str]:
    now = _datetime(now)
    for event in events or []:
        if not isinstance(event, dict) or str(event.get("impact", "")).lower() != "high":
            continue
        raw = event.get("event_at_ms") or event.get("time_utc") or event.get("timestamp") or event.get("ts") or event.get("time")
        if raw is None:
            continue
        try:
            event_time = _datetime(raw)
            # A pre-release blackout is intentional; after release, do not
            # continue blocking merely because the absolute delta is small.
            minutes = (event_time - now).total_seconds() / 60.0
            if 0 <= minutes < cfg.news_blackout_minutes:
                return False, "NEWS_BLACKOUT"
        except (TypeError, ValueError, OverflowError):
            continue
    return True, ""


def gate_data(cfg: ScalpConfig, m15: pd.DataFrame, h1: pd.DataFrame,
              min_candles_m15: int | None = None,
              min_candles_h1: int | None = None) -> tuple[bool, str]:
    required_m15 = cfg.min_candles_m15 if min_candles_m15 is None else min_candles_m15
    required_h1 = cfg.min_candles_h1 if min_candles_h1 is None else min_candles_h1
    if not isinstance(m15, pd.DataFrame) or len(m15) < required_m15:
        return False, f"INSUFFICIENT_M15({len(m15) if isinstance(m15, pd.DataFrame) else 0}/{required_m15})"
    if not isinstance(h1, pd.DataFrame) or len(h1) < required_h1:
        return False, f"INSUFFICIENT_H1({len(h1) if isinstance(h1, pd.DataFrame) else 0}/{required_h1})"
    required = {"open", "high", "low", "close"}
    for label, frame in (("M15", m15), ("H1", h1)):
        if not required.issubset(frame.columns):
            return False, f"{label}_OHLC_COLUMNS_MISSING"
        if not frame.index.is_monotonic_increasing:
            return False, f"{label}_DATA_NOT_SORTED"
        if frame.index.has_duplicates:
            return False, f"{label}_DUPLICATE_CANDLE_TIMESTAMPS"
        numeric = frame[list(required)].apply(pd.to_numeric, errors="coerce")
        if numeric.isna().to_numpy().mean() > cfg.max_nan_ratio:
            return False, f"{label}_NAN_RATIO_HIGH"
        if (numeric <= 0).to_numpy().any():
            return False, f"{label}_NON_POSITIVE_OHLC"
        invalid = ((numeric["high"] < numeric[["open", "low", "close"]].max(axis=1)) |
                   (numeric["low"] > numeric[["open", "high", "close"]].min(axis=1)))
        if invalid.any():
            return False, f"{label}_INVALID_OHLC_RANGE"
        gaps = frame.index.to_series().diff().dropna()
        # Ignore weekend/market closures; intraday gaps use timeframe-aware limits.
        intraday_gaps = gaps[gaps <= timedelta(hours=12)]
        gap_limit = cfg.max_gap_minutes if label == "M15" else max(120, cfg.max_gap_minutes * 4)
        if len(intraday_gaps) and intraday_gaps.max() > timedelta(minutes=gap_limit):
            return False, f"{label}_DATA_GAP>{gap_limit}min"
    return True, ""


def gate_volatility(cfg: ScalpConfig, m15: pd.DataFrame,
                    percentile_min: float | None = None,
                    percentile_max: float | None = None) -> tuple[bool, str]:
    pct = atr_percentile(m15, cfg.atr_period, cfg.atr_lookback)
    lower = cfg.atr_percentile_min if percentile_min is None else percentile_min
    upper = cfg.atr_percentile_max if percentile_max is None else percentile_max
    if pct < lower:
        return False, f"VOL_TOO_LOW({pct:.0f})"
    if pct > upper:
        return False, f"VOL_TOO_HIGH({pct:.0f})"
    return True, ""


def gate_trend_alignment(direction: str, h1: pd.DataFrame) -> tuple[bool, str]:
    if len(h1) < 51:
        return False, "H1_NOT_READY"
    fast, slow = ema(h1["close"], 20).iloc[-1], ema(h1["close"], 50).iloc[-1]
    if (direction == "BUY" and fast <= slow) or (direction == "SELL" and fast >= slow):
        return False, "TREND_MISALIGNED"
    return True, ""


def compute_targets(cfg: ScalpConfig, pair: str, entry: float, direction: str,
                    atr_m15: float, spread_pips: float,
                    min_tp_to_spread_ratio: float | None = None) -> Optional[ScalpTarget]:
    direction = str(direction).upper()
    if direction not in ("BUY", "SELL") or not math.isfinite(entry) or entry <= 0:
        return None
    if not math.isfinite(atr_m15) or atr_m15 <= 0 or not math.isfinite(spread_pips) or spread_pips < 0:
        return None
    ps = pip_size(pair)
    tp = min(cfg.tp_max_pips, max(cfg.tp_min_pips, cfg.tp_atr_mult * atr_m15 / ps))
    sl = min(cfg.sl_max_pips, max(cfg.sl_min_pips, cfg.sl_atr_mult * atr_m15 / ps))
    spread_ratio_floor = (cfg.min_tp_to_spread_ratio if min_tp_to_spread_ratio is None
                          else min_tp_to_spread_ratio)
    if tp / sl < cfg.min_tp_to_sl_ratio or tp / max(spread_pips, 0.1) < spread_ratio_floor:
        return None
    sign = 1 if direction == "BUY" else -1
    return ScalpTarget(tp, sl, entry, direction, entry + sign * tp * ps, entry - sign * sl * ps)


class ScalpDecisionEngine:
    def __init__(self, cfg: ScalpConfig | None = None):
        self.cfg = cfg or ScalpConfig()

    def decide(self, ctx: ScalpContext) -> ScalpDecision:
        cfg = self.cfg
        def no_trade(code: str, detail: str = "", confidence: float = 0.0,
                     snapshot: Optional[dict] = None) -> ScalpDecision:
            # Keep diagnostic model confidence visible on a rejected candidate;
            # zero confidence is reserved for cases where no valid probability exists.
            return ScalpDecision("NO_TRADE", ctx.pair, float(confidence),
                                 [code], [detail] if detail else [],
                                 ctx_snapshot=dict(snapshot or {}))
        pair = ctx.pair.upper()
        if pair not in cfg.enabled_pairs:
            return no_trade("PAIR_DISABLED")
        if not (math.isfinite(ctx.bid) and math.isfinite(ctx.ask) and 0 < ctx.bid <= ctx.ask):
            return no_trade("INVALID_QUOTE")
        is_eu_gu = pair in {"EURUSD", "GBPUSD"}
        ok, why = gate_data(
            cfg, ctx.m15, ctx.h1,
            min_candles_m15=140 if is_eu_gu else cfg.min_candles_m15,
            min_candles_h1=80 if is_eu_gu else cfg.min_candles_h1,
        )
        if not ok: return no_trade(why)
        ok, why = gate_session(cfg, ctx.now_utc)
        if not ok: return no_trade(why)
        ok, why = gate_news(cfg, ctx.now_utc, ctx.upcoming_events)
        if not ok: return no_trade(why)
        spread = ctx.spread_pips
        pair_spread_limit = (2.0 if pair == "EURUSD" else 2.2 if pair == "GBPUSD"
                             else cfg.max_spread_pips)
        ok, why = (False, f"SPREAD_TOO_HIGH({spread:.2f})") if spread > pair_spread_limit else (True, "")
        if not ok: return no_trade(why)
        ok, why = gate_volatility(
            cfg, ctx.m15,
            percentile_min=min(2.0, cfg.atr_percentile_min) if is_eu_gu else cfg.atr_percentile_min,
            percentile_max=max(98.0, cfg.atr_percentile_max) if is_eu_gu else cfg.atr_percentile_max,
        )
        if not ok: return no_trade(why)
        raw_probs = (ctx.model_probability_down, ctx.model_probability_flat, ctx.model_probability_up)
        if any(value is None for value in raw_probs):
            return no_trade("NO_VALIDATED_THREE_CLASS_PROBABILITY")
        try:
            down, flat, up = (float(value) for value in raw_probs)
        except (TypeError, ValueError, OverflowError):
            return no_trade("INVALID_MODEL_PROBABILITIES")
        total = down + flat + up
        if (not all(math.isfinite(value) and 0.0 <= value <= 1.0 for value in (down, flat, up))
                or total <= 0 or abs(total - 1.0) > 0.03):
            return no_trade("INVALID_MODEL_PROBABILITIES")
        down, flat, up = down / total, flat / total, up / total
        distribution = {"DOWN": round(down, 5), "FLAT": round(flat, 5), "UP": round(up, 5)}
        if flat >= max(down, up):
            return no_trade("FLAT_CLASS_DOMINANT", f"DOWN={down:.4f};FLAT={flat:.4f};UP={up:.4f}",
                            confidence=flat, snapshot={"probabilities": distribution,
                                                       "probability_is_signal": False})
        pair_min_probability = (0.51 if pair == "EURUSD" else 0.50 if pair == "GBPUSD"
                                else cfg.min_probability)
        if up >= pair_min_probability and up > down:
            direction, confidence = "BUY", up
        elif down >= pair_min_probability and down > up:
            direction, confidence = "SELL", down
        else:
            return no_trade("LOW_DIRECTIONAL_PROBABILITY",
                            f"DOWN={down:.4f};FLAT={flat:.4f};UP={up:.4f}",
                            confidence=max(down, flat, up),
                            snapshot={"probabilities": distribution, "probability_is_signal": False})
        diagnostic = {"probabilities": distribution, "probability_is_signal": False}
        trend_ok, trend_reason = gate_trend_alignment(direction, ctx.h1)
        if not trend_ok and not is_eu_gu:
            return no_trade(trend_reason, confidence=confidence, snapshot=diagnostic)
        last = ctx.m15.iloc[-1]
        e20, e50 = ema(ctx.m15["close"], 20).iloc[-1], ema(ctx.m15["close"], 50).iloc[-1]
        confirmations, notes = 0, []
        if not trend_ok and is_eu_gu:
            notes.append("H1_TREND_OPPOSITION_ADVISORY_ONLY")
        if direction == "BUY" and last["close"] > e20 > e50:
            confirmations += 1; notes.append("M15_TREND_UP")
        if direction == "SELL" and last["close"] < e20 < e50:
            confirmations += 1; notes.append("M15_TREND_DOWN")
        if ctx.scalp_score is not None and math.isfinite(float(ctx.scalp_score)):
            if (direction == "BUY" and ctx.scalp_score > 0) or (direction == "SELL" and ctx.scalp_score < 0):
                confirmations += 1; notes.append("BASE_ENGINE_AGREES")
        if "volume" in ctx.m15.columns:
            vol_ma = ctx.m15["volume"].tail(20).mean()
            if pd.notna(last["volume"]) and vol_ma > 0 and last["volume"] > 1.2 * vol_ma:
                confirmations += 1; notes.append("VOLUME_SPIKE")
        if confirmations < cfg.min_confirmations:
            return no_trade("NOT_ENOUGH_CONFIRMATIONS", f"confirmations={confirmations}",
                            confidence=confidence,
                            snapshot={**diagnostic, "confirmations": confirmations,
                                      "required_confirmations": cfg.min_confirmations,
                                      "confirmation_notes": notes})
        atr_value = float(atr(ctx.m15, cfg.atr_period).iloc[-1])
        entry = float(ctx.ask if direction == "BUY" else ctx.bid)
        target = compute_targets(
            cfg, pair, entry, direction, atr_value, spread,
            min_tp_to_spread_ratio=(3.5 if pair == "EURUSD" else 3.2 if pair == "GBPUSD"
                                    else cfg.min_tp_to_spread_ratio),
        )
        if target is None:
            return no_trade("TARGETS_INVALID", confidence=confidence, snapshot=diagnostic)
        snapshot = {"spread_pips": round(spread, 3),
                    "atr_m15_pips": round(atr_value / pip_size(pair), 2),
                    "atr_percentile": round(atr_percentile(ctx.m15, 14, cfg.atr_lookback), 1),
                    "probabilities": distribution, "confirmations": confirmations,
                    "confirmation_notes": notes}
        return ScalpDecision(direction, pair, confidence, [], notes, target, snapshot)


def _scalp_stop_valid(direction: str, entry: float, stop: float) -> bool:
    side = str(direction).upper()
    return ((side == "BUY" and math.isfinite(entry) and math.isfinite(stop) and 0 < stop < entry)
            or (side == "SELL" and math.isfinite(entry) and math.isfinite(stop) and 0 < entry < stop))


def _repair_scalp_candidate(candidate: ScalpCandidate) -> bool:
    """Validate initial SL; preserve already-armed break-even/profit trailing stops."""
    side = str(candidate.direction).upper()
    if side not in ("BUY", "SELL") or not (math.isfinite(candidate.entry) and candidate.entry > 0
                                            and math.isfinite(candidate.sl_price) and candidate.sl_price > 0):
        return False
    if _scalp_stop_valid(side, candidate.entry, candidate.sl_price):
        return True
    if candidate.breakeven_armed or candidate.trailing_active:
        return candidate.sl_price >= candidate.entry if side == "BUY" else candidate.sl_price <= candidate.entry
    distance = abs(candidate.sl_price - candidate.entry)
    if distance <= max(candidate.entry * 1e-10, 1e-12):
        return False
    candidate.sl_price = candidate.entry - distance if side == "BUY" else candidate.entry + distance
    candidate.sl_price = round(candidate.sl_price, 3 if candidate.pair.upper().endswith("JPY") else 5)
    return _scalp_stop_valid(side, candidate.entry, candidate.sl_price)


class ScalpTracker:
    """Persistent shadow tracker; no order routing or broker mutation."""
    def __init__(self, cfg: ScalpConfig | None = None, path: str | Path | None = None):
        self.cfg = cfg or ScalpConfig()
        self.path = Path(path or os.environ.get("ELIA_QUANT_SCALP_STATE", "/data/elia_quant_scalp.json"))
        self._open: list[ScalpCandidate] = []
        self._closed: list[ScalpCandidate] = []
        self.persistence_error: Optional[str] = None
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._open = [ScalpCandidate.from_dict(x) for x in data.get("open", [])]
            self._closed = [ScalpCandidate.from_dict(x) for x in data.get("closed", [])[-2000:]]
            changed = False
            valid_open = []
            for candidate in self._open:
                if _repair_scalp_candidate(candidate):
                    valid_open.append(candidate)
                    changed = True
                else:
                    candidate.status = "INVALID_SL_QUARANTINED"
                    candidate.reasons = list(candidate.reasons) + ["INVALID_DIRECTIONAL_STOP_LOSS"]
                    candidate.closed_at = candidate.opened_at
                    self._closed.append(candidate)
                    changed = True
            self._open = valid_open
            for candidate in self._closed:
                if candidate.status == "SL" and not _scalp_stop_valid(candidate.direction, candidate.entry, candidate.sl_price):
                    side = str(candidate.direction).upper()
                    # Never infer SELL for an unknown/corrupt side. Quarantine the
                    # historical result, but only mirror a stop for an explicit side.
                    if side in ("BUY", "SELL") and math.isfinite(candidate.entry) and candidate.entry > 0:
                        distance = abs(candidate.sl_price - candidate.entry)
                        if math.isfinite(distance) and distance > max(candidate.entry * 1e-10, 1e-12):
                            candidate.sl_price = round(
                                candidate.entry - distance if side == "BUY" else candidate.entry + distance,
                                3 if candidate.pair.upper().endswith("JPY") else 5
                            )
                    candidate.status = "INVALID_SL_QUARANTINED"
                    candidate.reasons = list(candidate.reasons) + ["INVALID_DIRECTIONAL_STOP_LOSS"]
                    changed = True
            self._closed = self._closed[-2000:]
            if changed:
                self._save()
        except FileNotFoundError:
            self._open, self._closed = [], []
        except (OSError, ValueError, TypeError, KeyError):
            self._open, self._closed = [], []
            self.persistence_error = "STATE_READ_FAILED"

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps({"open": [x.to_dict() for x in self._open],
                                       "closed": [x.to_dict() for x in self._closed[-2000:]]},
                                      ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
            self.persistence_error = None
        except OSError as exc:
            # Research state persistence failure is visible in health, not a trade action.
            self.persistence_error = "STATE_WRITE_FAILED:" + type(exc).__name__

    def open_count(self) -> int:
        return len(self._open)

    def open_candidates(self) -> list[ScalpCandidate]:
        return list(self._open)

    def closed_candidates(self) -> list[ScalpCandidate]:
        return list(self._closed)

    def open(self, decision: ScalpDecision, ctx: ScalpContext) -> Optional[ScalpCandidate]:
        if decision.action not in ("BUY", "SELL") or decision.target is None:
            return None
        if any(c.pair == decision.pair and c.direction == decision.action for c in self._open):
            return None
        if self.open_count() >= self.cfg.max_concurrent:
            return None
        t = decision.target
        if (str(t.direction).upper() != decision.action
                or not _scalp_stop_valid(decision.action, float(t.entry), float(t.sl_price))):
            return None
        candidate = ScalpCandidate(decision.decision_id, decision.pair, decision.action,
            t.entry, t.tp_pips, t.sl_pips, t.tp_price, t.sl_price, _datetime(ctx.now_utc),
            confidence=decision.confidence, reasons=list(decision.reason_codes))
        self._open.append(candidate); self._save()
        return candidate

    def update(self, candidate: ScalpCandidate, bid: float, ask: float, now: datetime) -> None:
        if candidate.status != "OPEN" or not (0 < bid <= ask): return
        if not _repair_scalp_candidate(candidate):
            candidate.status = "INVALID_SL_QUARANTINED"
            candidate.reasons = list(candidate.reasons) + ["INVALID_DIRECTIONAL_STOP_LOSS"]
            candidate.closed_at = _datetime(now)
            if candidate in self._open: self._open.remove(candidate)
            self._closed.append(candidate); self._save()
            return
        now = _datetime(now); ps = pip_size(candidate.pair); buy = candidate.direction == "BUY"
        exit_px = bid if buy else ask
        pnl = ((exit_px - candidate.entry) if buy else (candidate.entry - exit_px)) / ps
        candidate.mfe_pips = max(candidate.mfe_pips, pnl)
        candidate.mae_pips = max(candidate.mae_pips, -pnl)
        if not candidate.breakeven_armed and candidate.mfe_pips >= self.cfg.breakeven_at_mfe_pips:
            candidate.breakeven_armed = True
            candidate.sl_price = max(candidate.sl_price, candidate.entry) if buy else min(candidate.sl_price, candidate.entry)
        if candidate.mfe_pips >= self.cfg.trail_at_mfe_pips:
            candidate.trailing_active = True
            new_sl = candidate.entry + (candidate.mfe_pips - self.cfg.trail_gap_pips) * ps * (1 if buy else -1)
            candidate.sl_price = max(candidate.sl_price, new_sl) if buy else min(candidate.sl_price, new_sl)
        if buy and bid >= candidate.tp_price: self._close(candidate, "TP", bid, now)
        elif not buy and ask <= candidate.tp_price: self._close(candidate, "TP", ask, now)
        elif buy and bid <= candidate.sl_price: self._close(candidate, "BREAKEVEN" if candidate.breakeven_armed and candidate.sl_price >= candidate.entry else "SL", bid, now)
        elif not buy and ask >= candidate.sl_price: self._close(candidate, "BREAKEVEN" if candidate.breakeven_armed and candidate.sl_price <= candidate.entry else "SL", ask, now)
        elif (now - candidate.opened_at).total_seconds() >= self.cfg.timeout_minutes * 60:
            self._close(candidate, "TIMEOUT", exit_px, now)
        else: self._save()

    def _close(self, candidate: ScalpCandidate, status: str, price: float, now: datetime) -> None:
        candidate.status, candidate.close_price, candidate.closed_at = status, float(price), now
        candidate.pnl_pips = ((price - candidate.entry) if candidate.direction == "BUY"
                              else (candidate.entry - price)) / pip_size(candidate.pair)
        if candidate in self._open: self._open.remove(candidate)
        self._closed.append(candidate); self._closed = self._closed[-2000:]; self._save()

    def force_close(self, reason: str, bid: float, ask: float, now: datetime) -> None:
        for candidate in list(self._open):
            self._close(candidate, reason, bid if candidate.direction == "BUY" else ask, _datetime(now))


class ScalpMetrics:
    @staticmethod
    def summary(closed: list[ScalpCandidate]) -> dict:
        # Invalid legacy stops are quarantined and excluded from performance metrics.
        closed = [candidate for candidate in closed
                  if candidate.status != "INVALID_SL_QUARANTINED"]
        if not closed:
            return {"n": 0, "tp_rate": 0.0, "sl_rate": 0.0,
                    "breakeven_rate": 0.0, "timeout_rate": 0.0,
                    "win_rate": 0.0, "mean_mfe_pips": 0.0,
                    "mean_mae_pips": 0.0, "expectancy_pips": 0.0,
                    "execution_enabled": False}
        n = len(closed)
        wins = sum(1 for c in closed if (c.pnl_pips or 0) > 0)
        return {"n": n, "tp_rate": round(sum(c.status == "TP" for c in closed)/n, 4),
                "sl_rate": round(sum(c.status == "SL" for c in closed)/n, 4),
                "breakeven_rate": round(sum(c.status == "BREAKEVEN" for c in closed)/n, 4),
                "timeout_rate": round(sum(c.status == "TIMEOUT" for c in closed)/n, 4),
                "win_rate": round(wins/n, 4),
                "mean_mfe_pips": round(float(np.mean([c.mfe_pips for c in closed])), 2),
                "mean_mae_pips": round(float(np.mean([c.mae_pips for c in closed])), 2),
                "expectancy_pips": round(float(np.mean([c.pnl_pips or 0.0 for c in closed])), 3),
                "execution_enabled": False}

    @staticmethod
    def health(closed: list[ScalpCandidate]) -> dict:
        s = ScalpMetrics.summary(closed); warnings = []
        if s.get("n", 0) < 50: warnings.append("INSUFFICIENT_SAMPLES")
        if s.get("n", 0) and s.get("tp_rate", 0) < 0.45: warnings.append("TP_RATE_LOW")
        if s.get("n", 0) and s.get("timeout_rate", 0) > 0.10: warnings.append("TIMEOUT_RATE_HIGH")
        if s.get("n", 0) and s.get("expectancy_pips", 0) <= 0: warnings.append("EV_NON_POSITIVE")
        return {"summary": s, "warnings": warnings, "healthy": bool(s.get("n", 0) >= 50 and not warnings),
                "execution_enabled": False}


class ScalpLogger:
    """Append-only JSONL audit log for decisions and simulated lifecycle events."""
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.environ.get("ELIA_QUANT_SCALP_LOG", "/data/logs/scalp.jsonl"))
        self.last_error: Optional[str] = None

    def log(self, kind: str, payload: dict) -> None:
        record = {"ts": time.time(), "iso": datetime.now(UTC).isoformat(),
                  "kind": kind, **payload}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            self.last_error = None
        except OSError as exc:
            self.last_error = type(exc).__name__

    def log_decision(self, decision: ScalpDecision) -> None:
        self.log("decision", decision.to_dict())

    def log_candidate(self, candidate: ScalpCandidate, event: str) -> None:
        self.log(event, candidate.to_dict())


class ScalpModelGate:
    """Evaluate already out-of-sample chronological predictions; never random-split."""
    def __init__(self, cfg: ScalpConfig | None = None):
        self.cfg = cfg or ScalpConfig()

    def check(self, y_true: np.ndarray, p_pred: np.ndarray) -> dict:
        y = np.asarray(y_true).astype(int); p = np.asarray(p_pred).astype(float)
        if len(y) != len(p) or len(y) < self.cfg.model_min_oos:
            return {"approved": False, "reason": "OOS_SAMPLE_COUNT_INVALID", "n": int(len(y))}
        if not np.isfinite(p).all() or ((p < 0) | (p > 1)).any() or not set(np.unique(y)).issubset({0,1}):
            return {"approved": False, "reason": "INVALID_LABELS_OR_PROBABILITIES"}
        brier = float(np.mean((p-y)**2))
        positives, negatives = int((y == 1).sum()), int((y == 0).sum())
        try:
            from sklearn.metrics import roc_auc_score
            auc = float(roc_auc_score(y, p))
        except Exception:
            auc = 0.5
        win_rate = positives / len(y)
        reasons = []
        if brier > self.cfg.model_max_brier: reasons.append("BRIER_HIGH")
        if auc < self.cfg.model_min_auc: reasons.append("AUC_LOW")
        if win_rate < self.cfg.model_min_win_rate: reasons.append("WIN_RATE_LOW")
        if positives < self.cfg.model_min_class_presence or negatives < self.cfg.model_min_class_presence:
            reasons.append("CLASS_PRESENCE_LOW")
        return {"approved": not reasons, "reasons": reasons, "n_oos": int(len(y)),
                "brier": round(brier, 4), "auc": round(auc, 4), "win_rate": round(win_rate, 4),
                "wins": positives, "losses": negatives, "split_policy": "PRECOMPUTED_CHRONOLOGICAL_OOS"}


class ScalpBacktest:
    """Conservative M15 bar backtest; same-bar TP/SL collisions resolve to SL."""
    def __init__(self, cfg: ScalpConfig | None = None):
        self.cfg = cfg or ScalpConfig()
        self.engine = ScalpDecisionEngine(self.cfg)

    def run(self, pair: str, m15: pd.DataFrame, h1: pd.DataFrame,
            proba_series: Optional[pd.DataFrame] = None, spread_pips: float = 0.8,
            commission_pips: Optional[float] = None,
            slippage_pips: Optional[float] = None) -> dict:
        """Research backtest requiring timestamped DOWN/FLAT/UP probabilities.

        Commission and slippage are round-trip pip costs supplied by the caller.
        Scalar UP-only probabilities are intentionally rejected because they
        cannot distinguish DOWN from FLAT.
        """
        commission_cost = 0.0 if commission_pips is None else float(commission_pips)
        slippage_cost = 0.0 if slippage_pips is None else float(slippage_pips)
        costs = (commission_cost, slippage_cost, float(spread_pips))
        if not all(math.isfinite(value) and value >= 0 for value in costs):
            return {"n": 0, "reason": "INVALID_COST_INPUT", "execution_enabled": False}
        required = {"DOWN", "FLAT", "UP"}
        if not isinstance(proba_series, pd.DataFrame) or not required.issubset(proba_series.columns):
            return {"n": 0, "reason": "THREE_CLASS_PROBABILITY_FRAME_REQUIRED",
                    "execution_enabled": False}
        trades, next_free = [], 0
        for i in range(max(self.cfg.min_candles_m15, 200), len(m15)-1):
            if i < next_free:
                continue
            eligible = proba_series.loc[proba_series.index <= m15.index[i]]
            if eligible.empty:
                continue
            row = eligible.iloc[-1]
            try:
                down, flat, up = (float(row[key]) for key in ("DOWN", "FLAT", "UP"))
            except (TypeError, ValueError, KeyError, OverflowError):
                continue
            now = m15.index[i].to_pydatetime()
            now = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
            mid = float(m15["close"].iloc[i])
            half = spread_pips * pip_size(pair)/2
            h1_slice = h1.loc[h1.index <= m15.index[i]].tail(200)
            ctx = ScalpContext(pair, now, m15.iloc[:i+1], h1_slice,
                               mid-half, mid+half, model_probability_up=up,
                               model_probability_down=down, model_probability_flat=flat)
            decision = self.engine.decide(ctx)
            if decision.action not in ("BUY","SELL") or not decision.target:
                continue
            buy = decision.action == "BUY"
            target = decision.target
            outcome, exit_price, exit_index = "TIMEOUT", mid, min(len(m15)-1, i+6)
            max_bars = max(1, self.cfg.timeout_minutes // 15)
            end = min(i+1+max_bars, len(m15))
            for j in range(i+1, end):
                hi, lo = float(m15["high"].iloc[j]), float(m15["low"].iloc[j])
                bid_high, bid_low = hi-half, lo-half
                ask_high, ask_low = hi+half, lo+half
                hit_sl = bid_low <= target.sl_price if buy else ask_high >= target.sl_price
                hit_tp = bid_high >= target.tp_price if buy else ask_low <= target.tp_price
                if hit_sl and hit_tp:
                    outcome, exit_price = "SL", target.sl_price
                elif hit_sl:
                    outcome, exit_price = "SL", target.sl_price
                elif hit_tp:
                    outcome, exit_price = "TP", target.tp_price
                else:
                    continue
                exit_index = j
                break
            if outcome == "TIMEOUT" and end > i+1:
                exit_index = end-1
                exit_price = float(m15["close"].iloc[exit_index]) - (half if buy else -half)
            gross_pnl = ((exit_price-target.entry) if buy else (target.entry-exit_price))/pip_size(pair)
            total_cost = commission_cost + slippage_cost
            net_pnl = gross_pnl - total_cost
            trades.append({"outcome": outcome, "gross_pnl_pips": round(gross_pnl, 3),
                           "cost_pips": round(total_cost, 3), "pnl_pips": round(net_pnl, 3),
                           "entry_index": i, "exit_index": exit_index})
            next_free = exit_index + 1
        if not trades:
            return {"n": 0, "reason": "NO_QUALIFIED_TRADES", "execution_enabled": False,
                    "cost_model": "bid_ask_spread_plus_round_trip_commission_and_slippage"}
        frame = pd.DataFrame(trades)
        costs_complete = commission_pips is not None and slippage_pips is not None
        return {"n": len(frame), "tp_rate": round(float((frame.outcome=="TP").mean()),4),
                "sl_rate": round(float((frame.outcome=="SL").mean()),4),
                "timeout_rate": round(float((frame.outcome=="TIMEOUT").mean()),4),
                "mean_gross_pnl_pips": round(float(frame.gross_pnl_pips.mean()),3),
                "mean_pnl_pips": round(float(frame.pnl_pips.mean()),3),
                "sum_pnl_pips": round(float(frame.pnl_pips.sum()),2),
                "expectancy_pips": round(float(frame.pnl_pips.mean()),3),
                "cost_inputs": {"spread_pips": spread_pips, "commission_pips_round_trip": commission_pips,
                                "slippage_pips_round_trip": slippage_pips},
                "cost_model": "bid_ask_spread_plus_round_trip_commission_and_slippage",
                "cost_inputs_complete": costs_complete,
                "execution_enabled": False}


def frame_from_snapshot(rows: list[dict]) -> pd.DataFrame:
    clean = []
    for row in rows or []:
        if not isinstance(row, dict): continue
        try:
            ts = int(row["ts"]); o,h,l,c = (float(row[k]) for k in ("open","high","low","close"))
            if ts > 0 and all(math.isfinite(x) and x > 0 for x in (o,h,l,c)) and 0 < l <= min(o,c) <= max(o,c) <= h:
                clean.append((pd.to_datetime(ts, unit="ms", utc=True), o,h,l,c,
                              float(row.get("volume") or 0)))
        except (KeyError, TypeError, ValueError, OverflowError): continue
    if not clean: return pd.DataFrame(columns=["open","high","low","close","volume"])
    frame = pd.DataFrame(clean, columns=["time","open","high","low","close","volume"]).set_index("time")
    return frame[~frame.index.duplicated(keep="last")].sort_index()


def _probability_distribution(model_status: dict) -> Optional[dict[str, float]]:
    """Return probabilities only from individually checksum-verified READY models."""
    if not isinstance(model_status, dict):
        return None
    verified = {str(name).strip().lower().replace("-", "_") for name in
                (model_status.get("verified_models") or [])}
    outputs = model_status.get("outputs") if isinstance(model_status.get("outputs"), dict) else {}
    names = (("cnn_bilstm", "CNN-BiLSTM"), ("xgboost", "XGBoost"))
    valid = []
    for model_id, display_name in names:
        if model_id not in verified:
            continue
        row = outputs.get(display_name)
        if not isinstance(row, dict) or str(row.get("state", "")).upper() != "READY":
            continue
        item = row.get("probabilities")
        if not isinstance(item, dict):
            continue
        try:
            values = {key: float(item.get(key)) for key in ("DOWN", "FLAT", "UP")}
            total = sum(values.values())
            if (not all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in values.values())
                    or total <= 0 or abs(total - 1.0) > 0.03):
                continue
            valid.append({key: value / total for key, value in values.items()})
        except (TypeError, ValueError, OverflowError):
            continue
    if not valid:
        return None
    # Ensemble only the verified READY members; a missing sibling never contributes.
    return {key: sum(row[key] for row in valid) / len(valid)
            for key in ("DOWN", "FLAT", "UP")}


def _probability_up(model_status: dict) -> Optional[float]:
    """Compatibility accessor; callers must not use this scalar to infer SELL."""
    distribution = _probability_distribution(model_status)
    return distribution.get("UP") if distribution else None


def _scalp_release_status(action: str) -> str:
    """Expose valid gated scalp candidates as probationary advisory signals only."""
    return "PROBATIONARY_ACTIVE" if str(action).upper() in ("BUY", "SELL") else "WAIT"


def evaluate_scalp_snapshot(snapshot: dict, analysis: dict, model_statuses: dict,
                            tracker: ScalpTracker, engine: ScalpDecisionEngine,
                            logger: Optional[ScalpLogger] = None) -> dict:
    """Publish gated scalp candidates as probationary advice; never route broker orders."""
    now_ms = int(snapshot.get("now_ms") or time.time()*1000)
    now = datetime.fromtimestamp(now_ms/1000, tz=UTC)
    results = {}
    news = ((snapshot.get("news") or {}).get("events") or [])
    for pair in engine.cfg.enabled_pairs:
        bars = (snapshot.get("bars") or {}).get(pair) or {}
        m15, h1 = frame_from_snapshot(bars.get("M15") or []), frame_from_snapshot(bars.get("H1") or [])
        quote = (snapshot.get("quotes") or {}).get(pair) or {}
        try: bid, ask = float(quote["bid"]), float(quote["ask"])
        except (KeyError, TypeError, ValueError): bid = ask = 0.0
        model = ((model_statuses.get(pair) or {}).get("SCALP") or {})
        probabilities = _probability_distribution(model)
        p_up = probabilities.get("UP") if probabilities else None
        base_signals = ((analysis.get("symbols") or {}).get(pair) or {}).get("signals") or []
        score = None
        if base_signals:
            direction = str(base_signals[0].get("direction") or "").upper()
            if direction in ("BUY","SELL"): score = 1.0 if direction == "BUY" else -1.0
        pair_news = events_for_pair(news, pair)
        ctx = ScalpContext(pair, now, m15, h1, bid, ask, pair_news, p_up, score,
                            probabilities.get("DOWN") if probabilities else None,
                            probabilities.get("FLAT") if probabilities else None)
        decision = engine.decide(ctx)
        if logger:
            logger.log_decision(decision)
        if decision.action in ("BUY","SELL"):
            opened = tracker.open(decision, ctx)
            if opened and logger:
                logger.log_candidate(opened, "opened")
        if bid > 0 and ask >= bid:
            for candidate in tracker.open_candidates():
                if candidate.pair == pair:
                    before = candidate.status
                    tracker.update(candidate, bid, ask, now)
                    if logger and before != candidate.status:
                        logger.log_candidate(candidate, "closed")
        data_ready, data_reason = gate_data(engine.cfg, m15, h1)
        results[pair] = {"decision": decision.to_dict(),
                         "signal_status": _scalp_release_status(decision.action),
                         "signal_channel": "PROBATIONARY_ADVISORY",
                         "readiness": {"data": "READY" if data_ready else "WAIT",
                                       "data_reason": data_reason or None,
                                       "model": "READY" if probabilities else "WAIT",
                                       "model_reason": None if probabilities else "NO_VERIFIED_READY_MODEL"},
                         "model_probability_available": probabilities is not None,
                         "model_probabilities": probabilities,
                         "open_count": sum(c.pair == pair for c in tracker.open_candidates())}
    ready_count = sum(1 for item in results.values()
                      if item["readiness"]["data"] == "READY" and item["readiness"]["model"] == "READY")
    state = "READY" if ready_count == len(results) else "PARTIAL" if ready_count else "WAIT"
    active_count = sum(1 for item in results.values()
                       if item.get("signal_status") == "PROBATIONARY_ACTIVE")
    return {"state": state,
            "release_status": "PROBATIONARY_ACTIVE" if active_count else "WAITING_FOR_VALIDATED_SETUP",
            "signal_channel": "PROBATIONARY_ADVISORY", "active_signal_count": active_count,
            "ready_symbols": ready_count, "symbols": results,
            "metrics": ScalpMetrics.summary(tracker.closed_candidates()),
            "health": ScalpMetrics.health(tracker.closed_candidates()),
            "execution_enabled": False, "broker_orders_enabled": False,
            "persistence_error": tracker.persistence_error,
            "log_error": logger.last_error if logger else None}
