from app.quant_lab.elia98.research_architecture import get_research_architecture


def test_recovered_method_titles_and_unresolved_identity_boundaries():
    manifest = get_research_architecture()
    methods = {row["method_id"]: row for row in manifest["methods"]}

    expected = {
        "METHOD-001": "Log Returns",
        "METHOD-002": "Velocity",
        "METHOD-003": "Acceleration",
        "METHOD-004": "Jerk",
        "METHOD-005": "Integral of Motion",
        "METHOD-006": "Area Deviation",
        "METHOD-007": "Curvature",
    }
    for method_id, title in expected.items():
        assert methods[method_id]["historical_name"] == title

    for number in range(8, 13):
        row = methods[f"METHOD-{number:03d}"]
        assert row["historical_name"] is None
        assert row["status"] == "UNRESOLVED"
        assert row["engine_mapping"] is None


def test_five_by_twelve_and_twelve_by_twelve_are_fully_accounted():
    manifest = get_research_architecture()
    architecture = manifest["disciplinary_architecture"]
    matrix = manifest["interaction_matrix"]

    assert manifest["orientation"] == "5_DISCIPLINE_FAMILIES_X_12_RESEARCH_AXES"
    assert architecture["family_count"] == 5
    assert architecture["axis_count"] == 12
    assert architecture["cell_count"] == 60
    assert len(architecture["cells"]) == 60

    assert matrix["rows"] == 12
    assert matrix["columns"] == 12
    assert matrix["cell_count"] == 144
    assert len(matrix["cells"]) == 144
    assert all(cell["relation"] is None for cell in matrix["cells"])
