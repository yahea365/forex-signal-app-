from app.quant_lab.elia98.router import router as elia98_router
from app.quant_lab.yk65.router import router as yk65_router


def _paths(router):
    return {route.path for route in router.routes}


def test_numerical_forecast_routes_belong_only_to_yk65():
    elia98_paths = _paths(elia98_router)
    yk65_paths = _paths(yk65_router)
    assert not any("/forecasts" in path for path in elia98_paths)
    assert "/api/yk65/forecasts/first-slice" in yk65_paths
    assert "/api/yk65/forecasts" in yk65_paths
    assert "/api/yk65/forecasts/{forecast_id}/validate" in yk65_paths


def test_elia98_router_does_not_mount_yk65_page_or_engines():
    elia98_paths = _paths(elia98_router)
    assert "/yk65" not in elia98_paths
    assert "/api/yk65/research-engines" not in elia98_paths
    assert "/elia98" in elia98_paths
    assert "/api/elia98/status" in elia98_paths


def test_yk65_ledger_uses_its_own_table_namespace():
    from app.quant_lab.yk65.forecast_ledger import _connect

    con = _connect(":memory:")
    try:
        tables = {row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        assert "yk65_forecast_records" in tables
        assert "yk65_forecast_outcomes" in tables
        assert "elia98_forecast_records" not in tables
        assert "elia98_forecast_outcomes" not in tables
    finally:
        con.close()
