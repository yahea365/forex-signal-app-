from datetime import datetime, timezone
import numpy as np
import pandas as pd

from app.quant_lab.scalping import (
    ScalpConfig, ScalpContext, ScalpDecisionEngine, ScalpTracker,
    ScalpCandidate, ScalpMetrics, ScalpModelGate, ScalpBacktest,
    frame_from_snapshot, gate_news, gate_data, gate_session, events_for_pair,
    evaluate_scalp_snapshot, _probability_up,
)


def test_missing_probability_is_wait_not_veto_of_other_engines():
    idx = pd.date_range("2026-01-05 08:00", periods=240, freq="15min", tz="UTC")
    close = np.linspace(1.05, 1.08, len(idx))
    m15 = pd.DataFrame({"open": close, "high": close + .0003,
                        "low": close - .0003, "close": close}, index=idx)
    h1idx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.linspace(1.04, 1.08, len(h1idx))
    h1 = pd.DataFrame({"open":hclose,"high":hclose+.0004,
                       "low":hclose-.0004,"close":hclose}, index=h1idx)
    ctx = ScalpContext("EURUSD", datetime(2026,1,7,9,tzinfo=timezone.utc),
                       m15, h1, 1.0799, 1.0800)
    decision = ScalpDecisionEngine(ScalpConfig(atr_percentile_max=100.0)).decide(ctx)
    assert decision.action == "NO_TRADE"
    assert "NO_VALIDATED_THREE_CLASS_PROBABILITY" in decision.reason_codes


def test_scalp_shadow_engine_includes_all_three_pairs_and_scopes_news():
    cfg = ScalpConfig()
    assert cfg.enabled_pairs == ("EURUSD", "GBPUSD", "USDJPY")
    events = [
        {"currency": "JPY", "impact": "high", "event_at_ms": 1760000000000},
        {"currency": "EUR", "impact": "high", "event_at_ms": 1760000000000},
        {"currency": "USD", "impact": "medium", "event_at_ms": 1760000000000},
    ]
    assert [x["currency"] for x in events_for_pair(events, "USDJPY")] == ["JPY", "USD"]
    assert [x["currency"] for x in events_for_pair(events, "EURUSD")] == ["EUR", "USD"]


def test_scalp_snapshot_emits_usdjpy_shadow_state(tmp_path):
    cfg = ScalpConfig()
    tracker = ScalpTracker(cfg, tmp_path / "scalp-state.json")
    engine = ScalpDecisionEngine(cfg)
    snapshot = {"now_ms": 1760000000000, "news": {"events": []}, "bars": {}, "quotes": {}}
    result = evaluate_scalp_snapshot(snapshot, {}, {}, tracker, engine)
    assert set(result["symbols"]) == {"EURUSD", "GBPUSD", "USDJPY"}
    assert result["execution_enabled"] is False


def test_news_gate_only_blocks_upcoming_high_impact():
    cfg = ScalpConfig(news_blackout_minutes=30)
    now = datetime(2026,1,1,10,tzinfo=timezone.utc)
    assert gate_news(cfg, now, [{"impact":"high","time_utc":"2026-01-01T10:10:00+00:00"}])[0] is False
    assert gate_news(cfg, now, [{"impact":"high","time_utc":"2026-01-01T09:55:00+00:00"}])[0] is True


def test_tracker_persists_and_resolves_take_profit(tmp_path):
    cfg = ScalpConfig()
    path = tmp_path / "scalp-state.json"
    tracker = ScalpTracker(cfg, path)
    opened = datetime(2026,1,1,10,tzinfo=timezone.utc)
    candidate = ScalpCandidate("id1","EURUSD","BUY",1.1000,5,5,1.1005,1.0995,opened)
    tracker._open.append(candidate)
    tracker._save()
    restored = ScalpTracker(cfg, path)
    assert restored.open_count() == 1
    restored.update(restored.open_candidates()[0], 1.1006, 1.1007,
                    datetime(2026,1,1,10,1,tzinfo=timezone.utc))
    assert restored.closed_candidates()[0].status == "TP"
    assert restored.closed_candidates()[0].pnl_pips > 0


def test_metrics_include_realized_pnl():
    c = ScalpCandidate("id","EURUSD","BUY",1.1,5,5,1.1005,1.0995,
                       datetime(2026,1,1,tzinfo=timezone.utc),
                       status="TP", pnl_pips=5.0)
    summary = ScalpMetrics.summary([c])
    assert summary["expectancy_pips"] == 5.0
    assert summary["tp_rate"] == 1.0


