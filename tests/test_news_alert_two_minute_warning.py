from pathlib import Path


def test_high_impact_news_alerts_include_two_minute_native_and_immediate_window():
    html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert html.count("{ms:2*60_000,label:'۲ دقیقه'}") == 2
    assert "if(left<=2*60_000&&left>2*60_000-6*60_000)stage=windows[3]" in html
    assert "bridge.scheduleNotification(fireAt,title,body,key)" in html
    assert "۸ ساعت، ۱ ساعت، ۳۰ دقیقه و ۲ دقیقه قبل" in html


def test_existing_high_impact_news_warning_windows_are_preserved():
    html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(encoding="utf-8")
    for label in ("۸ ساعت", "۱ ساعت", "۳۰ دقیقه", "۲ دقیقه"):
        assert f"label:'{label}'" in html
