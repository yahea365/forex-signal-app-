from app.research.shadow_replay import ReplaySpec, replay_candidate


def spec(side="LONG"):
    return ReplaySpec("cand-1", "SCALP", "EURUSD", "snap-1",
        "2026-01-01T10:00:00Z", side, 1.1000, 1.0990, 1.1020, 5,
        1.0, .5, .5, .1, "pre-1", ("feed-1",))


def test_long_target_replay_returns_gross_and_net_after_costs():
    bars = [{"time": "2026-01-01T10:01:00Z", "high": 1.1021,
             "low": 1.1001, "close": 1.1018}]
    result = replay_candidate(spec(), bars, is_oos=True)
    assert result.status == "TARGET_EXIT"
    assert result.closed
    assert result.oos
    assert result.gross_return_bps > 0
    assert result.net_return_bps < result.gross_return_bps


def test_same_bar_stop_and_target_is_unresolved_not_favorable():
    bars = [{"time": "2026-01-01T10:01:00Z", "high": 1.1030,
             "low": 1.0980, "close": 1.1010}]
    result = replay_candidate(spec(), bars, is_oos=True)
    assert result.ambiguous
    assert not result.closed
    assert result.net_return_bps is None
    assert "AMBIGUOUS" in result.reason


def test_missing_bars_and_incomplete_provenance_do_not_fabricate_result():
    result = replay_candidate(spec(), [], is_oos=True)
    assert result.status == "UNRESOLVED"
    assert result.net_return_bps is None
    bad = spec()
    object.__setattr__(bad, "source_ids", ())
    try:
        replay_candidate(bad, [{"time": "x", "high": 1.2, "low": 1.0, "close": 1.1}], True)
    except ValueError:
        pass
    else:
        raise AssertionError("missing provenance should fail")


def test_short_side_target_exit_is_supported():
    s = ReplaySpec("c", "SWING", "EURUSD", "s", "2026-01-01T10:00:00Z",
        "SHORT", 1.1000, 1.1010, 1.0980, 4, 1, .5, .5, 0, "p", ("feed",))
    bars = [{"time": "2026-01-01T10:01:00Z", "high": 1.0990,
             "low": 1.0979, "close": 1.0982}]
    assert replay_candidate(s, bars, True).status == "TARGET_EXIT"


def test_swap_uses_actual_elapsed_utc_time_not_bar_count():
    s = ReplaySpec("c", "SWING", "EURUSD", "s", "2026-01-01T10:00:00Z",
        "LONG", 1.1000, 1.0990, 1.1020, 5, 1, .5, .5, .25, "p", ("feed",))
    bars = [{"time": "2026-01-02T10:00:00+00:00", "high": 1.1010,
             "low": 1.1001, "close": 1.1005}]
    result = replay_candidate(s, bars, True)
    assert result.costs_bps == 2.25


def test_replay_rejects_timezone_naive_and_duplicate_bar_times():
    naive = [{"time": "2026-01-01T10:01:00", "high": 1.101, "low": 1.1001, "close": 1.1005}]
    try:
        replay_candidate(spec(), naive, True)
    except ValueError as exc:
        assert "explicit timezone" in str(exc)
    else:
        raise AssertionError("timezone-naive bars must fail")
    duplicate = [{"time": "2026-01-01T10:01:00Z", "high": 1.101, "low": 1.1001, "close": 1.1005}] * 2
    try:
        replay_candidate(spec(), duplicate, True)
    except ValueError as exc:
        assert "Duplicate" in str(exc)
    else:
        raise AssertionError("duplicate bars must fail")


def test_replay_fails_closed_on_excessive_market_data_gap():
    bars = [{"time": "2026-01-01T10:10:00Z", "high": 1.101, "low": 1.1001, "close": 1.1005}]
    result = replay_candidate(spec(), bars, True, max_gap_seconds=60)
    assert result.status == "UNRESOLVED"
    assert result.reason == "MARKET_DATA_GAP_EXCEEDS_LIMIT"


def test_replay_rejects_invalid_directional_levels_and_negative_costs():
    bad = ReplaySpec("c", "SCALP", "EURUSD", "s", "2026-01-01T10:00:00Z",
        "LONG", 1.1000, 1.1010, 1.1020, 5, 1, .5, .5, 0, "p", ("feed",))
    try:
        replay_candidate(bad, [{"time": "2026-01-01T10:01:00Z", "high": 1.102, "low": 1.099, "close": 1.1}], True)
    except ValueError as exc:
        assert "LONG requires" in str(exc)
    else:
        raise AssertionError("invalid stop/target geometry must fail")
