import json, hashlib, pytest
from market_data_acceptance_steps391_450 import *
from research_evidence_governance_steps341_390 import dataset_manifest, audit_quote_rows, chronological_walk_forward

def fixture_data(tmp_path):
    p=tmp_path/"quotes.csv"; p.write_text("timestamp,bid,ask\n")
    m=dataset_manifest(p,symbol="EUR/USD",timeframe="M5",source_label="offline-fixture",provenance_verified=True)
    mp=tmp_path/"manifest.json"; mp.write_text(json.dumps(m))
    rows=[{"symbol":"EUR/USD","source_timestamp_ms":i*300000+1,"bid":1.1,"ask":1.1001} for i in range(90)]
    audit=audit_quote_rows(rows,symbol="EUR/USD",max_spread_pips=2)
    split=chronological_walk_forward([r["source_timestamp_ms"] for r in rows],min_each=10)
    return p,m,mp,audit,split

def test_valid_dataset_evidence(tmp_path):
    p,m,_,_,_=fixture_data(tmp_path)
    assert verify_dataset_evidence(m,p)["status"]=="PASS"

@pytest.mark.parametrize("mut,expected",[
    ({"provenance_verified":False},"provenance_unverified"),
    ({"sha256":"0"*64},"sha256_mismatch"),
    ({"bytes":999},"size_mismatch"),
    ({"file_name":"else.csv"},"filename_mismatch"),
    ({"timeframe":"M1"},"unsupported_timeframe"),
    ({"symbol":"USD/JPY"},"unsupported_symbol"),
    ({"schema_version":9},"unsupported_manifest_version"),
    ({"live_data":True},"live_data_claim_not_allowed"),
])
def test_manifest_tamper_rejected(tmp_path,mut,expected):
    p,m,_,_,_=fixture_data(tmp_path); m.update(mut)
    assert expected in verify_dataset_evidence(m,p)["errors"]

def test_missing_dataset_rejected(tmp_path):
    assert "dataset_missing" in verify_dataset_evidence({},tmp_path/"x")["errors"]

def test_bundle_passes(tmp_path):
    p,m,mp,a,s=fixture_data(tmp_path)
    assert build_audit_bundle(m,mp,p,a,s)["status"]=="PASS"

def test_bundle_detects_manifest_file_change(tmp_path):
    p,m,mp,a,s=fixture_data(tmp_path); mp.write_text("{}")
    assert "manifest_file_content_mismatch" in build_audit_bundle(m,mp,p,a,s)["errors"]

def test_bundle_rejects_bad_audit(tmp_path):
    p,m,mp,a,s=fixture_data(tmp_path); a["status"]="REJECT"
    assert "quote_audit_not_pass" in build_audit_bundle(m,mp,p,a,s)["errors"]

def test_bundle_rejects_bad_split(tmp_path):
    p,m,mp,a,s=fixture_data(tmp_path); s["overlap"]=True
    assert "chronological_split_not_pass" in build_audit_bundle(m,mp,p,a,s)["errors"]

def good_payload():
    return {"symbol":"EUR/USD","timeframe":"M5","timestamp":"2026-12-06T00:00:00Z",
            "bid":1.1,"ask":1.1001,"provider_request_id":"mock-1"}

def test_provider_contract_mock_passes():
    assert validate_provider_contract(good_payload(),expected_symbol="EUR/USD",
        expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)["status"]=="PASS"

@pytest.mark.parametrize("change,expected",[
    ({"symbol":"GBP/USD"},"symbol_mismatch"),({"timeframe":"H1"},"timeframe_mismatch"),
    ({"timestamp":"2020-01-01T00:00:00Z"},"stale_quote"),
    ({"timestamp":"2027-01-01T00:00:00Z"},"timestamp_in_future"),
    ({"bid":0},"invalid_bid_ask"),({"ask":1.0},"crossed_market"),
    ({"provider_request_id":None},"request_id_missing"),
])
def test_provider_contract_rejects_invalid_fields(change,expected):
    p=good_payload(); p.update(change)
    out=validate_provider_contract(p,expected_symbol="EUR/USD",expected_timeframe="M5",
        now_ms=1796515200000,max_age_ms=600000)
    assert expected in out["errors"]

