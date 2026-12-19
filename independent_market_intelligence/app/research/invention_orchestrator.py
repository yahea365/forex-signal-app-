"""Persist and audit one complete evidence -> need -> invention -> evaluation cycle."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from .invention_cycle import (
    Component, InventionEvaluator, ResearchContext, run_invention_cycle,
)
from .invention_registry import InventionRegistry
from .temporal_evidence import build_temporal_evidence_manifest


def _with_source_temporal_manifest(evidence: Mapping[str, Any]) -> dict[str, Any]:
    """Attach a manifest from explicit source observations, never inferred times."""
    normalized = dict(evidence)
    if ("temporal_evidence_manifest" not in normalized
            and "snapshot_time" in normalized
            and "source_observations" in normalized):
        normalized["temporal_evidence_manifest"] = build_temporal_evidence_manifest(
            normalized["snapshot_time"], normalized["source_observations"]
        )
    return normalized


def run_persisted_invention_cycle(
    registry: InventionRegistry,
    context: ResearchContext,
    evidence: Mapping[str, Any],
    components: Sequence[Component],
    baseline_id: str,
    preregistration_id: str,
    evaluation_evidence_by_invention: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run detectors/composer, persist identities, and append distinct evaluations.

    Evaluation evidence must carry a stable evidence_bundle_id. Repeating the same
    bundle is idempotent; a genuinely different bundle remains a separate history row.
    """
    cycle_evidence = _with_source_temporal_manifest(evidence)
    cycle = run_invention_cycle(context, cycle_evidence, components, baseline_id, preregistration_id)
    need_persistence = [
        {"need_id": need["need_id"], "persisted": registry.register_need(_need_from_dict(need))}
        for need in cycle["needs"]
    ]
    invention_objects = _inventions_from_cycle(cycle)
    invention_persistence = [
        {"invention_id": invention.invention_id,
         "persisted": registry.register_invention(invention)}
        for invention in invention_objects
    ]
    cycle_persisted = registry.register_cycle(cycle)

    evaluator = InventionEvaluator()
    evaluation_persistence: list[dict[str, Any]] = []
    supplied = evaluation_evidence_by_invention or {}
    for invention in invention_objects:
        evaluation = supplied.get(invention.invention_id)
        if evaluation is None:
            continue
        bundle_id = str(evaluation.get("evidence_bundle_id", "")).strip()
        if not bundle_id:
            raise ValueError("EVIDENCE_BUNDLE_ID_REQUIRED")
        evaluation_input = _with_source_temporal_manifest(evaluation)
        result = evaluator.evaluate(invention, evaluation_input)
        persisted = registry.record_evaluation(
            invention.invention_id, bundle_id, evaluation_input, result
        )
        evaluation_persistence.append({
            "invention_id": invention.invention_id,
            "evidence_bundle_id": bundle_id,
            "persisted": persisted,
            "status": result.status.value,
            "reason_codes": list(result.reason_codes),
            "production_promotion": False,
        })

    return {
        "cycle": cycle,
        "cycle_persisted": cycle_persisted,
        "need_persistence": need_persistence,
        "invention_persistence": invention_persistence,
        "evaluation_persistence": evaluation_persistence,
        "registry_counts": registry.counts(),
        "evaluation_history_counts": {
            invention.invention_id: len(registry.evaluation_history(invention.invention_id))
            for invention in invention_objects
        },
        "status": "SHADOW_RESEARCH_ONLY",
        "production_promotion_enabled": False,
        "signal_delivery_enabled": False,
        "trade_execution_enabled": False,
    }


def _need_from_dict(raw: Mapping[str, Any]):
    from .invention_cycle import NeedSignal, NeedType
    context = ResearchContext(**raw["context"])
    return NeedSignal(
        detector_id=raw["detector_id"], need_type=NeedType(raw["need_type"]),
        context=context, evidence_ids=tuple(raw["evidence_ids"]),
        description=raw["description"], severity=float(raw["severity"]),
        measurable_target=raw["measurable_target"], provenance=raw.get("provenance", {}),
    )


def _inventions_from_cycle(cycle: Mapping[str, Any]):
    from .invention_cycle import Component, Invention, InventionStatus
    context = ResearchContext(**cycle["context"])
    inventions = []
    for raw in cycle["inventions"]:
        components = tuple(Component(
            component_id=c["component_id"], kind=c["kind"], version=c["version"],
            hypothesis=c["hypothesis"], input_contract=c["input_contract"],
            output_contract=c["output_contract"],
            known_limitations=tuple(c.get("known_limitations", ())),
        ) for c in raw["components"])
        inventions.append(Invention(
            invention_id=raw["invention_id"], context=context,
            need_ids=tuple(raw["need_ids"]), components=components,
            composition=tuple(raw["composition"]), hypothesis=raw["hypothesis"],
            target_metric=raw["target_metric"], baseline_id=raw["baseline_id"],
            preregistration_id=raw["preregistration_id"],
            status=InventionStatus(raw["status"]), research_only=bool(raw["research_only"]),
        ))
    return inventions
