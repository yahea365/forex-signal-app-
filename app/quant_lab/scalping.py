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
    min_candles_m15: int = 200
    min_candles_h1: int = 100
    max_nan_ratio: float = 0.01
    max_gap_minutes: int = 30
    sessions_utc: tuple[tuple[str, str], ...] = (("06:00", "20:00"),)
    session_policy: str = "DST_AWARE_LONDON_NY"
    news_blackout_minutes: int = 30
    max_spread_pips: float = 1.5
    min_tp_to_spread_ratio: float = 4.0
    # Balanced volatility envelope: avoid only dead/extreme markets, not normal sessions.
    atr_percentile_min: float = 5.0
    atr_percentile_max: float = 95.0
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
    min_probability: float = 0.56
    max_probability: float = 0.44
    min_confirmations: int = 1
    timeout_minutes: int = 90
    max_concurrent: int = 3
    model_min_oos: int = 500
    model_max_brier: float = 0.18
    model_min_auc: float = 0.58
    model_min_positive_class_rate: float = 0.0  # Deprecated; class prevalence is descriptive, not a quality gate.
    # Deprecated compatibility alias; ignored for model approval.
    model_min_win_rate: Optional[float] = None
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
    current = _datetime(now)
    # Explicit custom UTC windows remain backward compatible. The default
    # policy follows actual London/New York local sessions through DST changes.
    if (str(cfg.session_policy).upper() == "FIXED_UTC"
            or cfg.sessions_utc != (("06:00", "20:00"),)):
        t = current.time()
        allowed = any(_parse_hhmm(a) <= t < _parse_hhmm(b)
                      for a, b in cfg.sessions_utc)
        return (True, "") if allowed else (False, "OUT_OF_SESSION")
    from .signal_governance import session_weight
    weight, session = session_weight(int(current.timestamp() * 1000))
    if session == "ROLLOVER":
        return False, "OUT_OF_SESSION"
    if session in ("LONDON_NY_OVERLAP", "LONDON", "NEW_YORK") and weight >= 0.8:
        return True, ""
    return False, "OUT_OF_SESSION"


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


def _event_datetime(event: dict) -> Optional[datetime]:
    """Parse economic-calendar timestamps without confusing epoch ms and seconds."""
    if event.get("event_at_ms") is not None:
        raw = event.get("event_at_ms")
        try:
            return datetime.fromtimestamp(float(raw) / 1000.0, tz=UTC)
        except (TypeError, ValueError, OverflowError, OSError):
            # Some providers misuse the field name and send ISO-8601 text.
            try:
                return _datetime(raw)
            except (TypeError, ValueError, OverflowError):
                return None
    for key in ("time_utc", "timestamp", "ts", "time"):
        raw = event.get(key)
        if raw is None:
            continue
        try:
            if isinstance(raw, (int, float)) or str(raw).strip().replace(".", "", 1).isdigit():
                value = float(raw)
                # Contemporary epoch milliseconds are 13 digits; seconds are 10.
                return datetime.fromtimestamp(value / (1000.0 if abs(value) >= 100_000_000_000 else 1.0),
                                              tz=UTC)
            return _datetime(raw)
        except (TypeError, ValueError, OverflowError, OSError):
            continue
    return None


def gate_news(cfg: ScalpConfig, now: datetime, events: list) -> tuple[bool, str]:
    now = _datetime(now)
    for event in events or []:
        if not isinstance(event, dict) or str(event.get("impact", "")).lower() != "high":
            continue
        event_time = _event_datetime(event)
        if event_time is None:
            continue
        # A pre-release blackout is intentional; after release, do not
        # continue blocking merely because the absolute delta is small.
        minutes = (event_time - now).total_seconds() / 60.0
        if 0 <= minutes < cfg.news_blackout_minutes:
            return False, "NEWS_BLACKOUT"
    return True, ""


