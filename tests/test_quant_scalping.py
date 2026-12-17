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


def test_news_gate_parses_epoch_milliseconds_without_false_non_block():
    cfg = ScalpConfig(news_blackout_minutes=30)
    now = datetime.fromtimestamp(1760000000, tz=timezone.utc)
    event = {"impact": "high", "event_at_ms": 1760000600000}
    assert gate_news(cfg, now, [event]) == (False, "NEWS_BLACKOUT")


def test_backtest_net_metrics_are_unavailable_when_broker_costs_are_missing():
    from app.quant_lab.scalping import ScalpDecision, ScalpTarget

    class AlwaysBuy:
        def __init__(self):
            self.used = False

        def decide(self, ctx):
            if self.used:
                return ScalpDecision("NO_TRADE", "EURUSD", 0.0)
            self.used = True
            entry = ctx.ask
            target = ScalpTarget(5.0, 5.0, entry, "BUY",
                                 entry + 0.0005, entry - 0.0005)
            return ScalpDecision("BUY", "EURUSD", 0.7, target=target)

    idx = pd.date_range("2026-01-05 08:00", periods=210, freq="15min", tz="UTC")
    close = np.full(len(idx), 1.1000)
    m15 = pd.DataFrame({"open": close, "high": close + 0.0001,
                        "low": close - 0.0001, "close": close}, index=idx)
    m15.iloc[201, m15.columns.get_loc("open")] = 1.1005
    m15.iloc[201, m15.columns.get_loc("high")] = 1.1020
    hidx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.full(len(hidx), 1.1000)
    h1 = pd.DataFrame({"open": hclose, "high": hclose + 0.0002,
                       "low": hclose - 0.0002, "close": hclose}, index=hidx)
    probs = pd.DataFrame({"DOWN": 0.2, "FLAT": 0.2, "UP": 0.6}, index=idx)

    backtest = ScalpBacktest(ScalpConfig())
    backtest.engine = AlwaysBuy()
    missing = backtest.run("EURUSD", m15, h1, probs)
    assert missing["n"] == 1
    assert missing["mean_gross_pnl_pips"] is not None
    assert missing["mean_pnl_pips"] is None
    assert missing["expectancy_pips"] is None
    assert missing["net_metrics_state"] == "UNAVAILABLE_MISSING_COMMISSION_SLIPPAGE_OR_SWAP"
    assert missing["trade_ledger"][0]["entry_price"] == 1.10054
    assert missing["trade_ledger"][0]["symbol"] == "EURUSD"
    assert missing["trade_ledger"][0]["direction"] == "BUY"
    assert missing["trade_ledger"][0]["decision_confidence_heuristic"] == 0.7
    assert missing["trade_ledger"][0]["stop_price"] < missing["trade_ledger"][0]["entry_price"]
    assert missing["trade_ledger"][0]["entry_spread_pips"] == 0.8
    assert missing["trade_ledger"][0]["exit_time"]

    backtest.engine = AlwaysBuy()
    complete = backtest.run("EURUSD", m15, h1, probs,
                            commission_pips=0.2, slippage_pips=0.1, swap_pips=0.0)
    assert complete["net_metrics_state"] == "AVAILABLE"
    assert complete["expectancy_pips"] is not None
    assert complete["cost_inputs"]["swap_pips_round_trip"] == 0.0
    assert complete["fill_model"] == "FIXED_SPREAD_ASSUMPTION"


def test_news_gate_only_blocks_upcoming_high_impact():
    cfg = ScalpConfig(news_blackout_minutes=30)
    now = datetime(2026,1,1,10,tzinfo=timezone.utc)
    assert gate_news(cfg, now, [{"impact":"high","time_utc":"2026-01-01T10:10:00+00:00"}])[0] is False
    assert gate_news(cfg, now, [{"impact":"high","time_utc":"2026-01-01T09:55:00+00:00"}])[0] is True



def test_session_news_spread_and_volatility_are_advisories_not_candidate_deletion():
    ctx = _balanced_scalp_context(probability=0.60)
    ctx.now_utc = datetime(2026, 1, 7, 22, 10, tzinfo=timezone.utc)
    ctx.upcoming_events = [{"impact": "high", "time_utc": "2026-01-07T22:20:00+00:00"}]
    ctx.bid, ctx.ask = 1.07970, 1.08000  # 3.0 pips: above the reference spread.
    engine = ScalpDecisionEngine(ScalpConfig(
        atr_percentile_min=0.0, atr_percentile_max=0.0
    ))
    decision = engine.decide(ctx)
    assert decision.action == "BUY"
    assert decision.target is not None
    assert {"SESSION_CONTEXT_REVIEW", "HIGH_IMPACT_NEWS_CONTEXT_REVIEW",
            "SPREAD_COST_REVIEW", "VOLATILITY_CONTEXT_REVIEW",
            "TP_SPREAD_ECONOMICS_REVIEW"}.issubset(set(decision.reason_codes))
    assert decision.ctx_snapshot["risk_budget_multiplier"] == 0.5
    assert decision.ctx_snapshot["execution_enabled"] is False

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


