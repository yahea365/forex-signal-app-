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
        for card in cards[:3]:
            candidate = card["facts"]["candidate"]
            assert candidate is not None
            assert candidate["tier"] in {"STRONG", "VALID", "FORMING"}
            assert candidate["tier_index"] in {1, 2, 3}
            assert candidate["execution_enabled"] is False


def test_cards_are_never_mislabeled_as_approved_trade_signals():
    cards = build_workspace_cards("EURUSD", {"M5": make_bars()})
    assert all(x["evidence_state"] == "RESEARCH_ONLY" for x in cards)
    assert all(x["decision"] == "OBSERVE_ONLY" for x in cards)
    assert all(x["status"] != "ACTIVE" for x in cards)
    assert all("entry" not in x["facts"] and "stop_loss" not in x["facts"] for x in cards)


def test_missing_timeframes_are_explicit_not_fabricated():
    cards = build_workspace_cards("USDJPY", {"M5": make_bars("USDJPY")})
    by_type = {x["card_type"]: x for x in cards}
    assert by_type["SCALP"]["status"] == "DEMO_CANDIDATE_AVAILABLE"
    assert by_type["MULTI_DAY"]["status"] == "INSUFFICIENT_DATA"
    assert by_type["FUTURE_TURNING_POINT"]["facts"]["confirmation"] == "NOT_CONFIRMED"


def test_unsupported_symbol_is_rejected():
    try:
        build_workspace_cards("XAUUSD", {})
    except ValueError:
        pass
    else:
        raise AssertionError("unsupported symbol must be rejected")


def test_type_four_candidate_uses_weighted_partial_evidence_for_demo_testing():
    now = 1_800_000_000_000
    h1=[]
    price=1.1000
    for i in range(80):
        price -= 0.00015
        h1.append({"ts":now-(79-i)*3_600_000,"open":price+0.00005,
                   "high":price+0.00010,"low":price-0.00010,
                   "close":price-0.00005,"complete":True})
    # Strong bullish rejection near the recent H1 low, while M15 momentum turns up.
    h1[-1]={"ts":now,"open":price-0.0002,"high":price+0.0002,
            "low":price-0.0006,"close":price+0.00008,"complete":True}
    m15=[]
    mprice=1.0900
    for i in range(60):
        mprice += 0.00005
        m15.append({"ts":now-(59-i)*900_000,"open":mprice-0.00002,
                    "high":mprice+0.00008,"low":mprice-0.00008,
                    "close":mprice,"complete":True})
    cards=build_workspace_cards("EURUSD",{"H1":h1,"M15":m15})
    candidate=next(x for x in cards if x["card_type"]=="FUTURE_TURNING_POINT")["facts"]["candidate"]
    assert candidate is not None
    if candidate is not None:
        assert candidate["direction"]=="BUY"
        assert candidate["execution_enabled"] is False
        assert len(candidate["take_profits"])==3
        assert candidate["label"]=="RESEARCH_ONLY_UNVALIDATED_CANDIDATE"
        assert candidate["tier"] in {"STRONG", "VALID", "FORMING"}
        assert candidate["tier_index"] in {1, 2, 3}
        assert 40 <= candidate["score"] <= 100
        assert candidate["execution_enabled"] is False
