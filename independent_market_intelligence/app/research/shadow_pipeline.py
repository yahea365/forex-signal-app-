"""End-to-end Shadow research pipeline: persist events, replay, ledger and audit."""
from __future__ import annotations
from typing import Any, Mapping, Sequence
from .shadow_adaptation import OpportunityRecord, ShadowOutcome, audit_opportunities
from .shadow_event_store import ShadowEventStore
from .central_shadow_ingest import ingest_central_shadow_result
from .shadow_replay import ReplaySpec, replay_candidate
from .opportunity_lifecycle import LifecycleEvent, OpportunityLifecycleStore
from .invention_registry import InventionRegistry
from .invention_orchestrator import run_persisted_invention_cycle


def run_shadow_pipeline(store: ShadowEventStore, events: Sequence[Mapping[str, Any]],
                        replay_specs: Sequence[ReplaySpec],
                        bars_by_candidate: Mapping[str, Sequence[Mapping[str, float | str]]],
                        opportunities: Sequence[OpportunityRecord],
                        is_oos_by_candidate: Mapping[str, bool],
                        session_by_candidate: Mapping[str, str],
                        regime_by_candidate: Mapping[str, str],
                        *, central_result: Mapping[str, Any] | None = None,
                        central_snapshot_id: str | None = None,
                        central_snapshot_timestamp: str | None = None,
                        central_symbol: str | None = None,
                        central_session: str | None = None,
                        central_regime: str | None = None,
                        lifecycle_events: Sequence[LifecycleEvent] = (),
                        invention_cycle_request: Mapping[str, Any] | None = None) -> dict[str, Any]:
    central_ingest_report = None
    if central_result is not None:
        central_ingest_report = ingest_central_shadow_result(
            store, central_result, snapshot_id=central_snapshot_id,
            snapshot_timestamp=central_snapshot_timestamp, symbol=central_symbol,
            session=central_session, regime=central_regime)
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
    lifecycle_store = OpportunityLifecycleStore(store.db)
    lifecycle_results = []
    for lifecycle_event in lifecycle_events:
        lifecycle_results.append({
            "event_id": lifecycle_event.event_id,
            "persisted": lifecycle_store.append(lifecycle_event),
        })
    lifecycle_report = lifecycle_store.report()
    invention_registry = InventionRegistry(store.db)
    invention_cycle_report = None
    if invention_cycle_request is not None:
        required = ("context", "evidence", "components", "baseline_id", "preregistration_id")
        missing = [key for key in required if key not in invention_cycle_request]
        if missing:
            raise ValueError("INVENTION_CYCLE_REQUEST_MISSING:" + ",".join(missing))
        invention_cycle_report = run_persisted_invention_cycle(
            invention_registry,
            invention_cycle_request["context"],
            invention_cycle_request["evidence"],
            invention_cycle_request["components"],
            invention_cycle_request["baseline_id"],
            invention_cycle_request["preregistration_id"],
            invention_cycle_request.get("evaluation_evidence_by_invention"),
        )
    ledger=store.load_ledger()
    central_research_audit = {
        "shadow_events": store.event_count(),
        "closed_oos_outcomes": store.outcome_count(),
        "opportunity_lifecycle": {
            "unique_opportunities": lifecycle_report["unique_opportunities"],
            "latest_state_counts": lifecycle_report["latest_state_counts"],
            "closed_oos_scored_n": lifecycle_report["closed_oos_scored_n"],
        },
        "invention_registry": invention_registry.counts(),
        "invention_cycle_executed": invention_cycle_report is not None,
        "shadow_only": True,
        "production_promotion_enabled": False,
        "signal_delivery_enabled": False,
        "trade_execution_enabled": False,
    }
    return {"central_research_audit":central_research_audit,
        "central_shadow_ingest":central_ingest_report,
        "event_persistence":event_results,
        "replay_results":[r.__dict__ for r in replay_results],
        "outcome_persistence":outcome_results,
        "opportunity_audit":audit_opportunities(opportunities),
        "opportunity_lifecycle_persistence":lifecycle_results,
        "opportunity_lifecycle_audit":lifecycle_report,
        "invention_cycle_audit":invention_cycle_report,
        "persisted_closed_oos_outcomes":store.outcome_count(),
        "loaded_ledger_size":store.outcome_count(),
        "shadow_only":True,"signal_delivery_enabled":False,"trade_execution_enabled":False,
        "automatic_tool_switch_enabled":False}
