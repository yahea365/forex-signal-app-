from app.quant_lab.exit_committee import evaluate_exit_committee


def _bars(n, start=1.10, step=0.00001):
    rows=[]
    for i in range(n):
        close=start+i*step
        rows.append({"open":close-step/3,"high":close+0.00025,
                     "low":close-0.00025,"close":close,"complete":True})
    return rows


def test_exit_committee_returns_operational_action_contract():
    result=evaluate_exit_committee({}, "BUY")
    assert result["version"]=="elia-exit-committee-v2"
    assert result["action"]=="HOLD"
    assert result["position_management_mode"]=="LIVE_SIGNAL_MANAGEMENT"
    assert "پژوهشی" not in result["action_label_fa"]
    assert result["execution_enabled"] is False
    assert result["broker_order_sent"] is False


def test_exit_committee_never_widens_buy_protective_stop():
    bars={"M15":_bars(40),"H1":_bars(110),"H4":_bars(30)}
    result=evaluate_exit_committee(bars,"BUY",current_stop=1.095)
    candidate=result["components"]["atr_chandelier"]["candidate_stop"]
    assert candidate is None or candidate>=1.095
    assert result["manual_execution_required"] in (True,False)


def test_exit_committee_never_widens_sell_protective_stop():
    bars={"M15":_bars(40),"H1":_bars(110),"H4":_bars(30)}
    result=evaluate_exit_committee(bars,"SELL",current_stop=1.105)
    candidate=result["components"]["atr_chandelier"]["candidate_stop"]
    assert candidate is None or candidate<=1.105
    assert result["execution_enabled"] is False


def test_exit_committee_rejects_invalid_direction():
    result=evaluate_exit_committee({}, "SIDEWAYS")
    assert result["state"]=="INVALID_DIRECTION"
    assert result["execution_enabled"] is False


def test_exit_committee_api_returns_open_signal_actions(monkeypatch, tmp_path):
    monkeypatch.setenv("ELIA_QUANT_SIGNAL_DB", str(tmp_path / "exit-api.sqlite3"))
    from app.quant_lab.api import quant_exit_committee_latest
    result=quant_exit_committee_latest(limit=20)
    assert result["state"]=="NO_OPEN_SIGNALS"
    assert result["open_signals"]==0
    assert result["execution_enabled"] is False


def test_exit_committee_issues_exit_now_after_multi_factor_confirmation(monkeypatch):
    import app.quant_lab.exit_committee as committee
    monkeypatch.setattr(committee, "hurst_rs", lambda *args, **kwargs: 0.30)
    monkeypatch.setattr(committee, "ou_zscore", lambda *args, **kwargs: (3.0, 10.0))
    monkeypatch.setattr(committee, "divergence", lambda *args, **kwargs: True)
    monkeypatch.setattr(committee, "_atr", lambda *args, **kwargs: None)
    result=committee.evaluate_exit_committee({}, "BUY")
    assert result["action"]=="EXIT_NOW"
    assert result["severity"]=="CRITICAL"
    assert result["operator_action_required"] is True
    assert "پژوهشی" not in result["action_label_fa"]
    assert result["execution_enabled"] is False
    assert result["broker_order_sent"] is False


def test_exit_now_closes_virtual_signal_record_without_broker_order(monkeypatch, tmp_path):
    import app.quant_lab.exit_committee as committee
    from app.quant_lab.auto_signal_history import update_signal_history, list_signal_history
    db=str(tmp_path/"exit-lifecycle.sqlite3")
    analysis={"symbols":{"EURUSD":{"signals":[{
        "direction":"BUY","cycle":"SWING","engine":"CORE-SWING",
        "entry":1.1000,"stop_loss":1.0950,
        "take_profits":[1.1100,1.1200,1.1300],
        "expires_minutes":1440,
    }]}}}
    snapshot={"now_ms":1_700_000_000_000,
              "quotes":{"EURUSD":{"bid":1.1050,"ask":1.1051}},
              "bars":{"EURUSD":{"M15":[],"H1":[],"H4":[]}}}
    created=update_signal_history(analysis,snapshot,path=db)
    assert created["created_count"]==1
    monkeypatch.setattr(committee,"evaluate_exit_committee",
        lambda *args,**kwargs:{"version":"elia-exit-committee-v2","state":"EXIT_NOW",
          "action":"EXIT_NOW","action_label_fa":"خروج کامل لازم است",
          "severity":"CRITICAL","score":6,"manual_execution_required":True,
          "execution_enabled":False,"broker_order_sent":False,"components":{}})
    result=update_signal_history({},snapshot,path=db)
    assert result["transition_count"]==1
    history=list_signal_history(path=db)
    assert history["open"]==0
    assert history["items"][0]["status"]=="EXIT_BY_COMMITTEE"
    assert history["execution_enabled"] is False
    assert any(event["event"]=="EXIT_NOW" for event in history["events"])
