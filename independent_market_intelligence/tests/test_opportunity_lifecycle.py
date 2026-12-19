import sqlite3
import pytest
from app.research.opportunity_lifecycle import LifecycleEvent, OpportunityLifecycleStore


def make_event(event_id, state, *, outcome=None, oos=False, closed=False, reason="CENTRAL_REVIEW"):
    return LifecycleEvent(event_id, "opp-1", "cand-1", "SWING", "EURUSD",
        "LONDON", "TREND", "PRE_NEWS", "H1", "snap-1",
        f"2026-12-19T10:0{len(event_id)}:00Z", state, reason, ("feed:v1",),
        outcome, oos, closed)


def test_lifecycle_append_keeps_history_and_reports_latest_state():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    store = OpportunityLifecycleStore(db)
    assert store.append(make_event("e1", "PROPOSED"))
    assert store.append(make_event("e2", "REJECTED", reason="LOW_SCORE"))
    assert store.append(make_event("e3", "CLOSED", outcome=12.0, oos=True, closed=True))
    report = store.report(family="SWING", session="LONDON")
    assert report["event_count"] == 3
    assert report["unique_opportunities"] == 1
    assert report["latest_state_counts"] == {"CLOSED": 1}
    assert report["closed_oos_scored_n"] == 1
    assert report["signal_delivery_enabled"] is False
    assert report["candidate_suppression_enabled"] is False
    db.close()


def test_rejected_candidate_outcome_is_visible_as_missed_opportunity_diagnostic():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    store = OpportunityLifecycleStore(db)
    store.append(make_event("e1", "REJECTED", outcome=8.5, oos=True, closed=True,
                            reason="REGIME_GATE"))
    report = store.report()
    assert report["rejected_or_missed_closed_oos_n"] == 1
    assert report["rejected_or_missed_mean_oos_bps"] == 8.5
    assert report["reason_counts"] == {"REGIME_GATE": 1}
    db.close()


def test_outcome_requires_closed_oos_and_duplicate_event_is_ignored():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    store = OpportunityLifecycleStore(db)
    with pytest.raises(ValueError):
        store.append(make_event("e1", "REJECTED", outcome=5.0, oos=False, closed=True))
    event = make_event("e1", "WATCHLIST")
    assert store.append(event)
    assert not store.append(event)
    db.close()


def test_lifecycle_requires_source_provenance_and_known_state():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    store = OpportunityLifecycleStore(db)
    event = make_event("e1", "PROPOSED")
    invalid = LifecycleEvent(**{**event.__dict__, "source_ids": ()})
    with pytest.raises(ValueError):
        store.append(invalid)
    invalid_state = LifecycleEvent(**{**event.__dict__, "state": "TRADE_NOW"})
    with pytest.raises(ValueError):
        store.append(invalid_state)
    db.close()


def test_closed_outcome_keeps_original_rejected_disposition_for_missed_opportunity_audit():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    store = OpportunityLifecycleStore(db)
    rejected = make_event("e1", "REJECTED", reason="LOW_SCORE")
    closed = make_event("e2", "CLOSED", outcome=14.0, oos=True, closed=True)
    closed = LifecycleEvent(**{**closed.__dict__, "event_time": "2026-12-19T11:00:00Z"})
    assert store.append(rejected)
    assert store.append(closed)

    report = store.report()
    assert report["latest_state_counts"] == {"CLOSED": 1}
    assert report["rejected_or_missed_closed_oos_n"] == 1
    assert report["rejected_or_missed_mean_oos_bps"] == 14.0
    assert report["accepted_closed_oos_n"] == 0
    assert report["reason_counts"] == {"LOW_SCORE": 1}
    db.close()
