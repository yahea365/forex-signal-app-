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


def test_protection_alert_outbox_deduplicates_and_marks_delivery(tmp_path):
    store = ResearchStore(str(tmp_path / "protection.sqlite3"))
    now = int(time.time() * 1000)
    alert = {"event_id":"protect-1","generated_at_ms":now,"symbol":"EURUSD",
             "action":"PROTECT_PARTIAL_PROFIT","severity":"WARNING"}
    assert store.enqueue_protection_alerts([alert, alert]) == 1
    assert [x["event_id"] for x in store.pending_protection_alerts()] == ["protect-1"]
    store.mark_protection_alerts_delivered(["protect-1"])
    assert store.pending_protection_alerts() == []
    assert store.summary()["sent_protection_alerts"] == 1


def test_protection_alert_outbox_rejects_stale_events(tmp_path):
    store = ResearchStore(str(tmp_path / "protection-stale.sqlite3"))
    now = int(time.time() * 1000)
    alert = {"event_id":"protect-old","generated_at_ms":now-600_000}
    assert store.enqueue_protection_alerts([alert]) == 0


def test_signal_outcome_review_tracks_targets_then_stop_using_closed_ohlc(tmp_path):
    store=ResearchStore(str(tmp_path/"outcomes.sqlite3"))
    now=int(time.time()*1000)
    created=now-150*60_000
    bars=[
        {"ts":now-180*60_000,"open":1.08,"high":1.081,"low":1.079,"close":1.08,"complete":True},
        {"ts":now-120*60_000,"open":1.08,"high":1.091,"low":1.081,"close":1.09,"complete":True},
        {"ts":now-60*60_000,"open":1.09,"high":1.101,"low":1.085,"close":1.10,"complete":True},
    ]
    signal={"signal_id":"outcome-1","symbol":"EURUSD","horizon":"SWING","direction":"BUY",
            "entry":1.08,"stop_loss":1.07,"take_profits":[1.09,1.10,1.11],
            "signal_created_ms":created}
    first=store.review_signal_outcomes([signal],{"EURUSD":{"H1":bars}},now_ms=now)
    assert first[0]["status"]=="TP2_REACHED"
    assert first[0]["highest_target_reached"]==2
    assert first[0]["method"]=="CLOSED_OHLC_PROXY"
    assert [x["target"] for x in first[0]["target_events"]] == [1, 2]
    assert first[0]["tp1"]["bar_ts"] == now-120*60_000
    assert first[0]["tp2"]["bar_ts"] == now-60*60_000
    assert first[0]["execution_enabled"] is False
    bars.append({"ts":now-10*60_000,"open":1.08,"high":1.081,"low":1.069,"close":1.075,"complete":True})
    second=store.review_signal_outcomes([signal],{"EURUSD":{"H1":bars}},now_ms=now)
    assert second[0]["status"]=="STOP_AFTER_TP2"
    assert second[0]["terminal"] is True
    assert second[0]["stop_event"]["bar_ts"] == now-10*60_000
    assert [x["target"] for x in second[0]["target_events"]] == [1, 2]


def test_signal_outcome_review_marks_same_candle_stop_and_target_ambiguous(tmp_path):
    store=ResearchStore(str(tmp_path/"ambiguous.sqlite3"))
    now=int(time.time()*1000)
    created=now-90*60_000
    bars=[
        {"ts":now-120*60_000,"open":1.08,"high":1.081,"low":1.079,"close":1.08,"complete":True},
        {"ts":now-30*60_000,"open":1.08,"high":1.091,"low":1.069,"close":1.08,"complete":True},
    ]
    signal={"signal_id":"ambiguous-1","symbol":"EURUSD","horizon":"SWING","direction":"BUY",
            "entry":1.08,"stop_loss":1.07,"take_profits":[1.09],
            "signal_created_ms":created}
    result=store.review_signal_outcomes([signal],{"EURUSD":{"H1":bars}},now_ms=now)
    assert result[0]["status"]=="AMBIGUOUS_SAME_CANDLE"
    assert result[0]["ambiguous"] is True
    assert result[0]["terminal"] is True


