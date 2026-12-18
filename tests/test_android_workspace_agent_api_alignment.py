from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_android_workspace_agent_uses_existing_history_api_route():
    source = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert "/api/quant/research-agent/history?limit=100" in source
    assert "/api/quant/research-agent/signal-history?limit=300" in source
    assert "renderWorkspaceAgentHistory({...history,signals:undefined,items:Array.isArray(signalHistory?.items)" in source


def test_android_bundle_displays_the_packaged_release_version():
    source = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    assert "نسخه 1.4.5 · تحلیل" in source
    assert "نسخه 1.4.1 · تحلیل" not in source
    assert "quant.js?v=1.4.5" in source
    workflow = (ROOT / ".github" / "workflows" / "elia-quant-android.yml").read_text(encoding="utf-8")
    assert workflow.count("-PfxVersionCode=34 -PfxVersionName=1.4.5") == 2


def test_all_mobile_assets_use_the_same_release_cache_key():
    source = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    assert 'quant.css?v=1.4.5' in source
    assert 'runtime-config.js?v=1.4.5' in source
    assert 'quant.js?v=1.4.5' in source


def test_workspace_history_has_its_own_navigation_page():
    source = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert 'data-tab="workspace-history"' in source
    assert 'id="panel-workspace-history"' in source
    assert "if(name==='workspace-agent'||name==='workspace-history')" in script
    assert "['workspace-agent','workspace-history','history']" in script
