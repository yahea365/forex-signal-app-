import json
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'app' / 'static'


def test_manifest_declares_installable_raster_icon_sizes():
    manifest = json.loads((STATIC / 'manifest.webmanifest').read_text(encoding='utf-8'))
    icons = {item['sizes']: item for item in manifest['icons']}
    assert icons['192x192']['src'] == '/static/icon-192.png'
    assert icons['512x512']['src'] == '/static/icon-512.png'
    for size in (192, 512):
        with Image.open(STATIC / f'icon-{size}.png') as icon:
            assert icon.size == (size, size)
            assert icon.format == 'PNG'


def test_pwa_has_user_controlled_install_and_update_actions():
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    for token in (
        'id="installApp"', 'beforeinstallprompt', 'appinstalled',
        'id="updateApp"', 'SKIP_WAITING', 'controllerchange',
        'navigator.serviceWorker.register',
    ):
        assert token in html


def test_service_worker_waits_for_user_update_and_precaches_icons():
    sw = (STATIC / 'sw.js').read_text(encoding='utf-8')
    assert 'fx-analyst-shell-v17' in sw
    assert "'/static/icon-192.png'" in sw
    assert "'/static/icon-512.png'" in sw
    assert "event.data.type === 'SKIP_WAITING'" in sw
    assert "url.pathname.startsWith('/api/')" in sw
    assert 'self.skipWaiting();' not in sw.split("addEventListener('install'", 1)[1].split("addEventListener('message'", 1)[0]


def test_contract_describes_pwa_install_and_update_capabilities():
    import sys
    sys.path.insert(0, str(ROOT / 'app'))
    from product_contract import get_app_contract
    contract = get_app_contract()
    assert contract['contract_version'] == '1.8.0'
    mobile = contract['mobile_delivery']
    assert mobile['install_prompt_supported'] is True
    assert mobile['user_confirmed_update_available'] is True
    assert mobile['raster_icons'] == ['192x192', '512x512']
    assert mobile['native_apk_built'] is False
    assert mobile['background_push_available'] is False


def test_api_serves_both_png_install_icons(monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / 'app'))
    from fastapi.testclient import TestClient
    import api_server
    monkeypatch.setenv('FX_DEPLOYMENT_MODE', 'local')
    client = TestClient(api_server.app)
    for size in (192, 512):
        response = client.get(f'/static/icon-{size}.png')
        assert response.status_code == 200
        assert response.headers['content-type'].startswith('image/png')