def test_tracker_rejects_non_finite_quotes_without_mutating_candidate(tmp_path):
    tracker = ScalpTracker(ScalpConfig(), tmp_path / "state.json")
    opened = datetime(2026,1,1,10,tzinfo=timezone.utc)
    candidate = ScalpCandidate("finite","EURUSD","BUY",1.1000,5,5,1.1005,1.0995,opened)
    tracker._open.append(candidate)
    tracker.update(candidate, float("inf"), float("inf"),
                   datetime(2026,1,1,10,1,tzinfo=timezone.utc))
    assert candidate.status == "OPEN"
    assert candidate.mfe_pips == 0.0
    assert candidate.mae_pips == 0.0
    assert tracker.open_count() == 1


def test_metrics_include_realized_pnl():
    c = ScalpCandidate("id","EURUSD","BUY",1.1,5,5,1.1005,1.0995,
                       datetime(2026,1,1,tzinfo=timezone.utc),
                       status="TP", pnl_pips=5.0)
    summary = ScalpMetrics.summary([c])
    assert summary["expectancy_pips"] == 5.0
    assert summary["tp_rate"] == 1.0


def test_model_gate_reports_positive_class_prevalence_not_trade_win_rate():
    y = np.array([0, 1] * 250)
    p = np.where(y == 1, 0.9, 0.1)
    result = ScalpModelGate(ScalpConfig(
        model_min_positive_class_rate=0.45
    )).check(y, p)
    assert result["approved"] is True
    assert result["positive_class_rate"] == 0.5
    assert result["positive_class_count"] == 250
    assert result["negative_class_count"] == 250
    assert "win_rate" not in result


def test_model_gate_legacy_win_rate_alias_does_not_gate_class_prevalence():
    y = np.array([0, 1] * 250)
    p = np.where(y == 1, 0.9, 0.1)
    result = ScalpModelGate(ScalpConfig(
        model_min_win_rate=0.55
    )).check(y, p)
    assert result["approved"] is True
    assert result["positive_class_rate"] == 0.5
    assert "POSITIVE_CLASS_RATE_LOW" not in result["reasons"]


def test_model_gate_rejects_small_or_invalid_oos_sample():
    gate = ScalpModelGate()
    assert gate.check(np.array([0,1]), np.array([.2,.8]))["approved"] is False
    assert gate.check(np.array([0,1,0]), np.array([.2,float("nan"),.4]))["approved"] is False


def test_model_gate_rejects_fractional_labels_before_integer_cast():
    y = np.array([0.0, 1.0] * 249 + [0.9, 1.0])
    p = np.where(y >= 0.95, 0.9, 0.1)
    result = ScalpModelGate().check(y, p)
    assert result["approved"] is False
    assert result["reason"] == "INVALID_LABELS_OR_PROBABILITIES"


def test_model_gate_rejects_non_vector_inputs():
    y = np.array([[0, 1]] * 250)
    p = np.array([[0.1, 0.9]] * 250)
    result = ScalpModelGate().check(y, p)
    assert result["approved"] is False
    assert result["reason"] == "OOS_SAMPLE_COUNT_INVALID"


def test_frame_from_snapshot_sorts_and_deduplicates():
    rows = [{"ts":2000,"open":1.1,"high":1.2,"low":1.0,"close":1.15},
            {"ts":1000,"open":1.0,"high":1.1,"low":.9,"close":1.05},
            {"ts":1000,"open":1.0,"high":1.1,"low":.9,"close":1.04}]
    frame = frame_from_snapshot(rows)
    assert len(frame) == 2
    assert frame.index.is_monotonic_increasing



