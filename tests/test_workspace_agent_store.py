import time

from workspace_agent.store import ResearchStore


def test_signal_outbox_requires_fresh_source_timestamp_and_expires_before_send(tmp_path):
    store = ResearchStore(str(tmp_path / "outbox.sqlite3"))
    now = int(time.time() * 1000)
    assert store.enqueue_signal_cards([
        {"signal_id": "missing-time", "symbol": "EURUSD"},
        {"signal_id": "stale", "created_ms": now - 600_000},
        {"signal_id": "fresh", "created_ms": now, "symbol": "USDJPY",
         "direction": "BUY", "entry": 155.0},
    ]) == 1
    pending = store.pending_signal_cards()
    assert [card["signal_id"] for card in pending] == ["fresh"]


def test_signal_outbox_expires_pending_event_after_five_minutes(tmp_path):
    store = ResearchStore(str(tmp_path / "outbox-expiry.sqlite3"))
    now = int(time.time() * 1000)
    assert store.enqueue_signal_cards([
        {"signal_id": "old-pending", "created_ms": now - 60_000}
    ]) == 1
    # Make the persisted source timestamp exceed the delivery window.
    with store._connect() as db:
        db.execute(
            "UPDATE signal_delivery_outbox SET created_at_ms=? WHERE signal_id=?",
            (now - 600_000, "old-pending"),
        )
    assert store.pending_signal_cards() == []
    with store._connect() as db:
        state = db.execute(
            "SELECT status FROM signal_delivery_outbox WHERE signal_id='old-pending'"
        ).fetchone()[0]
    assert state == "EXPIRED"


def test_outbox_cancels_pending_signal_when_core_no_longer_reports_active(tmp_path):
    store = ResearchStore(str(tmp_path / "outbox-cancel.sqlite3"))
    now = int(time.time() * 1000)
    assert store.enqueue_signal_cards([
        {"signal_id": "signal-1", "created_ms": now, "symbol": "EURUSD"}
    ]) == 1
    assert store.reconcile_pending_signal_cards([]) == 1
    assert store.pending_signal_cards() == []
    with store._connect() as db:
        state = db.execute(
            "SELECT status FROM signal_delivery_outbox WHERE signal_id='signal-1'"
        ).fetchone()[0]
    assert state == "CANCELLED"


def test_pending_signal_timestamp_refreshes_only_while_still_active(tmp_path):
    store = ResearchStore(str(tmp_path / "outbox-refresh.sqlite3"))
    now = int(time.time() * 1000)
    old = {"signal_id": "still-active", "created_ms": now - 240_000, "entry": 1.1}
    new = {"signal_id": "still-active", "created_ms": now, "entry": 1.1}
    assert store.enqueue_signal_cards([old]) == 1
    assert store.enqueue_signal_cards([new]) == 0
    pending = store.pending_signal_cards()
    assert len(pending) == 1
    assert pending[0]["created_ms"] == now
