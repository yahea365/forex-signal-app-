"""Fail-closed audit helpers for the future native Android wrapper.

This module does not create, build, sign, install, deploy or trade. It only
inspects a supplied project tree and evidence identifiers.
"""
from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path
from typing import Any

REQUIRED_NATIVE_FILES = (
    'settings.gradle', 'app/build.gradle', 'app/src/main/AndroidManifest.xml',
)
FORBIDDEN_SECRET_MARKERS = (
    'storepassword', 'keypassword', 'password=', 'BEGIN PRIVATE KEY',
    'BEGIN RSA PRIVATE KEY', 'api_key=', 'api-key=', 'bearer ',
)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''


def inspect_native_android_project(project_dir: str | Path) -> dict[str, Any]:
    """Audit a Gradle Android project conservatively; absent project => WAIT."""
    root = Path(project_dir).resolve()
    checks: list[dict[str, str]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({'name': name, 'state': 'PASS' if ok else 'WAIT', 'detail': detail})

    if not root.is_dir():
        return {'status': 'WAIT', 'native_project_present': False,
                'checks': [{'name': 'project_dir', 'state': 'WAIT', 'detail': 'project directory missing'}],
                'secret_markers_found': []}

    for rel in REQUIRED_NATIVE_FILES:
        p = root / rel
        add('file:' + rel, p.is_file() and not p.is_symlink(), 'regular file present' if p.is_file() else 'missing')

    wrapper = (root / 'gradlew').is_file() and not (root / 'gradlew').is_symlink()
    add('gradle_wrapper', wrapper, 'Gradle wrapper script present' if wrapper else 'wrapper not present')
    manifest = _read(root / 'app/src/main/AndroidManifest.xml')
    gradle = _read(root / 'app/build.gradle')
    settings = _read(root / 'settings.gradle')
    add('manifest_xml', bool(manifest.strip().startswith('<?xml') or '<manifest' in manifest),
        'manifest XML appears readable' if manifest else 'manifest missing or unreadable')
    add('internet_permission', 'android.permission.INTERNET' in manifest,
        'network permission declared' if 'android.permission.INTERNET' in manifest else 'network permission absent')
    add('cleartext_disabled', bool(re.search(r'usesCleartextTraffic\s*=\s*"false"', manifest)),
        'cleartext traffic explicitly disabled' if re.search(r'usesCleartextTraffic\s*=\s*"false"', manifest) else 'explicit cleartext prohibition not found')
    add('debuggable_not_forced', not bool(re.search(r'android:debuggable\s*=\s*"true"', manifest)),
        'manifest does not force debuggable=true' if not re.search(r'android:debuggable\s*=\s*"true"', manifest) else 'debuggable=true found')
    add('gradle_application_plugin', 'com.android.application' in gradle,
        'Android application plugin declared' if 'com.android.application' in gradle else 'application plugin not detected')
    app_id = re.search(r'applicationId\s*[= ]\s*["\']([^"\']+)', gradle)
    app_id_ok = bool(app_id and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+', app_id.group(1)))
    add('application_id', app_id_ok, 'valid reverse-domain applicationId detected' if app_id_ok else 'applicationId missing or invalid')
    add('project_included', bool(re.search(r'include\s*[\( ]', settings)),
        'Gradle settings includes a module' if re.search(r'include\s*[\( ]', settings) else 'module include not detected')

    scanned: list[Path] = []
    for rel in ('app/build.gradle', 'build.gradle', 'gradle.properties', 'app/src/main/AndroidManifest.xml'):
        p = root / rel
        if p.is_file() and not p.is_symlink():
            scanned.append(p)
    hits: list[str] = []
    for p in scanned:
        low = _read(p).lower()
        for marker in FORBIDDEN_SECRET_MARKERS:
            if marker in low:
                hits.append(f'{p.relative_to(root)}:{marker}')
    add('no_inline_signing_secrets', not hits,
        'no obvious inline secret markers found' if not hits else 'possible inline secret marker detected')

    passed = sum(c['state'] == 'PASS' for c in checks)
    waiting = len(checks) - passed
    return {'status': 'PASS' if waiting == 0 else 'WAIT', 'native_project_present': True,
            'checks': checks, 'passed': passed, 'waiting': waiting,
            'secret_markers_found': hits,
            'note': 'Static inspection only; it does not prove Gradle build, signing or device installation.'}


def inspect_apk_artifact(project_dir: str | Path, apk_path: str | Path | None) -> dict[str, Any]:
    """Verify an APK is a non-empty file contained within the project tree."""
    root = Path(project_dir).resolve()
    if apk_path is None:
        return {'status': 'WAIT', 'exists': False, 'sha256': None, 'size_bytes': 0,
                'reason': 'APK path not supplied'}
    candidate = Path(apk_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    if candidate.is_symlink():
        return {'status': 'FAIL', 'exists': False, 'sha256': None, 'size_bytes': 0,
                'reason': 'symbolic-link APK artifacts are not accepted'}
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        return {'status': 'FAIL', 'exists': False, 'sha256': None, 'size_bytes': 0,
                'reason': 'APK missing or outside project directory'}
    if not resolved.is_file() or resolved.is_symlink() or resolved.suffix.lower() != '.apk':
        return {'status': 'FAIL', 'exists': False, 'sha256': None, 'size_bytes': 0,
                'reason': 'artifact is not a regular APK file'}
    try:
        with zipfile.ZipFile(resolved) as archive:
            names = set(archive.namelist())
            archive_ok = archive.testzip() is None and 'AndroidManifest.xml' in names
    except (OSError, zipfile.BadZipFile):
        archive_ok = False
    if not archive_ok:
        return {'status': 'FAIL', 'exists': False, 'sha256': None, 'size_bytes': resolved.stat().st_size,
                'reason': 'APK is not a readable ZIP package with AndroidManifest.xml'}
    digest = hashlib.sha256()
    size = 0
    with resolved.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
            size += len(chunk)
    return {'status': 'PASS' if size > 0 else 'FAIL', 'exists': size > 0,
            'sha256': digest.hexdigest() if size else None, 'size_bytes': size,
            'reason': 'APK ZIP structure and manifest verified; file hashed' if size else 'empty APK file'}


def android_native_acceptance_gate(native_audit: dict[str, Any], apk_audit: dict[str, Any],
                                   *, build_evidence_id: str | None = None,
                                   device_install_evidence_id: str | None = None,
                                   release_signing_evidence_id: str | None = None) -> dict[str, Any]:
    """Require independent build, signing and real-device evidence; fail closed."""
    requirements = {
        'native_project': native_audit.get('status') == 'PASS',
        'apk_artifact': apk_audit.get('status') == 'PASS' and bool(apk_audit.get('sha256')),
        'build_evidence': bool(build_evidence_id),
        'device_install_evidence': bool(device_install_evidence_id),
        'release_signing_evidence': bool(release_signing_evidence_id),
    }
    missing = [key for key, ok in requirements.items() if not ok]
    return {'status': 'PASS' if not missing else 'WAIT', 'accepted': not missing,
            'requirements': requirements, 'missing_evidence': missing,
            'apk_sha256': apk_audit.get('sha256') if requirements['apk_artifact'] else None,
            'execution_enabled': False, 'deployment_allowed': False, 'orders_sent': 0}


def safety_invariants() -> dict[str, Any]:
    return {'execution_enabled': False, 'deployment_allowed': False,
            'orders_sent': 0, 'order_submission_capability': False}
