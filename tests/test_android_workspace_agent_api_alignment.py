from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_android_workspace_agent_uses_durable_history_routes_from_quant_api():
    mobile = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    api = (ROOT / "app" / "quant_lab" / "api.py").read_text(encoding="utf-8")
    history = (ROOT / "app" / "workspace_agent_signal_history.py").read_text(encoding="utf-8")

    assert "/api/quant/research-agent/history?limit=100" in mobile
    assert "/api/quant/research-agent/signal-history?limit=100" in mobile
    assert "/api/quant/research-agent/performance" in mobile
    assert '@app.get("/api/quant/research-agent/signal-history")' in api
    assert '@app.get("/api/quant/research-agent/performance")' in api
    assert "signal_ledger = record_workspace_agent_signals(stored)" in api
    assert "ARCHIVE_AFTER_MS = 300_000" in history
    assert "source='WORKSPACE_AGENT'" in history


def test_android_workspace_cards_are_limited_to_the_first_five_minutes():
    source = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert "AUTO_SIGNAL_ARCHIVE_DELAY_MS=300000" in source
    assert "age<AUTO_SIGNAL_ARCHIVE_DELAY_MS" in source
    assert "setAgentHTML(host,cards.map(card=>" in source


def test_online_android_uses_packaged_146_ui_with_live_api_origin():
    source = (ROOT / "android-offline-shell" / "app" / "src" / "main" / "java" /
              "app" / "forex" / "signal" / "analyst" / "MainActivity.java").read_text(encoding="utf-8")
    assert "shouldInterceptRequest(WebView view, WebResourceRequest request)" in source
    assert "interceptPackagedUiAsset(request.getUrl())" in source
    assert 'case "/static/quant.js":' in source
    assert 'case "/static/runtime-config.js":' in source
    assert "webView.loadUrl(onlineBuild ? BuildConfig.FX_API_BASE_URL" in source
    assert "WebResourceResponse(mimeType, encoding, 200, \"OK\", headers, body)" in source


def test_android_bundle_displays_the_packaged_release_version():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "elia-quant-android.yml").read_text(encoding="utf-8")
    assert "نسخه 1.4.7 · تحلیل" in html
    assert "نسخه 1.4.6 · تحلیل" not in html
    assert "quant.js?v=1.4.7" in html
    assert "-PfxVersionCode=36 -PfxVersionName=1.4.7" in workflow