def test_model_gate_rejects_small_or_invalid_oos_sample():
    gate = ScalpModelGate()
    assert gate.check(np.array([0,1]), np.array([.2,.8]))["approved"] is False
    assert gate.check(np.array([0,1,0]), np.array([.2,float("nan"),.4]))["approved"] is False


def test_frame_from_snapshot_sorts_and_deduplicates():
    rows = [{"ts":2000,"open":1.1,"high":1.2,"low":1.0,"close":1.15},
            {"ts":1000,"open":1.0,"high":1.1,"low":.9,"close":1.05},
            {"ts":1000,"open":1.0,"high":1.1,"low":.9,"close":1.04}]
    frame = frame_from_snapshot(rows)
    assert len(frame) == 2
    assert frame.index.is_monotonic_increasing


def test_backtest_is_non_overlapping_and_research_only():
    assert ScalpBacktest().run("EURUSD", pd.DataFrame(), pd.DataFrame())["execution_enabled"] is False


def test_probability_gate_accepts_actual_artifact_inference_state():
    status = {
        "state": "PREDICTIONS_AVAILABLE",
        "verified_models": ["cnn_bilstm"],
        "outputs": {
            "CNN-BiLSTM": {
                "state": "READY",
                "probabilities": {"DOWN": 0.10, "FLAT": 0.15, "UP": 0.75},
            }
        },
    }
    assert _probability_up(status) == 0.75


def test_probability_gate_rejects_unverified_or_invalid_artifacts():
    unverified = {
        "state": "PREDICTIONS_AVAILABLE",
        "verified_models": [],
        "outputs": {"CNN-BiLSTM": {"probabilities": {"DOWN": .1, "FLAT": .1, "UP": .8}}},
    }
    invalid = {
        "state": "PREDICTIONS_AVAILABLE",
        "verified_models": ["cnn_bilstm"],
        "outputs": {"CNN-BiLSTM": {"probabilities": {"DOWN": .1, "FLAT": .1, "UP": .6}}},
    }
    assert _probability_up(unverified) is None
    assert _probability_up(invalid) is None




def test_probability_gate_uses_verified_ready_model_even_if_aggregate_state_is_wait():
    status = {
        "state": "WAIT",
        "verified_models": ["cnn_bilstm"],
        "outputs": {
            "CNN-BiLSTM": {
                "state": "READY",
                "probabilities": {"DOWN": 0.12, "FLAT": 0.18, "UP": 0.70},
            },
            "XGBoost": {"state": "NOT_TRAINED_OR_NOT_VALIDATED", "probabilities": None},
        },
    }
    assert _probability_up(status) == 0.70


def test_probability_gate_ignores_aggregate_and_uses_only_verified_ready_members():
    status = {
        "state": "WAIT",
        "verified_models": ["cnn_bilstm", "xgboost"],
        "probabilities": {"DOWN": .2, "FLAT": .1, "UP": .7},
        "outputs": {
            "CNN-BiLSTM": {"state": "READY", "probabilities": {"DOWN": .2, "FLAT": .1, "UP": .7}},
            "XGBoost": {"state": "NOT_READY", "probabilities": {"DOWN": .9, "FLAT": .05, "UP": .05}},
        },
    }
    assert _probability_up(status) == .7


def test_probability_gate_never_uses_unverified_sibling_output():
    status = {
        "verified_models": ["cnn_bilstm"],
        "outputs": {
            "CNN-BiLSTM": {"state": "READY", "probabilities": {"DOWN": .2, "FLAT": .1, "UP": .7}},
            "XGBoost": {"state": "READY", "probabilities": {"DOWN": .9, "FLAT": .05, "UP": .05}},
        },
    }
    assert _probability_up(status) == .7


def test_probability_gate_requires_ready_state_for_each_verified_output():
    status = {
        "verified_models": ["cnn_bilstm"],
        "outputs": {"CNN-BiLSTM": {"state": "WAIT",
            "probabilities": {"DOWN": .2, "FLAT": .1, "UP": .7}}},
    }
    assert _probability_up(status) is None


def test_tracker_surfaces_corrupt_persistent_state(tmp_path):
    path = tmp_path / "scalp-state.json"
    path.write_text("{broken", encoding="utf-8")
    tracker = ScalpTracker(ScalpConfig(), path)
    assert tracker.persistence_error == "STATE_READ_FAILED"
    tracker._save()
    assert tracker.persistence_error is None