def test_provider_contract_rejects_non_object():
    assert validate_provider_contract([],expected_symbol="EUR/USD",expected_timeframe="M5",
        now_ms=1,max_age_ms=100)["status"]=="REJECT"

def test_provider_policy_bounds():
    assert provider_request_policy(timeout_seconds=5,max_attempts=2)["retry_allowed"] is True

@pytest.mark.parametrize("kwargs",[
    {"timeout_seconds":0,"max_attempts":1},{"timeout_seconds":31,"max_attempts":1},
    {"timeout_seconds":1,"max_attempts":0},{"timeout_seconds":1,"max_attempts":4},
    {"timeout_seconds":True,"max_attempts":1},{"timeout_seconds":1,"max_attempts":True},
    {"timeout_seconds":1,"max_attempts":1,"retryable_statuses":[999]},
])
def test_provider_policy_rejects_unsafe_bounds(kwargs):
    with pytest.raises(ValueError): provider_request_policy(**kwargs)

def test_non_idempotent_request_never_retried():
    assert provider_request_policy(timeout_seconds=2,max_attempts=3,idempotent=False)["retry_allowed"] is False

def test_safe_error_redacts_raw_body_and_secrets():
    e=safe_provider_error(401,"AUTH_FAILED")
    assert e["credentials_included"] is False and e["raw_body_included"] is False

def test_unknown_error_is_sanitized():
    assert safe_provider_error(500,"SECRET_TOKEN=abc")["error_code"]=="PROVIDER_ERROR"

def test_multitimeframe_exact_overlap():
    frames={tf:[{"symbol":"EUR/USD","timestamp":f"2026-12-06T00:{m:02d}:00Z"} for m in (0,15,30)] for tf in ("M5","M15","H1")}
    out=audit_multitimeframe(frames,symbol="EUR/USD")
    assert out["status"]=="PASS" and out["interpolation"] is False

def test_multitimeframe_missing_frame_fails():
    assert audit_multitimeframe({"M5":[]},symbol="EUR/USD")["status"]=="REJECT"

def test_multitimeframe_no_intersection_fails():
    frames={tf:[{"symbol":"EUR/USD","timestamp":f"2026-12-06T00:{m:02d}:00Z"}] for tf,m in zip(("M5","M15","H1"),(0,5,10))}
    assert "no_exact_common_timestamps" in audit_multitimeframe(frames,symbol="EUR/USD")["errors"]

def test_multitimeframe_rejects_symbol_mismatch():
    frames={tf:[{"symbol":"GBP/USD","timestamp":"2026-12-06T00:00:00Z"}] for tf in ("M5","M15","H1")}
    assert audit_multitimeframe(frames,symbol="EUR/USD")["status"]=="REJECT"

def test_multitimeframe_rejects_duplicate_timestamps():
    frames={tf:[{"symbol":"EUR/USD","timestamp":"2026-12-06T00:00:00Z"}]*2 for tf in ("M5","M15","H1")}
    assert audit_multitimeframe(frames,symbol="EUR/USD")["status"]=="REJECT"

def test_all_outputs_remain_non_executable():
    p=good_payload()
    r=validate_provider_contract(p,expected_symbol="EUR/USD",expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)
    assert r["execution_enabled"] is False and r["signal_eligible"] is False

def test_provider_contract_rejects_bad_expected_symbol():
    assert "unsupported_symbol" in validate_provider_contract(good_payload(),expected_symbol="USD/JPY",expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)["errors"]

def test_provider_contract_rejects_bad_expected_timeframe():
    assert "unsupported_timeframe" in validate_provider_contract(good_payload(),expected_symbol="EUR/USD",expected_timeframe="M1",now_ms=1796515200000,max_age_ms=600000)["errors"]

def test_provider_contract_rejects_bool_prices():
    p=good_payload(); p["bid"]=True
    assert "invalid_bid_ask" in validate_provider_contract(p,expected_symbol="EUR/USD",expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)["errors"]

