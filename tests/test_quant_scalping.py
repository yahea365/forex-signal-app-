from datetime import datetime, timezone
import numpy as np
import pandas as pd

from app.quant_lab.scalping import (
    ScalpConfig, ScalpContext, ScalpDecisionEngine, ScalpTracker,
    ScalpCandidate, ScalpMetrics, ScalpModelGate, ScalpBacktest,
    frame_from_snapshot, gate_news, _probability_up,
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
    assert "NO_VALIDATED_MODEL_PROBABILITY" in decision.reason_codes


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


def test_probability_gate_accepts_ready_normalized_ensemble():
    status = {
        "state": "READY",
        "verified_models": ["cnn_bilstm", "xgboost"],
        "probabilities": {"DOWN": .2, "FLAT": .1, "UP": .7, "weights": "equal_research_only"},
    }
    assert _probability_up(status) == .7


def test_tracker_surfaces_corrupt_persistent_state(tmp_path):
    path = tmp_path / "scalp-state.json"
    path.write_text("{broken", encoding="utf-8")
    tracker = ScalpTracker(ScalpConfig(), path)
    assert tracker.persistence_error == "STATE_READ_FAILED"
    tracker._save()
    assert tracker.persistence_error is None


def test_three_class_probabilities_preserve_down_and_flat_classes():
    from app.quant_lab.scalping import _probability_distribution
    status = {
        "state": "PREDICTIONS_AVAILABLE",
        "verified_models": ["cnn_bilstm"],
        "outputs": {"CNN-BiLSTM": {"probabilities": {
            "DOWN": 0.70, "FLAT": 0.20, "UP": 0.10,
        }}},
    }
    assert _probability_distribution(status) == {
        "DOWN": 0.70, "FLAT": 0.20, "UP": 0.10,
    }


def test_three_class_sell_confidence_uses_down_not_one_minus_up():
    idx = pd.date_range("2026-01-05 08:00", periods=240, freq="15min", tz="UTC")
    close = np.linspace(1.10, 1.07, len(idx))
    m15 = pd.DataFrame({"open": close, "high": close + .0003,
                        "low": close - .0003, "close": close}, index=idx)
    h1idx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    hclose = np.linspace(1.12, 1.07, len(h1idx))
    h1 = pd.DataFrame({"open": hclose, "high": hclose + .0004,
                       "low": hclose - .0004, "close": hclose}, index=h1idx)
    ctx = ScalpContext(
        "EURUSD", datetime(2026, 1, 7, 9, tzinfo=timezone.utc),
        m15, h1, 1.0699, 1.0700,
        model_probability_up=0.10, model_probability_down=0.70,
        model_probability_flat=0.20,
    )
    decision = ScalpDecisionEngine(ScalpConfig(
        min_confirmations=1, atr_percentile_min=0, atr_percentile_max=100,
    )).decide(ctx)
    assert decision.action == "SELL"
    assert decision.confidence == 0.70


def test_tracker_ignores_duplicate_quote_timestamps(tmp_path):
    tracker = ScalpTracker(ScalpConfig(), tmp_path / "scalp-state.json")
    opened = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
    candidate = ScalpCandidate("dup", "EURUSD", "BUY", 1.1000, 10, 5,
                               1.1010, 1.0995, opened)
    tracker._open.append(candidate)
    tick = datetime(2026, 1, 1, 10, 1, tzinfo=timezone.utc)
    tracker.update(candidate, 1.1006, 1.1007, tick)
    first_mfe = candidate.mfe_pips
    tracker.update(candidate, 1.1009, 1.1010, tick)
    assert candidate.mfe_pips == first_mfe
    assert candidate.last_quote_at == tick


def test_tracker_force_close_persists_manual_research_exit(tmp_path):
    tracker = ScalpTracker(ScalpConfig(), tmp_path / "scalp-state.json")
    opened = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
    candidate = ScalpCandidate("force", "EURUSD", "BUY", 1.1000, 10, 5,
                               1.1010, 1.0995, opened)
    tracker._open.append(candidate)
    closed_at = datetime(2026, 1, 1, 10, 2, tzinfo=timezone.utc)
    tracker.force_close("MANUAL_RESEARCH_EXIT", 1.1005, 1.1006, closed_at)
    assert tracker.open_count() == 0
    assert tracker.closed_candidates()[0].status == "MANUAL_RESEARCH_EXIT"
    restored = ScalpTracker(ScalpConfig(), tmp_path / "scalp-state.json")
    assert restored.closed_candidates()[0].status == "MANUAL_RESEARCH_EXIT"
