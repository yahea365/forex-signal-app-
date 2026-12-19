"""End-to-end Shadow research pipeline: persist events, replay, ledger and audit."""
from __future__ import annotations
from typing import Any, Mapping, Sequence
from .shadow_adaptation import OpportunityRecord, ShadowOutcome, audit_opportunities
from .shadow_event_store import ShadowEventStore
from .shadow_replay import ReplaySpec, replay_candidate


def run_shadow_pipeline(store: ShadowEventStore, events: Sequence[Mapping[str, Any]],
                        replay_specs: Sequence[ReplaySpec],
                        bars_by_candidate: Mapping[str, Sequence[Mapping[str, float | str]]],
                        opportunities: Sequence[OpportunityRecord],
                        is_oos_by_candidate: Mapping[str, bool],
                        session_by_candidate: Mapping[str, str],
                        regime_by_candidate: Mapping[str, str]) -> dict[str, Any]:
    event_results=[]
    for event in events:
        event_results.append({"event_id":event.get("event_id"),
                              "persisted":store.record_event(event)})
    replay_results=[]
    outcome_results=[]
    for spec in replay_specs:
        bars=bars_by_candidate.get(spec.candidate_id, ())
        oos=is_oos_by_candidate.get(spec.candidate_id, False)
        result=replay_candidate(spec,bars,is_oos=oos)
        replay_results.append(result)
        if result.closed and result.oos and result.net_return_bps is not None:
            session=session_by_candidate.get(spec.candidate_id)
            regime=regime_by_candidate.get(spec.candidate_id)
            if not session or not regime:
                outcome_results.append({"candidate_id":spec.candidate_id,
                    "persisted":False,"reason":"MISSING_SESSION_OR_REGIME_CONTEXT"})
                continue
            outcome=ShadowOutcome(
                outcome_id=f"replay:{spec.candidate_id}",candidate_id=spec.candidate_id,
                snapshot_id=spec.snapshot_id,family=spec.family,symbol=spec.symbol,
                session=session,regime=regime,tool_id="replay:"+spec.preregistration_id,
                entry_time=spec.entry_time,exit_time=str(result.exit_time),result=result.status,
                gross_return_bps=float(result.gross_return_bps),spread_bps=spec.spread_bps,
                commission_bps=spec.commission_bps,slippage_bps=spec.slippage_bps,
                swap_bps=spec.swap_bps_per_day*max(0,len(bars)/1440),
                is_oos=True,closed=True,preregistration_id=spec.preregistration_id,
                source_ids=spec.source_ids)
            outcome_results.append({"candidate_id":spec.candidate_id,
                                   "persisted":store.record_outcome(outcome)})
    ledger=store.load_ledger()
    return {"event_persistence":event_results,
        "replay_results":[r.__dict__ for r in replay_results],
        "outcome_persistence":outcome_results,
        "opportunity_audit":audit_opportunities(opportunities),
        "persisted_closed_oos_outcomes":store.outcome_count(),
        "loaded_ledger_size":store.outcome_count(),
        "shadow_only":True,"signal_delivery_enabled":False,"trade_execution_enabled":False,
        "automatic_tool_switch_enabled":False}
