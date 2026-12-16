"""Regression guards for the original ELIA 98 research project.

ELIA 98 retains its own research architecture, method provenance ledger,
eight shadow engines, horizons and signal outputs. YK65 owns only the
2026-12-15 numerical multi-layer future-path research.
"""
from pathlib import Path

from app.quant_lab.elia98.research_architecture import get_research_architecture
from app.quant_lab.elia98.research_manifest import get_research_manifest
from app.quant_lab.elia98.strategies import ENGINES
from app.quant_lab.elia98.router import router as elia98_router


def _paths():
    return {route.path for route in elia98_router.routes}


def test_elia98_original_research_registry_is_preserved():
    architecture = get_research_architecture()
    assert architecture["disciplinary_architecture"]["cell_count"] == 60
    assert architecture["interaction_matrix"]["cell_count"] == 144
    assert architecture["method_count"] == 70
    methods = architecture["methods"]
    assert len(methods) == 70
    assert [m["method_id"] for m in methods] == [
        f"METHOD-{i:03d}" for i in range(1, 71)
    ]


def test_unknown_historical_method_titles_are_not_guessed():
    methods = get_research_architecture()["methods"]
    by_id = {m["method_id"]: m for m in methods}
    for number in range(8, 13):
        method = by_id[f"METHOD-{number:03d}"]
        assert method["historical_name"] is None
        assert method["status"] == "UNRESOLVED"
        assert method["engine_mapping"] is None


def test_eight_independent_elia98_engines_and_three_horizons_remain():
    manifest = get_research_manifest()
    assert len(ENGINES) == 8
    scope = manifest["research_scope"]
    assert scope["engine_count"] == 8
    assert scope["horizons"] == ["SCALP", "SWING", "MULTI-DAY"]
    assert scope["symbols"] == ["EURUSD", "GBPUSD"]


def test_elia98_research_apis_and_signal_outputs_remain_available():
    paths = _paths()
    assert "/api/elia98/status" in paths
    assert "/api/elia98/research-manifest" in paths
    assert "/api/elia98/research-architecture" in paths
    assert "/api/elia98/market-snapshot" in paths
    assert "/elia98" in paths
    assert not any("/yk65/" in path or "/forecasts" in path for path in paths)


def test_elia98_page_keeps_its_own_signal_and_research_panels():
    page = Path("app/quant_lab/mobile/elia98.html").read_text(encoding="utf-8")
    assert 'id="outputTable"' in page
    assert 'id="researchLedger"' in page
    assert "پیش‌بینی عددی مسیر آینده" in page
    assert "متعلق به YK65" in page
