from pathlib import Path
import zipfile
import pytest
from android_native_readiness_steps2611_3010 import (
    inspect_native_android_project, inspect_apk_artifact,
    android_native_acceptance_gate, safety_invariants,
)


def make_native(root: Path):
    (root/'app/src/main').mkdir(parents=True)
    (root/'gradlew').write_text('#!/bin/sh\nexit 0\n')
    (root/'settings.gradle').write_text("include ':app'\n")
    (root/'app/build.gradle').write_text("plugins { id 'com.android.application' }\nandroid { defaultConfig { applicationId 'org.example.fxanalyst' } }\n")
    (root/'app/src/main/AndroidManifest.xml').write_text('''<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
<uses-permission android:name="android.permission.INTERNET" />
<application android:usesCleartextTraffic="false"><activity android:name=".MainActivity" /></application>
</manifest>''')


def test_missing_native_project_waits(tmp_path):
    report = inspect_native_android_project(tmp_path/'missing')
    assert report['status'] == 'WAIT' and not report['native_project_present']


def test_valid_scaffold_static_audit_passes(tmp_path):
    make_native(tmp_path)
    report = inspect_native_android_project(tmp_path)
    assert report['status'] == 'PASS', report
    assert report['waiting'] == 0


@pytest.mark.parametrize('mutation', [
    ('app/src/main/AndroidManifest.xml', 'android:usesCleartextTraffic="false"', ''),
    ('app/src/main/AndroidManifest.xml', 'android.permission.INTERNET', 'android.permission.CAMERA'),
    ('app/src/main/AndroidManifest.xml', '<application', '<application android:debuggable="true"'),
    ('app/build.gradle', "id 'com.android.application'", "id 'java'"),
    ('app/build.gradle', "applicationId 'org.example.fxanalyst'", "applicationId 'bad'"),
    ('settings.gradle', "include ':app'", "// no modules"),
])
def test_native_policy_mutations_wait(tmp_path, mutation):
    make_native(tmp_path)
    rel, old, new = mutation
    p = tmp_path/rel
    p.write_text(p.read_text().replace(old, new))
    assert inspect_native_android_project(tmp_path)['status'] == 'WAIT'


def test_inline_signing_secret_is_detected(tmp_path):
    make_native(tmp_path)
    p = tmp_path/'app/build.gradle'
    p.write_text(p.read_text() + "signingConfig { storePassword='secret-value' }\n")
    report = inspect_native_android_project(tmp_path)
    assert report['status'] == 'WAIT'
    assert report['secret_markers_found']


def test_gradle_wrapper_is_required(tmp_path):
    make_native(tmp_path)
    (tmp_path/'gradlew').unlink()
    assert inspect_native_android_project(tmp_path)['status'] == 'WAIT'


def test_apk_missing_waits(tmp_path):
    result = inspect_apk_artifact(tmp_path, None)
    assert result['status'] == 'WAIT' and result['sha256'] is None


def test_apk_outside_project_is_rejected(tmp_path):
    outside = tmp_path.parent/'outside.apk'
    outside.write_bytes(b'fake apk')
    result = inspect_apk_artifact(tmp_path, outside)
    assert result['status'] == 'FAIL'
    outside.unlink()


def test_apk_hash_is_reproducible(tmp_path):
    apk = tmp_path/'app-debug.apk'
    with zipfile.ZipFile(apk, 'w') as archive:
        archive.writestr('AndroidManifest.xml', b'test-manifest')
    a = inspect_apk_artifact(tmp_path, apk)
    b = inspect_apk_artifact(tmp_path, apk)
    assert a['status'] == 'PASS' and a['sha256'] == b['sha256']


def test_wrong_extension_and_empty_apk_fail(tmp_path):
    wrong = tmp_path/'artifact.zip'; wrong.write_bytes(b'x')
    empty = tmp_path/'empty.apk'; empty.write_bytes(b'')
    malformed = tmp_path/'malformed.apk'; malformed.write_bytes(b'not zip')
    assert inspect_apk_artifact(tmp_path, wrong)['status'] == 'FAIL'
    assert inspect_apk_artifact(tmp_path, empty)['status'] == 'FAIL'
    assert inspect_apk_artifact(tmp_path, malformed)['status'] == 'FAIL'


def test_acceptance_gate_waits_without_real_evidence(tmp_path):
    make_native(tmp_path)
    native = inspect_native_android_project(tmp_path)
    apk = inspect_apk_artifact(tmp_path, None)
    result = android_native_acceptance_gate(native, apk)
    assert result['status'] == 'WAIT' and not result['accepted']
    assert set(result['missing_evidence']) == {'apk_artifact','build_evidence','device_install_evidence','release_signing_evidence'}


def test_gate_requires_all_independent_evidence(tmp_path):
    make_native(tmp_path)
    apk_path = tmp_path/'app-debug.apk'
    with zipfile.ZipFile(apk_path, 'w') as archive:
        archive.writestr('AndroidManifest.xml', b'test-manifest')
    result = android_native_acceptance_gate(
        inspect_native_android_project(tmp_path), inspect_apk_artifact(tmp_path, apk_path),
        build_evidence_id='ci-build-42', device_install_evidence_id='pixel-test-7',
        release_signing_evidence_id='signing-audit-2')
    assert result['status'] == 'PASS' and result['accepted']
    assert result['orders_sent'] == 0 and result['execution_enabled'] is False


def test_safety_invariants():
    assert safety_invariants() == {'execution_enabled':False,'deployment_allowed':False,
                                   'orders_sent':0,'order_submission_capability':False}
