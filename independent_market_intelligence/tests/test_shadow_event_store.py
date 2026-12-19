import tempfile
from pathlib import Path

from app.research.shadow_adaptation import ShadowOutcome
from app.research.shadow_event_store import ShadowEventStore


def outcome(i=1, closed=True, oos=True):
    return ShadowOutcome(
        outcome_id=f"out-{i}", candidate_id=f"cand-{i}", snapshot_id=f"snap-{i}",
        family="SCALP", symbol="EURUSD", session="LONDON", regime="TREND",
        tool_id="tool-v1", entry_time="2026-01-01T10:00:00Z",
        exit_time="2026-01-01T10:05:00Z", result="WIN", gross_return_bps=12,
        spread_bps=2, commission_bps=1, slippage_bps=1, swap_bps=0,
        is_oos=oos, closed=closed, preregistration_id="pre-1", source_ids=("feed",))


def event(i=1):
    return {"event_id": f"ev-{i}", "event_type": "CANDIDATE_CREATED",
        "family": "SCALP", "symbol": "EURUSD", "session": "LONDON",
        "regime": "TREND", "snapshot_id": f"snap-{i}", "candidate_id": f"cand-{i}",
        "event_time": "2026-01-01T10:00:00Z", "payload": {"confidence": .6},
        "source_ids": ["feed-1"]}


def test_persistent_store_deduplicates_and_loads_net_oos_ledger():
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        assert store.record_event(event())
        assert not store.record_event(event())
        assert store.record_outcome(outcome())
        assert not store.record_outcome(outcome())
        ledger = store.load_ledger()
        summary = ledger.summarize(ledger.query("SCALP", "EURUSD", "LONDON", "TREND"))
        assert summary["n"] == 1
        assert summary["mean_net_bps"] == 8
        assert store.event_count("SCALP") == 1
        assert store.outcome_count("SCALP") == 1
        store.close()


def test_store_rejects_open_and_in_sample_outcomes():
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        try:
            store.record_outcome(outcome(closed=False))
        except ValueError:
            pass
        else:
            raise AssertionError("open outcome accepted")
        try:
            store.record_outcome(outcome(oos=False))
        except ValueError:
            pass
        else:
            raise AssertionError("in-sample outcome accepted")
        store.close()


def test_event_requires_source_ids_and_family_context():
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        bad = event()
        bad["source_ids"] = []
        try:
            store.record_event(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("event without source provenance accepted")
        store.close()
