"""Traceable research architecture for ELIA 98.

The historical framework is represented as five discipline families × twelve
research axes (5×12 = 60 cells). The twelve original axis labels and 12×12
matrix relationships remain unresolved until recovered from primary notes.
"""
from __future__ import annotations

from copy import deepcopy

DISCIPLINES = (
    "Mathematics, geometry and calculus",
    "Probability, statistics and information theory",
    "Physics and dynamical systems",
    "Signal processing and frequency analysis",
    "Computational intelligence",
)

# The recovered framework orientation is five discipline families × twelve
# research axes (5×12 = 60). Axis labels must be recovered, not guessed.
AXES = tuple({"axis_id": f"AXIS-{i:02d}", "historical_label": None,
              "identity_status": "UNRESOLVED_PRIMARY_NOTES_REQUIRED"}
             for i in range(1, 13))
DISCIPLINARY_CELLS = tuple(
    {"axis_id": axis["axis_id"], "discipline_id": f"DISC-{j:02d}",
     "discipline": DISCIPLINES[j-1], "status": "FRAMEWORK_SLOT_DEFINED_LABEL_PENDING"}
    for axis in AXES for j in range(1, 6)
)

# The 12x12 matrix is a full 144-cell ledger. Until the original 12 axes and
# directed relationship definitions are recovered, no edge is asserted.
MATRIX_AXES = tuple(f"MATRIX-AXIS-{i:02d}" for i in range(1, 13))
MATRIX_CELLS = tuple(
    {"row_axis": row, "column_axis": col, "relation": None,
     "status": "UNRESOLVED_PRIMARY_MATRIX_CELL_REQUIRED"}
    for row in MATRIX_AXES for col in MATRIX_AXES
)

RECORDED_RESEARCH_LABELS = {
    1: "Log Returns",
    2: "Velocity",
    3: "Acceleration",
    4: "Jerk",
    5: "Integral of Motion",
    6: "Area Deviation",
    7: "Curvature",
    59: "Optimal Transport",
    60: "Functional Data Analysis",
    61: "Path-Dependent Risk and Drawdown",
    62: "Multi-Asset Joint Trajectory Modeling",
    63: "Causal Discovery",
    64: "Information-Theoretic Path Selection",
    65: "Adaptive Horizon",
    66: "Conditional Path Calibration",
    67: "Optimal Stopping",
    68: "Online Drift Detection",
    69: "Execution-Aware Path Modeling",
    70: "Multi-Resolution Coherence",
}


def _method_status(number: int) -> tuple[str, str]:
    if number <= 7:
        return ("TITLE_RECOVERED_CONCEPTUAL_AUDIT",
                "Historical title recovered from prior research record; empirical validation is not established by this registry.")
    if number <= 12:
        return ("UNRESOLVED", "Historical identity is unresolved; do not infer or rename.")
    if number <= 36:
        return ("PARTIAL_PROVENANCE", "Prior records indicate recovery, but complete exact title evidence is absent here.")
    if number <= 48:
        return ("CONFLICT_REVIEW_REQUIRED", "Historical attribution conflicts require source-level resolution.")
    if number <= 58:
        return ("NOT_RECONSTRUCTED", "No identity or approval is inferred.")
    if number <= 64:
        return ("CONCEPTUALLY_AUDITED", "Conceptual audit status only; empirical acceptance is not implied.")
    return ("THEORETICAL_COMPLEMENT", "Theoretical complement; empirical validation is not implied.")


METHOD_REGISTRY = tuple(
    {
        "method_id": f"METHOD-{i:03d}",
        "historical_name": {1: "Log Returns", 2: "Velocity", 3: "Acceleration", 4: "Jerk", 5: "Integral of Motion", 6: "Area Deviation", 7: "Curvature"}.get(i),
        "research_label": RECORDED_RESEARCH_LABELS.get(i),
        "status": _method_status(i)[0],
        "provenance_note": _method_status(i)[1],
        "implementation_status": "NOT_CONNECTED_TO_ENGINE",
        "empirical_status": "NOT_VALIDATED",
        "engine_mapping": None,
    }
    for i in range(1, 71)
)


def get_research_architecture() -> dict:
    return deepcopy({
        "orientation": "5_DISCIPLINE_FAMILIES_X_12_RESEARCH_AXES",
        "disciplinary_architecture": {
            "family_count": 5, "axis_count": 12, "discipline_count": 5, "cell_count": 60,
            "disciplines": list(DISCIPLINES), "axes": list(AXES),
            "cells": list(DISCIPLINARY_CELLS),
            "status": "5X12_STRUCTURE_ENUMERATED_12_AXIS_LABELS_PENDING_SOURCE_RECOVERY",
        },
        "interaction_matrix": {
            "rows": 12, "columns": 12, "cell_count": 144,
            "axes": list(MATRIX_AXES), "cells": list(MATRIX_CELLS),
            "status": "STRUCTURE_ENUMERATED_RELATIONS_PENDING_SOURCE_RECOVERY",
        },
        "methods": list(METHOD_REGISTRY),
        "method_count": 70,
        "method_status_counts": {
            status: sum(1 for method in METHOD_REGISTRY if method["status"] == status)
            for status in sorted({method["status"] for method in METHOD_REGISTRY})
        },
        "implementation_rule": "A method can be connected to an engine only after exact identity, definition, source, mathematical specification and acceptance tests are traceable.",
    })
