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
import threading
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
    enabled_pairs: tuple[str, ...] = ("EURUSD", "GBPUSD")
    timeframes: tuple[str, ...] = ("M15", "H1")
    log_every_tick: bool = False
    min_candles_m15: int = 200
    min_candles_h1: int = 100
    max_nan_ratio: float = 0.01
    max_gap_minutes: int = 30
    sessions_utc: tuple[tuple[str, str], ...] = (("07:00", "11:00"), ("12:00", "16:00"))
    news_blackout_minutes: int = 30
    max_spread_pips: float = 1.2
    min_tp_to_spread_ratio: float = 5.0
    atr_percentile_min: float = 20.0
    atr_percentile_max: float = 80.0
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
    min_probability: float = 0.62
    max_probability: float = 0.38
    min_confirmations: int = 2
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
    last_quote_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        row = asdict(self)
        row["opened_at"] = self.opened_at.isoformat()
        row["closed_at"] = self.closed_at.isoformat() if self.closed_at else None
        row["last_quote_at"] = self.last_quote_at.isoformat() if self.last_quote_at else None
        return row

    @classmethod
    def from_dict(cls, row: dict) -> "ScalpCandidate":
        data = dict(row)
        data["opened_at"] = _datetime(data["opened_at"])
        data["closed_at"] = _datetime(data["closed_at"]) if data.get("closed_at") else None
        data["last_quote_at"] = _datetime(data["last_quote_at"]) if data.get("last_quote_at") else None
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


def gate_news(cfg: ScalpConfig, now: datetime, events: list) -> tuple[bool, str]:
    now = _datetime(now)
    for event in events or []:
        if not isinstance(event, dict) or str(event.get("impact", "")).lower() != "high":
            continue
        raw = event.get("time_utc") or event.get("timestamp") or event.get("ts") or event.get("time")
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


def gate_data(cfg: ScalpConfig, m15: pd.DataFrame, h1: pd.DataFrame) -> tuple[bool, str]:
    if not isinstance(m15, pd.DataFrame) or len(m15) < cfg.min_candles_m15:
        return False, f"INSUFFICIENT_M15({len(m15) if isinstance(m15, pd.DataFrame) else 0}/{cfg.min_candles_m15})"
    if not isinstance(h1, pd.DataFrame) or len(h1) < cfg.min_candles_h1:
        return False, f"INSUFFICIENT_H1({len(h1) if isinstance(h1, pd.DataFrame) else 0}/{cfg.min_candles_h1})"
    required = {"open", "high", "low", "close"}
    if not required.issubset(m15.columns) or not required.issubset(h1.columns):
        return False, "OHLC_COLUMNS_MISSING"
    if m15[list(required)].isna().to_numpy().mean() > cfg.max_nan_ratio:
        return False, "NAN_RATIO_HIGH"
    if not m15.index.is_monotonic_increasing or not h1.index.is_monotonic_increasing:
        return False, "DATA_NOT_SORTED"
    if m15.index.has_duplicates or h1.index.has_duplicates:
        return False, "DUPLICATE_CANDLE_TIMESTAMPS"
    gaps = m15.index.to_series().diff().dropna()
    # Ignore long weekend/market-closure gaps, but reject suspicious intraday holes.
    intraday_gaps = gaps[gaps <= timedelta(hours=12)]
    if len(intraday_gaps) and intraday_gaps.max() > timedelta(minutes=cfg.max_gap_minutes):
        return False, f"DATA_GAP>{cfg.max_gap_minutes}min"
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
    tp = min(cfg.tp_max_pips, max(cfg.tp_min_pips, cfg.tp_atr_mult * atr_m15 / ps))
    sl = min(cfg.sl_max_pips, max(cfg.sl_min_pips, cfg.sl_atr_mult * atr_m15 / ps))
    if tp / sl < cfg.min_tp_to_sl_ratio or tp / max(spread_pips, 0.1) < cfg.min_tp_to_spread_ratio:
        return None
    sign = 1 if direction == "BUY" else -1
    return ScalpTarget(tp, sl, entry, direction, entry + sign * tp * ps, entry - sign * sl * ps)


