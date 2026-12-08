from pathlib import Path


def test_forecast_panels_preserve_last_valid_cards_during_refresh():
    html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(encoding="utf-8")
    statistical = html.split("const forecastButton=", 1)[1].split("const predictiveButton=", 1)[0]
    predictive = html.split("const predictiveButton=", 1)[1].split("// Keep the calibration ledger", 1)[0]
    for handler in (statistical, predictive):
        before_request = handler.split("try{", 1)[0]
        assert "results.innerHTML=''" not in before_request
        assert "if(existing)existing.replaceWith(card);else results.appendChild(card)" in handler
        assert "آخرین پیش‌بینی معتبر حفظ شده است" in handler or "آخرین خروجی معتبر حفظ شده است" in handler
        assert "setTimeout" in handler


def test_forecast_panels_only_replace_each_symbol_when_fresh_valid_data_exists():
    html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "item.state==='FORECAST_AVAILABLE'" in html
    assert "Number(item.bars_used||0)>=520" in html
    assert "if(existing)continue" in html
