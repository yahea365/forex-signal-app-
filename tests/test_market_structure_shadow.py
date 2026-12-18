from app.quant_lab.market_structure_shadow import analyze_market_structure_shadow


def _bars(count=240, step=0.0001):
    rows = []
    price = 1.1000
    for index in range(count):
        # A deterministic stair-step trend with small alternating pullbacks.
        delta = step if index % 4 != 3 else -step * 0.25
        close = price + delta
        rows.append({
            "open": price,
            "high": max(price, close) + step * 0.35,
            "low": min(price, close) - step * 0.35,
            "close": close,
        })
        price = close
    return rows


def test_shadow_reports_multi_timeframe_structure_and_swing_candidate():
    signal = {
        "id": "candidate-1",
        "cycle": "SWING",
        "direction": "BUY",
        "entry": 1.1200,
        "stop_loss": 1.1100,
        "take_profits": [1.1300],
    }
    before = dict(signal)
    snapshot = {
        timeframe: _bars()
        for timeframe in ("M5", "M15", "H1", "H4", "D1")
    }
    result = analyze_market_structure_shadow(
        snapshot, [signal], {"bid": 1.1230, "ask": 1.1232}
    )

    assert result["state"] == "SHADOW_DIAGNOSTICS"
    assert result["baseline_signals_modified"] is False
    assert result["signal_gating_enabled"] is False
    assert result["execution_enabled"] is False
    assert result["timeframes"]["H1"]["usable_bars"] == 240
    review = result["candidate_reviews"][0]
    assert review["cycle"] == "SWING"
    assert review["analysis_timeframes"] == ["H1", "H4"]
    assert review["assessment"] == "SHADOW_ONLY_NOT_A_FILTER"
    assert review["signal_modified"] is False
    assert signal == before


def test_shadow_handles_missing_history_without_rejecting_candidates():
    signal = {"cycle": "SWING", "direction": "SELL", "entry": 1.1}
    result = analyze_market_structure_shadow({"H1": [], "H4": []}, [signal], {})
    review = result["candidate_reviews"][0]
    assert result["timeframes"]["H1"]["state"] == "WAIT"
    assert review["primary_trend_context"] == "UNKNOWN"
    assert review["structural_stop_candidate"] is None
    assert result["signal_gating_enabled"] is False


def test_shadow_uses_distinct_horizons_for_scalp_swing_and_multi_day():
    candidates = [
        {"cycle": "SCALP", "direction": "BUY", "entry": 1.12},
        {"cycle": "SWING", "direction": "SELL", "entry": 1.12},
        {"cycle": "MULTI_DAY", "direction": "BUY", "entry": 1.12},
    ]
    rows = {timeframe: _bars() for timeframe in ("M5", "M15", "H1", "H4", "D1")}
    result = analyze_market_structure_shadow(rows, candidates, {})
    reviews = result["candidate_reviews"]
    assert reviews[0]["analysis_timeframes"] == ["M5", "M15", "H1"]
    assert reviews[1]["analysis_timeframes"] == ["H1", "H4"]
    assert reviews[2]["analysis_timeframes"] == ["H4", "D1"]
    assert all(item["signal_modified"] is False for item in reviews)


def test_shadow_covers_all_four_signal_families_including_reversal():
    candidates = [
        {"cycle": "SCALP", "direction": "BUY", "entry": 1.12},
        {"cycle": "SWING", "direction": "SELL", "entry": 1.12},
        {"cycle": "MULTI_DAY", "direction": "BUY", "entry": 1.12},
        {"cycle": "REVERSAL", "direction": "SELL", "entry": 1.12},
    ]
    rows = {timeframe: _bars() for timeframe in ("M5", "M15", "H1", "H4", "D1")}
    result = analyze_market_structure_shadow(rows, candidates, {})
    assert result["signal_families"] == ["SCALP", "SWING", "MULTI_DAY", "REVERSAL"]
    assert [item["cycle"] for item in result["opportunity_scan"]] == [
        "SCALP", "SWING", "MULTI_DAY", "REVERSAL"
    ]
    assert [item["analysis_timeframes"] for item in result["candidate_reviews"]] == [
        ["M5", "M15", "H1"],
        ["H1", "H4"],
        ["H4", "D1"],
        ["M15", "H1", "H4"],
    ]
    assert all(item["is_live_signal"] is False for item in result["opportunity_scan"])
    assert all(item["is_win_probability"] is False for item in result["opportunity_scan"])
    assert all(item["is_filter"] is False for item in result["opportunity_scan"])
    assert all(item["signal_modified"] is False for item in result["candidate_reviews"])


def test_reversal_shadow_scan_detects_m15_sweep_reclaim_evidence():
    m15 = [
        {"open": 1.1000, "high": 1.1010, "low": 1.0990, "close": 1.1001}
        for _ in range(30)
    ]
    m15[-1] = {
        "open": 1.1000, "high": 1.1008, "low": 1.0980, "close": 1.1005
    }
    rows = {timeframe: _bars() for timeframe in ("M5", "M15", "H1", "H4", "D1")}
    rows["M15"] = m15
    result = analyze_market_structure_shadow(rows, [], {})
    reversal = next(item for item in result["opportunity_scan"] if item["cycle"] == "REVERSAL")
    assert "M15_BUY_SWEEP_RECLAIM_WITH_REJECTION_WICK" in reversal["observations"]
    assert reversal["is_live_signal"] is False


def test_four_family_scan_exposes_scored_directional_research_candidates():
    rows = {timeframe: _bars() for timeframe in ("M5", "M15", "H1", "H4", "D1")}
    result = analyze_market_structure_shadow(rows, [], {})
    by_cycle = {item["cycle"]: item for item in result["opportunity_scan"]}
    assert set(by_cycle) == {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}
    for cycle in ("SWING", "MULTI_DAY"):
        candidates = by_cycle[cycle]["directional_candidates"]
        assert candidates
        assert all(candidate["direction"] == "BUY" for candidate in candidates)
        assert all(candidate["score_is_probability"] is False for candidate in candidates)
        assert all(candidate["state"] == "RESEARCH_CANDIDATE" for candidate in candidates)
    assert all(item["is_live_signal"] is False for item in by_cycle.values())
    assert all(item["is_filter"] is False for item in by_cycle.values())
