from workspace_agent.config import Settings
from workspace_agent.runner import run_once
from workspace_agent.store import ResearchStore
from workspace_agent.telegram_delivery import TelegramDeliveryError
from unittest import mock
import sqlite3
import time


def bars(n=120):
    rows=[]
    price=1.08
    for i in range(n):
        price += 0.00002 if i%7<4 else -0.000015
        rows.append({"ts":(i+1)*900000,"open":price,"high":price+0.0001,"low":price-0.0001,"close":price,"complete":True})
    return rows


class FakeClient:
    def __init__(self): self.requested=[]
    def market_context(self):
        return {"dxy":{"valid":False},"news":{"status":"unknown"}}
    def candles(self,symbol,timeframe):
        self.requested.append((symbol,timeframe))
        if symbol == "USDJPY":
            rows=[]
            price=155.300
            for i in range(120):
                price += 0.001 if i%7<4 else -0.001
                rows.append({"ts":(i+1)*900000,"open":price,"high":price+0.010,
                    "low":price-0.010,"close":price,"complete":True})
            return {"candles":rows,"source":"fixture-readonly-jpy"}
        return {"candles":bars(),"source":"fixture-readonly"}


def test_runner_persists_results_and_only_sends_new_core_signals(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"agent.sqlite3"),dry_run=False,telegram_enabled=True,
        signal_sink_enabled=True,signal_sink_url="https://app.example/api/quant/research-agent/signals",
        signal_sink_token="separate-token",symbols=("EURUSD",),timeframes=("M15","H1"))
    store=ResearchStore(settings.database_path)
    sent=[]
    app_scan={"status":"SIGNALS","engine_version":"v4.0","summary":{"signals":1,"waiting":0},
        "symbols":{"EURUSD":{"signals":[{"engine":"SCALP","direction":"BUY","entry":1.08,
        "stop_loss":1.079,"take_profits":[1.082,1.083],"score":4.2,
        "confidence_label":"technical score only"}]}},
        "signal_cards":[{"symbol":"EURUSD","horizon":"SCALP","direction":"BUY","entry":1.08,"stop_loss":1.079,"take_profits":[1.082,1.083],"score":4.2,"meta_state":"ACTIVE"}],
        "audit":{"new_signal_events":1,"created_signals":[{"signal_id":"signal-001","symbol":"EURUSD","engine":"SCALP","cycle":"SCALP","direction":"BUY","entry":1.08,"stop_loss":1.079,"take_profits":[1.082,1.083],"created_ms":int(time.time()*1000)}]},"execution_enabled":False}
    with mock.patch("workspace_agent.runner.fetch_elia_quant_signals",return_value=app_scan):
        result=run_once(settings,client=FakeClient(),store=store,
            sender=lambda message:(sent.append(message) or {"status":"sent"}))
    assert result["status"]=="COMPLETED"
    assert result["result_count"]==15
    assert result["backtest_count"]==2
    assert result["delivery"]["status"]=="sent"
    assert len(sent)==1 and "ورود:" in sent[0] and "حدضرر:" in sent[0]
    assert store.summary()["runs"]==1
    assert store.summary()["backtests"]==2


def test_workspace_demo_candidates_are_delivered_when_core_feed_has_no_active_signals(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"agent.sqlite3"),dry_run=False,telegram_enabled=True,
        signal_sink_enabled=True,signal_sink_url="https://app.example/api/quant/research-agent/signals",
        signal_sink_token="separate-token",symbols=("EURUSD",),timeframes=("M15",))
    app_scan={"status":"WAIT","summary":{"signals":0,"waiting":2},"symbols":{},
        "audit":{"new_signal_events":0,"created_signals":[]},"execution_enabled":False}
    sent=[]
    with mock.patch("workspace_agent.runner.fetch_elia_quant_signals",return_value=app_scan):
        result=run_once(settings,client=FakeClient(),
            sender=lambda message:(sent.append(message) or {"status":"sent"}))
    assert result["delivery"]["status"]=="sent"
    assert sent and "RESEARCH_ONLY" in sent[0]
    assert "رده" in sent[0]


def test_telegram_failure_does_not_abort_or_mark_scan_failed(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"agent.sqlite3"),dry_run=False,telegram_enabled=True,
        signal_sink_enabled=True,signal_sink_url="https://app.example/api/quant/research-agent/signals",
        signal_sink_token="separate-token",symbols=("EURUSD",),timeframes=("M15",))
    app_scan={"summary":{"signals":1},"symbols":{"EURUSD":{"signals":[]}},
        "audit":{"new_signal_events":1,"created_signals":[{"signal_id":"signal-fail","symbol":"EURUSD","engine":"SCALP","cycle":"SCALP","direction":"BUY","entry":1.08,"stop_loss":1.079,"take_profits":[1.082,1.083],"created_ms":int(time.time()*1000)}]},"execution_enabled":False}
    with mock.patch("workspace_agent.runner.fetch_elia_quant_signals",return_value=app_scan):
        result=run_once(settings,client=FakeClient(),
            sender=lambda _:(_ for _ in ()).throw(TelegramDeliveryError("Telegram API rejected report (HTTP 400): chat not found")))
    assert result["delivery"]["status"]=="failed"
    assert result["status"]=="PARTIAL"
    assert "chat not found" in result["delivery"]["error"]


