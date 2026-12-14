from app.quant_lab.api import _attach_quality_diagnostics


def test_usdjpy_score_is_displayed_as_motor_strength_not_probability(monkeypatch):
    import app.quant_lab.api as api

    monkeypatch.setattr(api.time, "time", lambda: 1_800_000_000.0)
    analysis = {
        "symbols": {
            "USDJPY": {
                "signals": [{
                    "symbol": "USDJPY",
                    "source": "USDJPY_SIX_MOTOR_RESEARCH",
                    "score": 5.0,
                    "engine_score_raw": 1.0,
                    "score_kind": "ENGINE_STRENGTH_UNCALIBRATED",
                    "score_scale_max": 5.0,
                }]
            }
        }
    }
    result = _attach_quality_diagnostics(analysis)
    signal = result["symbols"]["USDJPY"]["signals"][0]
    assert signal["score_display"]["display"] == (
        "5.00 / 5.00 · قدرت موتور (مقیاس پژوهشی؛ نه احتمال برد)"
    )
    assert signal["score_display"]["confidence_pct"] is None
    assert signal["score_display"]["is_probability"] is False
    assert signal["engine_score_raw"] == 1.0