def gate_data(cfg: ScalpConfig, m15: pd.DataFrame, h1: pd.DataFrame) -> tuple[bool, str]:
    if not isinstance(m15, pd.DataFrame) or len(m15) < cfg.min_candles_m15:
        return False, f"INSUFFICIENT_M15({len(m15) if isinstance(m15, pd.DataFrame) else 0}/{cfg.min_candles_m15})"
    if not isinstance(h1, pd.DataFrame) or len(h1) < cfg.min_candles_h1:
        return False, f"INSUFFICIENT_H1({len(h1) if isinstance(h1, pd.DataFrame) else 0}/{cfg.min_candles_h1})"
    required = {"open", "high", "low", "close"}
    for label, frame in (("M15", m15), ("H1", h1)):
        if not required.issubset(frame.columns):
            return False, f"{label}_OHLC_COLUMNS_MISSING"
        if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
            return False, f"{label}_TIMESTAMP_INDEX_INVALID"
        if not frame.index.is_monotonic_increasing:
            return False, f"{label}_DATA_NOT_SORTED"
        if frame.index.has_duplicates:
            return False, f"{label}_DUPLICATE_CANDLE_TIMESTAMPS"
        numeric = frame[list(required)].apply(pd.to_numeric, errors="coerce")
        if numeric.isna().to_numpy().mean() > cfg.max_nan_ratio:
            return False, f"{label}_NAN_RATIO_HIGH"
        # A small historical missing-data allowance must never permit a broken
        # indicator window or target calculation on the most recent bars.
        if numeric.tail(max(cfg.atr_period + 1, 20)).isna().to_numpy().any():
            return False, f"{label}_LATEST_INDICATOR_WINDOW_INCOMPLETE"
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