def test_usdjpy_research_uses_verified_three_decimal_closed_candles(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"agent.sqlite3"),dry_run=True,signal_sink_enabled=False,
        symbols=("USDJPY",),timeframes=("M15",))
    client=FakeClient()
    result=run_once(settings,client=client)
    assert client.requested==[("USDJPY","M15")]
    assert result["status"]=="COMPLETED"
    assert result["errors"]==[]
    assert result["result_count"]==14


def test_finalized_nightly_audit_is_delivered_even_without_new_signals(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"nightly.sqlite3"),dry_run=False,telegram_enabled=True,
        signal_sink_enabled=False,symbols=("EURUSD",),timeframes=("M15",))
    class EmptyClient:
        def market_context(self):
            return {"dxy":{"valid":False},"news":{"status":"unknown"}}
        def candles(self,symbol,timeframe):
            return {"candles":[],"source":"empty-verified-fixture"}
    store=ResearchStore(settings.database_path)
    sent=[]
    with mock.patch("workspace_agent.runner.due_audit_day",return_value="2026-12-18"):
        result=run_once(settings,client=EmptyClient(),store=store,
            sender=lambda message:(sent.append(message) or {"status":"sent"}))
    assert result["delivery"]["status"]=="sent"
    assert sent and "DAILY_FOUR_FAMILY_AUDIT" in sent[0]
    with store._connection() as db:
        row=db.execute("SELECT status,run_id FROM daily_audit_runs WHERE audit_day='2026-12-18'").fetchone()
    assert row==("COMPLETED",result["run_id"])
    with store._connection() as db:
        evolution=db.execute("SELECT result_json FROM engine_results WHERE run_id=? AND engine_id='AUTONOMOUS_RESEARCH_EVOLUTION_DIRECTOR'",(result["run_id"],)).fetchone()
    assert evolution is not None
    facts=__import__("json").loads(evolution[0])["facts"]
    assert facts["autonomous_research_generation_enabled"] is True
    assert facts["specialist_panel_count"] == 6
    assert facts["specialist_panel"]["specialist_count"] == 6
    assert facts["live_strategy_change_allowed"] is False
    assert facts["specialist_panel"]["family_synthesis"]["FUTURE_TURNING_POINT"]["priority"] == "DATA_AND_LABEL_REPAIR_FIRST"


def test_report_delivery_is_deduplicated_and_rate_limited(tmp_path):
    import time
    store=ResearchStore(str(tmp_path/"reports.sqlite3"))
    run=store.start_run({"test":True})
    now=int(time.time()*1000)
    assert store.should_deliver_report("digest-a",900,now_ms=now)
    store.save_report(run,"sent","first report","digest-a")
    assert not store.should_deliver_report("digest-a",900,now_ms=now+1000)
    assert not store.should_deliver_report("digest-b",900,now_ms=now+1000)
    assert store.should_deliver_report("digest-b",900,now_ms=now+901000)


def test_runner_publishes_all_four_research_cards_without_enabling_execution(tmp_path):
    settings=Settings(
        readonly_base_url="https://example.test", readonly_token="read-token",
        database_path=str(tmp_path/"agent.sqlite3"), dry_run=True,
        card_sink_enabled=True,
        card_sink_url="https://app.example/api/quant/research-agent/ingest",
        card_sink_token="ingest-token",
        symbols=("EURUSD",), timeframes=("M15",),
    )
    captured={}
    def publish(url, token, **kwargs):
        captured.update({"url":url,"token":token,**kwargs})
        return {"status":"published","stored":4,"run_id":kwargs["run_id"]}
    with mock.patch("workspace_agent.runner.publish_workspace_cards",side_effect=publish):
        result=run_once(settings,client=FakeClient())
    assert result["workspace_card_count"]==4
    assert result["card_publication"]["status"]=="published"
    assert len(captured["cards"])==4
    assert all(card["evidence_state"]=="RESEARCH_ONLY" for card in captured["cards"])
    assert all(card["decision"]=="OBSERVE_ONLY" for card in captured["cards"])
    assert all(card["execution_enabled"] is False for card in captured["cards"])
    assert captured["url"].endswith("/api/quant/research-agent/ingest")


