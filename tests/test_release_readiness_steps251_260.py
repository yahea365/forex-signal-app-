from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from release_readiness import build_release_readiness, pwa_assets_exist


def _inputs():
    return {
        "providers": {"all_sources_verified": False, "quote_data": {"state": "no_fresh_quotes"}},
        "market": {"ready": False, "message": "داده معتبر موجود نیست؛ WAIT."},
        "deployment": {"deployment_allowed": False, "status": "LOCAL_ONLY"},
        "auth_configured": False,
        "pwa_assets_present": True,
    }


def test_release_gate_fails_closed_when_live_data_and_external_checks_missing():
    report = build_release_readiness(**_inputs())
    assert report["release_ready"] is False
    assert report["deployment_allowed"] is False
    assert report["execution_enabled"] is False
    assert report["orders_sent"] == 0
    by_id = {item["id"]: item for item in report["checks"]}
    assert by_id["providers"]["state"] == "BLOCKED"
    assert by_id["market_readiness"]["state"] == "BLOCKED"
    assert by_id["staging"]["state"] == "EXTERNAL"
    assert by_id["device"]["state"] == "EXTERNAL"


def test_release_gate_requires_both_pairs_and_all_sources_verified():
    args = _inputs()
    args["providers"] = {"all_sources_verified": True, "quote_data": {"state": "one_pair_fresh"}}
    report = build_release_readiness(**args)
    assert next(x for x in report["checks"] if x["id"] == "providers")["state"] == "BLOCKED"
    args["providers"]["quote_data"]["state"] = "both_pairs_fresh"
    report = build_release_readiness(**args)
    assert next(x for x in report["checks"] if x["id"] == "providers")["state"] == "PASS"


def test_pwa_asset_check_uses_real_project_files():
    assert pwa_assets_exist(ROOT) is True
    assert pwa_assets_exist(ROOT / "missing") is False


def test_release_readiness_endpoint_is_read_only_and_exposes_no_secrets(monkeypatch):
    from fastapi.testclient import TestClient
    import api_server
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "local")
    monkeypatch.delenv("FX_AUTH_SECRET", raising=False)
    monkeypatch.delenv("FX_ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("FX_ADMIN_PASSWORD", raising=False)
    client = TestClient(api_server.app)
    response = client.get("/api/release/readiness")
    assert response.status_code == 200
    body = response.json()
    assert body["release_ready"] is False
    assert body["deployment_allowed"] is False
    assert body["execution_enabled"] is False
    assert body["orders_sent"] == 0
    assert "secret" not in str(body).lower()
    assert response.headers["cache-control"].startswith("no-store")


def test_contract_exposes_release_readiness_as_diagnostic_only():
    from product_contract import get_app_contract
    contract = get_app_contract()
    assert contract["contract_version"] == "1.8.0"
    assert contract["read_endpoints"]["release_readiness"] == "GET /api/release/readiness"
    assert contract["release_gate"]["diagnostic_only"] is True
    assert contract["release_gate"]["deployment_permission_granted"] is False



def test_release_gate_blocks_when_railway_account_storage_is_ephemeral():
    args = _inputs()
    args["storage_persistent"] = False
    report = build_release_readiness(**args)
    storage = next(x for x in report["checks"] if x["id"] == "storage")
    assert storage["state"] == "BLOCKED"
    assert "Volume" in storage["detail"]
