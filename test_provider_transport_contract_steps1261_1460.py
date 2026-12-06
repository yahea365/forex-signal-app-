import pytest
from provider_transport_contract_steps1261_1460 import (
    RetryPolicy, TransportResponse, ProviderTransportContract, validate_destination,
    assess_clock_skew, build_provenance, reconcile_quotes,
)

HOSTS={"tiingo":{"api.tiingo.com"},"dxy":{"api.example.test"},"news":{"calendar.example.test"}}

def test_no_transport_means_no_network_attempt():
    c=ProviderTransportContract(allowed_hosts=HOSTS)
    r=c.get("tiingo","https://api.tiingo.com/iex/" )
    assert r["reason"]=="transport_not_injected" and c.calls==0

@pytest.mark.parametrize("url,reason",[
 ("http://api.tiingo.com/x","https_origin_required"),
 ("https://evil.test/x","host_not_allowlisted"),
 ("https://user:pass@api.tiingo.com/x","https_origin_required"),
 ("https://api.tiingo.com:444/x","https_origin_required"),
 ("https://api.tiingo.com/x#frag","fragment_not_allowed"),
 ("https://api.tiingo.com/x?api_key=secret","credential_in_url_forbidden"),
])
def test_destination_rejected(url,reason):
    assert validate_destination(url,allowed_hosts=HOSTS["tiingo"])["reason"]==reason

def test_valid_destination():
    assert validate_destination("https://api.tiingo.com/iex/",allowed_hosts=HOSTS["tiingo"])["valid"]

def test_successful_injected_transport_and_digest():
    seen=[]
    def fake(method,url,**kwargs):
        seen.append((method,url,kwargs)); return TransportResponse(200,{"price":1.2})
    c=ProviderTransportContract(fake,allowed_hosts=HOSTS)
    r=c.get("tiingo","https://api.tiingo.com/iex/")
    assert r["ok"] and r["attempts"]==1 and len(r["body_sha256"])==64
    assert seen[0][0]=="GET" and seen[0][2]["timeout"]==5.0
    assert r["orders_sent"]==0 and r["execution_enabled"] is False

def test_retry_on_503_then_success():
    calls=[]
    def fake(*a,**k):
        calls.append(1)
        return TransportResponse(503,{}) if len(calls)==1 else TransportResponse(200,{"ok":True})
    delays=[]
    c=ProviderTransportContract(fake,allowed_hosts=HOSTS,retry_policy=RetryPolicy(3,10,40),sleeper=delays.append)
    r=c.get("tiingo","https://api.tiingo.com/x")
    assert r["ok"] and r["attempts"]==2 and delays==[0.01]

def test_retry_is_bounded():
    c=ProviderTransportContract(lambda *a,**k:TransportResponse(503,{}),allowed_hosts=HOSTS,
                                retry_policy=RetryPolicy(2,0,0))
    r=c.get("tiingo","https://api.tiingo.com/x")
    assert not r["ok"] and r["attempts"]==2 and c.calls==2

def test_timeout_retries_then_fails_without_leaking_exception():
    def timeout(*a,**k): raise TimeoutError("TOKEN=secret")
    c=ProviderTransportContract(timeout,allowed_hosts=HOSTS,retry_policy=RetryPolicy(2,0,0))
    r=c.get("tiingo","https://api.tiingo.com/x")
    assert r["reason"]=="transport_timeout" and "secret" not in repr(r)

@pytest.mark.parametrize("status",[400,401,403,404,422])
def test_non_retryable_http_status(status):
    c=ProviderTransportContract(lambda *a,**k:TransportResponse(status,{}),allowed_hosts=HOSTS)
    r=c.get("tiingo","https://api.tiingo.com/x")
    assert r["reason"]=="http_status_rejected" and r["attempts"]==1

def test_bad_transport_return_rejected():
    c=ProviderTransportContract(lambda *a,**k:{"status":200},allowed_hosts=HOSTS)
    assert c.get("tiingo","https://api.tiingo.com/x")["reason"]=="invalid_transport_response"

def test_response_size_limit():
    c=ProviderTransportContract(lambda *a,**k:TransportResponse(200,{"x":"123456"}),
                                allowed_hosts=HOSTS,max_response_bytes=5)
    assert c.get("tiingo","https://api.tiingo.com/x")["reason"]=="response_too_large"

