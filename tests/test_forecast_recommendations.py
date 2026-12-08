from app.forecast_recommendations import statistical_recommendation, ai_recommendation

def test_statistical_forecast_waits_without_clear_edge():
    result=statistical_recommendation({"model_probability_up_pct":52,"model_probability_down_pct":40,
        "model_probability_flat_pct":8,"model_quality_score":70,"regime":"TREND"})
    assert result["action"]=="WAIT"
    assert result["executable"] is False

def test_statistical_forecast_does_not_show_direction_before_calibration():
    result=statistical_recommendation({"model_probability_up_pct":68,"model_probability_down_pct":20,
        "model_probability_flat_pct":12,"model_quality_score":70,"regime":"TREND",
        "calibration":"COLLECTING","calibration_samples":0})
    assert result["action"]=="WAIT"

def test_ai_requires_validation_edge_and_low_reversal_risk():
    h={"state":"PREDICTION","probability_up_pct":65,"probability_down_pct":20,
       "probability_flat_pct":15,"validation_accuracy_pct":60,"validation_baseline_pct":55}
    assert ai_recommendation(h,25)["action"]=="BUY"
    assert ai_recommendation(h,75)["action"]=="WAIT"
