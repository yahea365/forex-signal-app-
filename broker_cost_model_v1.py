#!/usr/bin/env python3
"""Broker-specific transaction-cost model; no trading or broker connectivity.

Historical BID/ASK spread is already represented by executable-side fills in
bid_ask_backtest_v1. This module adds only commission, slippage and swap.
All monetary inputs must be expressed in the account currency, and pip value
must be supplied by the broker for the instrument and lot size being tested.
"""
from dataclasses import dataclass
import math
import os
from typing import Mapping, Optional


@dataclass(frozen=True)
class BrokerCostProfile:
    commission_round_turn_per_lot: float
    pip_value_per_lot: float
    slippage_round_turn_pips: float
    swap_long_pips_per_rollover: float
    swap_short_pips_per_rollover: float

    def __post_init__(self):
        vals = (
            self.commission_round_turn_per_lot,
            self.pip_value_per_lot,
            self.slippage_round_turn_pips,
            self.swap_long_pips_per_rollover,
            self.swap_short_pips_per_rollover,
        )
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in vals):
            raise ValueError('all broker cost inputs must be numeric (not bool)')
        if any(not math.isfinite(float(v)) for v in vals):
            raise ValueError('all broker cost inputs must be finite')
        if self.commission_round_turn_per_lot < 0:
            raise ValueError('commission cannot be negative')
        if self.pip_value_per_lot <= 0:
            raise ValueError('pip value must be positive')
        if self.slippage_round_turn_pips < 0:
            raise ValueError('slippage cannot be negative')

    def extra_cost_pips(self, side: str, rollover_nights: int = 0) -> float:
        side = side.upper()
        if side not in {'BUY', 'SELL'}:
            raise ValueError('side must be BUY or SELL')
        if isinstance(rollover_nights, bool) or not isinstance(rollover_nights, int) or rollover_nights < 0:
            raise ValueError('rollover_nights must be a non-negative integer')
        commission_pips = (
            self.commission_round_turn_per_lot / self.pip_value_per_lot
        )
        swap = (self.swap_long_pips_per_rollover if side == 'BUY'
                else self.swap_short_pips_per_rollover) * rollover_nights
        # Positive swap is a credit; negative swap is a debit.
        return commission_pips + self.slippage_round_turn_pips - swap


def load_profile(env: Optional[Mapping[str, str]] = None):
    """Return (profile, missing_names); never invent missing broker values."""
    env = os.environ if env is None else env
    names = {
        'commission_round_turn_per_lot': 'BROKER_COMMISSION_RT_PER_LOT',
        'pip_value_per_lot': 'BROKER_PIP_VALUE_PER_LOT',
        'slippage_round_turn_pips': 'BROKER_SLIPPAGE_PIPS',
        'swap_long_pips_per_rollover': 'BROKER_SWAP_LONG_PIPS',
        'swap_short_pips_per_rollover': 'BROKER_SWAP_SHORT_PIPS',
    }
    missing = [env_name for env_name in names.values() if env.get(env_name, '').strip() == '']
    if missing:
        return None, missing
    values = {}
    for field, env_name in names.items():
        try:
            values[field] = float(env[env_name])
        except (TypeError, ValueError):
            raise ValueError(f'{env_name} must be numeric')
    return BrokerCostProfile(**values), []


SYMBOL_ENV_PREFIXES = {
    'EUR/USD': 'EURUSD_',
    'GBP/USD': 'GBPUSD_',
    'USD/JPY': 'USDJPY_',
}


def load_symbol_profiles(env: Optional[Mapping[str, str]] = None, symbols=None):
    """Load independent broker cost profiles for each FX symbol.

    Returns (profiles, missing_by_symbol). A symbol is omitted from profiles
    unless every required value is explicitly configured. No cross-symbol
    fallback is permitted because pip value/account conversion can differ.
    """
    env = os.environ if env is None else env
    symbols = tuple(SYMBOL_ENV_PREFIXES) if symbols is None else tuple(symbols)
    base_names = (
        'BROKER_COMMISSION_RT_PER_LOT',
        'BROKER_PIP_VALUE_PER_LOT',
        'BROKER_SLIPPAGE_PIPS',
        'BROKER_SWAP_LONG_PIPS',
        'BROKER_SWAP_SHORT_PIPS',
    )
    profiles, missing_by_symbol = {}, {}
    for symbol in symbols:
        if symbol not in SYMBOL_ENV_PREFIXES:
            raise ValueError(f'unsupported symbol: {symbol}')
        prefix = SYMBOL_ENV_PREFIXES[symbol]
        scoped = {name: env.get(prefix + name, '') for name in base_names}
        profile, missing = load_profile(scoped)
        if missing:
            missing_by_symbol[symbol] = [prefix + name for name in missing]
        else:
            profiles[symbol] = profile
    return profiles, missing_by_symbol


def apply_costs_to_trades(trades, profile: BrokerCostProfile, rollover_nights):
    """Return copied trade rows with broker-specific net pips.

    rollover_nights must contain one broker-confirmed rollover count per
    trade. It is intentionally mandatory: holding duration alone cannot
    establish broker rollover dates/timezone or triple-swap treatment.
    Existing `net` is treated as gross less historical Bid/Ask spread only.
    """
    if len(trades) != len(rollover_nights):
        raise ValueError('one explicit rollover count is required per trade')
    adjusted = []
    for trade, nights in zip(trades, rollover_nights):
        if 'side' not in trade or 'net' not in trade:
            raise ValueError('trade requires side and net fields')
        if isinstance(trade['net'], bool) or not isinstance(trade['net'], (int, float)) or not math.isfinite(float(trade['net'])):
            raise ValueError('trade net must be a finite number')
        cost = profile.extra_cost_pips(trade['side'], nights)
        row = dict(trade)
        row['broker_extra_cost_pips'] = cost
        row['net_after_broker_cost'] = float(trade['net']) - cost
        row['broker_cost_status'] = 'APPLIED_WITH_EXPLICIT_ROLLOVER'
        adjusted.append(row)
    return adjusted
