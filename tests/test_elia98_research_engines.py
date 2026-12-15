import math
from datetime import datetime, timezone

from app.quant_lab.elia98.research_engines import ENGINE_SPECS, run_research_engines


def valid_snapshot():
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    frames = {}
    for frame, duration in (("M5", 300_000), ("H1", 3_600_000), ("H4", 14_400_000)):
        bars = []
        for i in range(160):
            close = 1.08 + i * 0.00002 + math.sin(i / 5) * 0.00004
            bars.append({
                "ts": now - (160-i) * duration,
                "open": close - 0.00001, "high": close + 0.00008,
                "low": close - 0.00008, "close": close, "complete": True,
            })
        frames[frame] = bars
    return {
        "data_valid": True, "snapshot_id": "unit-test-snapshot",
        "bars": {symbol: frames for symbol in ("EURUSD", "GBPUSD")},
    }


def test_all_eight_research_engines_produce_48_independent_slots():
    outputs = run_research_engines(valid_snapshot())
    assert len(ENGINE_SPECS) == 8
    assert len(outputs) == 48
    assert len({(x["engine_id"], x["symbol"], x["horizon"]) for x in outputs}) == 48
    assert all(x["implementation_status"] == "IMPLEMENTED_RESEARCH_DIAGNOSTIC" for x in outputs)
    assert all(x["scientific_status"] == "NOT_VALIDATED" for x in outputs)
    assert all(x["historical_method_mapping"] == "NONE_CLAIMED" for x in outputs)
    assert all(x["execution_enabled"] is False and x["read_only"] is True for x in outputs)


def test_invalid_or_incomplete_snapshot_fails_closed():
    outputs = run_research_engines({"data_valid": False})
    assert len(outputs) == 48
    assert all(x["state"] == "WAIT" for x in outputs)
    broken = valid_snapshot()
    broken["bars"]["EURUSD"]["M5"][10]["complete"] = False
    outputs = run_research_engines(broken)
    eur_scalp = [x for x in outputs if x["symbol"] == "EURUSD" and x["horizon"] == "SCALP"]
    assert all(x["state"] == "WAIT" for x in eur_scalp)


def test_statistical_baseline_quantiles_are_ordered_and_not_probability_claims():
    outputs = run_research_engines(valid_snapshot())
    rows = [x for x in outputs if x["engine_id"] == "E6"]
    assert len(rows) == 6
    for row in rows:
        q = row["next_bar_baseline"]["price_quantiles"]
        assert 0 < q["q05"] <= q["q50"] <= q["q95"]
        assert row["next_bar_baseline"]["calibration_status"] == "NOT_CALIBRATED"


def test_wavelet_and_turning_outputs_are_explicitly_heuristic():
    outputs = run_research_engines(valid_snapshot())
    wavelet = [x for x in outputs if x["engine_id"] == "E3"]
    turning = [x for x in outputs if x["engine_id"] == "E4"]
    assert all(x["wavelet"]["predictive_validity"] == "NOT_ESTABLISHED" for x in wavelet)
    assert all(x["turning_risk"]["score_type"] == "HEURISTIC_UNCALIBRATED_NOT_PROBABILITY" for x in turning)


def test_cross_market_engine_does_not_claim_causality_without_aligned_dxy():
    outputs = run_research_engines(valid_snapshot())
    rows = [x for x in outputs if x["engine_id"] == "E7"]
    assert all(x["cross_market"]["dxy_return_correlation"] is None for x in rows)
    assert all(x["cross_market"]["relationship_status"] == "ASSOCIATION_ONLY_NOT_CAUSAL" for x in rows)


def test_research_engine_api_is_read_only_and_returns_all_slots_when_data_is_unavailable():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.quant_lab.elia98.router import router

    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/api/elia98/research-engines")
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine_count"] == 8
    assert payload["output_count"] == 48
    assert payload["state"] == "WAIT_DATA"
    assert payload["execution_enabled"] is False
    assert payload["can_modify_elia_quant_signals"] is False
    assert all(item["state"] == "WAIT" for item in payload["outputs"])



def test_malformed_snapshot_shapes_fail_closed_without_raising():
    for snapshot in (
        {"data_valid": True, "bars": []},
        {"data_valid": True, "bars": {"EURUSD": []}},
        {"data_valid": True, "bars": {"EURUSD": "not-a-frame-map"}},
        {"data_valid": True, "bars": {"EURUSD": {"M5": "not-a-list"}}},
    ):
        outputs = run_research_engines(snapshot)
        assert len(outputs) == 48
        assert all(item["state"] == "WAIT" for item in outputs)


def test_statistical_engine_emits_causal_multi_step_path_quantiles():
    outputs = run_research_engines(valid_snapshot())
    expected = {"SCALP": 12, "SWING": 8, "MULTI_DAY": 5}
    rows = [x for x in outputs if x["engine_id"] == "E6"]
    assert len(rows) == 6
    for row in rows:
        path = row["probabilistic_price_path"]
        assert path["steps"] == expected[row["horizon"]]
        assert len(path["path_quantiles"]) == path["steps"]
        assert path["calibration_status"] == "NOT_CALIBRATED"
        assert path["not_a_turning_point_distribution"] is True
        assert all(point["q05"] <= point["q50"] <= point["q95"] for point in path["path_quantiles"])


def test_turning_point_engine_reports_structural_zones_without_fake_timing_or_probability():
    outputs = run_research_engines(valid_snapshot())
    rows = [x for x in outputs if x["engine_id"] == "E4"]
    assert len(rows) == 6
    for row in rows:
        zones = row["turning_point_candidates"]
        assert zones["top_price_zone"]["lower"] <= zones["top_price_zone"]["upper"]
        assert zones["bottom_price_zone"]["lower"] <= zones["bottom_price_zone"]["upper"]
        assert zones["time_to_turn"] is None
        assert zones["probability"] is None
        assert zones["time_estimation_status"] == "NOT_ESTIMATED_NO_VALIDATED_TIME_MODEL"
