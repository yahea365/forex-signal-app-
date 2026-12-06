import json
from paper_monitor_audit_step48 import PaperMonitorAudit

def test_hash_chain_verifies_and_detects_tampering(tmp_path):
    path=tmp_path/"paper.jsonl"; audit=PaperMonitorAudit(path, clock_ms=lambda:123)
    audit.append(symbol="EURUSD",status="WAIT",reasons=["STALE"])
    audit.append(symbol="GBPUSD",status="HEALTHY",reasons=[],metrics={"spread_pips":0.8})
    assert audit.verify()["valid"] is True
    lines=path.read_text().splitlines(); record=json.loads(lines[0]); record["status"]="HEALTHY"
    lines[0]=json.dumps(record); path.write_text("\n".join(lines)+"\n")
    assert audit.verify()["valid"] is False

def test_audit_never_authorizes_signal_or_execution(tmp_path):
    result=PaperMonitorAudit(tmp_path/"a.jsonl",clock_ms=lambda:1).append(symbol="EURUSD",status="WAIT",reasons=[])
    assert result["signal_eligible"] is False and result["execution_enabled"] is False