def test_scalp_snapshot_requires_explicitly_closed_candles_and_excludes_open_bar():
    from app.quant_lab.scalping import frame_from_snapshot
    now_ms = 1_767_800_000_000
    rows = [
        {"ts": now_ms - 1_800_000, "open": 1.1, "high": 1.101,
         "low": 1.099, "close": 1.1005, "complete": True},
        {"ts": now_ms - 900_000, "open": 1.1005, "high": 1.102,
         "low": 1.100, "close": 1.101, "complete": True},
        {"ts": now_ms, "open": 1.101, "high": 1.103,
         "low": 1.100, "close": 1.102, "complete": True},
        {"ts": now_ms - 2_700_000, "open": 1.1, "high": 1.101,
         "low": 1.099, "close": 1.1005},  # no explicit completion marker
    ]
    frame = frame_from_snapshot(rows, now_ms=now_ms, timeframe="M15")
    assert len(frame) == 2
    assert frame.index.is_monotonic_increasing
    assert frame.index[-1].value // 1_000_000 == now_ms - 900_000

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
    assert cfg.min_probability == 0.56
    assert cfg.max_probability == 0.44
    assert cfg.min_confirmations == 1
    assert cfg.atr_percentile_min == 5.0
    assert cfg.atr_percentile_max == 95.0
    assert cfg.max_spread_pips == 1.5
    assert cfg.min_tp_to_spread_ratio == 4.0
    assert cfg.min_candles_m15 == 200
    assert cfg.min_candles_h1 == 100
    assert cfg.max_nan_ratio == 0.01


def test_scalp_session_tracks_dst_aware_london_and_new_york_hours():
    cfg = ScalpConfig()
    assert gate_session(cfg, datetime(2026, 1, 7, 18, 0, tzinfo=timezone.utc)) == (True, "")
    assert gate_session(cfg, datetime(2026, 1, 7, 20, 0, tzinfo=timezone.utc)) == (True, "")
    allowed, reason = gate_session(cfg, datetime(2026, 1, 7, 22, 0, tzinfo=timezone.utc))
    assert allowed is False
    assert reason == "OUT_OF_SESSION"


def test_scalp_session_keeps_explicit_fixed_utc_override_compatible():
    cfg = ScalpConfig(session_policy="FIXED_UTC")
    assert gate_session(cfg, datetime(2026, 1, 7, 19, 59, tzinfo=timezone.utc)) == (True, "")
    assert gate_session(cfg, datetime(2026, 1, 7, 20, 0, tzinfo=timezone.utc)) == (False, "OUT_OF_SESSION")


def test_low_confidence_wait_keeps_actual_probability_visible():
    engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
    decision = engine.decide(_balanced_scalp_context(probability=0.55))
    assert decision.action == "NO_TRADE"
    assert decision.reason_codes == ["LOW_DIRECTIONAL_PROBABILITY"]
    assert decision.confidence == 0.55
    assert decision.ctx_snapshot["probability_is_signal"] is False


def test_one_independent_confirmation_is_enough_after_probability_and_h1_gates():
    engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
    decision = engine.decide(_balanced_scalp_context(probability=0.60))
    assert decision.action == "BUY"
    assert decision.confidence == 0.60
    assert decision.ctx_snapshot["confirmations"] >= 1


def test_h1_opposition_is_context_not_a_hard_veto():
    ctx = _balanced_scalp_context(probability=0.60)
    # Keep M15 bullish while making H1 bearish: this is a pullback/transition candidate.
    hclose = np.linspace(1.09, 1.05, len(ctx.h1))
    ctx.h1.loc[:, "open"] = hclose
    ctx.h1.loc[:, "high"] = hclose + .0004
    ctx.h1.loc[:, "low"] = hclose - .0004
    ctx.h1.loc[:, "close"] = hclose
    engine = ScalpDecisionEngine(ScalpConfig(atr_percentile_min=0.0, atr_percentile_max=100.0))
    decision = engine.decide(ctx)
    assert decision.action == "BUY"
    assert decision.ctx_snapshot["h1_alignment"] is False
    assert "H1_TREND_OPPOSITION_REVIEW" in decision.reasons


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


