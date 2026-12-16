from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app/quant_lab/mobile/static/yk65.js"
HTML = ROOT / "app/quant_lab/mobile/yk65.html"


def test_wavelet_chart_exposes_only_sub_30_minute_scales():
    source = JS.read_text(encoding="utf-8")
    assert "keys=[1,2]" in source
    assert "keys=[1,2,4,8]" not in source
    assert "پنجره‌های Haar برابر ۱۰ و ۲۰ دقیقه" in source
    assert "مقیاس‌های ۴۰ و ۸۰ دقیقه حذف شده‌اند" in source


def test_yk65_page_uses_cache_busted_wavelet_bundle():
    source = HTML.read_text(encoding="utf-8")
    assert "/static/yk65.js?v=0.3.8" in source
