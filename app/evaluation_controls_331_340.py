"""Fail-closed evaluation controls for stages 331-340. No broker execution."""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from math import isfinite
from typing import Iterable


@dataclass(frozen=True)
class CostModel:
    spread_pips: float
    slippage_pips_per_side: float
    commission_pips_round_trip: float
    swap_pips: float = 0.0
    verified: bool = False

    def validate(self):
        vals = (self.spread_pips, self.slippage_pips_per_side,
                self.commission_pips_round_trip, self.swap_pips)
        if not all(isinstance(v, (int, float)) and isfinite(v) for v in vals):
            return False, "INVALID_COST_VALUE"
        if self.spread_pips < 0 or self.slippage_pips_per_side < 0 or self.commission_pips_round_trip < 0:
            return False, "NEGATIVE_COST"
        if not self.verified:
            return False, "COSTS_UNVERIFIED"
        return True, "OK"

    @property
    def round_trip_cost_pips(self):
        ok, reason = self.validate()
        if not ok:
            raise ValueError(reason)
        return (self.spread_pips + 2 * self.slippage_pips_per_side
                + self.commission_pips_round_trip + self.swap_pips)


def net_result_pips(gross_pips: float, costs: CostModel):
    if not isinstance(gross_pips, (int, float)) or not isfinite(gross_pips):
        raise ValueError("INVALID_GROSS_RESULT")
    return round(gross_pips - costs.round_trip_cost_pips, 8)


def validate_oos_windows(train: tuple, validation: tuple, test: tuple):
    """Windows are inclusive UTC datetimes; require strict chronological separation."""
    windows = (train, validation, test)
    for window in windows:
        if not isinstance(window, tuple) or len(window) != 2:
            return False, "INVALID_WINDOW"
        start, end = window
        if not isinstance(start, datetime) or not isinstance(end, datetime):
            return False, "INVALID_DATETIME"
        if start.tzinfo is None or end.tzinfo is None:
            return False, "TIMEZONE_REQUIRED"
        if start.utcoffset() != timezone.utc.utcoffset(start) or end.utcoffset() != timezone.utc.utcoffset(end):
            return False, "UTC_REQUIRED"
        if start >= end:
            return False, "EMPTY_OR_REVERSED_WINDOW"
    if not (train[1] < validation[0] and validation[1] < test[0]):
        return False, "WINDOW_OVERLAP_OR_LEAKAGE"
    return True, "OK"


def evaluate_trade_sample(trades: Iterable[dict], costs: CostModel, minimum_trades=30):
    ok, reason = costs.validate()
    if not ok:
        return {"status": "BLOCKED", "reason": reason, "trades": 0}
    rows = list(trades)
    if len(rows) < minimum_trades:
        return {"status": "INSUFFICIENT_SAMPLE", "reason": "MINIMUM_SAMPLE_NOT_MET",
                "trades": len(rows)}
    gross = []
    for row in rows:
        value = row.get("gross_pips") if isinstance(row, dict) else None
        if not isinstance(value, (int, float)) or not isfinite(value):
            return {"status": "BLOCKED", "reason": "INVALID_TRADE_RESULT", "trades": len(rows)}
        gross.append(float(value))
    net = [net_result_pips(x, costs) for x in gross]
    wins = sum(1 for x in net if x > 0)
    return {
        "status": "EVALUATED", "trades": len(net),
        "gross_total_pips": round(sum(gross), 8),
        "net_total_pips": round(sum(net), 8),
        "win_rate_net": round(wins / len(net), 6),
        "average_net_pips": round(sum(net) / len(net), 8),
        "cost_model_verified": True,
        "execution_enabled": False,
    }


class ForwardPaperLedger:
    """Append-only in-memory paper observations; never submits or simulates broker orders."""
    def __init__(self):
        self._records = []

    def record(self, *, signal_id, symbol, side, observed_at, source_verified):
        if not source_verified:
            raise ValueError("UNVERIFIED_SOURCE")
        if not signal_id or symbol not in ("EURUSD", "GBPUSD") or side not in ("BUY", "SELL"):
            raise ValueError("INVALID_SIGNAL")
        if not isinstance(observed_at, datetime) or observed_at.tzinfo is None:
            raise ValueError("AWARE_TIMESTAMP_REQUIRED")
        if self._records and observed_at <= self._records[-1]["observed_at"]:
            raise ValueError("NON_MONOTONIC_OBSERVATION")
        record = {"signal_id": str(signal_id), "symbol": symbol, "side": side,
                  "observed_at": observed_at.astimezone(timezone.utc),
                  "mode": "PAPER_ONLY", "order_sent": False}
        self._records.append(record)
        return dict(record)

    def snapshot(self):
        return [dict(item) for item in self._records]

    @property
    def order_count(self):
        return 0
