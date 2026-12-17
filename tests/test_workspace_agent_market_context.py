import json
from datetime import datetime, timezone, timedelta

from workspace_agent.data_provider import EliaQuantReadOnlyClient, DataProviderError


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


def candle_rows(symbol, count=40):
    now = datetime.now(timezone.utc)
    base = 155.0 if symbol == "USDJPY" else (1.27 if symbol == "GBPUSD" else 1.08)
    step = 0.001 if symbol == "USDJPY" else 0.00001
    delta = 0.01 if symbol == "USDJPY" else 0.0001
    start = now - timedelta(minutes=5 * count)
    return [
        {
            "ts": int((start + timedelta(minutes=5 * i)).timestamp() * 1000),
            "open": base + i * step,
            "high": base + i * step + delta,
            "low": base + i * step - delta,
            "close": base + (i + 1) * step,
            "complete": True,
        }
        for i in range(count)
    ]


def test_market_context_uses_only_high_impact_news_and_calendar():
    seen = []

    def opener(request, timeout):
        seen.append((request.get_method(), request.full_url,
                     request.get_header("X-elia-quant-readonly")))
        return Response({
            "source": "ELIA QUANT market context",
            "dxy": {"valid": True, "value": 104.2, "source": "fixture"},
            "news": {"status": "ok", "events": [
                {"currency": "USD", "impact": "HIGH", "name": "CPI"},
                {"currency": "EUR", "impact": "MEDIUM", "name": "PMI"},
            ]},
            "forex_calendar": {"status": "ok", "events": [
                {"currency": "GBP", "impact": "HIGH", "name": "BoE Rate"},
                {"currency": "USD", "impact": "LOW", "name": "Survey"},
            ]},
        })

    client = EliaQuantReadOnlyClient("https://elia-quant.example", "agent-secret", opener=opener)
    result = client.market_context()
    assert result["news"]["filter"] == "HIGH_ONLY"
    assert [x["name"] for x in result["news"]["events"]] == ["CPI"]
    assert result["economic_indicators"]["filter"] == "HIGH_ONLY"
    assert [x["name"] for x in result["economic_indicators"]["events"]] == ["BoE Rate"]
    assert result["dxy"]["valid"] is True
    assert result["execution_enabled"] is False
    assert seen == [("GET", "https://elia-quant.example/api/market-context", "agent-secret")]


def test_usdjpy_candles_use_scoped_endpoint_and_jpy_pip():
    seen = []

    def opener(request, timeout):
        seen.append((request.get_method(), request.full_url,
                     request.get_header("X-elia-quant-readonly")))
        from urllib.parse import urlsplit, parse_qs
        query = parse_qs(urlsplit(request.full_url).query)
        symbol = query["symbol"][0]
        timeframe = query["timeframe"][0]
        return Response({
            "valid": True, "symbol": symbol, "timeframe": timeframe,
            "source": "BiQuote validated closed candles",
            "candles": candle_rows(symbol),
        })

    client = EliaQuantReadOnlyClient("https://elia-quant.example", "agent-secret", opener=opener)
    result = client.candles("USDJPY", "M5")
    assert result["symbol"] == "USDJPY"
    assert result["pip_size"] == 0.01
    assert len(result["candles"]) == 40
    assert seen[0][0] == "GET"
    assert seen[0][1].startswith("https://elia-quant.example/api/market-candles?")
    assert seen[0][2] == "agent-secret"


def test_invalid_or_missing_market_data_fails_closed():
    client = EliaQuantReadOnlyClient(
        "https://elia-quant.example", "agent-secret",
        opener=lambda *a, **k: Response({"valid": False, "candles": []}),
    )
    import pytest
    with pytest.raises(DataProviderError):
        client.candles("EURUSD", "M15")


def test_usdjpy_price_scale_is_checked():
    rows = candle_rows("USDJPY")
    rows[0]["close"] = 1.55
    client = EliaQuantReadOnlyClient(
        "https://elia-quant.example", "agent-secret",
        opener=lambda *a, **k: Response({
            "valid": True, "symbol": "USDJPY", "timeframe": "M5",
            "candles": rows, "source": "fixture",
        }),
    )
    import pytest
    with pytest.raises(DataProviderError):
        client.candles("USDJPY", "M5")
