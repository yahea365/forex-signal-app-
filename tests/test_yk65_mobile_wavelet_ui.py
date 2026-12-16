from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app/quant_lab/mobile/static/yk65.js"
HTML = ROOT / "app/quant_lab/mobile/yk65.html"
DASHBOARD = ROOT / "app/quant_lab/mobile/index.html"


def test_wavelet_chart_exposes_only_sub_30_minute_scales():
    source = JS.read_text(encoding="utf-8")
    assert "keys=[1,2]" in source
    assert "keys=[1,2,4,8]" not in source
    assert "پنجره‌های Haar برابر ۱۰ و ۲۰ دقیقه" in source
    assert "مقیاس‌های ۴۰ و ۸۰ دقیقه حذف شده‌اند" in source


def test_yk65_page_uses_cache_busted_wavelet_bundle():
    source = HTML.read_text(encoding="utf-8")
    assert "/static/yk65.js?v=0.4.1" in source


def test_multilayer_forecast_charts_are_large_and_zoomable():
    source = HTML.read_text(encoding="utf-8")
    for frame in ("D1", "H4", "M15", "M5"):
        assert f'id="ykPath{frame}"' in source
        assert f'data-target="ykPath{frame}"' in source
    assert "yk-wave-grid" in source
    assert "بازنشانی زوم" in source


def test_yas_is_reachable_from_dashboard_navigation_and_home():
    source = DASHBOARD.read_text(encoding="utf-8")
    assert 'data-tab="yas"' in source
    assert 'data-home-tab="yas"' in source
    assert 'src="./yas/index.html"' in source or 'src="/yas"' in source or 'src="/yas/index.html"' in source
    assert 'id="panel-yas"' in source


def test_yk65_forecast_paths_have_elliott_style_wave_labels_and_zoom():
    source = JS.read_text(encoding="utf-8")
    assert "['۱','۲','۳','۴','۵','A','B','C']" in source
    assert "Math.min(5,z*1.25)" in source
    assert "زوم ۱ تا ۵ برابر" in source


def test_yk65_and_yas_are_adjacent_in_dashboard_navigation():
    source = DASHBOARD.read_text(encoding="utf-8")
    assert source.index('data-tab="yas"') < source.index('data-tab="yk65"') < source.index('data-tab="signals"')
    assert source.index('data-home-tab="yas"') < source.index('data-home-tab="yk65"') < source.index('data-home-tab="signals"')
