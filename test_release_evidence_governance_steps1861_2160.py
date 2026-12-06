import json
import os
import sqlite3
import pytest
from release_evidence_governance_steps1861_2160 import (
    FixtureContractRegistry, build_evidence_manifest, verify_evidence_manifest,
    backup_verified_ledger, fault_matrix_result, release_evidence_gate,
    safety_invariants,
)
from provider_evidence_ledger_steps1761_1860 import ProviderEvidenceLedger


def test_contract_validation_and_unknown_version():
    r = FixtureContractRegistry()
    r.register('tiingo', 'v01', required=['timestamp', 'bid'], optional=['ask'])
    assert r.validate('tiingo', 'v01', {'timestamp': 1, 'bid': 1.2})['status'] == 'PASS'
    assert r.validate('tiingo', 'v02', {'timestamp': 1})['status'] == 'WAIT'
    assert r.validate('tiingo', 'v01', {'timestamp': 1})['reason'] == 'contract_mismatch'


def test_contract_version_immutable():
    r = FixtureContractRegistry(); r.register('dxy', 'v01', required=['bid'])
    with pytest.raises(ValueError, match='contract_version_immutable'):
        r.register('dxy', 'v01', required=['ask'])


def test_contract_rejects_noncanonical_values():
    r = FixtureContractRegistry(); r.register('news', 'v01', required=['items'])
    assert r.validate('news', 'v01', {'items': float('nan')})['status'] == 'WAIT'


def test_compatibility_add_optional_is_safe():
    r = FixtureContractRegistry()
    r.register('tiingo', 'v01', required=['bid'], optional=['ts'])
    r.register('tiingo', 'v02', required=['bid'], optional=['ts', 'ask'])
    assert r.compatibility('tiingo', 'v01', 'v02')['backward_compatible'] is True


def test_compatibility_new_required_is_wait():
    r = FixtureContractRegistry()
    r.register('tiingo', 'v01', required=['bid'])
    r.register('tiingo', 'v02', required=['bid', 'ask'])
    assert r.compatibility('tiingo', 'v01', 'v02')['status'] == 'WAIT'


def test_manifest_roundtrip_and_tamper(tmp_path):
    (tmp_path/'a.txt').write_text('market evidence', encoding='utf-8')
    m = build_evidence_manifest(tmp_path, ['a.txt'])
    assert verify_evidence_manifest(tmp_path, m)['status'] == 'PASS'
    (tmp_path/'a.txt').write_text('changed', encoding='utf-8')
    assert verify_evidence_manifest(tmp_path, m)['status'] == 'FAIL'


@pytest.mark.parametrize('bad', ['../escape', '/absolute', 'folder\\file', '.env', 'api_token.txt'])
def test_manifest_rejects_unsafe_paths(tmp_path, bad):
    with pytest.raises(ValueError): build_evidence_manifest(tmp_path, [bad])


def test_manifest_rejects_symlink(tmp_path):
    outside = tmp_path.parent/'outside_evidence.txt'; outside.write_text('x')
    (tmp_path/'link.txt').symlink_to(outside)
    with pytest.raises(ValueError): build_evidence_manifest(tmp_path, ['link.txt'])


def test_manifest_duplicate_rejected(tmp_path):
    (tmp_path/'a').write_text('x')
    with pytest.raises(ValueError): build_evidence_manifest(tmp_path, ['a', 'a'])


def test_verified_backup_matches_ledger(tmp_path):
    src = tmp_path/'ledger.db'; dst = tmp_path/'backup.db'
    ledger = ProviderEvidenceLedger(src)
    ledger.append('event_000000000001', 'provider_check', 1, {'status':'PASS','provider':'tiingo'})
    result = backup_verified_ledger(src, dst)
    assert result['status'] == 'PASS' and result['records'] == 1
    assert ProviderEvidenceLedger(dst).verify()['status'] == 'PASS'


def test_backup_rejects_existing_destination(tmp_path):
    src=tmp_path/'src.db'; dst=tmp_path/'dst.db'; ProviderEvidenceLedger(src); dst.write_text('occupied')
    assert backup_verified_ledger(src, dst)['status'] == 'WAIT'


def test_backup_rejects_tampered_source(tmp_path):
    src=tmp_path/'src.db'; ProviderEvidenceLedger(src)
    with sqlite3.connect(src) as db:
        db.execute("INSERT INTO evidence(event_id,event_type,occurred_at_ms,payload_json,previous_hash,record_hash) VALUES('event_000000000001','provider_check',1,'{}','x','y')")
    assert backup_verified_ledger(src, tmp_path/'backup.db')['status'] == 'WAIT'


@pytest.mark.parametrize('scenario,expected', [
    ('provider_timeout','WAIT_NO_SIGNAL'), ('stale_quote','WAIT_NO_SIGNAL'),
    ('invalid_schema','WAIT_NO_SIGNAL'), ('ledger_tamper','FAIL_CLOSED'),
    ('missing_secret','WAIT_NOT_AUTHENTICATED'), ('unknown_provider','WAIT_NOT_CONFIGURED'),
    ('network_unavailable','WAIT_NO_SIGNAL')])
def test_fault_matrix_expected_behavior(scenario, expected):
    assert fault_matrix_result(scenario, observed_behavior=expected)['status'] == 'PASS'


def test_fault_matrix_wrong_behavior_fails():
    assert fault_matrix_result('stale_quote', observed_behavior='BUY') ['status'] == 'FAIL'


def test_fault_matrix_unknown_waits():
    assert fault_matrix_result('arbitrary', observed_behavior='PASS')['status'] == 'WAIT'


def test_release_gate_fail_closed():
    assert release_evidence_gate({})['status'] == 'WAIT'
    assert release_evidence_gate(None)['deployment_allowed'] is False


def test_release_gate_complete_still_does_not_deploy():
    keys = ['threat_model_id','fault_test_id','backup_restore_test_id',
            'fixture_contract_review_id','manifest_audit_id','operator_review_id']
    result = release_evidence_gate({k:'evidence-001' for k in keys})
    assert result['status'] == 'PASS' and result['deployment_allowed'] is False


def test_safety_invariants():
    assert safety_invariants() == {'execution_enabled':False, 'deployment_allowed':False,
        'orders_sent':0, 'order_submission_capability':False}
