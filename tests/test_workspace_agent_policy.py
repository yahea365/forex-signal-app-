from workspace_agent.policy import (
    CandidateState, ModelEvidence, ModelState, SignalCandidate,
    model_is_approved, validate_candidate,
)


def evidence(**overrides):
    data = dict(
        model_id="test-model", version="0.1.0", state=ModelState.APPROVED,
        gates={name: True for name in (
            "mathematical", "statistical", "out_of_sample",
            "temporal", "economic_after_costs",
        )},
        out_of_sample_samples=250,
        cost_adjusted_expectancy=0.12,
        calibration_error=0.04,
        human_approved=True,
    )
    data.update(overrides)
    return ModelEvidence(**data)


def candidate(**overrides):
    data = dict(
        symbol="EURUSD", horizon="SCALP", side="BUY",
        entry=1.0800, stop_loss=1.0780, take_profit=1.0840,
        quote_timestamp_ms=100_000, evaluated_at_ms=101_000,
        source="read-only-verified-feed", model_id="test-model",
    )
    data.update(overrides)
    return SignalCandidate(**data)


def test_model_requires_manual_approval_and_all_gates():
    assert model_is_approved(evidence())
    assert not model_is_approved(evidence(human_approved=False))
    assert not model_is_approved(evidence(gates={"mathematical": True}))


def test_buy_sl_must_be_below_entry():
    state, reasons = validate_candidate(
        candidate(stop_loss=1.0810), evidence(), now_ms=102_000
    )
    assert state is CandidateState.BLOCKED
    assert "INVALID_BUY_SL_TP_GEOMETRY" in reasons


def test_sell_sl_must_be_above_entry():
    state, reasons = validate_candidate(
        candidate(side="SELL", stop_loss=1.0790, take_profit=1.0820),
        evidence(), now_ms=102_000,
    )
    assert state is CandidateState.BLOCKED
    assert "INVALID_SELL_SL_TP_GEOMETRY" in reasons


def test_stale_quotes_are_blocked():
    state, reasons = validate_candidate(
        candidate(quote_timestamp_ms=1), evidence(), now_ms=102_000
    )
    assert state is CandidateState.BLOCKED
    assert "STALE_QUOTE" in reasons


def test_usdjpy_is_blocked_until_pip_contract_is_verified():
    state, reasons = validate_candidate(
        candidate(symbol="USDJPY"), evidence(), now_ms=102_000
    )
    assert state is CandidateState.BLOCKED
    assert "USDJPY_PIP_CONTRACT_UNVERIFIED" in reasons


def test_validated_candidate_is_only_team_review_not_trade():
    state, reasons = validate_candidate(
        candidate(), evidence(), now_ms=102_000
    )
    assert state is CandidateState.READY_FOR_TEAM_REVIEW
    assert "EVIDENCE_GATES_PASSED_REQUIRES_TEAM_REVIEW" in reasons
