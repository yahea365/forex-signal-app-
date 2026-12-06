import sqlite3
import pytest
from provider_evidence_ledger_steps1761_1860 import ProviderEvidenceLedger


def test_append_verify_and_reopen(tmp_path):
    p=tmp_path/'ledger.sqlite'; l=ProviderEvidenceLedger(p)
    a=l.append('event_000000000001','provider_check',100,{'provider':'tiingo','status':'PASS','evidence_id':'ev-123'})
    assert a['status']=='APPENDED'
    assert ProviderEvidenceLedger(p).verify()['records']==1


def test_idempotent_duplicate_does_not_append(tmp_path):
    l=ProviderEvidenceLedger(tmp_path/'x.db')
    a=l.append('event_000000000001','freshness_result',100,{'provider':'dxy','status':'WAIT','age_ms':20000})
    b=l.append('event_000000000001','freshness_result',100,{'provider':'dxy','status':'WAIT','age_ms':20000})
    assert b['status']=='DUPLICATE' and b['seq']==a['seq']
    assert l.verify()['records']==1
    with pytest.raises(ValueError, match='idempotency_key_conflict'):
        l.append('event_000000000001','freshness_result',101,{'provider':'dxy','status':'WAIT','age_ms':20000})


@pytest.mark.parametrize('event_id',['short','has spaces 12345','x'*97])
def test_bad_event_id_rejected(tmp_path,event_id):
    with pytest.raises(ValueError): ProviderEvidenceLedger(tmp_path/'x.db').append(event_id,'provider_check',1,{'status':'PASS'})


@pytest.mark.parametrize('payload',[
    {'status':'PASS','api_key':'secret'}, {'status':'yes'}, {'status':'PASS','provider':'unknown'},
    {'status':'PASS','provider':'tiingo','evidence_id':'x'},
    {'status':'PASS','provider':'tiingo','age_ms':True},
])
def test_payload_rejects_unexpected_or_invalid_fields(tmp_path,payload):
    l=ProviderEvidenceLedger(tmp_path/'x.db')
    with pytest.raises(ValueError): l.append('event_000000000001','provider_check',1,payload)


def test_timestamp_bool_rejected(tmp_path):
    with pytest.raises(ValueError): ProviderEvidenceLedger(tmp_path/'x.db').append('event_000000000001','provider_check',True,{'status':'PASS'})


def test_hash_chain_detects_tamper(tmp_path):
    p=tmp_path/'x.db'; l=ProviderEvidenceLedger(p)
    l.append('event_000000000001','provider_check',1,{'status':'PASS','provider':'tiingo'})
    l.append('event_000000000002','schema_result',2,{'status':'PASS','provider':'dxy','schema_version':'v01'})
    with sqlite3.connect(p) as db: db.execute("UPDATE evidence SET payload_json='{}' WHERE seq=1")
    assert l.verify()['status']=='FAIL'


def test_summary_is_non_executing(tmp_path):
    s=ProviderEvidenceLedger(tmp_path/'x.db').summary()
    assert s['records']==0 and s['execution_enabled'] is False and s['orders_sent']==0


def test_concurrent_idempotency(tmp_path):
    import threading
    l=ProviderEvidenceLedger(tmp_path/'x.db'); out=[]
    def f(): out.append(l.append('event_000000000001','provider_check',1,{'status':'PASS'} )['status'])
    ts=[threading.Thread(target=f) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert out.count('APPENDED')==1 and l.verify()['records']==1
