import json
import pytest
from forward_paper_store_step111 import ForwardPaperStore

FP = "a" * 64


def test_append_reopen_and_verify_hash_chain(tmp_path):
    path = tmp_path / "paper.jsonl"
    store = ForwardPaperStore(path)
    first = store.append(observation_id="obs-1", timestamp_ms=1000, symbol="EUR/USD",
                         status="WAIT", candidate_fingerprint=FP)
    second = store.append(observation_id="obs-2", timestamp_ms=2000, symbol="GBP/USD",
                          status="CANDIDATE", candidate_fingerprint=FP, data_quality="VALID")
    assert second["previous_hash"] == first["record_hash"]
    reopened = ForwardPaperStore(path)
    audit = reopened.verify()
    assert audit["valid"] and audit["count"] == 2
    assert audit["orders_sent"] == 0 and audit["execution_enabled"] is False


def test_rejects_duplicate_out_of_order_and_invalid_candidate(tmp_path):
    store = ForwardPaperStore(tmp_path / "paper.jsonl")
    store.append(observation_id="obs", timestamp_ms=2000, symbol="EUR/USD",
                 status="WAIT", candidate_fingerprint=FP)
    with pytest.raises(ValueError):
        store.append(observation_id="obs", timestamp_ms=3000, symbol="EUR/USD",
                     status="WAIT", candidate_fingerprint=FP)
    with pytest.raises(ValueError):
        store.append(observation_id="obs-2", timestamp_ms=1000, symbol="EUR/USD",
                     status="WAIT", candidate_fingerprint=FP)
    with pytest.raises(ValueError):
        store.append(observation_id="obs-3", timestamp_ms=3000, symbol="EUR/USD",
                     status="CANDIDATE", candidate_fingerprint=FP, data_quality="UNKNOWN")


def test_detects_tampering(tmp_path):
    path = tmp_path / "paper.jsonl"
    store = ForwardPaperStore(path)
    store.append(observation_id="obs", timestamp_ms=1000, symbol="EUR/USD",
                 status="WAIT", candidate_fingerprint=FP)
    row = json.loads(path.read_text().strip())
    row["note"] = "tampered"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        ForwardPaperStore(path)


def test_rejects_partial_trailing_record(tmp_path):
    path = tmp_path / "paper.jsonl"
    path.write_text('{"partial":')
    with pytest.raises(ValueError, match="incomplete trailing"):
        ForwardPaperStore(path)