def test_type_four_research_candidate_is_sent_once_with_explicit_non_trade_label(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"type4.sqlite3"),dry_run=False,telegram_enabled=True,
        signal_sink_enabled=False,symbols=("EURUSD",),timeframes=("M15",))
    candidate={"candidate_id":"type4:eurusd:bottom-zone","direction":"BUY",
        "entry":1.0800,"stop_loss":1.0780,"take_profits":[1.0820,1.0840,1.0860],
        "label":"RESEARCH_ONLY_UNVALIDATED_CANDIDATE","execution_enabled":False,
        "warning":"unvalidated"}
    card={"symbol":"EURUSD","card_type":"FUTURE_TURNING_POINT",
        "status":"RESEARCH_CANDIDATE_AVAILABLE","evidence_state":"RESEARCH_ONLY",
        "decision":"OBSERVE_ONLY","execution_enabled":False,"facts":{"candidate":candidate}}
    sent=[]
    with mock.patch("workspace_agent.runner.build_workspace_cards",return_value=[card]), \
         mock.patch("workspace_agent.runner.build_report",return_value="R"*4096):
        result=run_once(settings,client=FakeClient(),
            sender=lambda message:(sent.append(message) or {"status":"sent"}))
        assert result["delivery"]["status"]=="sent"
        assert "REVERSAL" in sent[0]
        assert "RESEARCH_ONLY" in sent[0]
        assert sent[0].index("نامزد پژوهشی نوع چهارم") < 3900
        result2=run_once(settings,client=FakeClient(),
            sender=lambda message:(_ for _ in ()).throw(AssertionError("duplicate candidate must not resend")))
        assert result2["delivery"]["status"]=="no_new_signal"



def test_all_horizon_candidates_are_included_in_one_demo_delivery_batch(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"all-horizons.sqlite3"),dry_run=False,telegram_enabled=True,
        signal_sink_enabled=False,symbols=("EURUSD",),timeframes=("M15",))
    cards=[]
    for kind,horizon in (("SCALP","SCALP"),("SWING","SWING"),("MULTI_DAY","MULTI_DAY"),
                         ("FUTURE_TURNING_POINT","REVERSAL")):
        candidate={"candidate_id":f"demo-{horizon.lower()}","horizon":horizon,
            "direction":"BUY","entry":1.0800,"stop_loss":1.0780,
            "take_profits":[1.0820,1.0840,1.0860],"tier":"VALID","tier_index":2,
            "score":70,"execution_enabled":False,"warning":"demo only"}
        cards.append({"symbol":"EURUSD","card_type":kind,"status":"DEMO_CANDIDATE_AVAILABLE",
            "evidence_state":"RESEARCH_ONLY","decision":"OBSERVE_ONLY",
            "execution_enabled":False,"facts":{"candidate":candidate,"timeframe":horizon}})
    sent=[]
    with mock.patch("workspace_agent.runner.build_workspace_cards",return_value=cards):
        with mock.patch("workspace_agent.runner.build_report",return_value="research report"):
            result=run_once(settings,client=FakeClient(),
                sender=lambda message:(sent.append(message) or {"status":"sent"}))
    assert result["delivery"]["status"]=="sent"
    assert len(sent)==1
    for horizon in ("SCALP","SWING","MULTI_DAY","REVERSAL"):
        assert horizon in sent[0]
    assert sent[0].count("رده 2 VALID") == 4
    assert "RESEARCH_ONLY" in sent[0]



def test_telegram_signal_card_is_compact_and_formats_pair_prices():
    from workspace_agent.runner import _telegram_signal_card, _telegram_price
    card=_telegram_signal_card({
        "symbol":"EURUSD","direction":"BUY","horizon":"SCALP","tier":"STRONG",
        "tier_index":1,"entry":1.06815432,"stop_loss":1.06699999,
        "take_profits":[1.06987654,1.07123456,1.07234567],
    })
    assert "<b>EURUSD</b>" in card
    assert "<b>1.06815</b>" in card
    assert "TP1" in card and "TP2" in card and "TP3" in card
    assert "<b>1.06988</b>" in card
    assert "<b>1.07123</b>" in card
    assert "<b>1.07235</b>" in card
    assert "1.06699999" not in card
    assert _telegram_price(155.12345,"USDJPY")=="155.123"
    assert _telegram_price(1.06815432,"EURUSD")=="1.06815"



def test_telegram_signal_card_uses_real_line_breaks_and_reversal_label():
    from workspace_agent.runner import _telegram_signal_card
    card=_telegram_signal_card({
        "alert_type":"TYPE4_RESEARCH_CANDIDATE","symbol":"EURUSD",
        "direction":"BUY","horizon":"FUTURE_TURNING_POINT","tier":"FORMING",
        "tier_index":3,"entry":1.06815,"stop_loss":1.06615,
        "take_profits":[1.07015,1.07215,1.07415],
    })
    assert "\n" in card
    assert "\\n" not in card
    assert "نامزد پژوهشی نوع چهارم" in card
    assert "REVERSAL" in card