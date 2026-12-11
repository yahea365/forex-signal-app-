from replay_engine import replay_pair_cycle, summarize_replay
from app.quant_lab.risk_sizing import compute_position_size


class StubEngine:
    def __init__(self):
        self.seen = []

    def analyze(self, payload):
        self.seen.append(payload)
        assert all(int(row["ts"]) + {"M5":300000,"M15":900000,"H1":3600000,
                   "H4":14400000,"D1":86400000}[tf] <= payload["now_ms"]
                   for tf, rows in payload["bars"].items() for row in rows)
        return {"status": "WAIT", "reason": "TEST_WAIT"}


def _bars(tf_ms, n=65, start=1_700_000_000_000):
    rows = []
    for i in range(n):
        close = 1.10 + i * 0.00001
        rows.append({"ts": start + i * tf_ms, "open": close,
                     "high": close + 0.0001, "low": close - 0.0001,
                     "close": close, "complete": True})
    return rows


def test_replay_never_exposes_unclosed_or_future_bars():
    engine = StubEngine()
    bars = {"M15": _bars(900_000), "H1": _bars(3_600_000)}
    result = replay_pair_cycle(bars, "EURUSD", "SCALP", engine,
                               warmup_bars=60, decision_step=4)
    assert result.decisions
    assert len(engine.seen) == len(result.decisions)
    assert all(p["news_status"] == "unknown" and p["dxy_trend"] == "unknown"
               for p in engine.seen)
    assert summarize_replay(result)["execution_enabled"] is False


def test_multiday_is_not_silently_mapped_to_swing():
    result = replay_pair_cycle({}, "EURUSD", "MULTI_DAY", StubEngine())
    assert result.config["state"] == "UNSUPPORTED_CYCLE"
    assert result.decisions == []


def test_position_sizing_requires_explicit_pip_value_and_never_executes():
    missing = compute_position_size(equity=10000, risk_pct=.5, entry=1.1,
                                    stop_loss=1.095, symbol="EURUSD",
                                    pip_value_per_lot_account_ccy=0)
    assert missing["state"] == "INVALID_PIP_VALUE_OR_LIMIT"
    sized = compute_position_size(equity=10000, risk_pct=.5, entry=1.1,
                                  stop_loss=1.095, symbol="EURUSD",
                                  pip_value_per_lot_account_ccy=10)
    assert sized["state"] == "OK"
    assert sized["execution_enabled"] is False
    assert sized["risk_pct_actual"] <= .5
