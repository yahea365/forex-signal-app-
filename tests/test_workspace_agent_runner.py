from workspace_agent.config import Settings
from workspace_agent.runner import run_once
from workspace_agent.store import ResearchStore

def bars(n=120):
    rows=[]
    price=1.08
    for i in range(n):
        price += 0.00002 if i%7<4 else -0.000015
        rows.append({"ts":(i+1)*900000,"open":price,"high":price+0.0001,"low":price-0.0001,"close":price,"complete":True})
    return rows

class FakeClient:
    def market_context(self):
        return {"dxy":{"valid":False},"news":{"status":"unknown"}}
    def candles(self,symbol,timeframe):
        return {"candles":bars(),"source":"fixture-readonly"}

def test_runner_persists_results_and_calls_report_sender_only_when_enabled(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"agent.sqlite3"),dry_run=False,telegram_enabled=True,symbols=("EURUSD",),timeframes=("M15","H1"))
    store=ResearchStore(settings.database_path)
    sent=[]
    result=run_once(settings,client=FakeClient(),store=store,sender=lambda message:(sent.append(message) or {"status":"sent"}))
    assert result["status"]=="COMPLETED"
    assert result["result_count"]==8
    assert result["backtest_count"]==2
    assert result["delivery"]["status"]=="sent"
    assert len(sent)==1 and "بدون معامله خودکار" in sent[0]
    assert store.summary()["runs"]==1
    assert store.summary()["backtests"]==2

def test_runner_dry_run_never_calls_sender(tmp_path):
    settings=Settings(readonly_base_url="https://example.test",readonly_token="test-token",
        database_path=str(tmp_path/"agent.sqlite3"),dry_run=True,symbols=("EURUSD",),timeframes=("M15",))
    def forbidden(_):
        raise AssertionError("sender must not be called in dry-run")
    result=run_once(settings,client=FakeClient(),store=ResearchStore(settings.database_path),sender=forbidden)
    assert result["delivery"]["status"]=="dry_run"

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