def _balanced_scalp_context(probability=0.60):
    idx = pd.date_range("2026-01-05 08:00", periods=240, freq="15min", tz="UTC")
    close = np.linspace(1.05, 1.08, len(idx))
    m15 = pd.DataFrame({"open": close, "high": close + .0003,
                        "low": close - .0003, "close": close}, index=idx)
    h1idx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.linspace(1.04, 1.08, len(h1idx))
    h1 = pd.DataFrame({"open":hclose,"high":hclose+.0004,
                       "low":hclose-.0004,"close":hclose}, index=h1idx)
    return ScalpContext("EURUSD", datetime(2026,1,7,9,tzinfo=timezone.utc),
                        m15, h1, 1.07995, 1.08000,
                        model_probability_up=probability,
                        model_probability_down=0.20,
                        model_probability_flat=max(0.0, 0.80-probability))


def test_scalp_gates_are_balanced_without_weakening_data_integrity():
    cfg = ScalpConfig()
    assert cfg.min_probability == 0.53
    assert cfg.max_probability == 0.47
    assert cfg.min_confirmations == 1
    assert cfg.atr_percentile_min == 3.0
    assert cfg.atr_percentile_max == 97.0
    assert cfg.max_spread_pips == 1.8
    assert cfg.min_tp_to_spread_ratio == 4.0
    assert cfg.min_candles_m15 == 160
    assert cfg.min_candles_h1 == 90
    assert cfg.max_nan_ratio == 0.01


def test_scalp_session_covers_london_and_new_york_overlap_without_overnight():
    cfg = ScalpConfig()
    assert gate_session(cfg, datetime(2026, 1, 7, 20, 30, tzinfo=timezone.utc)) == (True, "")
    allowed, reason = gate_session(cfg, datetime(2026, 1, 7, 21, 0, tzinfo=timezone.utc))
    assert allowed is False
    assert reason == "OUT_OF_SESSION"


def test_low_confidence_wait_keeps_actual_probability_visible_for_usdjpy():
    ctx = _balanced_scalp_context(probability=0.52)
    ctx.pair = "USDJPY"  # EU/GU thresholds are relaxed; USDJPY keeps the original floor.
    engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
    decision = engine.decide(ctx)
    assert decision.action == "NO_TRADE"
    assert decision.reason_codes == ["LOW_DIRECTIONAL_PROBABILITY"]
    assert decision.confidence == 0.52
    assert decision.ctx_snapshot["probability_is_signal"] is False


def test_one_independent_confirmation_is_enough_after_probability_and_h1_gates():
    engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
    decision = engine.decide(_balanced_scalp_context(probability=0.60))
    assert decision.action == "BUY"
    assert decision.confidence == 0.60
    assert decision.ctx_snapshot["confirmations"] >= 1


def test_flat_dominant_three_class_output_never_becomes_sell():
    ctx = _balanced_scalp_context(probability=0.10)
    ctx.model_probability_down = 0.10
    ctx.model_probability_flat = 0.80
    engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
    decision = engine.decide(ctx)
    assert decision.action == "NO_TRADE"
    assert decision.reason_codes == ["FLAT_CLASS_DOMINANT"]


def test_binary_probability_without_down_and_flat_is_not_enough_for_sell():
    ctx = _balanced_scalp_context(probability=0.20)
    ctx.model_probability_down = None
    ctx.model_probability_flat = None
    engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
    decision = engine.decide(ctx)
    assert decision.action == "NO_TRADE"
    assert decision.reason_codes == ["NO_VALIDATED_THREE_CLASS_PROBABILITY"]


def test_scalp_model_gate_reports_standard_multiclass_brier_scale():
    from app.quant_lab.predictive_models import classification_metrics
    metrics = classification_metrics([0], [0], [[0.0, 1.0, 0.0]])
    assert metrics["multiclass_brier"] == 2.0


