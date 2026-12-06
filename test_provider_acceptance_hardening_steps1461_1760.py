import threading
import pytest
from provider_acceptance_hardening_steps1461_1760 import (
    sign_provenance, verify_provenance, ReplayGuard, FreshnessPolicy, assess_freshness,
    ProviderCircuitBreaker, normalize_provider_payload, staging_acceptance,
    SafeProviderMetrics, provider_readiness,
)

KEY=b'k'*32

def test_signature_roundtrip_and_tamper():
    env=sign_provenance({'provider':'tiingo','hash':'abc'},KEY)
    assert verify_provenance(env,KEY)
    env['record']['hash']='changed'
    assert not verify_provenance(env,KEY)

@pytest.mark.parametrize('key',[b'',b'x'*31,'x'*32,None])
def test_signature_rejects_bad_key(key):
    with pytest.raises(ValueError): sign_provenance({'a':1},key)

def test_signature_rejects_noncanonical_nan():
    with pytest.raises(ValueError): sign_provenance({'x':float('nan')},KEY)

def test_replay_guard_duplicate_expiry_and_capacity():
    g=ReplayGuard(capacity=2,ttl_ms=1000)
    assert g.accept('nonce_abcdefghijkl',1000)
    assert not g.accept('nonce_abcdefghijkl',1100)
    assert g.accept('nonce_abcdefghijkl',2101)
    assert g.accept('nonce_abcdefghijkl2',2200)
    assert g.accept('nonce_abcdefghijkl3',2300)
    assert len(g._seen)<=2

@pytest.mark.parametrize('nonce',['short','has space 123456','x'*129,''])
def test_replay_guard_rejects_invalid_nonce(nonce):
    assert not ReplayGuard().accept(nonce,1000)

def test_replay_guard_thread_safety():
    g=ReplayGuard(); results=[]
    def run(): results.append(g.accept('same_nonce_123456',1000))
    ts=[threading.Thread(target=run) for _ in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(results)==1

def test_freshness_pass_stale_and_future():
    assert assess_freshness(99000,100000)['status']=='PASS'
    assert assess_freshness(1,100000)['reason']=='stale_observation'
    assert assess_freshness(110000,100000)['reason']=='timestamp_in_future'

def test_freshness_bad_timestamps_fail_closed():
    assert assess_freshness(True,1000)['status']=='WAIT'
    with pytest.raises(ValueError): FreshnessPolicy(max_age_ms=True)

def test_breaker_open_half_open_single_probe_and_close():
    b=ProviderCircuitBreaker(2,100)
    b.failure(100); b.failure(110)
    assert b.snapshot(150)['state']=='OPEN'
    assert b.allow(210)
    assert not b.allow(211)
    assert b.snapshot(211)['state']=='PROBE_IN_FLIGHT'
    b.success()
    assert b.snapshot(212)['state']=='CLOSED' and b.allow(212)

def test_breaker_probe_failure_reopens():
    b=ProviderCircuitBreaker(1,100); b.failure(100)
    assert b.allow(200); b.failure(201)
    assert b.snapshot(202)['state']=='OPEN'

@pytest.mark.parametrize('args',[(0,100),(21,100),(2,99),(2,3600001)])
def test_breaker_rejects_bad_policy(args):
    with pytest.raises(ValueError): ProviderCircuitBreaker(*args)

def test_normalize_tiingo_fixture():
    r=normalize_provider_payload('tiingo',[{'bidPrice':1.1,'askPrice':1.2,'timestamp':'2026-12-06T00:00:00Z'}],symbol='EURUSD')
    assert r['status']=='PASS' and r['quote_eligible'] and r['bid']==1.1

def test_normalize_dxy_fixture():
    r=normalize_provider_payload('dxy',{'bid':99.1,'ask':99.2,'timestamp_ms':123},symbol='DXY')
    assert r['status']=='PASS'

def test_news_never_quote_eligible():
    r=normalize_provider_payload('news',{'items':[{'title':'x'}]},symbol='EURUSD')
    assert r['status']=='PASS' and r['quote_eligible'] is False

@pytest.mark.parametrize('payload',[{}, {'bid':1,'ask':2}, {'bid':True,'ask':2,'timestamp_ms':1}, {'bid':2,'ask':1,'timestamp_ms':1}])
def test_dxy_bad_payload_wait(payload):
    assert normalize_provider_payload('dxy',payload,symbol='EURUSD')['status']=='WAIT'

def test_staging_gate_requires_all_ids_and_never_deploys():
    assert staging_acceptance(None)['status']=='WAIT'
    e={k:'evid-1234' for k in ('provider_host_review_id','tls_test_id','secret_manager_review_id','auth_test_id','independent_feed_test_id','operator_approval_id')}
    r=staging_acceptance(e)
    assert r['status']=='PASS' and r['deployment_allowed'] is False and r['orders_sent']==0
    e['tls_test_id']='secret=do-not-accept'
    assert staging_acceptance(e)['status']=='WAIT'

def test_metrics_allowlist_and_snapshot_copy():
    m=SafeProviderMetrics(); m.increment('request_ok',2)
    s=m.snapshot(); s['request_ok']=999
    assert m.snapshot()['request_ok']==2
    with pytest.raises(ValueError): m.increment('api_key')
    with pytest.raises(ValueError): m.increment('timeout',True)

def test_readiness_is_strict_and_non_executing():
    kwargs=dict(authenticated=True,tls_verified=True,independent=True,fresh=True,schema_valid=True,operator_approved=True)
    assert provider_readiness(**kwargs)['status']=='PASS'
    kwargs['authenticated']=1
    r=provider_readiness(**kwargs)
    assert r['status']=='WAIT' and r['execution_enabled'] is False and r['orders_sent']==0
