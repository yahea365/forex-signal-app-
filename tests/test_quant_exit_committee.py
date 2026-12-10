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
