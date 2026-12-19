"""End-to-end Shadow research pipeline: persist events, replay, ledger and audit.

A caller must provide recorded candidate event and actual bar data. This pipeline
never fetches or fabricates market data, and never enables signal delivery/trading.
"""
from __future__ import annotations
from typing import Any, Mapping, Sequence
from .shadow_adaptation import OpportunityRecord, audit_opportunities, recommend_context_tool
from .shadow_event_store import ShadowEventStore
from .shadow_replay import ReplaySpec, replay_candidate


def run_shadow_pipeline(store: ShadowEventStore, events: Sequence[Mapping[str, Any]],
                        replay_specs: Sequence[ReplaySpec],
                        bars_by_candidate: Mapping[str, Sequence[Mapping[str, float | str]]],
                        opportunities: Sequence[OpportunityRecord],
                        is_oos_by_candidate: Mapping[str, bool]) -> dict[str, Any]:
    event_results=[]
    for event in events:
        event_results.append({"event_id":event.get("event_id"),
                              "persisted":store.record_event(event)})
    replay_results=[]
    for spec in replay_specs:
        bars=bars_by_candidate.get(spec.candidate_id, ())
        oos=is_oos_by_candidate.get(spec.candidate_id, False)
        result=replay_candidate(spec,bars,is_oos=oos)
        replay_results.append(result)
        if result.closed and result.oos and result.net_return_bps is not None:
            from .shadow_adaptation import ShadowOutcome
            outcome=ShadowOutcome(
                outcome_id=f"replay:{spec.candidate_id}",candidate_id=spec.candidate_id,
                snapshot_id=spec.snapshot_id,family=spec.family,symbol=spec.symbol,
                session=str(getattr(spec,"session","UNKNOWN")),regime=str(getattr(spec,"regime","UNKNOWN")),
                tool_id="replay:"+spec.preregistration_id,entry_time=spec.entry_time,
                exit_time=str(result.exit_time),result=result.status,
                gross_return_bps=float(result.gross_return_bps),spread_bps=spec.spread_bps,
                commission_bps=spec.commission_bps,slippage_bps=spec.slippage_bps,
                swap_bps=spec.swap_bps_per_day*max(0,len(bars)/1440),
                is_oos=True,closed=True,preregistration_id=spec.preregistration_id,
                source_ids=spec.source_ids)
            store.record_outcome(outcome)
    ledger=store.load_ledger()
    return {"event_persistence":event_results,
        "replay_results":[r.__dict__ for r in replay_results],
        "opportunity_audit":audit_opportunities(opportunities),
        "persisted_closed_oos_outcomes":store.outcome_count(),
        "loaded_ledger_size":sum(ledger.summarize(ledger.query(f,s,ss,rg))["n"]
            for f,s,ss,rg in {(o.family,o.symbol,o.session,o.regime) for o in replay_results
            if getattr(o,"closed",False)}),
        "shadow_only":True,"signal_delivery_enabled":False,"trade_execution_enabled":False,
        "automatic_tool_switch_enabled":False}
