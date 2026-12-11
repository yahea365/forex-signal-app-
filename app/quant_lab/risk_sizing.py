"""Informational FX position sizing. No broker orders or execution."""
from __future__ import annotations
import math
from typing import Any

PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001}


def compute_position_size(*, equity: float, risk_pct: float, entry: float,
                          stop_loss: float, symbol: str,
                          pip_value_per_lot_account_ccy: float,
                          contract_units: int = 100_000,
                          max_leverage: float = 30.0) -> dict[str, Any]:
    """Require broker/account-specific pip value; never assume USD 10 per pip."""
    symbol = symbol.upper().replace("/", "")
    vals = (equity, risk_pct, entry, stop_loss,
            pip_value_per_lot_account_ccy, max_leverage, contract_units)
    if symbol not in PIP_SIZE or any(isinstance(v, bool) or
        not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
        return {"state": "INVALID_INPUT", "execution_enabled": False}
    if equity <= 0 or not 0 < risk_pct <= 2 or entry <= 0 or stop_loss <= 0:
        return {"state": "INVALID_INPUT", "execution_enabled": False}
    if (pip_value_per_lot_account_ccy <= 0 or max_leverage <= 0 or
            contract_units <= 0 or int(contract_units) != contract_units):
        return {"state": "INVALID_PIP_VALUE_OR_LIMIT", "execution_enabled": False}
    distance = abs(entry - stop_loss)
    if distance <= 0:
        return {"state": "ZERO_SL_DISTANCE", "execution_enabled": False}
    sl_pips = distance / PIP_SIZE[symbol]
    risk_cash = equity * risk_pct / 100.0
    lots = risk_cash / (sl_pips * pip_value_per_lot_account_ccy)
    notional = lots * contract_units * entry
    leverage = notional / equity
    capped = leverage > max_leverage
    if capped:
        lots *= max_leverage / leverage
        notional = lots * contract_units * entry
        leverage = max_leverage
    effective_risk = lots * sl_pips * pip_value_per_lot_account_ccy
    return {
        "state": "OK", "lots": round(lots, 5),
        "units": round(lots * contract_units, 2),
        "stop_distance_pips": round(sl_pips, 2),
        "risk_amount_account_ccy": round(effective_risk, 2),
        "risk_pct_actual": round(100 * effective_risk / equity, 4),
        "notional_estimate": round(notional, 2),
        "leverage_estimate": round(leverage, 3),
        "leverage_capped": capped,
        "execution_enabled": False,
        "warning": "Indicative only; confirm contract size, pip value, conversion rate and broker margin rules.",
    }
