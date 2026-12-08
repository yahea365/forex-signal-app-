import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JS = ROOT / "app/static/api-base.js"


def run_node(source):
    completed = subprocess.run(
        ["node", "-e", source], cwd=ROOT, text=True, capture_output=True, check=False
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
    return completed.stdout.strip()


def test_hosted_pwa_uses_its_own_origin():
    output = run_node("""
      const api=require('./app/static/api-base.js');
      console.log(api.resolveApiUrl('/api/health',{config:{apiBaseUrl:''},location:{protocol:'https:',origin:'https://fx.example'}}));
    """)
    assert output == "https://fx.example/api/health"


def test_native_shell_requires_explicit_secure_api_origin():
    output = run_node("""
      const api=require('./app/static/api-base.js');
      try { api.resolveApiUrl('/api/health',{config:{apiBaseUrl:''},location:{protocol:'capacitor:',origin:'capacitor://localhost'}}); process.exit(2); }
      catch (e) { console.log(e.message); }
    """)
    assert "تنظیم نشده" in output


def test_native_shell_accepts_https_origin_and_preserves_query():
    output = run_node("""
      const api=require('./app/static/api-base.js');
      console.log(api.resolveApiUrl('/api/scans?limit=20',{config:{apiBaseUrl:'https://api.example'},location:{protocol:'capacitor:',origin:'capacitor://localhost'}}));
    """)
    assert output == "https://api.example/api/scans?limit=20"


def test_rejects_http_and_credentials_and_non_origin_configurations():
    output = run_node("""
      const api=require('./app/static/api-base.js');
      const bad=['http://api.example','https://user:pass@api.example','https://api.example/v1','https://api.example/?x=1'];
      for (const value of bad) { try { api.normalizeBase(value,{protocol:'capacitor:',origin:'capacitor://localhost'}); process.exit(3); } catch (_) {} }
      console.log('rejected');
    """)
    assert output == "rejected"


def test_rejects_non_api_and_protocol_relative_paths():
    output = run_node("""
      const api=require('./app/static/api-base.js');
      for (const path of ['/login','//evil.example/api/health','https://evil.example/api/health','/api\\\\evil']) {
        try { api.resolveApiUrl(path,{config:{apiBaseUrl:'https://api.example'},location:{protocol:'capacitor:',origin:'capacitor://localhost'}}); process.exit(4); } catch (_) {}
      }
      console.log('rejected');
    """)
    assert output == "rejected"


def test_runtime_config_is_public_placeholder_and_contains_no_credentials():
    config = (ROOT / "app/static/runtime-config.js").read_text(encoding="utf-8")
    assert "apiBaseUrl: ''" in config
    for forbidden in ("apiKey", "password", "brokerSecret", "access_token"):
        assert forbidden not in config


def test_index_loads_api_resolver_before_application_code_and_uses_it():
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert html.index('src="/static/runtime-config.js"') < html.index('src="/static/api-base.js"') < html.index("async function api(")
    assert "FX_API.resolveApiUrl(path" in html


def test_static_runtime_assets_are_served_by_fastapi():
    import sys
    sys.path.insert(0, str(ROOT / "app"))
    from fastapi.testclient import TestClient
    import api_server
    client = TestClient(api_server.app)
    assert client.get('/static/runtime-config.js').status_code == 200
    assert client.get('/static/api-base.js').status_code == 200


def test_safety_contract_remains_analysis_only():
    source = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert "هیچ معامله‌ای به‌صورت خودکار انجام نمی‌دهد" in source
    assert "orders_sent" not in source or "orders_sent = 0" in source


def test_offline_native_shell_refuses_api_calls_with_clear_reason():
    output = run_node("""
      const api=require('./app/static/api-base.js');
      try { api.resolveApiUrl('/api/health',{config:{apiBaseUrl:'',offlineMode:true,backendStatus:'not_configured'},location:{protocol:'capacitor:',origin:'capacitor://localhost'}}); process.exit(5); }
      catch (e) { console.log(e.message); }
    """)
    assert "سرور تحلیل هنوز راه‌اندازی نشده" in output
