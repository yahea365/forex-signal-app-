import json, struct
from pathlib import Path
import pytest
from android_delivery_preflight_steps2161_2610 import (
    inspect_pwa_bundle, inspect_android_toolchain, android_delivery_gate, safety_invariants,
)


def make_bundle(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    (root/'index.html').write_text('<html dir="rtl"><head><link rel="manifest" href="/manifest.webmanifest"></head><script>fetch("/api/x",{cache:\'no-store\'})</script></html>')
    (root/'sw.js').write_text("if (request.method !== 'GET' || url.pathname.startsWith('/api/')) return;")
    for n, size in [('icon-192.png',192),('icon-512.png',512)]:
        (root/n).write_bytes(b'\x89PNG\r\n\x1a\n'+b'\x00\x00\x00\rIHDR'+struct.pack('>II',size,size)+b'\x08\x06\x00\x00\x00')
    (root/'icon.svg').write_text('<svg/>')
    (root/'manifest.webmanifest').write_text(json.dumps({'dir':'rtl','lang':'fa','display':'standalone','icons':[
        {'src':'/static/icon-192.png','sizes':'192x192'}, {'src':'/static/icon-512.png','sizes':'512x512'}]}))


def test_actual_project_pwa_static_audit_passes():
    report=inspect_pwa_bundle(Path(__file__).parent/'app'/'static')
    assert report['status']=='PASS', report


def test_missing_static_directory_fails(tmp_path):
    assert inspect_pwa_bundle(tmp_path/'missing')['status']=='FAIL'


def test_valid_fixture_bundle_passes(tmp_path):
    make_bundle(tmp_path)
    assert inspect_pwa_bundle(tmp_path)['status']=='PASS'

@pytest.mark.parametrize('field,value', [('dir','ltr'),('lang','en'),('display','browser')])
def test_manifest_policy_mismatch_fails(tmp_path,field,value):
    make_bundle(tmp_path)
    p=tmp_path/'manifest.webmanifest'; data=json.loads(p.read_text()); data[field]=value; p.write_text(json.dumps(data))
    assert inspect_pwa_bundle(tmp_path)['status']=='FAIL'

@pytest.mark.parametrize('asset',['index.html','manifest.webmanifest','sw.js','icon-192.png','icon-512.png','icon.svg'])
def test_required_asset_missing_fails(tmp_path,asset):
    make_bundle(tmp_path); (tmp_path/asset).unlink()
    assert inspect_pwa_bundle(tmp_path)['status']=='FAIL'

@pytest.mark.parametrize('size', [191,193,511,513])
def test_icon_dimensions_mismatch_fails(tmp_path,size):
    make_bundle(tmp_path)
    (tmp_path/'icon-192.png').write_bytes(b'\x89PNG\r\n\x1a\n'+b'\x00\x00\x00\rIHDR'+struct.pack('>II',size,size))
    assert inspect_pwa_bundle(tmp_path)['status']=='FAIL'

@pytest.mark.parametrize('bad_sw', ["url.pathname === '/api/x'", "request.method === 'POST'"])
def test_service_worker_missing_bypass_fails(tmp_path,bad_sw):
    make_bundle(tmp_path); (tmp_path/'sw.js').write_text(bad_sw)
    assert inspect_pwa_bundle(tmp_path)['status']=='FAIL'


def test_toolchain_report_never_claims_build_success():
    result=inspect_android_toolchain({'PATH':''})
    assert result['status']=='TOOLCHAIN_INCOMPLETE'
    assert 'successful APK build' in result['note']


def test_gate_waits_without_native_project_or_evidence():
    result=android_delivery_gate({'status':'PASS'},{'status':'TOOLCHAIN_DETECTED'})
    assert result['status']=='WAIT' and result['apk_ready'] is False
    assert set(result['missing_evidence'])=={'native_android_project','release_build_evidence','device_install_evidence'}


def test_gate_stays_wait_if_any_evidence_missing():
    result=android_delivery_gate({'status':'PASS'},{'status':'TOOLCHAIN_DETECTED'},native_project_present=True,
                                release_build_test_id='build-1')
    assert result['status']=='WAIT' and 'device_install_evidence' in result['missing_evidence']


def test_gate_pass_means_evidence_complete_but_never_claims_apk_ready():
    result=android_delivery_gate({'status':'PASS'},{'status':'TOOLCHAIN_DETECTED'},native_project_present=True,
                                 device_install_test_id='device-1',release_build_test_id='build-1')
    assert result['status']=='PASS' and result['apk_ready'] is False


def test_safety_invariants():
    assert safety_invariants()=={'execution_enabled':False,'deployment_allowed':False,'orders_sent':0,
                                 'order_submission_capability':False}
