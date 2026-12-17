import json
from urllib.parse import urlsplit, parse_qs

from workspace_agent.data_provider import EliaQuantReadOnlyClient, DataProviderError
from workspace_agent.engines import run_engines
from workspace_agent.report import build_report
from workspace_agent.store import ResearchStore


class Response:
    status = 200
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, n=-1):
        return json.dumps(self.payload).encode()


def bars(symbol="EURUSD", n=80):
    p = 155.3 if symbol == "USDJPY" else (1.27 if symbol == "GBPUSD" else 1.08)
    pip = 0.01 if symbol == "USDJPY" else 0.0001
    return [{
        "ts": i * 900000 + 900000, "open": p,
        "high": p + pip * 10, "low": p - pip * 10,
        "close": p, "complete": True,
    } for i in range(n)]


def candle_payload(symbol="EURUSD", timeframe="M15", rows=None):
    return {"valid": True, "symbol": symbol, "timeframe": timeframe,
            "candles": rows or bars(symbol), "source": "ELIA QUANT validated market candles",
            "execution_enabled": False}


def context_payload():
    return {
        "read_only": True, "execution_enabled": False,
        "source": "ELIA QUANT market context",
        "dxy": {"status": "valid", "value": 104.2},
        "news": {"status": "clear", "events": [
            {"currency": "USD", "impact": "HIGH", "name": "CPI"},
            {"currency": "EUR", "impact": "MEDIUM", "name": "PMI"},
            {"currency": "GBP", "importance": "LOW", "name": "Survey"},
        ]},
    }


def snapshot_payload():
    now=1800000000000
    data={}
    for symbol in ("EURUSD","GBPUSD","USDJPY"):
        data[symbol]={"M15":bars(symbol)}
    return {"updated_at_ms":now,"execution_enabled":False,"source":"ELIA QUANT validated snapshot",
        "snapshot":{"bars":data,"dxy":{"status":"valid","value":104.2},
        "news":{"status":"clear","events":[
            {"currency":"USD","impact":"HIGH","name":"CPI"},
            {"currency":"EUR","impact":"MEDIUM","name":"PMI"},
            {"currency":"GBP","importance":"LOW","name":"Survey"}]},
        "economic_indicators":{"status":"ok","events":[
            {"currency":"USD","impact":"HIGH","name":"FOMC"},
            {"currency":"EUR","impact":"MEDIUM","name":"PMI"}]}}}


def test_client_only_calls_exact_authenticated_get_snapshot_route():
    seen=[]
    def opener(req,timeout):
        seen.append((req.full_url,req.get_method(),req.get_header("X-elia-quant-readonly"),req.data))
        return Response(snapshot_payload())
    client=EliaQuantReadOnlyClient("https://example.test","secret",opener=opener)
    got=client.candles("EURUSD","M15")
    context=client.market_context()
    assert len(got["candles"])==80
    assert context["read_only"] is True
    assert [event["name"] for event in context["news"]["events"]]==["CPI"]
    assert [event["name"] for event in context["economic_indicators"]["events"]]==["FOMC"]
    assert seen==[("https://example.test/api/quant/research-agent/snapshot","GET","secret",None)]

def test_client_accepts_usdjpy_with_verified_jpy_pip_convention():
    client = EliaQuantReadOnlyClient("https://example.test", "secret",
        opener=lambda req, timeout: Response(snapshot_payload()))
    got = client.candles("USDJPY", "M15")
    assert len(got["candles"]) == 80
    assert got["candles"][-1]["close"] == 155.3
    assert got["pip_size"] == 0.01


def test_client_rejects_symbols_outside_three_pair_allowlist():
    client = EliaQuantReadOnlyClient("https://example.test", "secret")
    try:
        client.candles("XAUUSD", "M15")
    except DataProviderError:
        pass
    else:
        raise AssertionError("unsupported symbol must be rejected")


def test_client_rejects_usdjpy_prices_with_invalid_scale():
    rows = bars("USDJPY")
    rows[10]["open"] = 15.530
    client = EliaQuantReadOnlyClient("https://example.test", "secret",
        opener=lambda req, timeout: Response(candle_payload("USDJPY", "M15", rows)))
    try:
        client.candles("USDJPY", "M15")
    except DataProviderError:
        pass
    else:
        raise AssertionError("invalid JPY precision must be rejected")


