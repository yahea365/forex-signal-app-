import json, sqlite3
from workspace_agent.data_provider import EliaQuantReadOnlyClient, DataProviderError
from workspace_agent.engines import run_engines
from workspace_agent.report import build_report
from workspace_agent.store import ResearchStore

class Response:
    status=200
    def __init__(self, payload): self.payload=payload
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self,n=-1): return json.dumps(self.payload).encode()

def bars(n=80):
    return [{"ts":i*900000+900000,"open":1+i*.0001,"high":1.001+i*.0001,"low":.999+i*.0001,"close":1+i*.0001,"complete":True} for i in range(n)]

def test_client_only_calls_allowlisted_get_endpoints():
    seen=[]
    def opener(req,timeout):
        seen.append((req.full_url,req.get_method(),req.get_header("X-elia-quant-readonly")))
        return Response({"symbol":"EURUSD","timeframe":"M15","valid":True,"source":"test","candles":bars()})
    c=EliaQuantReadOnlyClient("https://example.test","secret",opener=opener)
    got=c.candles("EURUSD","M15")
    assert len(got["candles"])==80
    assert seen[0][1]=="GET" and seen[0][2]=="secret"
    assert "/api/market-candles?" in seen[0][0]

def test_client_rejects_symbols_outside_verified_three_pair_allowlist():
    c=EliaQuantReadOnlyClient("https://example.test","secret")
    try: c.candles("XAUUSD","M15")
    except DataProviderError: pass
    else: raise AssertionError("unsupported symbol must be rejected")

def test_client_accepts_usdjpy_with_three_decimal_price_convention():
    rows=[{"ts":i*900000+900000,"open":155.300,"high":155.400,
           "low":155.200,"close":155.350,"complete":True} for i in range(80)]
    payload={"symbol":"USDJPY","timeframe":"M15","valid":True,
             "source":"BiQuote OHLC","candles":rows}
    c=EliaQuantReadOnlyClient("https://example.test","secret",
        opener=lambda req,timeout:Response(payload))
    got=c.candles("USDJPY","M15")
    assert len(got["candles"])==80
    assert got["candles"][-1]["close"]==155.350

def test_client_rejects_usdjpy_prices_with_invalid_precision():
    rows=[{"ts":i*900000+900000,"open":155.3001,"high":155.400,
           "low":155.200,"close":155.350,"complete":True} for i in range(80)]
    payload={"symbol":"USDJPY","timeframe":"M15","valid":True,
             "source":"BiQuote OHLC","candles":rows}
    c=EliaQuantReadOnlyClient("https://example.test","secret",
        opener=lambda req,timeout:Response(payload))
    try: c.candles("USDJPY","M15")
    except DataProviderError: pass
    else: raise AssertionError("invalid JPY precision must be rejected")

def test_client_rejects_bad_ohlc():
    payload={"symbol":"EURUSD","timeframe":"M15","valid":True,"candles":bars()}
    payload["candles"][5]["high"]=0.5
    c=EliaQuantReadOnlyClient("https://example.test","secret",opener=lambda *a,**k:Response(payload))
    try: c.candles("EURUSD","M15")
    except DataProviderError: pass
    else: raise AssertionError("bad OHLC must be rejected")

def test_eight_engine_slots_are_always_returned():
    data={tf:bars() for tf in ("M5","M15","H1","H4","D1")}
    result=run_engines("EURUSD",data,{"dxy":{"valid":False},"news":{"status":"unknown"}})
    assert len(result)==8
    assert all(x["evidence_state"]=="RESEARCH_ONLY" and x["decision"]=="OBSERVE_ONLY" for x in result)
    assert next(x for x in result if x["engine_id"]=="FORECAST_AI")["status"]=="NOT_CONFIGURED"

def test_sqlite_journal_roundtrip(tmp_path):
    store=ResearchStore(str(tmp_path/"agent.sqlite3"))
    run=store.start_run({"test":True})
    store.save_candles("EURUSD","M15","test",bars())
    outputs=run_engines("EURUSD",{"M15":bars()})
    store.save_engine_results(run,outputs)
    report=build_report(run,outputs)
    store.save_report(run,"dry_run",report)
    store.finish_run(run,"COMPLETED",{})
    summary=store.summary()
    assert summary["runs"]==1 and summary["candles"]==80 and summary["engine_results"]==8
    assert "بدون معامله خودکار" in report

def test_readonly_http_redirects_are_not_followed():
    from workspace_agent.data_provider import _NoRedirect
    handler=_NoRedirect()
    req=__import__("urllib.request",fromlist=["Request"]).Request("https://safe.example/api/candles")
    assert handler.redirect_request(req,None,302,"Found",{},"https://attacker.example/collect") is None

def test_statistical_engine_runs_time_ordered_oos_evaluation():
    from workspace_agent.engines import run_engines
    data=[]
    price=1.1
    for i in range(500):
        price *= 1 + (0.00012 if i%3 else -0.00008)
        data.append({"ts":(i+1)*3600000,"open":price,"high":price*1.0001,"low":price*.9999,"close":price})
    result=next(x for x in run_engines("EURUSD",{"H1":data}) if x["engine_id"]=="FORECAST_STATISTICAL")
    assert result["facts"]["model"]=="AR1_RESEARCH_BASELINE"
    assert result["facts"]["oos_samples"] >= 30
    assert result["facts"]["approval"]=="NOT_APPROVED_RESEARCH_ONLY"
    assert result["facts"]["probabilities_calibrated"] is False