class ScalpDecisionEngine:
    def __init__(self, cfg: ScalpConfig | None = None):
        self.cfg = cfg or ScalpConfig()

    def decide(self, ctx: ScalpContext) -> ScalpDecision:
        cfg = self.cfg
        def no_trade(code: str, detail: str = "") -> ScalpDecision:
            return ScalpDecision("NO_TRADE", ctx.pair, 0.0, [code], [detail] if detail else [])
        pair = ctx.pair.upper()
        if pair not in cfg.enabled_pairs:
            return no_trade("PAIR_DISABLED")
        if not (math.isfinite(ctx.bid) and math.isfinite(ctx.ask) and 0 < ctx.bid <= ctx.ask):
            return no_trade("INVALID_QUOTE")
        ok, why = gate_data(cfg, ctx.m15, ctx.h1)
        if not ok: return no_trade(why)
        ok, why = gate_session(cfg, ctx.now_utc)
        if not ok: return no_trade(why)
        ok, why = gate_news(cfg, ctx.now_utc, ctx.upcoming_events)
        if not ok: return no_trade(why)
        spread = ctx.spread_pips
        ok, why = (False, f"SPREAD_TOO_HIGH({spread:.2f})") if spread > cfg.max_spread_pips else (True, "")
        if not ok: return no_trade(why)
        ok, why = gate_volatility(cfg, ctx.m15)
        if not ok: return no_trade(why)
        p_up = ctx.model_probability_up
        p_down = ctx.model_probability_down
        p_flat = ctx.model_probability_flat
        if p_up is None or not math.isfinite(float(p_up)) or not 0 <= float(p_up) <= 1:
            return no_trade("NO_VALIDATED_MODEL_PROBABILITY")
        p_up = float(p_up)
        # Three-class models must use the DOWN class directly. 1-P(UP)
        # incorrectly folds FLAT probability into the SELL vote.
        if p_down is None:
            p_down = 1.0 - p_up  # backward-compatible binary callers
        if not math.isfinite(float(p_down)) or not 0 <= float(p_down) <= 1:
            return no_trade("INVALID_MODEL_PROBABILITIES")
        p_down = float(p_down)
        p_flat = float(p_flat) if p_flat is not None and math.isfinite(float(p_flat)) else max(0.0, 1.0-p_up-p_down)
        if p_up >= cfg.min_probability and p_up > p_down:
            direction, confidence = "BUY", p_up
        elif p_down >= cfg.min_probability and p_down > p_up:
            direction, confidence = "SELL", p_down
        else:
            return no_trade("LOW_CONFIDENCE", f"UP={p_up:.3f}, DOWN={p_down:.3f}, FLAT={p_flat:.3f}")
        ok, why = gate_trend_alignment(direction, ctx.h1)
        if not ok: return no_trade(why)
        last = ctx.m15.iloc[-1]
        e20, e50 = ema(ctx.m15["close"], 20).iloc[-1], ema(ctx.m15["close"], 50).iloc[-1]
        confirmations, notes = 0, []
        if direction == "BUY" and last["close"] > e20 > e50:
            confirmations += 1; notes.append("M15_TREND_UP")
        if direction == "SELL" and last["close"] < e20 < e50:
            confirmations += 1; notes.append("M15_TREND_DOWN")
        # RSI momentum is an independent, volume-optional confirmation. It
        # must be directional and moving with price; neutral RSI adds no vote.
        close_series = ctx.m15["close"].astype(float)
        delta = close_series.diff()
        gains = delta.clip(lower=0).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
        losses = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
        rs = gains / losses.replace(0, np.nan)
        rsi_series = 100.0 - (100.0 / (1.0 + rs))
        rsi_series = rsi_series.where(losses.ne(0), 100.0)
        rsi_series = rsi_series.where(~(gains.eq(0) & losses.eq(0)), 50.0)
        rsi_now = float(rsi_series.iloc[-1]) if pd.notna(rsi_series.iloc[-1]) else None
        rsi_prev = float(rsi_series.iloc[-2]) if len(rsi_series) > 1 and pd.notna(rsi_series.iloc[-2]) else None
        if rsi_now is not None and rsi_prev is not None:
            if direction == "BUY" and rsi_now > 50.0 and rsi_now >= rsi_prev:
                confirmations += 1; notes.append("RSI_MOMENTUM_UP")
            elif direction == "SELL" and rsi_now < 50.0 and rsi_now <= rsi_prev:
                confirmations += 1; notes.append("RSI_MOMENTUM_DOWN")
        if ctx.scalp_score is not None and math.isfinite(float(ctx.scalp_score)):
            if (direction == "BUY" and ctx.scalp_score > 0) or (direction == "SELL" and ctx.scalp_score < 0):
                confirmations += 1; notes.append("BASE_ENGINE_AGREES")
        if "volume" in ctx.m15.columns:
            vol_ma = ctx.m15["volume"].tail(20).mean()
            if pd.notna(last["volume"]) and vol_ma > 0 and last["volume"] > 1.2 * vol_ma:
                confirmations += 1; notes.append("VOLUME_SPIKE")
        if confirmations < cfg.min_confirmations:
            return no_trade("NOT_ENOUGH_CONFIRMATIONS", f"confirmations={confirmations}")
        atr_value = float(atr(ctx.m15, cfg.atr_period).iloc[-1])
        entry = float(ctx.ask if direction == "BUY" else ctx.bid)
        target = compute_targets(cfg, pair, entry, direction, atr_value, spread)
        if target is None: return no_trade("TARGETS_INVALID")
        snapshot = {"spread_pips": round(spread, 3),
                    "atr_m15_pips": round(atr_value / pip_size(pair), 2),
                    "atr_percentile": round(atr_percentile(ctx.m15, 14, cfg.atr_lookback), 1),
                    "p_up": round(p_up, 4), "p_down": round(p_down, 4),
                    "p_flat": round(p_flat, 4), "rsi_m15": round(rsi_now, 2) if rsi_now is not None else None,
                    "confirmations": confirmations, "confirmation_notes": notes}
        return ScalpDecision(direction, pair, confidence, [], notes, target, snapshot)


