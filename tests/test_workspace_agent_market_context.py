import json
from datetime import datetime, timezone, timedelta

from workspace_agent.data_provider import EliaQuantReadOnlyClient


class Response:
    status = 200
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, n=-1):
        return json.dumps(self.payload).encode("utf-8")


def test_market_context_uses_high_impact_news_and_forex_calendar_only():
    now = datetime.now(timezone.utc)
    body = {
        "read_only": True,
        "dxy": {"valid": True, "value": 104.2, "source": "fixture"},
        "news": {"status": "ok", "events": [
            {"currency": "USD", "impact": "HIGH", "name": "CPI"},
            {"currency": "EUR", "impact": "MEDIUM", "name": "PMI"},
        ]},
        "forex_calendar": {"status": "ok", "events": [
            {"currency": "GBP", "impact": "HIGH", "name": "BoE Rate"},
            {"currency": "USD", "impact": "LOW", "name": "Survey"},
        ]},
    }
    seen = []
    def opener(request, timeout):
        seen.append((request.get_method(), request.full_url, request.get_header("X-elia-quant-readonly")))
        return Response(body)
    client = EliaQuantReadOnlyClient(
        "https://elia-quant.example", "read-secret", opener=opener,
    )
    result = client.market_context()
    assert result["news"]["filter"] == "HIGH_ONLY"
    assert [x["name"] for x in result["news"]["events"]] == ["CPI"]
    assert result["economic_indicators"]["filter"] == "HIGH_ONLY"
    assert [x["name"] for x in result["economic_indicators"]["events"]] == ["BoE Rate"]
    assert result["dxy"]["valid"] is True
    assert seen == [("GET", "https://elia-quant.example/api/market-context", "read-secret")]


def test_usdjpy_market_candles_are_requested_from_the_readonly_market_route():
    now = datetime.now(timezone.utc)
    bars = []
    start = now - timedelta(minutes=5 * 40)
    for i in range(40):
        price = 155.0 + i * 0.001
        bars.append({
            "ts": int((start + timedelta(minutes=5 * i)).timestamp() * 1000),
            "open": price, "high": price + 0.02,
            "low": price - 0.02, "close": price + 0.001, "complete": True,
        })
    seen = []
    def opener(request, timeout):
        seen.append(request.full_url)
        return Response({
            "valid": True, "symbol": "USDJPY", "timeframe": "M5",
            "source": "fixture-verified-usdjpy", "candles": bars,
        })
    client = EliaQuantReadOnlyClient("https://elia-quant.example", "read-secret", opener=opener)
    result = client.candles("USDJPY", "M5")
    assert result["symbol"] == "USDJPY"
    assert result["pip_size"] == 0.01
    assert len(result["candles"]) == 40
    assert seen[0].startswith("https://elia-quant.example/api/market-candles?")
    assert "symbol=USDJPY" in seen[0]