def test_signal_outcome_review_never_guesses_when_creation_time_missing_or_history_left_censored(tmp_path):
    store=ResearchStore(str(tmp_path/"left-censored.sqlite3"))
    now=int(time.time()*1000)
    bars=[{"ts":now-60*60_000,"open":1.08,"high":1.081,"low":1.079,"close":1.08,"complete":True}]
    missing={"signal_id":"missing-time","symbol":"EURUSD","horizon":"SWING","direction":"BUY",
             "entry":1.08,"stop_loss":1.07,"take_profits":[1.09]}
    old={"signal_id":"left-censored","symbol":"GBPUSD","horizon":"SWING","direction":"SELL",
         "entry":1.27,"stop_loss":1.28,"take_profits":[1.26],"signal_created_ms":now-5*60*60_000}
    results=store.review_signal_outcomes([missing,old],{"EURUSD":{"H1":bars},"GBPUSD":{"H1":bars}},now_ms=now)
    by_id={x["signal_id"]:x for x in results}
    assert by_id["missing-time"]["status"]=="UNVERIFIED_MISSING_OR_INVALID_SIGNAL_TIMESTAMP"
    assert by_id["left-censored"]["status"]=="LEFT_CENSORED_INSUFFICIENT_HISTORY"



def test_expired_signal_can_be_requeued_when_it_reappears(tmp_path):
    store = ResearchStore(str(tmp_path / "outbox-retry.sqlite3"))
    now = int(time.time() * 1000)
    signal = {"signal_id": "retry-signal", "created_ms": now, "symbol": "EURUSD"}
    assert store.enqueue_signal_cards([signal]) == 1
    with store._connect() as db:
        db.execute(
            "UPDATE signal_delivery_outbox SET created_at_ms=? WHERE signal_id=?",
            (now - 600_000, "retry-signal"),
        )
    assert store.pending_signal_cards() == []
    assert store.enqueue_signal_cards([{**signal, "created_ms": now + 1}]) == 1
    assert [x["signal_id"] for x in store.pending_signal_cards()] == ["retry-signal"]


def test_expired_protection_alert_can_be_requeued_when_it_reappears(tmp_path):
    store = ResearchStore(str(tmp_path / "protection-retry.sqlite3"))
    now = int(time.time() * 1000)
    alert = {"event_id": "retry-alert", "generated_at_ms": now, "symbol": "EURUSD"}
    assert store.enqueue_protection_alerts([alert]) == 1
    with store._connect() as db:
        db.execute(
            "UPDATE protection_alert_outbox SET created_at_ms=? WHERE event_id=?",
            (now - 600_000, "retry-alert"),
        )
    assert store.pending_protection_alerts() == []
    assert store.enqueue_protection_alerts([{**alert, "generated_at_ms": now + 1}]) == 1
    assert [x["event_id"] for x in store.pending_protection_alerts()] == ["retry-alert"]


def test_workspace_candidate_review_continues_after_candidate_leaves_latest_scan(tmp_path):
    store = ResearchStore(str(tmp_path / "candidate-continuation.sqlite3"))
    now = int(time.time() * 1000)
    created = now - 150 * 60_000
    bars = [
        {"ts": now - 180 * 60_000, "open": 1.08, "high": 1.081, "low": 1.079, "close": 1.08, "complete": True},
        {"ts": now - 120 * 60_000, "open": 1.08, "high": 1.091, "low": 1.081, "close": 1.09, "complete": True},
        {"ts": now - 60 * 60_000, "open": 1.09, "high": 1.101, "low": 1.085, "close": 1.10, "complete": True},
    ]
    candidate = {
        "signal_id": "demo:continuation-1", "symbol": "EURUSD", "horizon": "SWING",
        "direction": "BUY", "entry": 1.08, "stop_loss": 1.07,
        "take_profits": [1.09, 1.10, 1.11], "signal_created_ms": created,
    }
    first = store.review_signal_outcomes([candidate], {"EURUSD": {"H1": bars}},
                                         signal_feed_available=False, now_ms=now)
    assert next(x for x in first if x["signal_id"] == candidate["signal_id"])["status"] == "TP2_REACHED"
    bars.append({"ts": now - 10 * 60_000, "open": 1.08, "high": 1.081, "low": 1.069, "close": 1.075, "complete": True})
    second = store.review_signal_outcomes([], {"EURUSD": {"H1": bars}},
                                          signal_feed_available=False, now_ms=now)
    outcome = next(x for x in second if x["signal_id"] == candidate["signal_id"])
    assert outcome["status"] == "STOP_AFTER_TP2"
    assert outcome["terminal"] is True
