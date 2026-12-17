import json
from datetime import datetime, timezone, timedelta

from workspace_agent.data_provider import EliaQuantReadOnlyClient


class Response:
    status = 200
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, n=-1): return json.dumps(self.payload).encode("utf-8")


def snapshot_payload(bars=None):
    now = datetime.now(timezone.utc)
    if bars is None:
        bars = {}
        for symbol, base, step in (("EURUSD", 1.08, .00001), ("GBPUSD", 1.27, .00001), ("USDJPY", 155.0, .001)):
            rows = []
            start = now - timedelta(minutes=5 * 40)
            for i in range(40):
                price = base + i * step
                delta = .0001 if symbol != "USDJPY" else .02
                rows.append({"ts": int((start + timedelta(minutes=5*i)).timestamp()*1000),
                    "open":price,"high":price+delta,"low":price-delta,"close":price+step,
                    "complete":True})
            bars[symbol] = {"M5":rows}
    return {"updated_at_ms":int(now.timestamp()*1000),"execution_enabled":False,
        "snapshot":{"bars":bars,"dxy":{"valid":True,"value":104.2,"source":"fixture"},
            "news":{"status":"ok","events":[
                {"currency":"USD","impact":"HIGH","name":"CPI"},
                {"currency":"EUR","impact":"MEDIUM","name":"PMI"}]},
            "economic_indicators":{"status":"ok","events":[
                {"currency":"GBP","impact":"HIGH","name":"BoE Rate"},
                {"currency":"USD","impact":"LOW","name":"Survey"}]},
            "now_ms":int(now.timestamp()*1000),"source":"ELIA QUANT validated market snapshot"}}


def test_market_context_uses_high_impact_news_and_calendar_from_snapshot():
    seen=[]
    def opener(request, timeout):
        seen.append((request.get_method(),request.full_url,request.get_header("X-elia-quant-readonly")))
        return Response(snapshot_payload())
    client=EliaQuantReadOnlyClient("https://elia-quant.example","agent-secret",opener=opener)
    result=client.market_context()
    assert result["news"]["filter"]=="HIGH_ONLY"
    assert [x["name"] for x in result["news"]["events"]]==["CPI"]
    assert result["economic_indicators"]["filter"]=="HIGH_ONLY"
    assert [x["name"] for x in result["economic_indicators"]["events"]]==["BoE Rate"]
    assert result["dxy"]["valid"] is True
    assert seen==[("GET","https://elia-quant.example/api/quant/research-agent/snapshot","agent-secret")]


def test_usdjpy_candles_are_read_from_validated_snapshot_with_three_decimal_pip():
    body=snapshot_payload()
    seen=[]
    def opener(request,timeout):
        seen.append((request.get_method(),request.full_url,request.get_header("X-elia-quant-readonly")))
        return Response(body)
    client=EliaQuantReadOnlyClient("https://elia-quant.example","agent-secret",opener=opener)
    result=client.candles("USDJPY","M5")
    assert result["symbol"]=="USDJPY"
    assert result["pip_size"]==0.01
    assert len(result["candles"])==40
    assert seen==[("GET","https://elia-quant.example/api/quant/research-agent/snapshot","agent-secret")]
    # Context and candles share one cached authenticated snapshot per cycle.
    client.market_context()
    assert len(seen)==1


def test_snapshot_candle_validation_rejects_bad_price_scale_and_order():
    body=snapshot_payload()
    body["snapshot"]["bars"]["USDJPY"]["M5"][0]["close"]=1.55
    client=EliaQuantReadOnlyClient("https://elia-quant.example","agent-secret",
        opener=lambda *a,**k:Response(body))
    import pytest
    with pytest.raises(Exception):
        client.candles("USDJPY","M5")