def test_provider_contract_rejects_missing_timestamp():
    p=good_payload(); p.pop("timestamp")
    assert "invalid_timestamp" in validate_provider_contract(p,expected_symbol="EUR/USD",expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)["errors"]

def test_provider_contract_rejects_naive_timestamp():
    p=good_payload(); p["timestamp"]="2026-12-06T00:00:00"
    assert "invalid_timestamp" in validate_provider_contract(p,expected_symbol="EUR/USD",expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)["errors"]

def test_provider_contract_rejects_missing_request_id():
    p=good_payload(); p.pop("provider_request_id")
    assert "request_id_missing" in validate_provider_contract(p,expected_symbol="EUR/USD",expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)["errors"]

def test_provider_contract_never_marks_source_trusted():
    r=validate_provider_contract(good_payload(),expected_symbol="EUR/USD",expected_timeframe="M5",now_ms=1796515200000,max_age_ms=600000)
    assert r["trusted_provider"] is False

def test_policy_deduplicates_statuses():
    assert provider_request_policy(timeout_seconds=1,max_attempts=1,retryable_statuses=[429,429])["retryable_statuses"]==[429]

def test_policy_exposes_no_credentials():
    assert provider_request_policy(timeout_seconds=1,max_attempts=1)["credential_logging"] is False

def test_error_sanitizer_hides_raw_provider_message():
    r=safe_provider_error(502,"password=secret")
    assert "password" not in json.dumps(r)

def test_error_sanitizer_rejects_invalid_status():
    assert safe_provider_error(999,"TIMEOUT")["status_code"] is None

def test_mtf_rejects_unsupported_symbol():
    assert "unsupported_symbol" in audit_multitimeframe({},symbol="USD/JPY")["errors"]

def test_mtf_rejects_naive_timestamp():
    frames={tf:[{"symbol":"EUR/USD","timestamp":"2026-12-06T00:00:00"}] for tf in ("M5","M15","H1")}
    assert audit_multitimeframe(frames,symbol="EUR/USD")["status"]=="REJECT"

def test_mtf_no_forward_fill_flag():
    frames={tf:[{"symbol":"EUR/USD","timestamp":"2026-12-06T00:00:00Z"}] for tf in ("M5","M15","H1")}
    assert audit_multitimeframe(frames,symbol="EUR/USD")["forward_fill"] is False

def test_mtf_output_never_signal_eligible():
    frames={tf:[{"symbol":"EUR/USD","timestamp":"2026-12-06T00:00:00Z"}] for tf in ("M5","M15","H1")}
    assert audit_multitimeframe(frames,symbol="EUR/USD")["signal_eligible"] is False

def test_audit_bundle_has_zero_orders(tmp_path):
    p,m,mp,a,s=fixture_data(tmp_path)
    assert build_audit_bundle(m,mp,p,a,s)["orders_sent"]==0

def test_audit_bundle_rejects_missing_manifest_file(tmp_path):
    p,m,mp,a,s=fixture_data(tmp_path); mp.unlink()
    assert "manifest_file_missing" in build_audit_bundle(m,mp,p,a,s)["errors"]

def test_dataset_evidence_fails_after_file_mutation(tmp_path):
    p,m,_,_,_=fixture_data(tmp_path); p.write_text("changed")
    assert verify_dataset_evidence(m,p)["status"]=="REJECT"

def test_dataset_evidence_does_not_authorize_signal(tmp_path):
    p,m,_,_,_=fixture_data(tmp_path)
    assert verify_dataset_evidence(m,p)["signal_eligible"] is False

def test_audit_bundle_does_not_authorize_execution(tmp_path):
    p,m,mp,a,s=fixture_data(tmp_path)
    assert build_audit_bundle(m,mp,p,a,s)["execution_enabled"] is False

def test_payload_size_limit_constant_is_bounded():
    assert 0 < MAX_PROVIDER_PAYLOAD_BYTES <= 5_000_000
