import pytest
from strategy_diagnostics_step96_100 import diagnose_strategy, enrich_oos_trades, utc_session


def sample_pair(ts):
    return {"ts": ts, "a_open": 1.1002, "b_open": 1.1000,
            "a_close": 1.1003, "b_close": 1.1001}


def test_utc_session_buckets_are_explicit():
    from datetime import datetime, timezone
    def ts(h):
        return int(datetime(2026, 1, 1, h, tzinfo=timezone.utc).timestamp() * 1000)
    assert utc_session(ts(3)) == "ASIA_00_07_UTC"
    assert utc_session(ts(9)) == "LONDON_07_13_UTC"
    assert utc_session(ts(15)) == "NEW_YORK_13_21_UTC"
    assert utc_session(ts(22)) == "ROLLOVER_21_24_UTC"


def test_enrich_trade_attaches_spread_and_duration():
    rows = [sample_pair(1000), sample_pair(901000)]
    trade = {"entry_i": 0, "exit_i": 1, "entry_ts": 1000, "exit_ts": 901000,
             "net": 2.0, "side": "BUY", "reason": "TP"}
    out = enrich_oos_trades(rows, [trade])[0]
    assert out["entry_spread_pips"] == pytest.approx(2.0)
    assert out["exit_spread_pips"] == pytest.approx(2.0)
    assert out["holding_bars_m15"] == 2


def test_diagnose_groups_and_keeps_research_only_flags():
    rows = [{"net": 2.0, "side": "BUY", "exit_reason": "TP", "month_utc": "2026-01",
             "session_utc": "LONDON_07_13_UTC", "holding_bars_m15": 2,
             "entry_spread_pips": 1.0, "exit_spread_pips": 1.2},
            {"net": -3.0, "side": "SELL", "exit_reason": "SL", "month_utc": "2026-01",
             "session_utc": "ASIA_00_07_UTC", "holding_bars_m15": 3,
             "entry_spread_pips": 2.0, "exit_spread_pips": 2.2}]
    out = diagnose_strategy(rows)
    assert out["overall"]["net_pips"] == -1.0
    assert set(out["by_side"]) == {"BUY", "SELL"}
    assert out["signal_eligible"] is False
    assert out["execution_enabled"] is False


def test_rejects_nonfinite_returns():
    with pytest.raises(ValueError):
        diagnose_strategy([{"net": float("nan"), "entry_spread_pips": 1,
                            "exit_spread_pips": 1, "holding_bars_m15": 1}])


def test_rejects_invalid_trade_indices():
    with pytest.raises(ValueError):
        enrich_oos_trades([sample_pair(1000)], [{"entry_i": 2, "exit_i": 2,
            "entry_ts": 1000, "net": 1, "side": "BUY", "reason": "TP"}])


def test_rejects_negative_spread():
    with pytest.raises(ValueError):
        diagnose_strategy([{"net": 1, "side": "BUY", "exit_reason": "TP", "month_utc": "x",
            "session_utc": "x", "holding_bars_m15": 1, "entry_spread_pips": -1,
            "exit_spread_pips": 1}])
