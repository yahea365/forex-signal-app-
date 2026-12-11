from __future__ import annotations

from elia_eight_core import attach_eight_core


def test_eight_core_attaches_all_eight_without_turning_research_into_votes(monkeypatch):
    import probabilistic_forecast_v1
    import elia_predictive_ai_v1

    monkeypatch.setattr(probabilistic_forecast_v1, "forecast_snapshot", lambda _s: {
        "state": "AVAILABLE", "symbols": {"EURUSD": {
            "state": "FORECAST_AVAILABLE", "calibration": "NOT_CALIBRATED",
            "horizons": {"6h": {"status": "RESEARCH_ONLY_UNCALIBRATED"}},
        }},
    })
    monkeypatch.setattr(elia_predictive_ai_v1, "predictive_ai_snapshot", lambda _s: {
        "state": "AVAILABLE", "symbols": {"EURUSD": {
            "state": "SILENCE", "horizons": {}, "reversal_risk_pct": 35,
        }},
    })
    symbols = {"EURUSD": {
        "signals": [{"engine": "SCALP", "direction": "BUY"}],
        "engine_diagnostics": {"SCALP": {"status": "SIGNAL"}},
    }}
    summary = attach_eight_core(
        symbols, {"bars": {}},
        {"ready": True, "trend": "SELL", "source": "test"},
        {"EURUSD": {"ready": True, "state": {"status": "CLEAR"}, "source": "test"}},
    )
    panel = symbols["EURUSD"]["eight_core"]
    assert summary["core_count"] == 8
    assert summary["connected_core_count"] == 8
    assert len(panel["cores"]) == 8
    assert panel["research_forecasts_vote"] is False
    assert panel["macro_and_news_vote"] is False
    assert panel["execution_enabled"] is False
    assert 0 <= panel["ready_core_count"] <= 8
    assert symbols["EURUSD"]["research_forecasts"]["probabilistic"]["calibration"] == "NOT_CALIBRATED"


def test_eight_core_fails_closed_when_forecast_engines_raise(monkeypatch):
    import probabilistic_forecast_v1
    import elia_predictive_ai_v1

    def fail(_snapshot):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(probabilistic_forecast_v1, "forecast_snapshot", fail)
    monkeypatch.setattr(elia_predictive_ai_v1, "predictive_ai_snapshot", fail)
    symbols = {"GBPUSD": {"signals": [], "engine_diagnostics": {}}}
    attach_eight_core(symbols, {}, {"ready": False}, {"GBPUSD": {"ready": False}})
    panel = symbols["GBPUSD"]["eight_core"]
    assert len(panel["cores"]) == 8
    assert panel["cores"][4]["status"] == "WAIT"
    assert panel["cores"][5]["status"] == "SILENCE"
    assert panel["execution_enabled"] is False



def test_global_ready_core_count_counts_unique_motors_not_symbol_observations(monkeypatch):
    import probabilistic_forecast_v1
    import elia_predictive_ai_v1

    monkeypatch.setattr(probabilistic_forecast_v1, "forecast_snapshot", lambda _s: {
        "state": "AVAILABLE", "symbols": {
            "EURUSD": {"state": "AVAILABLE", "horizons": {}},
            "GBPUSD": {"state": "AVAILABLE", "horizons": {}},
        },
    })
    monkeypatch.setattr(elia_predictive_ai_v1, "predictive_ai_snapshot", lambda _s: {
        "state": "AVAILABLE", "symbols": {
            "EURUSD": {"state": "AVAILABLE", "horizons": {}},
            "GBPUSD": {"state": "AVAILABLE", "horizons": {}},
        },
    })
    symbols = {}
    for pair in ("EURUSD", "GBPUSD"):
        symbols[pair] = {
            "signals": [{"engine": name, "direction": "BUY"} for name in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL")],
            "engine_diagnostics": {},
        }
    summary = attach_eight_core(
        symbols, {"bars": {}},
        {"ready": True, "trend": "UNKNOWN"},
        {pair: {"ready": True, "state": {"status": "CLEAR"}} for pair in symbols},
    )
    assert summary["ready_core_count"] == 8
    assert summary["ready_core_observations_total"] == 16