def test_backtest_stop_gap_uses_worse_executable_open_fill():
    from app.quant_lab.scalping import ScalpDecision, ScalpTarget

    class AlwaysBuy:
        def __init__(self):
            self.used = False

        def decide(self, ctx):
            if self.used:
                return ScalpDecision("NO_TRADE", "EURUSD", 0.0)
            self.used = True
            entry = ctx.ask
            target = ScalpTarget(5.0, 5.0, entry, "BUY",
                                 entry + 0.0005, entry - 0.0005)
            return ScalpDecision("BUY", "EURUSD", 0.7, target=target)

    idx = pd.date_range("2026-01-05 08:00", periods=207, freq="15min", tz="UTC")
    close = np.full(len(idx), 1.1000)
    m15 = pd.DataFrame({"open": close, "high": close + 0.0001,
                        "low": close - 0.0001, "close": close}, index=idx)
    m15.iloc[202, m15.columns.get_loc("open")] = 1.0990
    m15.iloc[202, m15.columns.get_loc("high")] = 1.1002
    m15.iloc[202, m15.columns.get_loc("low")] = 1.0988
    m15.iloc[202, m15.columns.get_loc("close")] = 1.0992
    hidx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.full(len(hidx), 1.1000)
    h1 = pd.DataFrame({"open": hclose, "high": hclose + 0.0002,
                       "low": hclose - 0.0002, "close": hclose}, index=hidx)
    probs = pd.DataFrame({"DOWN": 0.2, "FLAT": 0.2, "UP": 0.6}, index=idx)
    backtest = ScalpBacktest(ScalpConfig())
    backtest.engine = AlwaysBuy()
    result = backtest.run("EURUSD", m15, h1, probs,
                          commission_pips=0.0, slippage_pips=0.0)
    assert result["n"] == 1
    assert result["sl_rate"] == 1.0
    assert result["mean_gross_pnl_pips"] < -5.0


def test_backtest_right_censors_open_positions_at_dataset_edge():
    from app.quant_lab.scalping import ScalpDecision, ScalpTarget

    class AlwaysBuy:
        def decide(self, ctx):
            entry = ctx.ask
            return ScalpDecision("BUY", "EURUSD", 0.7, target=ScalpTarget(
                5.0, 5.0, entry, "BUY", entry + 0.0005, entry - 0.0005))

    idx = pd.date_range("2026-01-05 08:00", periods=202, freq="15min", tz="UTC")
    close = np.full(len(idx), 1.1000)
    m15 = pd.DataFrame({"open": close, "high": close + .0001,
                        "low": close - .0001, "close": close}, index=idx)
    hidx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.full(len(hidx), 1.1000)
    h1 = pd.DataFrame({"open": hclose, "high": hclose + .0002,
                       "low": hclose - .0002, "close": hclose}, index=hidx)
    probs = pd.DataFrame({"DOWN": .2, "FLAT": .2, "UP": .6}, index=idx)
    backtest = ScalpBacktest(ScalpConfig())
    backtest.engine = AlwaysBuy()
    result = backtest.run("EURUSD", m15, h1, probs)
    assert result["n"] == 0
    assert result["censored_candidates"] == 1
    assert result["reason"] == "RIGHT_CENSORED_AT_DATASET_END"


def test_backtest_never_uses_probability_from_next_entry_bar():
    from app.quant_lab.scalping import ScalpDecision, ScalpTarget

    class AlwaysBuy:
        def decide(self, ctx):
            entry = ctx.ask
            return ScalpDecision("BUY", "EURUSD", .7, target=ScalpTarget(
                5., 5., entry, "BUY", entry + .0005, entry - .0005))

    idx = pd.date_range("2026-01-05 08:00", periods=202, freq="15min", tz="UTC")
    close = np.full(len(idx), 1.1)
    m15 = pd.DataFrame({"open": close, "high": close + .0001,
                        "low": close - .0001, "close": close}, index=idx)
    hidx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.full(len(hidx), 1.1)
    h1 = pd.DataFrame({"open": hclose, "high": hclose + .0002,
                       "low": hclose - .0002, "close": hclose}, index=hidx)
    probs = pd.DataFrame({"DOWN": [.2], "FLAT": [.2], "UP": [.6]}, index=[idx[201]])
    backtest = ScalpBacktest(ScalpConfig())
    backtest.engine = AlwaysBuy()
    result = backtest.run("EURUSD", m15, h1, probs)
    assert result["n"] == 0
    assert result["reason"] == "NO_QUALIFIED_TRADES"


