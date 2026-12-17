from workspace_agent.cards import build_workspace_cards


def make_bars(symbol="EURUSD", count=100, step=0.0001):
    price = 1.08 if symbol != "USDJPY" else 155.0
    return [{
        "ts": (i + 1) * 300000,
        "open": price + i * step,
        "high": price + i * step + step * 2,
        "low": price + i * step - step,
        "close": price + i * step + step,
        "complete": True,
    } for i in range(count)]


def test_four_distinct_cards_are_returned_for_each_supported_pair():
    for symbol in ("EURUSD", "GBPUSD", "USDJPY"):
        bars = {tf: make_bars(symbol, 100, 0.01 if symbol == "USDJPY" else 0.0001)
                for tf in ("M5", "M15", "H1", "H4", "D1")}
        cards = build_workspace_cards(symbol, bars)
        assert [x["card_type"] for x in cards] == [
            "SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"
        ]
        assert all(x["brand"] == "ELIA WORKSPACE AGENT" for x in cards)
        assert all(x["execution_enabled"] is False for x in cards)


def test_cards_are_never_mislabeled_as_approved_trade_signals():
    cards = build_workspace_cards("EURUSD", {"M5": make_bars()})
    assert all(x["evidence_state"] == "RESEARCH_ONLY" for x in cards)
    assert all(x["decision"] == "OBSERVE_ONLY" for x in cards)
    assert all(x["status"] != "ACTIVE" for x in cards)
    assert all("entry" not in x["facts"] and "stop_loss" not in x["facts"] for x in cards)


def test_missing_timeframes_are_explicit_not_fabricated():
    cards = build_workspace_cards("USDJPY", {"M5": make_bars("USDJPY")})
    by_type = {x["card_type"]: x for x in cards}
    assert by_type["SCALP"]["status"] == "OBSERVATION_AVAILABLE"
    assert by_type["MULTI_DAY"]["status"] == "INSUFFICIENT_DATA"
    assert by_type["FUTURE_TURNING_POINT"]["facts"]["confirmation"] == "NOT_CONFIRMED"


def test_unsupported_symbol_is_rejected():
    try:
        build_workspace_cards("XAUUSD", {})
    except ValueError:
        pass
    else:
        raise AssertionError("unsupported symbol must be rejected")
