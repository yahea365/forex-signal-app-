from app.research.multiple_testing import benjamini_hochberg, invention_promotion_gate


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