def test_client_rejects_bad_ohlc_and_invalid_market_candle_contract():
    rows = bars()
    rows[5]["high"] = 0.5
    client = EliaQuantReadOnlyClient("https://example.test", "secret",
        opener=lambda req, timeout: Response(candle_payload("EURUSD", "M15", rows)))
    try:
        client.candles("EURUSD", "M15")
    except DataProviderError:
        pass
    else:
        raise AssertionError("bad OHLC must be rejected")


def test_client_rejects_context_that_does_not_confirm_read_only():
    data = context_payload()
    data["execution_enabled"] = True
    client = EliaQuantReadOnlyClient("https://example.test", "secret",
        opener=lambda req, timeout: Response(data))
    try:
        client.market_context()
    except DataProviderError:
        pass
    else:
        raise AssertionError("context without read-only confirmation must be rejected")


def test_eight_engine_slots_are_always_returned():
    data = {tf: bars() for tf in ("M5", "M15", "H1", "H4", "D1")}
    result = run_engines("EURUSD", data, {"dxy": {"valid": False}, "news": {"status": "unknown"}})
    assert len(result) == 8
    assert all(x["evidence_state"] == "RESEARCH_ONLY" and x["decision"] == "OBSERVE_ONLY" for x in result)
    assert next(x for x in result if x["engine_id"] == "FORECAST_AI")["status"] == "NOT_CONFIGURED"


def test_sqlite_journal_roundtrip(tmp_path):
    store = ResearchStore(str(tmp_path / "agent.sqlite3"))
    run = store.start_run({"test": True})
    store.save_candles("EURUSD", "M15", "test", bars())
    outputs = run_engines("EURUSD", {"M15": bars()})
    store.save_engine_results(run, outputs)
    report = build_report(run, outputs)
    store.save_report(run, "dry_run", report)
    store.finish_run(run, "COMPLETED", {})
    summary = store.summary()
    assert summary["runs"] == 1 and summary["candles"] == 80 and summary["engine_results"] == 8
    assert "بدون معامله خودکار" in report


def test_readonly_http_redirects_are_not_followed():
    from workspace_agent.data_provider import _NoRedirect
    handler = _NoRedirect()
    req = __import__("urllib.request", fromlist=["Request"]).Request(
        "https://safe.example/api/quant/research-agent/snapshot"
    )
    assert handler.redirect_request(req, None, 302, "Found", {},
                                    "https://attacker.example/collect") is None


def test_statistical_engine_runs_time_ordered_oos_evaluation():
    data = []
    price = 1.1
    for i in range(500):
        price *= 1 + (0.00012 if i % 3 else -0.00008)
        data.append({"ts": (i + 1) * 3600000, "open": price,
                     "high": price * 1.0001, "low": price * .9999, "close": price})
    result = next(x for x in run_engines("EURUSD", {"H1": data})
                  if x["engine_id"] == "FORECAST_STATISTICAL")
    assert result["facts"]["model"] == "AR1_RESEARCH_BASELINE"
    assert result["facts"]["oos_samples"] >= 30
    assert result["facts"]["approval"] == "NOT_APPROVED_RESEARCH_ONLY"
    assert result["facts"]["probabilities_calibrated"] is False


def test_client_retries_transient_gateway_failure_without_changing_or_fabricating_data(monkeypatch):
    from urllib.error import HTTPError
    import workspace_agent.data_provider as provider
    calls=[]
    def opener(req,timeout):
        calls.append(req.full_url)
        if len(calls)==1:
            raise HTTPError(req.full_url,502,"Bad Gateway",{},None)
        return Response(snapshot_payload())
    monkeypatch.setattr(provider.time,"sleep",lambda _:None)
    client=EliaQuantReadOnlyClient("https://example.test","secret",opener=opener)
    got=client.candles("EURUSD","M15")
    assert len(calls)==2
    assert len(got["candles"])==80
    assert got["source"]=="ELIA QUANT validated snapshot"
