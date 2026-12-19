import tempfile
from pathlib import Path
from app.research.shadow_event_store import ShadowEventStore
from app.research.shadow_pipeline import run_shadow_pipeline
from app.research.shadow_replay import ReplaySpec
from app.research.shadow_adaptation import OpportunityRecord


def test_pipeline_persists_event_replay_outcome_and_stays_shadow_only():
    spec=ReplaySpec("c1","SCALP","EURUSD","snap1","2026-01-01T10:00:00Z",
        "LONG",1.1000,1.0990,1.1020,4,1,.5,.5,0,"pre",("feed",))
    bars={"c1":[{"time":"2026-01-01T10:01:00Z","high":1.1021,"low":1.1001,"close":1.1018}]}
    event={"event_id":"e1","event_type":"CANDIDATE","family":"SCALP","symbol":"EURUSD",
        "session":"LONDON","regime":"TREND","snapshot_id":"snap1","candidate_id":"c1",
        "event_time":"2026-01-01T10:00:00Z","payload":{},"source_ids":["feed"]}
    opp=OpportunityRecord("op1","SCALP","EURUSD","LONDON","TREND","snap1","c1",
        "MISSED","NOT_SELECTED",4,True,True)
    with tempfile.TemporaryDirectory() as d:
        store=ShadowEventStore(Path(d)/"shadow.sqlite")
        report=run_shadow_pipeline(store,[event],[spec],bars,[opp],{"c1":True},
            {"c1":"LONDON"},{"c1":"TREND"})
        assert report["event_persistence"][0]["persisted"]
        assert report["outcome_persistence"][0]["persisted"]
        assert report["persisted_closed_oos_outcomes"]==1
        assert report["loaded_ledger_size"]==1
        assert report["shadow_only"]
        assert not report["signal_delivery_enabled"]
        assert not report["trade_execution_enabled"]
        store.close()


def test_pipeline_does_not_store_outcome_without_context_dimensions():
    spec=ReplaySpec("c1","SCALP","EURUSD","snap1","2026-01-01T10:00:00Z",
        "LONG",1.1000,1.0990,1.1020,4,1,.5,.5,0,"pre",("feed",))
    bars={"c1":[{"time":"2026-01-01T10:01:00Z","high":1.1021,"low":1.1001,"close":1.1018}]}
    with tempfile.TemporaryDirectory() as d:
        store=ShadowEventStore(Path(d)/"shadow.sqlite")
        report=run_shadow_pipeline(store,[],[spec],bars,[],{"c1":True},{},{})
        assert report["outcome_persistence"][0]["persisted"] is False
        assert report["persisted_closed_oos_outcomes"]==0
        store.close()

def test_pipeline_can_ingest_central_decisions_and_report_coverage():
    candidate = {
        "candidate_id": "central-1", "family": "SWING", "symbol": "GBPUSD",
        "session": "NEW_YORK", "regime": "RANGE", "snapshot_id": "s-2",
        "timestamp": "2026-12-19T12:00:00Z", "news_state": "POST_NEWS",
        "timeframe": "H1", "source_ids": ["feed:market-v2"],
        "disposition": "WATCHLIST", "reason": "CENTRAL_REVIEW",
    }
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        report = run_shadow_pipeline(store, [], [], {}, [], {}, {}, {},
            central_result={"final_decision_engine": {"candidates": [candidate]}})
        ingest = report["central_shadow_ingest"]
        assert ingest["normalized_candidates"] == 1
        assert ingest["persisted_candidates"] == 1
        assert ingest["family_counts"] == {"SWING": 1}
        assert store.event_count("SWING") == 1
        assert report["signal_delivery_enabled"] is False
        assert report["trade_execution_enabled"] is False
        store.close()


def test_pipeline_persists_lifecycle_and_returns_rejection_opportunity_audit():
    from app.research.opportunity_lifecycle import LifecycleEvent
    with tempfile.TemporaryDirectory() as d:
        store = ShadowEventStore(Path(d) / "shadow.sqlite")
        lifecycle = LifecycleEvent("life-1", "opp-1", "cand-1", "SCALP",
            "EURUSD", "LONDON", "TREND", "PRE_NEWS", "M5", "snap-1",
            "2026-12-19T10:00:00Z", "REJECTED", "LOW_SCORE", ("feed:1",),
            7.0, True, True)
        report = run_shadow_pipeline(store, [], [], {}, [], {}, {}, {},
                                     lifecycle_events=[lifecycle])
        assert report["opportunity_lifecycle_persistence"] == [
            {"event_id": "life-1", "persisted": True}]
        audit = report["opportunity_lifecycle_audit"]
        assert audit["latest_state_counts"] == {"REJECTED": 1}
        assert audit["rejected_or_missed_closed_oos_n"] == 1
        assert audit["rejected_or_missed_mean_oos_bps"] == 7.0
        assert report["signal_delivery_enabled"] is False
        store.close()