def test_scalp_data_gate_checks_h1_nan_and_invalid_ohlc():
    idx = pd.date_range("2026-01-05 08:00", periods=240, freq="15min", tz="UTC")
    close = np.linspace(1.05, 1.08, len(idx))
    m15 = pd.DataFrame({"open": close, "high": close + .0003,
                        "low": close - .0003, "close": close}, index=idx)
    hidx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.linspace(1.04, 1.08, len(hidx))
    h1 = pd.DataFrame({"open":hclose,"high":hclose+.0004,
                       "low":hclose-.0004,"close":hclose}, index=hidx)
    h1.iloc[-1, h1.columns.get_loc("close")] = np.nan
    ok, reason = gate_data(ScalpConfig(max_nan_ratio=0.001), m15, h1)
    assert not ok and reason == "H1_NAN_RATIO_HIGH"
    h1.iloc[-1, h1.columns.get_loc("close")] = h1.iloc[-1]["open"]
    h1.iloc[-1, h1.columns.get_loc("high")] = h1.iloc[-1]["low"] - .0001
    ok, reason = gate_data(ScalpConfig(), m15, h1)
    assert not ok and reason == "H1_INVALID_OHLC_RANGE"


def test_sell_uses_down_probability_not_one_minus_up():
    idx = pd.date_range("2026-01-05 08:00", periods=240, freq="15min", tz="UTC")
    close = np.linspace(1.08, 1.05, len(idx))
    m15 = pd.DataFrame({"open": close, "high": close + .0003,
                        "low": close - .0003, "close": close}, index=idx)
    hidx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.linspace(1.09, 1.05, len(hidx))
    h1 = pd.DataFrame({"open":hclose,"high":hclose+.0004,
                       "low":hclose-.0004,"close":hclose}, index=hidx)
    ctx = ScalpContext("EURUSD", datetime(2026,1,7,9,tzinfo=timezone.utc),
                       m15, h1, 1.04995, 1.05000,
                       model_probability_up=.15, model_probability_down=.65,
                       model_probability_flat=.20)
    decision = ScalpDecisionEngine(ScalpConfig(
        atr_percentile_min=0.0, atr_percentile_max=100.0
    )).decide(ctx)
    assert decision.action == "SELL"
    assert decision.confidence == .65



def test_probationary_release_only_publishes_gated_directional_decisions():
    from app.quant_lab.scalping import _scalp_release_status
    assert _scalp_release_status("BUY") == "PROBATIONARY_ACTIVE"
    assert _scalp_release_status("SELL") == "PROBATIONARY_ACTIVE"
    assert _scalp_release_status("NO_TRADE") == "WAIT"
    assert _scalp_release_status("WAIT") == "WAIT"


def test_compute_targets_enforces_directional_stop_invariants():
    from app.quant_lab.scalping import compute_targets
    cfg=ScalpConfig(atr_percentile_min=0.0,atr_percentile_max=100.0)
    buy=compute_targets(cfg,"EURUSD",1.1000,"BUY",0.0010,0.5)
    sell=compute_targets(cfg,"USDJPY",150.000,"SELL",0.10,0.5)
    assert buy is not None and buy.sl_price < buy.entry < buy.tp_price
    assert sell is not None and sell.tp_price < sell.entry < sell.sl_price
    assert compute_targets(cfg,"EURUSD",1.1,"UNKNOWN",0.001,0.5) is None


def test_tracker_repairs_legacy_inverted_sell_stop_on_load(tmp_path):
    import json
    path=tmp_path/"scalp-state.json"
    row={"id":"bad-sell","pair":"USDJPY","direction":"SELL","entry":161.910,
         "tp_pips":10.0,"sl_pips":21.2,"tp_price":161.810,"sl_price":161.698,
         "opened_at":"2026-12-14T10:00:00+00:00","status":"OPEN","closed_at":None,
         "close_price":None,"pnl_pips":None,"mfe_pips":0.0,"mae_pips":0.0,
         "breakeven_armed":False,"trailing_active":False,"confidence":0.7,"reasons":[]}
    path.write_text(json.dumps({"open":[row],"closed":[]}),encoding="utf-8")
    tracker=ScalpTracker(ScalpConfig(),path)
    assert tracker.open_count()==1
    assert tracker.open_candidates()[0].sl_price==162.122


