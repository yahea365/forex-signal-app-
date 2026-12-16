from pathlib import Path

from app.quant_lab.elia98.router import router as elia98_router
from app.quant_lab.yk65.router import router as yk65_router
from app.quant_lab.yas.router import router as yas_router


def _paths(router):
    return {route.path for route in router.routes}


def test_yas_routes_are_independent_from_yk65_and_elia98():
    yas_paths = _paths(yas_router)
    assert "/yas" in yas_paths
    assert "/api/yas/signals" in yas_paths
    assert "/api/yas/signals" not in _paths(yk65_router)
    assert "/api/yas/signals" not in _paths(elia98_router)


def test_main_dashboard_exposes_yas_navigation_and_home_tile():
    page = Path("app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
    assert 'data-tab="yas"' in page
    assert 'data-home-tab="yas"' in page
    assert 'id="panel-yas"' in page
    assert 'data-src="./yas.html"' in page


def test_yas_page_is_separate_and_declares_no_trade_execution():
    page = Path("app/quant_lab/mobile/yas.html").read_text(encoding="utf-8")
    assert "آزمایشگاه مستقل تست سیگنال" in page
    assert "NO AUTO-TRADE" in page
    assert "/static/yas.js" in page


def test_yas_mobile_page_has_same_origin_dashboard_routes():
    api = Path("app/quant_lab/api.py").read_text(encoding="utf-8")
    assert '@app.get("/yas.html", include_in_schema=False)' in api
    assert '@app.get("/yas/index.html", include_in_schema=False)' in api
    assert 'return FileResponse(MOBILE_DIR / "yas.html")' in api


def test_android_bundle_workflow_copies_yas_route_into_both_apks():
    workflow = Path(".github/workflows/elia-quant-android.yml").read_text(encoding="utf-8")
    assert workflow.count('("yas", "yas.html")') == 2
    assert workflow.count('for route in ("elia98", "yk65", "yas")') == 2
    assert workflow.count('root_yas_html=(staging/"yas.html").read_text(encoding="utf-8").replace("../static/","static/")') == 2
    assert 'shutil.copytree(route_source,root/"build/native/www"/route,dirs_exist_ok=True)' in workflow