def gate_volatility(cfg: ScalpConfig, m15: pd.DataFrame) -> tuple[bool, str]:
    pct = atr_percentile(m15, cfg.atr_period, cfg.atr_lookback)
    if pct < cfg.atr_percentile_min:
        return False, f"VOL_TOO_LOW({pct:.0f})"
    if pct > cfg.atr_percentile_max:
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
                    atr_m15: float, spread_pips: float) -> Optional[ScalpTarget]:
    ps = pip_size(pair)
    direction = str(direction).upper()
    try:
        entry, atr_m15, spread_pips = float(entry), float(atr_m15), float(spread_pips)
    except (TypeError, ValueError, OverflowError):
        return None
    if (str(direction).upper() not in ("BUY", "SELL") or not all(math.isfinite(x) for x in
            (entry, atr_m15, spread_pips)) or entry <= 0 or atr_m15 <= 0 or spread_pips < 0
            or cfg.tp_min_pips <= 0 or cfg.sl_min_pips <= 0
            or cfg.tp_max_pips < cfg.tp_min_pips or cfg.sl_max_pips < cfg.sl_min_pips):
        return None
    tp = min(cfg.tp_max_pips, max(cfg.tp_min_pips, cfg.tp_atr_mult * atr_m15 / ps))
    sl = min(cfg.sl_max_pips, max(cfg.sl_min_pips, cfg.sl_atr_mult * atr_m15 / ps))
    # Reward/risk and spread economics are diagnostics, not candidate-deletion rules.
    # Preserve calculated structure for shadow review; execution remains disabled.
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
        try:
            bid, ask = float(ctx.bid), float(ctx.ask)
        except (TypeError, ValueError, OverflowError):
            return no_trade("INVALID_QUOTE")
        if not (math.isfinite(bid) and math.isfinite(ask) and 0 < bid <= ask):
            return no_trade("INVALID_QUOTE")
        try:
            decision_time = _datetime(ctx.now_utc)
        except (TypeError, ValueError, OverflowError):
            return no_trade("INVALID_DECISION_TIMESTAMP")
        ok, why = gate_data(cfg, ctx.m15, ctx.h1)
        if not ok: return no_trade(why)
        # Session, news, spread and volatility are visible advisories. They must
        # not erase a directionally valid candidate from the research signal ledger.
        advisory_codes: list[str] = []
        advisory_notes: list[str] = []
        session_ok, session_reason = gate_session(cfg, decision_time)
        if not session_ok:
            advisory_codes.append("SESSION_CONTEXT_REVIEW")
            advisory_notes.append(session_reason or "OUT_OF_SESSION")
        news_ok, news_reason = gate_news(cfg, decision_time, ctx.upcoming_events)
        if not news_ok:
            advisory_codes.append("HIGH_IMPACT_NEWS_CONTEXT_REVIEW")
            advisory_notes.append(news_reason or "NEWS_BLACKOUT")
        spread = (ask - bid) / pip_size(pair)
        if spread > cfg.max_spread_pips:
            advisory_codes.append("SPREAD_COST_REVIEW")
            advisory_notes.append(f"SPREAD_TOO_HIGH({spread:.2f})")
        volatility_ok, volatility_reason = gate_volatility(cfg, ctx.m15)
        if not volatility_ok:
            advisory_codes.append("VOLATILITY_CONTEXT_REVIEW")
            advisory_notes.append(volatility_reason or "VOLATILITY_OUTSIDE_REFERENCE")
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
        if up >= cfg.min_probability and up > down:
            direction, confidence = "BUY", up
        elif down >= cfg.min_probability and down > up:
            direction, confidence = "SELL", down
        else:
            return no_trade("LOW_DIRECTIONAL_PROBABILITY",
                            f"DOWN={down:.4f};FLAT={flat:.4f};UP={up:.4f}",
                            confidence=max(down, flat, up),
                            snapshot={"probabilities": distribution, "probability_is_signal": False})
        diagnostic = {"probabilities": distribution, "probability_is_signal": False}
        # H1 alignment is retained as context, not a hard veto. A validated
        # directional model plus independent M15/base/volume confirmation may
        # still produce a shadow candidate during an H1 pullback or transition.
        h1_aligned, h1_reason = gate_trend_alignment(direction, ctx.h1)
        last = ctx.m15.iloc[-1]
        e20, e50 = ema(ctx.m15["close"], 20).iloc[-1], ema(ctx.m15["close"], 50).iloc[-1]
        confirmations, notes = 0, []
        notes.append("H1_TREND_ALIGNED" if h1_aligned else "H1_TREND_OPPOSITION_REVIEW")
        if direction == "BUY" and last["close"] > e20 > e50:
            confirmations += 1; notes.append("M15_TREND_UP")
        if direction == "SELL" and last["close"] < e20 < e50:
            confirmations += 1; notes.append("M15_TREND_DOWN")
        try:
            base_score = float(ctx.scalp_score) if ctx.scalp_score is not None else None
        except (TypeError, ValueError, OverflowError):
            base_score = None
        if base_score is not None and math.isfinite(base_score):
            if (direction == "BUY" and base_score > 0) or (direction == "SELL" and base_score < 0):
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
        entry = ask if direction == "BUY" else bid
        target = compute_targets(cfg, pair, entry, direction, atr_value, spread)
        if target is None:
            return no_trade("TARGETS_INVALID", confidence=confidence, snapshot=diagnostic)
        target_ratio = target.tp_pips / target.sl_pips if target.sl_pips > 0 else None
        tp_spread_ratio = target.tp_pips / max(spread, 0.1)
        if target_ratio is not None and target_ratio < cfg.min_tp_to_sl_ratio:
            advisory_codes.append("REWARD_RISK_RATIO_REVIEW")
            advisory_notes.append("TP_TO_SL_BELOW_REFERENCE")
        if tp_spread_ratio < cfg.min_tp_to_spread_ratio:
            advisory_codes.append("TP_SPREAD_ECONOMICS_REVIEW")
            advisory_notes.append("TP_TO_SPREAD_BELOW_REFERENCE")
        snapshot = {"spread_pips": round(spread, 3),
                    "atr_m15_pips": round(atr_value / pip_size(pair), 2),
                    "atr_percentile": round(atr_percentile(ctx.m15, 14, cfg.atr_lookback), 1),
                    "probabilities": distribution, "confirmations": confirmations,
                    "h1_alignment": bool(h1_aligned), "h1_alignment_reason": h1_reason,
                    "confirmation_notes": notes,
                    "advisory_codes": list(dict.fromkeys(advisory_codes)),
                    "advisory_notes": advisory_notes,
                    "risk_budget_multiplier": 0.5 if advisory_codes else 1.0,
                    "session_context_open": session_ok,
                    "news_context_clear": news_ok,
                    "volatility_within_reference": volatility_ok,
                    "execution_enabled": False}
        return ScalpDecision(direction, pair, confidence,
                             list(dict.fromkeys(advisory_codes)),
                             notes + advisory_notes, target, snapshot)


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
        target = decision.target
        try:
            values = (float(target.entry), float(target.tp_pips), float(target.sl_pips),
                      float(target.tp_price), float(target.sl_price))
        except (TypeError, ValueError, OverflowError):
            return None
        if (str(decision.pair).upper() != str(ctx.pair).upper()
                or str(target.direction).upper() != decision.action
                or not all(math.isfinite(x) for x in values)
                or values[0] <= 0 or values[1] <= 0 or values[2] <= 0
                or (decision.action == "BUY" and not values[4] < values[0] < values[3])
                or (decision.action == "SELL" and not values[3] < values[0] < values[4])):
            return None
        if any(c.pair == decision.pair and c.direction == decision.action for c in self._open):
            return None
        if self.open_count() >= self.cfg.max_concurrent:
            return None
        t = decision.target
        candidate = ScalpCandidate(decision.decision_id, decision.pair, decision.action,
            t.entry, t.tp_pips, t.sl_pips, t.tp_price, t.sl_price, _datetime(ctx.now_utc),
            confidence=decision.confidence, reasons=list(decision.reason_codes))
        self._open.append(candidate); self._save()
        return candidate

    def update(self, candidate: ScalpCandidate, bid: float, ask: float, now: datetime) -> None:
        # Reject non-finite quotes explicitly; comparisons alone can admit
        # positive infinity (including bid=ask=inf) and poison persisted MFE/PnL.
        try:
            bid, ask = float(bid), float(ask)
        except (TypeError, ValueError, OverflowError):
            return
        if (candidate.status != "OPEN" or not math.isfinite(bid) or not math.isfinite(ask)
                or not (0 < bid <= ask)):
            return
        try:
            now = _datetime(now)
            opened_at = _datetime(candidate.opened_at)
        except (TypeError, ValueError, OverflowError):
            return
        if now < opened_at:
            return
        ps = pip_size(candidate.pair); buy = candidate.direction == "BUY"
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
        if not math.isfinite(float(price)) or float(price) <= 0:
            return
        try:
            now = _datetime(now)
            if now < _datetime(candidate.opened_at):
                return
        except (TypeError, ValueError, OverflowError):
            return
        candidate.status, candidate.close_price, candidate.closed_at = status, float(price), now
        candidate.pnl_pips = ((price - candidate.entry) if candidate.direction == "BUY"
                              else (candidate.entry - price)) / pip_size(candidate.pair)
        if candidate in self._open: self._open.remove(candidate)
        self._closed.append(candidate); self._closed = self._closed[-2000:]; self._save()

    def force_close(self, reason: str, bid: float, ask: float, now: datetime) -> None:
        try:
            bid, ask = float(bid), float(ask)
        except (TypeError, ValueError, OverflowError):
            return
        if not (math.isfinite(bid) and math.isfinite(ask) and 0 < bid <= ask):
            return
        try:
            current = _datetime(now)
        except (TypeError, ValueError, OverflowError):
            return
        for candidate in list(self._open):
            self._close(candidate, reason, bid if candidate.direction == "BUY" else ask, current)


