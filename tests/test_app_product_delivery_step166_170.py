from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_exposes_product_required_signal_fields_and_context():
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    for token in (
        'id="cards"', 'id="dataInfo"', 'ورود پیشنهادی', 'حد ضرر',
        'اهداف:', 'هشدارها:', 'دلایل:', 'امتیاز آزمایشی',
    ):
        assert token in html


def test_dashboard_has_persistent_local_notification_preferences():
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    for token in (
        'id="alertsEnabled"', 'id="minScore"', 'id="symEUR"',
        'id="symGBP"', 'id="modeScalp"', 'id="modeSwing"',
        "fx_notification_settings", "saveSettings",
    ):
        assert token in html


def test_dashboard_displays_both_scan_and_signal_history():
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'id="scanHistory"' in html
    assert 'id="signalHistory"' in html
    assert "'/api/scans?limit=20'" in html
    assert "'/api/history/review?limit=200'" in html
    assert 'eliaSignalOutcomeBadge' in html


def test_service_worker_precaches_the_actual_manifest_route_and_avoids_api_cache():
    sw = (ROOT / "app" / "static" / "sw.js").read_text(encoding="utf-8")
    assert "fx-analyst-shell-v17" in sw
    assert "'/manifest.webmanifest'" in sw
    assert "'/static/manifest.webmanifest'" not in sw
    assert "url.pathname.startsWith('/api/')" in sw
