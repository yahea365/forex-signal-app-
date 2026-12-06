from signal_readiness_orchestrator_step51 import SignalReadinessOrchestrator
NOW=1_799_971_200_000

def test_missing_external_context_forces_wait():
    r=SignalReadinessOrchestrator().evaluate(symbol="EURUSD",quote_report=None,candles={},dxy=None,news=None,now_utc_ms=NOW)
    assert r["signal_eligible"] is False
    assert all(v["status"]=="WAIT" for v in r["modes"].values())

def test_unverified_provider_cannot_pass_even_if_quote_gate_healthy():
    q={"status":"HEALTHY","provider_identity_verified":False,"independence_verified":False}
    r=SignalReadinessOrchestrator().evaluate(symbol="GBPUSD",quote_report=q,candles={},dxy={"status":"HEALTHY","verified":True},news={"status":"HEALTHY","verified":True},now_utc_ms=NOW)
    assert r["signal_eligible"] is False
    assert "QUOTE_PROVIDER_IDENTITY_OR_INDEPENDENCE_UNVERIFIED" in r["modes"]["SCALP"]["reasons"]