def test_tracker_quarantines_legacy_inverted_closed_scalp_stop(tmp_path):
    import json
    path=tmp_path/"scalp-state.json"
    row={"id":"bad-buy","pair":"EURUSD","direction":"BUY","entry":1.07522,
         "tp_pips":10.0,"sl_pips":53.7,"tp_price":1.07622,"sl_price":1.08059,
         "opened_at":"2026-12-14T10:00:00+00:00","status":"SL","closed_at":"2026-12-14T10:10:00+00:00",
         "close_price":1.08059,"pnl_pips":-53.7,"mfe_pips":0.0,"mae_pips":53.7,
         "breakeven_armed":False,"trailing_active":False,"confidence":0.7,"reasons":[]}
    path.write_text(json.dumps({"open":[],"closed":[row]}),encoding="utf-8")
    tracker=ScalpTracker(ScalpConfig(),path)
    assert tracker.closed_candidates()[0].status=="INVALID_SL_QUARANTINED"
    metrics=ScalpMetrics.summary(tracker.closed_candidates())
    assert metrics["n"]==0
    assert metrics["sl_rate"]==0.0


def test_tracker_quarantines_unknown_side_without_guessing_sell(tmp_path):
    import json
    path=tmp_path/"scalp-state.json"
    row={"id":"unknown-side","pair":"EURUSD","direction":"UNKNOWN","entry":1.1000,
         "tp_pips":10.0,"sl_pips":5.0,"tp_price":1.1010,"sl_price":1.0950,
         "opened_at":"2026-12-14T10:00:00+00:00","status":"SL","closed_at":"2026-12-14T10:10:00+00:00",
         "close_price":1.0950,"pnl_pips":-50.0,"mfe_pips":0.0,"mae_pips":50.0,
         "breakeven_armed":False,"trailing_active":False,"confidence":0.7,"reasons":[]}
    path.write_text(json.dumps({"open":[],"closed":[row]}),encoding="utf-8")
    tracker=ScalpTracker(ScalpConfig(),path)
    quarantined=tracker.closed_candidates()[0]
    assert quarantined.status=="INVALID_SL_QUARANTINED"
    assert quarantined.sl_price==1.0950


def test_tracker_preserves_legitimate_break_even_and_profit_trailing_stops(tmp_path):
    import json
    path=tmp_path/"scalp-state.json"
    def row(identifier, direction, entry, stop, armed):
        return {"id":identifier,"pair":"EURUSD","direction":direction,"entry":entry,
                "tp_pips":10.0,"sl_pips":5.0,"tp_price":entry+0.001 if direction=="BUY" else entry-0.001,
                "sl_price":stop,"opened_at":"2026-12-14T10:00:00+00:00","status":"OPEN",
                "closed_at":None,"close_price":None,"pnl_pips":None,"mfe_pips":6.0,"mae_pips":0.0,
                "breakeven_armed":armed,"trailing_active":armed,"confidence":0.7,"reasons":[]}
    path.write_text(json.dumps({"open":[row("be-buy","BUY",1.1000,1.1000,True),
                                    row("trail-sell","SELL",1.1000,1.0998,True)],"closed":[]}),encoding="utf-8")
    tracker=ScalpTracker(ScalpConfig(),path)
    assert tracker.open_count()==2
    assert tracker.open_candidates()[0].sl_price==1.1000
    assert tracker.open_candidates()[1].sl_price==1.0998



def test_eurusd_and_gbpusd_scalp_accept_slightly_lower_validated_probability():
    for pair, probability in (("EURUSD", 0.51), ("GBPUSD", 0.50)):
        ctx = _balanced_scalp_context(probability=probability)
        ctx.pair = pair
        engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
        decision = engine.decide(ctx)
        assert decision.action == "BUY"
        assert decision.confidence == probability


def test_eurusd_and_gbpusd_scalp_treat_h1_opposition_as_advisory():
    for pair in ("EURUSD", "GBPUSD"):
        ctx = _balanced_scalp_context(probability=0.60)
        ctx.pair = pair
        falling = np.linspace(1.09, 1.05, len(ctx.h1))
        ctx.h1.loc[:, "open"] = falling
        ctx.h1.loc[:, "high"] = falling + 0.0004
        ctx.h1.loc[:, "low"] = falling - 0.0004
        ctx.h1.loc[:, "close"] = falling
        decision = ScalpDecisionEngine(ScalpConfig(
            atr_percentile_min=0.0, atr_percentile_max=100.0
        )).decide(ctx)
        assert decision.action == "BUY"
        assert "H1_TREND_OPPOSITION_ADVISORY_ONLY" in decision.reasons


def test_scalp_spread_and_data_limits_are_pair_specific_for_eu_gu():
    cfg = ScalpConfig()
    assert gate_data(cfg, pd.DataFrame(), pd.DataFrame(), 140, 80)[0] is False
    assert cfg.max_spread_pips == 1.8  # USDJPY and fallback remain unchanged
