from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_quant_dashboard_keeps_two_fx_pairs_and_professional_pair_and_dxy_charts():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert 'value="EURUSD"' in html and 'value="GBPUSD"' in html
    assert 'id="dxyChartOutput"' in html
    assert "renderProCandleChart('dxyChartOutput'" in js
    assert "SMA 20 / SMA 50" in js
    assert "MACD 12 / 26 / 9" in js
    assert "RSI 14" in js


def test_quant_news_ui_scopes_events_and_schedules_native_pre_release_alerts():
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert "function renderNewsPage(data)" in js
    assert "['USD','EUR','GBP']" in js
    assert "windows=[480,60,30,5,2]" in js
    assert "bridge.scheduleNotification(fireAt" in js
    assert "به‌تنهایی سیگنال را مسدود نمی‌کند" in js


def test_quant_bundle_version_is_bumped_for_new_fx_moe_release():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "elia-quant-android.yml").read_text(encoding="utf-8")
    assert "1.3.0" in html
    assert "PfxVersionCode=13" in workflow
    assert "PfxVersionName=1.3.0" in workflow


def test_live_signals_expose_independent_motor_ids_and_shadow_quality():
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert "function motorCode(x)" in js
    assert "Q-MOE" in js
    assert "diagnostic_score" in js
    assert "engine_stats" in js
    assert "tp3_completion_rate_pct" in js
    assert "HMM-SWING" in js
    assert "FM-CANDLE" in js
    assert "NEWS-IMPACT" in js
