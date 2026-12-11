"""Pair-specific quote conventions and catastrophic data guards for ELIA QUANT."""
from __future__ import annotations

PAIRS = ("EURUSD", "GBPUSD", "USDJPY")
PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}
SPREAD_CAP_PIPS = {"EURUSD": 0.8, "GBPUSD": 1.2, "USDJPY": 0.9}
PRICE_DECIMALS = {"EURUSD": 5, "GBPUSD": 5, "USDJPY": 3}
DXY_SIGN = {"EURUSD": -1, "GBPUSD": -1, "USDJPY": 1}
MAX_QUOTE_AGE_SECONDS = 3600.0
CATASTROPHIC_SPREAD_MULTIPLIER = 5.0


def pip_size(symbol: str) -> float:
    return PIP.get(str(symbol).upper().replace("/", ""), 0.0001)


def spread_cap_pips(symbol: str) -> float:
    return SPREAD_CAP_PIPS.get(str(symbol).upper().replace("/", ""), 1.0)


def round_price(symbol: str, price: float) -> float:
    return round(float(price), PRICE_DECIMALS.get(str(symbol).upper().replace("/", ""), 5))
