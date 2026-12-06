import csv, json
from pathlib import Path
import pytest
from paper_governance_steps122_132 import QuoteRecord
from quote_evidence_pipeline_steps134_145 import (import_and_normalize, to_quote_records,
 build_import_audit, compare_quote_sets, quote_health, context_source_gate,
 forward_paper_gate, export_mobile_audit, pipeline_status)

H=['symbol','source_timestamp','received_timestamp','bid','ask','provider']
def mkcsv(p, rows, header=H):
    with p.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(header); w.writerows(rows)
def row(t='2026-12-05T10:00:00Z', sym='EURUSD', bid='1.1000', ask='1.1001', provider='A', ps=None):
    r=[sym,t,'2026-12-05T10:00:01Z',bid,ask,provider]
    if ps is not None: r.append(ps)
    return r

def test_134_optional_provider_symbol_and_legacy(tmp_path):
    p=tmp_path/'a.csv'; mkcsv(p,[row()]); a=import_and_normalize(p)
    assert a['contract_version']==1 and len(to_quote_records(a))==1
    p2=tmp_path/'b.csv'; mkcsv(p2,[row(ps='EURUSD.pro')],H+['provider_symbol']); b=import_and_normalize(p2)
    assert b['contract_version']==2 and b['accepted'][0]['provider_symbol']=='EURUSD.pro'

def test_135_records_are_offline_and_compatible(tmp_path):
    p=tmp_path/'a.csv'; mkcsv(p,[row()]); result=import_and_normalize(p)
    q=to_quote_records(result)[0]; q.validate()
    assert q.sequence==1 and q.provider=='A'

def test_136_audit_is_honest(tmp_path):
    p=tmp_path/'a.csv'; mkcsv(p,[row()]); a=build_import_audit(import_and_normalize(p))
    assert a['source_authenticated'] is False and a['execution_enabled'] is False
    assert a['rows_accepted']==1

def test_137_compare_aligned_data():
    a=QuoteRecord('a','EUR/USD','a',1000,1000,1,1.1,1.1001)
    b=QuoteRecord('b','EUR/USD','b',1000,1000,1,1.1000,1.1002)
    r=compare_quote_sets([a],[b],tolerance_pips=2)
    assert r['matched_count']==1 and r['source_authenticated'] is False

def test_137_reject_duplicate_keys():
    a=QuoteRecord('a','EUR/USD','a',1000,1000,1,1.1,1.1001)
    b=QuoteRecord('b','EUR/USD','b',1000,1000,2,1.1,1.1001)
    with pytest.raises(ValueError): compare_quote_sets([a,b],[])

def test_138_health_stale_and_fresh():
    q=QuoteRecord('a','EUR/USD','a',900,950,1,1.1,1.1001)
    r=quote_health([q],now_ms=1000,max_age_ms=100)
    assert r['fresh']==1 and r['status']=='DATA_PRESENT_NOT_AUTHENTICATED'

def test_139_140_context_fail_closed():
    r=context_source_gate(dxy_status='UNKNOWN',news_status='MISSING',max_age_ok=False,source_authenticated=False)
    assert r['status']=='WAIT' and len(r['blockers'])==4

def test_141_142_forward_paper_requires_all_evidence():
    r=forward_paper_gate(quote_health_report={'fresh':1,'source_authenticated':False},
       context_gate={'status':'WAIT'},broker_costs_verified=False,strategy_approved=False)
    assert r['status']=='RESEARCH_HOLD' and r['orders_sent']==0

def test_143_144_mobile_export_read_only(tmp_path):
    p=tmp_path/'audit.json'; h=export_mobile_audit({'status':'WAIT'},p)
    d=json.loads(p.read_text()); assert len(h)==64 and d['read_only'] and not d['execution_enabled']

def test_145_status_truthful():
    s=pipeline_status(); assert s['android_apk']=='NOT_BUILT' and s['dxy_live']=='NOT_VERIFIED'

def test_invalid_provider_symbol_metadata_quarantined(tmp_path):
    p=tmp_path/'a.csv'; mkcsv(p,[row(ps='bad\nname')],H+['provider_symbol'])
    a=import_and_normalize(p)
    assert a['rows_quarantined']==1 and a['rows_accepted']==0