class ScalpTracker:
    """Persistent shadow tracker; no order routing or broker mutation."""
    def __init__(self, cfg: ScalpConfig | None = None, path: str | Path | None = None):
        self.cfg = cfg or ScalpConfig()
        self.path = Path(path or os.environ.get("ELIA_QUANT_SCALP_STATE", "/data/elia_quant_scalp.json"))
        self._open: list[ScalpCandidate] = []
        self._closed: list[ScalpCandidate] = []
        self.persistence_error: Optional[str] = None
        self._lock = threading.RLock()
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
        with self._lock:
            return len(self._open)

    def open_candidates(self) -> list[ScalpCandidate]:
        with self._lock:
            return list(self._open)

    def closed_candidates(self) -> list[ScalpCandidate]:
        with self._lock:
            return list(self._closed)

    def open(self, decision: ScalpDecision, ctx: ScalpContext) -> Optional[ScalpCandidate]:
        with self._lock:
            if decision.action not in ("BUY", "SELL") or decision.target is None:
                return None
            if any(c.pair == decision.pair and c.direction == decision.action for c in self._open):
                return None
            if len(self._open) >= self.cfg.max_concurrent:
                return None
            t = decision.target
            candidate = ScalpCandidate(decision.decision_id, decision.pair, decision.action,
                t.entry, t.tp_pips, t.sl_pips, t.tp_price, t.sl_price, _datetime(ctx.now_utc),
                confidence=decision.confidence, reasons=list(decision.reason_codes))
            self._open.append(candidate); self._save()
            return candidate

    def update(self, candidate: ScalpCandidate, bid: float, ask: float, now: datetime) -> None:
        with self._lock:
            if candidate.status != "OPEN" or not (0 < bid <= ask): return
            now = _datetime(now)
            # Ignore duplicate/out-of-order quotes so repeated snapshots cannot
            # fabricate extra tracker observations or advance timeout state.
            if candidate.last_quote_at is not None and now <= candidate.last_quote_at:
                return
            candidate.last_quote_at = now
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
        candidate.status, candidate.close_price, candidate.closed_at = status, float(price), now
        candidate.pnl_pips = ((price - candidate.entry) if candidate.direction == "BUY"
                              else (candidate.entry - price)) / pip_size(candidate.pair)
        if candidate in self._open: self._open.remove(candidate)
        self._closed.append(candidate); self._closed = self._closed[-2000:]; self._save()

    def force_close(self, reason: str, bid: float, ask: float, now: datetime) -> None:
        with self._lock:
            for candidate in list(self._open):
                self._close(candidate, reason, bid if candidate.direction == "BUY" else ask, _datetime(now))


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
            proba_series: Optional[pd.Series] = None, spread_pips: float = 0.8) -> dict:
        trades, next_free = [], 0
        for i in range(max(self.cfg.min_candles_m15, 200), len(m15)-1):
            if i < next_free: continue
            now = m15.index[i].to_pydatetime()
            now = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
            p_up = None
            if proba_series is not None:
                eligible = proba_series.loc[proba_series.index <= m15.index[i]]
                if len(eligible): p_up = float(eligible.iloc[-1])
            mid = float(m15["close"].iloc[i]); half = spread_pips * pip_size(pair)/2
            h1_slice = h1.loc[h1.index <= m15.index[i]].tail(200)
            ctx = ScalpContext(pair, now, m15.iloc[:i+1], h1_slice,
                               mid-half, mid+half, model_probability_up=p_up)
            decision = self.engine.decide(ctx)
            if decision.action not in ("BUY","SELL") or not decision.target: continue
            buy = decision.action == "BUY"; target = decision.target
            outcome, exit_price, exit_index = "TIMEOUT", mid, min(len(m15)-1, i+6)
            max_bars = max(1, self.cfg.timeout_minutes // 15)
            end = min(i+1+max_bars, len(m15))
            for j in range(i+1, end):
                hi, lo = float(m15["high"].iloc[j]), float(m15["low"].iloc[j])
                # Convert midpoint OHLC into executable bid/ask extremes.
                bid_high, bid_low = hi - half, lo - half
                ask_high, ask_low = hi + half, lo + half
                hit_sl = bid_low <= target.sl_price if buy else ask_high >= target.sl_price
                hit_tp = bid_high >= target.tp_price if buy else ask_low <= target.tp_price
                if hit_sl and hit_tp: outcome, exit_price = "SL", target.sl_price if buy else target.sl_price
                elif hit_sl: outcome, exit_price = "SL", target.sl_price
                elif hit_tp: outcome, exit_price = "TP", target.tp_price
                else: continue
                exit_index = j; break
            if outcome == "TIMEOUT" and end > i+1:
                exit_index = end-1
                exit_price = float(m15["close"].iloc[exit_index]) - (half if buy else -half)
            pnl = ((exit_price-target.entry) if buy else (target.entry-exit_price))/pip_size(pair)
            trades.append({"outcome": outcome, "pnl_pips": round(pnl, 3), "entry_index": i, "exit_index": exit_index})
            next_free = exit_index + 1
        if not trades: return {"n": 0, "reason": "NO_QUALIFIED_TRADES", "execution_enabled": False}
        frame = pd.DataFrame(trades)
        return {"n": len(frame), "tp_rate": round(float((frame.outcome=="TP").mean()),4),
                "sl_rate": round(float((frame.outcome=="SL").mean()),4),
                "timeout_rate": round(float((frame.outcome=="TIMEOUT").mean()),4),
                "mean_pnl_pips": round(float(frame.pnl_pips.mean()),3),
                "sum_pnl_pips": round(float(frame.pnl_pips.sum()),2),
                "expectancy_pips": round(float(frame.pnl_pips.mean()),3),
                "cost_model": "bid_ask_spread_only; commission_and_slippage_not_included",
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
    """Return validated raw DOWN/FLAT/UP probabilities without collapsing FLAT."""
    if not isinstance(model_status, dict) or model_status.get("state") not in {"READY", "PREDICTIONS_AVAILABLE"}:
        return None
    if not model_status.get("verified_models"):
        return None
    outputs = model_status.get("outputs") if isinstance(model_status.get("outputs"), dict) else {}
    candidates = [model_status.get("probabilities")]
    for name in ("CNN-BiLSTM", "XGBoost"):
        output = outputs.get(name)
        if isinstance(output, dict):
            candidates.append(output.get("probabilities"))
    for item in candidates:
        if not isinstance(item, dict):
            continue
        try:
            down = float(item.get("DOWN", item.get("down", 0.0)))
            flat = float(item.get("FLAT", item.get("flat", 0.0)))
            up = float(item.get("UP", item.get("up", 0.0)))
            total = down + flat + up
            if (all(math.isfinite(x) and x >= 0 for x in (down, flat, up))
                    and abs(total - 1.0) <= 0.03 and total > 0):
                return {"DOWN": down / total, "FLAT": flat / total, "UP": up / total}
        except (TypeError, ValueError, OverflowError):
            continue
    return None


def _probability_up(model_status: dict) -> Optional[float]:
    """Compatibility helper retained for existing callers and tests."""
    distribution = _probability_distribution(model_status)
    return distribution["UP"] if distribution else None


def evaluate_scalp_snapshot(snapshot: dict, analysis: dict, model_statuses: dict,
                            tracker: ScalpTracker, engine: ScalpDecisionEngine,
                            logger: Optional[ScalpLogger] = None) -> dict:
    """Attach independent scalp observations and update shadow lifecycle from fresh quotes."""
    now_ms = int(snapshot.get("now_ms") or time.time()*1000)
    now = datetime.fromtimestamp(now_ms/1000, tz=UTC)
    results = {}
    news = ((snapshot.get("news") or {}).get("events") or [])
    for pair in ("EURUSD", "GBPUSD"):
        bars = (snapshot.get("bars") or {}).get(pair) or {}
        m15, h1 = frame_from_snapshot(bars.get("M15") or []), frame_from_snapshot(bars.get("H1") or [])
        quote = (snapshot.get("quotes") or {}).get(pair) or {}
        try: bid, ask = float(quote["bid"]), float(quote["ask"])
        except (KeyError, TypeError, ValueError): bid = ask = 0.0
        model = ((model_statuses.get(pair) or {}).get("SCALP") or {})
        distribution = _probability_distribution(model)
        p_up = distribution["UP"] if distribution else None
        p_down = distribution["DOWN"] if distribution else None
        p_flat = distribution["FLAT"] if distribution else None
        base_signals = ((analysis.get("symbols") or {}).get(pair) or {}).get("signals") or []
        score = None
        if base_signals:
            direction = str(base_signals[0].get("direction") or "").upper()
            if direction in ("BUY","SELL"): score = 1.0 if direction == "BUY" else -1.0
        ctx = ScalpContext(pair, now, m15, h1, bid, ask, news, p_up, score, p_down, p_flat)
        decision = engine.decide(ctx)
        if logger:
            logger.log_decision(decision)
        if decision.action in ("BUY","SELL"):
            opened = tracker.open(decision, ctx)
            if opened and logger:
                logger.log_candidate(opened, "opened")
        if bid > 0 and ask >= bid:
            quote_ts = quote.get("ts")
            try:
                quote_time = datetime.fromtimestamp(float(quote_ts) / 1000.0, tz=UTC) if quote_ts else now
            except (TypeError, ValueError, OverflowError, OSError):
                quote_time = now
            for candidate in tracker.open_candidates():
                if candidate.pair == pair:
                    before = candidate.status
                    tracker.update(candidate, bid, ask, quote_time)
                    if logger and before != candidate.status:
                        logger.log_candidate(candidate, "closed")
        results[pair] = {"decision": decision.to_dict(), "model_probability_available": p_up is not None,
                         "model_probabilities": distribution,
                         "bar_counts": {"M15": len(m15), "H1": len(h1)},
                         "quote": {"bid": bid, "ask": ask, "spread_pips": round((ask-bid)/pip_size(pair), 3) if bid > 0 and ask >= bid else None},
                         "open_count": sum(c.pair == pair for c in tracker.open_candidates())}
    return {"state": "READY", "symbols": results,
            "metrics": ScalpMetrics.summary(tracker.closed_candidates()),
            "health": ScalpMetrics.health(tracker.closed_candidates()),
            "execution_enabled": False, "broker_orders_enabled": False,
            "log_error": logger.last_error if logger else None}