def test_non_json_shape_rejected():
    c=ProviderTransportContract(lambda *a,**k:TransportResponse(200,"html"),allowed_hosts=HOSTS)
    assert c.get("tiingo","https://api.tiingo.com/x")["reason"]=="response_json_shape_invalid"

def test_unknown_provider_rejected_without_transport():
    c=ProviderTransportContract(lambda *a,**k:None,allowed_hosts=HOSTS)
    assert c.get("other","https://api.tiingo.com/x")["reason"]=="unknown_provider" and c.calls==0

@pytest.mark.parametrize("args",[(0,1,1),(6,1,2),(True,1,2),(3,-1,2),(3,3,2)])
def test_retry_policy_invalid(args):
    with pytest.raises(ValueError): RetryPolicy(*args)

def test_retry_delay_caps():
    p=RetryPolicy(5,100,250)
    assert [p.delay_ms(i) for i in range(4)]==[100,200,250,250]

def test_retry_index_invalid():
    with pytest.raises(ValueError): RetryPolicy().delay_ms(True)

@pytest.mark.parametrize("timeout",[0,0.01,31,float("nan"),float("inf")])
def test_timeout_bounds(timeout):
    with pytest.raises(ValueError): ProviderTransportContract(timeout_s=timeout)

def test_clock_skew_within_tolerance():
    assert assess_clock_skew(100500,100000)["status"]=="PASS"

def test_clock_skew_outside_tolerance():
    r=assess_clock_skew(106000,100000)
    assert r["status"]=="WAIT" and r["skew_ms"]==6000

@pytest.mark.parametrize("bad",[True,-1,1.2,"10"])
def test_clock_inputs_invalid(bad):
    with pytest.raises(ValueError): assess_clock_skew(bad,1000)

def test_clock_tolerance_cap():
    with pytest.raises(ValueError): assess_clock_skew(1,1,tolerance_ms=60001)

def test_provenance_is_deterministic_and_marks_unverified():
    a=build_provenance("tiingo","feed-A",1000,{"b":2,"a":1})
    b=build_provenance("tiingo","feed-A",1000,{"a":1,"b":2})
    assert a["payload_sha256"]==b["payload_sha256"]
    assert a["provider_authenticated"] is False and a["source_independence_verified"] is False

@pytest.mark.parametrize("provider,source,ts,payload",[("x","a",1,{}),("tiingo","",1,{}),("tiingo","a",True,{})])
def test_provenance_invalid_inputs(provider,source,ts,payload):
    with pytest.raises(ValueError): build_provenance(provider,source,ts,payload)

def test_provenance_rejects_nonfinite_payload():
    with pytest.raises(ValueError): build_provenance("tiingo","a",1,{"v":float("nan")})

def test_reconcile_two_consistent_sources():
    r=reconcile_quotes([{"source":"a","bid":1.1,"ask":1.1001},{"source":"b","bid":1.10001,"ask":1.10011}])
    assert r["accepted"] and r["status"]=="PASS" and r["independence_verified"] is False

def test_reconcile_rejects_duplicate_sources():
    r=reconcile_quotes([{"source":"a","bid":1,"ask":1.0001},{"source":"a","bid":1,"ask":1.0001}])
    assert r["reason"]=="duplicate_or_invalid_source"

def test_reconcile_rejects_outlier():
    r=reconcile_quotes([{"source":"a","bid":1,"ask":1.0001},{"source":"b","bid":1.0001,"ask":1.0002},{"source":"c","bid":1.02,"ask":1.0201}])
    assert r["status"]=="WAIT" and r["reason"]=="source_deviation_exceeded"

def test_reconcile_rejects_crossed_market():
    r=reconcile_quotes([{"source":"a","bid":1.1,"ask":1.0},{"source":"b","bid":1.1,"ask":1.2}])
    assert r["reason"]=="invalid_bid_ask"

def test_reconcile_requires_two_to_five_sources():
    assert reconcile_quotes([])["status"]=="WAIT"
    assert reconcile_quotes([{"source":"a","bid":1,"ask":1.1}])["status"]=="WAIT"

def test_reconcile_boolean_prices_rejected():
    r=reconcile_quotes([{"source":"a","bid":True,"ask":1.1},{"source":"b","bid":1,"ask":1.1}])
    assert r["reason"]=="invalid_bid_ask"