class ScalpMetrics:
    @staticmethod
    def summary(closed: list[ScalpCandidate]) -> dict:
        if not closed: return {"n": 0, "execution_enabled": False}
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
        try:
            raw_y = np.asarray(y_true)
            p = np.asarray(p_pred, dtype=float)
            y_numeric = np.asarray(raw_y, dtype=float)
        except (TypeError, ValueError, OverflowError):
            return {"approved": False, "reason": "INVALID_LABELS_OR_PROBABILITIES"}
        if (y_numeric.ndim != 1 or p.ndim != 1 or len(y_numeric) != len(p)
                or len(y_numeric) < self.cfg.model_min_oos):
            return {"approved": False, "reason": "OOS_SAMPLE_COUNT_INVALID", "n": int(len(y_numeric))}
        # Validate original labels before integer conversion: astype(int) silently
        # truncates fractional labels (e.g. 0.9 -> 0), corrupting prevalence/Brier/AUC.
        if (not np.isfinite(y_numeric).all()
                or not np.isin(y_numeric, (0.0, 1.0)).all()
                or not np.isfinite(p).all()
                or ((p < 0) | (p > 1)).any()):
            return {"approved": False, "reason": "INVALID_LABELS_OR_PROBABILITIES"}
        y = y_numeric.astype(int)
        brier = float(np.mean((p-y)**2))
        positives, negatives = int((y == 1).sum()), int((y == 0).sum())
        # Compute ROC-AUC with the rank/Mann–Whitney definition so the
        # model gate has identical behavior when scikit-learn is not installed
        # in the lightweight Railway/CI runtime. Average ranks are assigned to ties.
        positives = int((y == 1).sum())
        negatives = int((y == 0).sum())
        if positives and negatives:
            order = np.argsort(p, kind="mergesort")
            sorted_p = p[order]
            ranks = np.empty(len(p), dtype=float)
            start = 0
            while start < len(p):
                end = start + 1
                while end < len(p) and sorted_p[end] == sorted_p[start]:
                    end += 1
                ranks[order[start:end]] = (start + 1 + end) / 2.0
                start = end
            auc = float((ranks[y == 1].sum() - positives * (positives + 1) / 2.0)
                        / (positives * negatives))
        else:
            auc = 0.5
        positive_class_rate = positives / len(y)
        # Class prevalence is reported for audit only. It is not a model-quality
        # metric and must not reject a balanced chronological OOS sample.
        reasons = []
        if brier > self.cfg.model_max_brier: reasons.append("BRIER_HIGH")
        if auc < self.cfg.model_min_auc: reasons.append("AUC_LOW")
        if positives < self.cfg.model_min_class_presence or negatives < self.cfg.model_min_class_presence:
            reasons.append("CLASS_PRESENCE_LOW")
        return {"approved": not reasons, "reasons": reasons, "n_oos": int(len(y)),
                "brier": round(brier, 4), "auc": round(auc, 4),
                "positive_class_rate": round(positive_class_rate, 4),
                "positive_class_count": positives, "negative_class_count": negatives,
                "split_policy": "PRECOMPUTED_CHRONOLOGICAL_OOS"}


