from scripts.replay_four_family_shadow import Bar, _evaluate, aggregate_complete


def test_aggregate_complete_h1_requires_four_contiguous_closed_m15_bars():
    rows = [
        Bar(i * 900_000, 1.0 + i * .0001, 1.0003 + i * .0001,
            .9999 + i * .0001, 1.0002 + i * .0001)
        for i in range(5)
    ]
    h1 = aggregate_complete(rows, "H1")
    assert len(h1) == 1
    assert h1[0].time == 0
    assert h1[0].open == rows[0].open
    assert h1[0].close == rows[3].close


def test_aggregate_complete_rejects_missing_m15_bar():
    rows = [
        Bar(i * 900_000, 1.0, 1.0003, .9999, 1.0002)
        for i in (0, 1, 3)
    ]
    assert aggregate_complete(rows, "H1") == []


def test_shadow_replay_same_bar_stop_and_target_resolves_conservatively():
    bid = [Bar(900_000, 1.1002, 1.1015, 1.0990, 1.1005)]
    ask = [Bar(900_000, 1.1004, 1.1017, 1.0992, 1.1007)]
    trade = _evaluate(
        "REVERSAL", "BUY", 1.1004, 1.0992, 1.1012,
        bid, ask, 900_000, .0001,
    )
    assert trade is not None
    assert trade["outcome"] == "STOP_AMBIGUOUS_BAR_CONSERVATIVE"
    assert trade["gross_pips"] < 0


def test_shadow_replay_right_censors_when_full_holding_horizon_is_missing():
    bid = [Bar(ts, 1.1002, 1.1005, 1.1000, 1.1003)
           for ts in (900_000, 1_800_000, 2_700_000, 3_600_000)]
    ask = [Bar(x.time, x.open + .0002, x.high + .0002, x.low + .0002,
               x.close + .0002) for x in bid]
    assert _evaluate(
        "REVERSAL", "BUY", 1.1004, 1.0900, 1.1100,
        bid, ask, 900_000, .0001,
    ) is None
