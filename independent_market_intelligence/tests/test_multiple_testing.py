from app.research.multiple_testing import benjamini_hochberg, holm_bonferroni, invention_promotion_gate


def test_bh_adjustment_is_monotone_and_preserves_input_order():
    result=benjamini_hochberg([.01,.04,.03,.8],alpha=.05)
    adjusted=result["adjusted_p_values"]
    assert adjusted[0] <= adjusted[2] <= adjusted[1] <= adjusted[3]
    assert result["method"]=="BH_FDR"
    assert result["number_of_hypotheses"]==4


def test_empty_and_invalid_p_values():
    assert benjamini_hochberg([])["reject"]==[]
    try:
        benjamini_hochberg([1.2])
    except ValueError:
        pass
    else:
        raise AssertionError("invalid p-value must fail")


def test_research_gate_never_authorizes_production():
    result=invention_promotion_gate([.001,.03,.2,.4],0,True,100,150,3,1)
    assert result["research_candidate"]
    assert result["production_promotion"] is False


def test_missing_holdout_and_sample_fail_research_gate():
    result=invention_promotion_gate([.001,.03,.2,.4],0,False,100,10,3,1)
    assert not result["research_candidate"]
    assert result["gates"]["independent_holdout"] is False
    assert result["gates"]["minimum_oos_sample"] is False


def test_fdr_gate_requires_actual_full_p_value_vector():
    try:
        invention_promotion_gate([],0,True,100,150,3,1)
    except ValueError as exc:
        assert "Full preregistered" in str(exc)
    else:
        raise AssertionError("empty hypothesis family must fail closed")


def test_holm_controls_familywise_error_without_dependence_assumption():
    result = holm_bonferroni([.01, .04, .03, .8], alpha=.05)
    adjusted = result["adjusted_p_values"]
    assert adjusted == [.04, .09, .09, .8]
    assert result["method"] == "HOLM_BONFERRONI"
    assert result["dependence_assumption"].startswith("No independence")


def test_promotion_gate_defaults_to_holm_for_correlated_inventions():
    result = invention_promotion_gate([.001, .03, .2, .4], 0, True, 100, 150, 3, 1)
    assert result["correction_method"] == "HOLM_BONFERRONI"
    assert result["adjusted_p_value"] == .004
    assert result["production_promotion"] is False


def test_unknown_correction_method_fails_closed():
    try:
        invention_promotion_gate([.01], 0, True, 1, 1, 1, 0, "MADE_UP")
    except ValueError as exc:
        assert "Unsupported" in str(exc)
    else:
        raise AssertionError("unknown correction must fail closed")