class ScalpBacktest:
    """Chronological M15 shadow backtest with next-bar execution and conservative fills."""
    def __init__(self, cfg: ScalpConfig | None = None):
        self.cfg = cfg or ScalpConfig()
        self.engine = ScalpDecisionEngine(self.cfg)

    @staticmethod
    def _valid_ohlc(frame: pd.DataFrame, columns: tuple[str, ...]) -> bool:
        if not isinstance(frame, pd.DataFrame) or not set(columns).issubset(frame.columns):
            return False
        if (not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None
                or not frame.index.is_monotonic_increasing or frame.index.has_duplicates):
            return False
        values = frame[list(columns)].apply(pd.to_numeric, errors="coerce")
        if values.empty or not np.isfinite(values.to_numpy(dtype=float)).all() or (values <= 0).to_numpy().any():
            return False
        for prefix in ("",):
            opn, high, low, close = (values[name] for name in columns[:4])
            if ((high < pd.concat([opn, low, close], axis=1).max(axis=1)) |
                    (low > pd.concat([opn, high, close], axis=1).min(axis=1))).any():
                return False
        return True

    @staticmethod
    def _validate_bid_ask(frame: pd.DataFrame, index: pd.Index) -> tuple[bool, str]:
        required = ("bid_open", "bid_high", "bid_low", "bid_close",
                    "ask_open", "ask_high", "ask_low", "ask_close")
        if not isinstance(frame, pd.DataFrame) or not set(required).issubset(frame.columns):
            return False, "BID_ASK_OHLC_COLUMNS_REQUIRED"
        if not frame.index.equals(index):
            return False, "BID_ASK_INDEX_MISMATCH"
        for side in ("bid", "ask"):
            values = frame[[f"{side}_{x}" for x in ("open", "high", "low", "close")]].apply(
                pd.to_numeric, errors="coerce")
            if not np.isfinite(values.to_numpy(dtype=float)).all() or (values <= 0).to_numpy().any():
                return False, f"INVALID_{side.upper()}_OHLC"
            opn, high, low, close = (values[f"{side}_{x}"] for x in ("open", "high", "low", "close"))
            if ((high < pd.concat([opn, low, close], axis=1).max(axis=1)) |
                    (low > pd.concat([opn, high, close], axis=1).min(axis=1))).any():
                return False, f"INVALID_{side.upper()}_OHLC_RANGE"
        for field in ("open", "high", "low", "close"):
            if (frame[f"ask_{field}"].astype(float) < frame[f"bid_{field}"].astype(float)).any():
                return False, "CROSSED_BID_ASK_QUOTES"
        return True, ""

    def run(self, pair: str, m15: pd.DataFrame, h1: pd.DataFrame,
            proba_series: Optional[pd.DataFrame] = None, spread_pips: float = 0.8,
            commission_pips: Optional[float] = None,
            slippage_pips: Optional[float] = None,
            swap_pips: Optional[float] = None,
            bid_ask_bars: Optional[pd.DataFrame] = None) -> dict:
        """Run only on chronological data.

        A prediction indexed by an M15 candle timestamp is treated as available
        for that candle only after it closes. Entry is the following candle open.
        When bid_ask_bars is supplied, all fills use its executable bid/ask OHLC.
        Otherwise a fixed spread assumption is applied to mid OHLC. Commission,
        slippage and swap are round-trip pip costs supplied by the caller; net
        metrics remain unavailable unless all three are explicitly provided.
        """
        try:
            fixed_spread = float(spread_pips)
            commission_cost = 0.0 if commission_pips is None else float(commission_pips)
            slippage_cost = 0.0 if slippage_pips is None else float(slippage_pips)
            swap_cost = 0.0 if swap_pips is None else float(swap_pips)
        except (TypeError, ValueError, OverflowError):
            return {"n": 0, "reason": "INVALID_COST_INPUT", "execution_enabled": False}
        costs = (fixed_spread, commission_cost, slippage_cost, swap_cost)
        if not all(math.isfinite(value) and value >= 0 for value in costs):
            return {"n": 0, "reason": "INVALID_COST_INPUT", "execution_enabled": False}
        if not self._valid_ohlc(m15, ("open", "high", "low", "close")):
            return {"n": 0, "reason": "INVALID_OR_UNSORTED_M15_OHLC", "execution_enabled": False}
        if not self._valid_ohlc(h1, ("open", "high", "low", "close")):
            return {"n": 0, "reason": "INVALID_OR_UNSORTED_H1_OHLC", "execution_enabled": False}
        if bid_ask_bars is not None:
            valid_quotes, quote_reason = self._validate_bid_ask(bid_ask_bars, m15.index)
            if not valid_quotes:
                return {"n": 0, "reason": quote_reason, "execution_enabled": False}
        required = {"DOWN", "FLAT", "UP"}
        if not isinstance(proba_series, pd.DataFrame) or not required.issubset(proba_series.columns):
            return {"n": 0, "reason": "THREE_CLASS_PROBABILITY_FRAME_REQUIRED",
                    "execution_enabled": False}
        if (not isinstance(proba_series.index, pd.DatetimeIndex) or proba_series.index.tz is None
                or not proba_series.index.is_monotonic_increasing or proba_series.index.has_duplicates):
            return {"n": 0, "reason": "INVALID_PROBABILITY_TIMESTAMPS", "execution_enabled": False}

        costs_complete = all(value is not None for value in (commission_pips, slippage_pips, swap_pips))
        trades: list[dict[str, Any]] = []
        censored = 0
        next_free = 0
        start_i = max(self.cfg.min_candles_m15, 200)
        max_bars = max(1, int(math.ceil(self.cfg.timeout_minutes / 15.0)))
        ps = pip_size(pair)
        half_fixed = fixed_spread * ps / 2.0

        for i in range(start_i, len(m15) - 1):
            if i < next_free:
                continue
            # Probability rows are keyed to the signal candle's open timestamp;
            # never consume a row timestamped at the following entry candle.
            eligible = proba_series.loc[proba_series.index <= m15.index[i]]
            if eligible.empty:
                continue
            row = eligible.iloc[-1]
            try:
                down, flat, up = (float(row[key]) for key in ("DOWN", "FLAT", "UP"))
            except (TypeError, ValueError, KeyError, OverflowError):
                continue

            signal_bar_open = m15.index[i]
            signal_close_time = signal_bar_open + pd.Timedelta(minutes=15)
            now_value = signal_close_time.to_pydatetime()
            now = now_value.replace(tzinfo=UTC) if now_value.tzinfo is None else now_value.astimezone(UTC)
            closed_m15 = m15.iloc[:i+1]
            # H1 candles are eligible only after their full 60-minute interval ended.
            closed_h1 = h1.loc[(h1.index + pd.Timedelta(hours=1)) <= signal_close_time].tail(200)
            mid_close = float(m15["close"].iloc[i])
            if bid_ask_bars is not None:
                current_bid = float(bid_ask_bars["bid_close"].iloc[i])
                current_ask = float(bid_ask_bars["ask_close"].iloc[i])
            else:
                current_bid, current_ask = mid_close-half_fixed, mid_close+half_fixed
            current_spread_pips = (current_ask-current_bid)/ps
            ctx = ScalpContext(pair, now, closed_m15, closed_h1, current_bid, current_ask,
                               model_probability_up=up, model_probability_down=down,
                               model_probability_flat=flat)
            decision = self.engine.decide(ctx)
            if decision.action not in ("BUY", "SELL") or not decision.target:
                continue

            # No same-candle close fill: execute at the next M15 bar's open.
            entry_i = i + 1
            if bid_ask_bars is not None:
                bid_open = float(bid_ask_bars["bid_open"].iloc[entry_i])
                ask_open = float(bid_ask_bars["ask_open"].iloc[entry_i])
            else:
                mid_open = float(m15["open"].iloc[entry_i])
                bid_open, ask_open = mid_open-half_fixed, mid_open+half_fixed
            buy = decision.action == "BUY"
            entry_price = ask_open if buy else bid_open
            atr_value = float(atr(closed_m15, self.cfg.atr_period).iloc[-1])
            target = compute_targets(self.cfg, pair, entry_price, decision.action,
                                     atr_value, current_spread_pips)
            if target is None:
                continue

            # Require a full observation window; a dataset-edge open trade is
            # right-censored, never mislabeled TIMEOUT or silently counted.
            end = entry_i + max_bars
            if end > len(m15):
                censored += 1
                next_free = len(m15)
                break

            outcome, exit_price, exit_index = "TIMEOUT", None, end-1
            for j in range(entry_i, end):
                if bid_ask_bars is not None:
                    bo = float(bid_ask_bars["bid_open"].iloc[j])
                    bh = float(bid_ask_bars["bid_high"].iloc[j])
                    bl = float(bid_ask_bars["bid_low"].iloc[j])
                    ao = float(bid_ask_bars["ask_open"].iloc[j])
                    ah = float(bid_ask_bars["ask_high"].iloc[j])
                    al = float(bid_ask_bars["ask_low"].iloc[j])
                    bid_close = float(bid_ask_bars["bid_close"].iloc[j])
                    ask_close = float(bid_ask_bars["ask_close"].iloc[j])
                else:
                    opn = float(m15["open"].iloc[j])
                    hi, lo = float(m15["high"].iloc[j]), float(m15["low"].iloc[j])
                    cl = float(m15["close"].iloc[j])
                    bo, bh, bl = opn-half_fixed, hi-half_fixed, lo-half_fixed
                    ao, ah, al = opn+half_fixed, hi+half_fixed, lo+half_fixed
                    bid_close, ask_close = cl-half_fixed, cl+half_fixed
                hit_sl = bl <= target.sl_price if buy else ah >= target.sl_price
                hit_tp = bh >= target.tp_price if buy else al <= target.tp_price
                stop_fill = min(target.sl_price, bo) if buy else max(target.sl_price, ao)
                if hit_sl:  # stop priority on ambiguous same-bar TP/SL collisions
                    outcome, exit_price = "SL", stop_fill
                elif hit_tp:
                    outcome, exit_price = "TP", target.tp_price
                else:
                    continue
                exit_index = j
                break
            if outcome == "TIMEOUT":
                exit_price = bid_close if buy else ask_close
            gross_pnl = ((exit_price-entry_price) if buy else (entry_price-exit_price))/ps
            total_cost = commission_cost + slippage_cost + swap_cost
            net_pnl = gross_pnl-total_cost if costs_complete else None
            exit_spread_pips = ((ask_close-bid_close)/ps)
            entry_spread_pips = ((ask_open-bid_open)/ps)
            trades.append({
                "symbol": pair, "direction": decision.action,
                "decision_confidence_heuristic": round(float(decision.confidence), 4),
                "model_probabilities": {"DOWN": down, "FLAT": flat, "UP": up},
                "stop_price": round(float(target.sl_price), 8),
                "target_price": round(float(target.tp_price), 8),
                "entry_spread_pips": round(entry_spread_pips, 3),
                "exit_bar_spread_pips": round(exit_spread_pips, 3),
                "outcome": outcome, "entry_price": round(entry_price, 8),
                "exit_price": round(float(exit_price), 8),
                "gross_pnl_pips": round(gross_pnl, 3),
                "commission_pips": round(commission_cost, 3) if commission_pips is not None else None,
                "slippage_pips": round(slippage_cost, 3) if slippage_pips is not None else None,
                "swap_pips": round(swap_cost, 3) if swap_pips is not None else None,
                "cost_pips": round(total_cost, 3) if costs_complete else None,
                "pnl_pips": round(net_pnl, 3) if net_pnl is not None else None,
                "signal_bar_index": i, "entry_index": entry_i, "exit_index": exit_index,
                "signal_close_time": signal_close_time.isoformat(),
                "entry_time": m15.index[entry_i].isoformat(),
                "exit_time": m15.index[exit_index].isoformat(),
                "fill_model": "HISTORICAL_BID_ASK_OHLC" if bid_ask_bars is not None else "FIXED_SPREAD_ASSUMPTION",
            })
            next_free = exit_index + 1

        if not trades:
            return {"n": 0, "censored_candidates": censored,
                    "reason": "NO_QUALIFIED_TRADES" if not censored else "RIGHT_CENSORED_AT_DATASET_END",
                    "execution_enabled": False,
                    "cost_model": "historical_bid_ask_or_fixed_spread_plus_commission_slippage_swap"}
        frame = pd.DataFrame(trades)
        net_mean = round(float(frame.pnl_pips.mean()), 3) if costs_complete else None
        net_sum = round(float(frame.pnl_pips.sum()), 2) if costs_complete else None
        return {
            "n": len(frame), "censored_candidates": censored, "trade_ledger": trades,
            "tp_rate": round(float((frame.outcome == "TP").mean()), 4),
            "sl_rate": round(float((frame.outcome == "SL").mean()), 4),
            "timeout_rate": round(float((frame.outcome == "TIMEOUT").mean()), 4),
            "mean_gross_pnl_pips": round(float(frame.gross_pnl_pips.mean()), 3),
            "mean_pnl_pips": net_mean, "sum_pnl_pips": net_sum,
            "expectancy_pips": net_mean,
            "net_metrics_state": "AVAILABLE" if costs_complete else
                "UNAVAILABLE_MISSING_COMMISSION_SLIPPAGE_OR_SWAP",
            "cost_inputs": {"fixed_spread_pips": fixed_spread,
                            "commission_pips_round_trip": commission_pips,
                            "slippage_pips_round_trip": slippage_pips,
                            "swap_pips_round_trip": swap_pips},
            "cost_model": "HISTORICAL_BID_ASK_PLUS_COMMISSION_SLIPPAGE_SWAP" if bid_ask_bars is not None
                          else "FIXED_SPREAD_ASSUMPTION_PLUS_COMMISSION_SLIPPAGE_SWAP",
            "fill_model": "HISTORICAL_BID_ASK_OHLC" if bid_ask_bars is not None else "FIXED_SPREAD_ASSUMPTION",
            "cost_inputs_complete": costs_complete, "execution_enabled": False,
        }


def frame_from_snapshot(rows: list[dict], now_ms: int | None = None,
                        timeframe: str | None = None) -> pd.DataFrame:
    """Build a sorted frame; when timeframe is supplied, require explicitly closed bars."""
    frame_ms = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000,
                "H4": 14_400_000, "D1": 86_400_000}
    if timeframe is not None and (timeframe not in frame_ms or now_ms is None):
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    clean = []
    for row in rows or []:
        if not isinstance(row, dict): continue
        try:
            ts = int(row["ts"]); o,h,l,c = (float(row[k]) for k in ("open","high","low","close"))
            if timeframe is not None and (row.get("complete") is not True or ts + frame_ms[timeframe] > int(now_ms)):
                continue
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
        # The classical scalp path must use the same explicit closed-candle contract
        # as the primary adapter; never infer completion from an open timestamp alone.
        m15 = frame_from_snapshot(bars.get("M15") or [], now_ms=now_ms, timeframe="M15")
        h1 = frame_from_snapshot(bars.get("H1") or [], now_ms=now_ms, timeframe="H1")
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