def test_backtest_accepts_real_bid_ask_ohlc_and_uses_executable_sides():
    from app.quant_lab.scalping import ScalpDecision, ScalpTarget

    class AlwaysBuy:
        def __init__(self):
            self.used = False

        def decide(self, ctx):
            if self.used:
                return ScalpDecision("NO_TRADE", "EURUSD", 0.0)
            self.used = True
            entry = ctx.ask
            return ScalpDecision("BUY", "EURUSD", .7, target=ScalpTarget(
                5., 5., entry, "BUY", entry + .0005, entry - .0005))

    idx = pd.date_range("2026-01-05 08:00", periods=210, freq="15min", tz="UTC")
    mid = np.full(len(idx), 1.1)
    m15 = pd.DataFrame({"open": mid, "high": mid + .0001,
                        "low": mid - .0001, "close": mid}, index=idx)
    hidx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hc = np.full(len(hidx), 1.1)
    h1 = pd.DataFrame({"open": hc, "high": hc + .0002,
                       "low": hc - .0002, "close": hc}, index=hidx)
    quotes = pd.DataFrame(index=idx)
    for field in ("open", "high", "low", "close"):
        quotes[f"bid_{field}"] = m15[field] - .00005
        quotes[f"ask_{field}"] = m15[field] + .00005
    quotes.loc[idx[201], "bid_high"] = 1.1010
    quotes.loc[idx[201], "ask_high"] = 1.1011
    probs = pd.DataFrame({"DOWN": .2, "FLAT": .2, "UP": .6}, index=idx)
    backtest = ScalpBacktest(ScalpConfig())
    backtest.engine = AlwaysBuy()
    result = backtest.run("EURUSD", m15, h1, probs, bid_ask_bars=quotes,
                          commission_pips=.2, slippage_pips=.1, swap_pips=0.)
    assert result["n"] == 1
    assert result["fill_model"] == "HISTORICAL_BID_ASK_OHLC"
    assert result["net_metrics_state"] == "AVAILABLE"


def test_tracker_ignores_out_of_order_quote_timestamp(tmp_path):
    tracker = ScalpTracker(ScalpConfig(), tmp_path / "out-of-order.json")
    opened = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
    candidate = ScalpCandidate("ordered", "EURUSD", "BUY", 1.1, 5, 5,
                               1.1005, 1.0995, opened)
    tracker._open.append(candidate)
    tracker.update(candidate, 1.1006, 1.1007,
                   datetime(2026, 1, 1, 9, 59, tzinfo=timezone.utc))
    assert candidate.status == "OPEN"
    assert candidate.mfe_pips == 0.0
    assert tracker.open_count() == 1


def test_tracker_rejects_invalid_candidate_geometry(tmp_path):
    from app.quant_lab.scalping import ScalpDecision, ScalpTarget
    tracker = ScalpTracker(ScalpConfig(), tmp_path / "invalid-geometry.json")
    ctx = _balanced_scalp_context(probability=.6)
    target = ScalpTarget(5, 5, 1.08, "BUY", 1.079, 1.081)
    decision = ScalpDecision("BUY", "EURUSD", .6, target=target)
    assert tracker.open(decision, ctx) is None
    assert tracker.open_count() == 0


def test_tracker_force_close_rejects_crossed_or_nonfinite_quotes(tmp_path):
    tracker = ScalpTracker(ScalpConfig(), tmp_path / "force-close.json")
    opened = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
    candidate = ScalpCandidate("force", "EURUSD", "BUY", 1.1, 5, 5,
                               1.1005, 1.0995, opened)
    tracker._open.append(candidate)
    tracker.force_close("MANUAL", float("nan"), 1.1,
                        datetime(2026, 1, 1, 10, 1, tzinfo=timezone.utc))
    assert candidate.status == "OPEN"
    assert tracker.open_count() == 1


def test_scalp_engine_ignores_non_numeric_optional_base_score_without_crashing():
    ctx = _balanced_scalp_context(probability=.60)
    ctx.scalp_score = "not-a-number"
    decision = ScalpDecisionEngine(ScalpConfig(
        atr_percentile_min=0.0, atr_percentile_max=100.0)).decide(ctx)
    assert decision.action == "BUY"
    assert "BASE_ENGINE_AGREES" not in decision.reasons


def test_scalp_data_gate_rejects_missing_values_in_latest_indicator_window():
    ctx = _balanced_scalp_context(probability=.60)
    ctx.m15.iloc[-1, ctx.m15.columns.get_loc("close")] = np.nan
    ok, reason = gate_data(ScalpConfig(), ctx.m15, ctx.h1)
    assert not ok
    assert reason == "M15_LATEST_INDICATOR_WINDOW_INCOMPLETE"


def test_scalp_data_gate_requires_timezone_aware_datetime_index():
    ctx = _balanced_scalp_context(probability=.60)
    ctx.m15.index = pd.RangeIndex(len(ctx.m15))
    ok, reason = gate_data(ScalpConfig(), ctx.m15, ctx.h1)
    assert not ok
    assert reason == "M15_TIMESTAMP_INDEX_INVALID"
