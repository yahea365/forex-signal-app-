from app.quant_lab.project_research_ledger import record_project_signal, list_project_signals

def test_elia98_and_yk65_ledgers_are_physically_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("ELIA98_LEDGER_DB", str(tmp_path / "elia98.sqlite3"))
    monkeypatch.setenv("YK65_LEDGER_DB", str(tmp_path / "yk65.sqlite3"))
    payload = {"signal_id":"same-id","symbol":"EURUSD","horizon":"SCALP",
               "side":"WAIT","entry":1.1,"target":1.101,
               "scientific_status":"RESEARCH_ONLY"}
    record_project_signal("elia98", payload)
    record_project_signal("yk65", {**payload, "target":1.102})
    e98 = list_project_signals("elia98")
    yk = list_project_signals("yk65")
    assert e98["project_id"] == "elia98"
    assert yk["project_id"] == "yk65"
    assert len(e98["items"]) == len(yk["items"]) == 1
    assert e98["items"][0]["target"] == 1.101
    assert yk["items"][0]["target"] == 1.102

def test_project_ledger_rejects_unknown_project():
    import pytest
    with pytest.raises(ValueError):
        record_project_signal("elia_quant", {"symbol":"EURUSD","horizon":"SCALP"})
