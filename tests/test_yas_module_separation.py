from pathlib import Path

from app.quant_lab.elia98.router import router as elia98_router
from app.quant_lab.yk65.router import router as yk65_router
from app.quant_lab.yas.router import router as yas_router


def _paths(router):
    return {route.path for route in router.routes}


def test_yas_routes_are_independent_from_yk65_and_elia98():
    yas_paths = _paths(yas_router)
    assert "/yas" in yas_paths
    assert "/yas/index.html" in yas_paths
    assert "/api/yas/signals" in yas_paths
    assert "/api/yas/signals" not in _paths(yk65_router)
    assert "/api/yas/signals" not in _paths(elia98_router)


def test_main_dashboard_exposes_yas_navigation_and_home_tile():
    page = Path("app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
    assert 'data-tab="yas"' in page
    assert 'data-home-tab="yas"' in page
    assert 'id="panel-yas"' in page
    assert 'src="/yas/index.html"' in page
    # Keep YAS immediately discoverable on narrow phone screens.
    assert page.index('data-tab="yas"') < page.index('data-tab="signals"')
    assert page.index('data-home-tab="yas"') < page.index('data-home-tab="signals"')
    assert 'title="YAS Signal Testing Lab"' in page
    assert 'id="openYasFromHero"' in page
    assert 'id="eliaEnterYas"' in page
    assert "eliaEnterYas" in Path("app/quant_lab/mobile/static/quant.js").read_text(encoding="utf-8")
    styles = Path("app/quant_lab/mobile/static/quant.css").read_text(encoding="utf-8")
    assert "#eliaEnterYas" in styles
    navigation = Path("app/quant_lab/mobile/static/quant.js").read_text(encoding="utf-8")
    assert "openYasFromHero" in navigation and "activeTab('yas')" in navigation


def test_yas_page_is_separate_and_declares_no_trade_execution():
    page = Path("app/quant_lab/mobile/yas.html").read_text(encoding="utf-8")
    assert "آزمایشگاه مستقل تست سیگنال" in page
    assert "NO AUTO-TRADE" in page
    assert "/static/yas.js" in page


def test_android_bundle_workflow_copies_yas_route_into_both_apks():
    workflow = Path(".github/workflows/elia-quant-android.yml").read_text(encoding="utf-8")
    assert workflow.count('("yas", "yas.html")') == 2
    assert workflow.count('for route in ("elia98", "yk65", "yas")') == 2
    assert 'shutil.copytree(route_source,root/"build/native/www"/route,dirs_exist_ok=True)' in workflow



def test_yas_and_yk65_iframe_routes_load_runtime_config_for_online_apk():
    yas_page = Path("app/quant_lab/mobile/yas.html").read_text(encoding="utf-8")
    yk65_page = Path("app/quant_lab/mobile/yk65.html").read_text(encoding="utf-8")
    yas_js = Path("app/quant_lab/mobile/static/yas.js").read_text(encoding="utf-8")
    yk65_js = Path("app/quant_lab/mobile/static/yk65.js").read_text(encoding="utf-8")
    assert "../static/runtime-config.js" in yas_page
    assert "/static/runtime-config.js" in yk65_page
    assert "window.FX_RUNTIME_CONFIG" in yas_js
    assert "window.FX_RUNTIME_CONFIG" in yk65_js
    assert "fetch(apiUrl('/api/yk65/" in yk65_js
