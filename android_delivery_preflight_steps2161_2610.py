"""Offline Android/PWA delivery preflight. It never builds, signs, deploys or trades."""
from __future__ import annotations
import json, os, shutil, struct
from pathlib import Path
from typing import Any

REQUIRED_ASSETS = (
    'index.html', 'manifest.webmanifest', 'sw.js',
    'icon-192.png', 'icon-512.png', 'icon.svg',
)


def _png_size(path: Path) -> tuple[int, int] | None:
    try:
        raw = path.read_bytes()[:24]
        if len(raw) != 24 or raw[:8] != b'\x89PNG\r\n\x1a\n' or raw[12:16] != b'IHDR':
            return None
        return struct.unpack('>II', raw[16:24])
    except OSError:
        return None


def inspect_pwa_bundle(static_dir: str | Path) -> dict[str, Any]:
    """Inspect local PWA assets without network access."""
    root = Path(static_dir).resolve()
    checks: list[dict[str, str]] = []
    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({'name': name, 'state': 'PASS' if ok else 'FAIL', 'detail': detail})
    if not root.is_dir():
        return {'status': 'FAIL', 'checks': [{'name':'static_dir','state':'FAIL','detail':'static directory missing'}]}
    for name in REQUIRED_ASSETS:
        p = root / name
        safe = p.resolve().parent == root and p.is_file() and not p.is_symlink()
        add('asset:' + name, safe, 'present and regular' if safe else 'missing, symlink or unsafe path')
    manifest_path = root / 'manifest.webmanifest'
    manifest: dict[str, Any] = {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        add('manifest_json', isinstance(manifest, dict), 'valid JSON object')
    except Exception as exc:
        add('manifest_json', False, type(exc).__name__)
    add('manifest_rtl', manifest.get('dir') == 'rtl' and manifest.get('lang') == 'fa', 'Persian RTL metadata')
    add('manifest_standalone', manifest.get('display') == 'standalone', 'standalone display configured')
    icons = manifest.get('icons') if isinstance(manifest.get('icons'), list) else []
    for size in (192, 512):
        icon = next((x for x in icons if isinstance(x, dict) and x.get('sizes') == f'{size}x{size}'), None)
        file_name = icon.get('src', '').removeprefix('/static/') if icon else ''
        dims = _png_size(root / file_name) if file_name and '/' not in file_name and '..' not in file_name else None
        add(f'icon_{size}', dims == (size, size), f'detected dimensions: {dims}')
    html = (root / 'index.html').read_text(encoding='utf-8', errors='replace') if (root/'index.html').is_file() else ''
    sw = (root / 'sw.js').read_text(encoding='utf-8', errors='replace') if (root/'sw.js').is_file() else ''
    add('html_manifest_link', 'rel="manifest"' in html and 'manifest.webmanifest' in html, 'manifest linked from app shell')
    add('html_rtl', 'dir="rtl"' in html or "dir='rtl'" in html, 'document declares RTL')
    add('api_no_store_client', "cache:'no-store'" in html or 'cache: "no-store"' in html, 'API fetch requests opt out of cache')
    add('sw_api_bypass', "url.pathname.startsWith('/api/')" in sw, 'API requests bypass service-worker cache')
    add('sw_non_get_bypass', "request.method !== 'GET'" in sw, 'non-GET requests bypass service-worker cache')
    states = [c['state'] for c in checks]
    return {'status': 'PASS' if all(s == 'PASS' for s in states) else 'FAIL', 'checks': checks,
            'passed': states.count('PASS'), 'failed': states.count('FAIL')}


def inspect_android_toolchain(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Report local build prerequisites; PATH/SDK presence is not proof of a working build."""
    e = dict(os.environ if env is None else env)
    java = shutil.which('java', path=e.get('PATH'))
    gradle = shutil.which('gradle', path=e.get('PATH'))
    node = shutil.which('node', path=e.get('PATH'))
    sdk = e.get('ANDROID_HOME') or e.get('ANDROID_SDK_ROOT')
    sdk_ok = bool(sdk and Path(sdk).expanduser().is_dir())
    checks = [
        {'name':'java', 'state':'PRESENT' if java else 'MISSING'},
        {'name':'gradle', 'state':'PRESENT' if gradle else 'MISSING'},
        {'name':'node', 'state':'PRESENT' if node else 'MISSING'},
        {'name':'android_sdk', 'state':'PRESENT' if sdk_ok else 'MISSING'},
    ]
    return {'status':'TOOLCHAIN_INCOMPLETE' if any(x['state']=='MISSING' for x in checks) else 'TOOLCHAIN_DETECTED',
            'checks':checks, 'sdk_path_reported': bool(sdk),
            'note':'Presence checks do not prove SDK component compatibility, signing readiness or successful APK build.'}


def android_delivery_gate(pwa_report: dict[str, Any], toolchain_report: dict[str, Any],
                         *, native_project_present: bool = False,
                         device_install_test_id: str | None = None,
                         release_build_test_id: str | None = None) -> dict[str, Any]:
    """Fail-closed release gate; APK is never declared ready from static checks alone."""
    pwa_ok = pwa_report.get('status') == 'PASS'
    toolchain_ok = toolchain_report.get('status') == 'TOOLCHAIN_DETECTED'
    evidence_ok = bool(device_install_test_id and release_build_test_id and native_project_present)
    ready = pwa_ok and toolchain_ok and evidence_ok
    missing = []
    if not pwa_ok: missing.append('pwa_static_audit')
    if not toolchain_ok: missing.append('android_toolchain')
    if not native_project_present: missing.append('native_android_project')
    if not release_build_test_id: missing.append('release_build_evidence')
    if not device_install_test_id: missing.append('device_install_evidence')
    return {'status':'PASS' if ready else 'WAIT', 'apk_ready':False,
            'pwa_static_audit_passed':pwa_ok, 'toolchain_detected':toolchain_ok,
            'missing_evidence':missing, 'execution_enabled':False,
            'deployment_allowed':False, 'orders_sent':0}


def safety_invariants() -> dict[str, Any]:
    return {'execution_enabled':False, 'deployment_allowed':False, 'orders_sent':0,
            'order_submission_capability':False}
