from scripts.replay_eu_gu_overlay import (
    Bar, completed_h1, evaluate_trade, join_bid_ask, remove_stale_flat_runs,
)


def test_long_flat_forward_filled_run_is_removed_not_replayed_as_market_action():
    flat = [Bar(i * 900_000, 1.1, 1.1, 1.1, 1.1) for i in range(12)]
    moving = [Bar((12 + i) * 900_000, 1.1 + i * .0001, 1.1002 + i * .0001,
                   1.0999 + i * .0001, 1.1001 + i * .0001) for i in range(4)]
    kept, removed = remove_stale_flat_runs(flat + moving)
    assert removed == 12
    assert kept == moving


def test_bid_ask_join_rejects_non_positive_spread_and_keeps_timestamp_alignment():
    bid = {i * 900_000: Bar(i * 900_000, 1.1, 1.101, 1.099, 1.1) for i in range(4)}
    ask = {i * 900_000: Bar(i * 900_000, 1.1002, 1.1012, 1.0992, 1.1002) for i in range(4)}
    ask[2 * 900_000] = Bar(2 * 900_000, 1.1, 1.101, 1.099, 1.1)
    b, a, quality = join_bid_ask(bid, ask)
    assert [x.time for x in b] == [x.time for x in a]
    assert quality["invalid_spread_rows"] == 1
    assert quality["usable_rows"] == 3


def test_h1_aggregation_only_emits_complete_utc_hours():
    rows = [Bar(i * 900_000, 1.0 + i * .0001, 1.0003 + i * .0001,
                .9999 + i * .0001, 1.0002 + i * .0001) for i in range(5)]
    h1 = completed_h1(rows)
    assert len(h1) == 1
    assert h1[0].time == 0
    assert h1[0].open == rows[0].open
    assert h1[0].close == rows[3].close


def test_same_bar_stop_and_target_is_scored_conservatively_as_stop():
    signal = {
        "engine": "BREAKOUT", "cycle": "SWING", "direction": "BUY",
        "entry": 1.1002, "stop_loss": 1.0992, "take_profits": [1.1012],
        "expires_minutes": 60, "_signal_ts_ms": 900_000, "pip_size": .0001,
    }
    bid = [Bar(900_000, 1.1002, 1.1015, 1.0990, 1.1005)]
    ask = [Bar(900_000, 1.1004, 1.1017, 1.0992, 1.1007)]
    trade = evaluate_trade(signal, bid, ask, .0001)
    assert trade["outcome"] == "STOP_AMBIGUOUS_BAR_CONSERVATIVE"
    assert trade["gross_pips"] < 0
    assert trade["net_pips"] is None


def test_data_gap_forces_executable_open_exit_instead_of_bridging_missing_bars():
    signal = {
        "engine": "MOMENTUM", "cycle": "SCALP", "direction": "BUY",
        "entry": 1.1002, "stop_loss": 1.0992, "take_profits": [1.1012],
        "expires_minutes": 240, "_signal_ts_ms": 900_000, "pip_size": .0001,
    }
    bid = [
        Bar(900_000, 1.1002, 1.1005, 1.1000, 1.1003),
        Bar(2_700_000, 1.0980, 1.0985, 1.0975, 1.0982),
    ]
    ask = [
        Bar(900_000, 1.1004, 1.1007, 1.1002, 1.1005),
        Bar(2_700_000, 1.0982, 1.0987, 1.0977, 1.0984),
    ]
    trade = evaluate_trade(signal, bid, ask, .0001)
    assert trade["outcome"] == "GAP_STOP"
    assert trade["exit"] == 1.098


def test_replay_excludes_trade_when_fold_or_history_ends_before_expiry():
    signal = {
        "engine": "MOMENTUM", "cycle": "SCALP", "direction": "BUY",
        "entry": 1.1002, "stop_loss": 1.0902, "take_profits": [1.1102],
        "expires_minutes": 60, "_signal_ts_ms": 900_000, "pip_size": .0001,
    }
    bid = [Bar(ts, 1.1002, 1.1005, 1.1000, 1.1003)
           for ts in (900_000, 1_800_000, 2_700_000, 3_600_000)]
    ask = [Bar(x.time, x.open + .0002, x.high + .0002, x.low + .0002, x.close + .0002)
           for x in bid]
    assert evaluate_trade(signal, bid, ask, .0001) is None


def test_replay_records_time_exit_only_after_full_holding_horizon_is_observed():
    signal = {
        "engine": "MOMENTUM", "cycle": "SCALP", "direction": "BUY",
        "entry": 1.1002, "stop_loss": 1.0902, "take_profits": [1.1102],
        "expires_minutes": 60, "_signal_ts_ms": 900_000, "pip_size": .0001,
    }
    bid = [Bar(ts, 1.1002, 1.1005, 1.1000, 1.1003)
           for ts in (900_000, 1_800_000, 2_700_000, 3_600_000, 4_500_000)]
    ask = [Bar(x.time, x.open + .0002, x.high + .0002, x.low + .0002, x.close + .0002)
           for x in bid]
    trade = evaluate_trade(signal, bid, ask, .0001)
    assert trade is not None
    assert trade["outcome"] == "TIME_EXIT"
    assert trade["exit_ts_ms"] == 4_500_000
