from app.research.walk_forward import PredictionOutcome, evaluate_walk_forward


def row(i, split, win=True, prob=.65, net=4):
    return PredictionOutcome(f"id-{i}", "SCALP", "EURUSD", "LONDON", "TREND",
        f"2026-01-{i:02d}T10:00:00Z", prob, win, net, split, "pre-1", ("feed-1",))


def test_walk_forward_reports_oos_win_rate_net_expectancy_and_holdout():
    rows=[row(1,"TRAIN"),row(2,"VALIDATION"),row(3,"OOS"),row(4,"OOS",False,.35,-5),
          row(5,"HOLDOUT"),row(6,"HOLDOUT",False,.4,-2)]
    report=evaluate_walk_forward(rows,minimum_oos_n=2,minimum_holdout_n=2)
    assert report["oos"]["n"]==2
    assert report["oos"]["win_rate"]==.5
    assert report["oos"]["net_expectancy_bps"]==-0.5
    assert report["untouched_holdout"]["n"]==2
    assert report["production_promotion"] is False


def test_walk_forward_requires_sample_size_and_sequential_time_splits():
    report=evaluate_walk_forward([row(1,"TRAIN"),row(2,"VALIDATION"),row(3,"OOS"),row(4,"HOLDOUT")])
    assert report["research_pass"] is False
    assert report["gates"]["oos_minimum_sample"] is False
    assert report["gates"]["untouched_holdout_minimum_sample"] is False


def test_walk_forward_rejects_mixed_family_and_duplicate_ids():
    rows=[row(1,"TRAIN"),row(2,"VALIDATION")]
    other=row(3,"OOS")
    object.__setattr__(other,"family","SWING")
    try:
        evaluate_walk_forward(rows+[other])
    except ValueError as exc:
        assert "Cannot pool" in str(exc)
    else:
        raise AssertionError("mixed contexts must fail")
    duplicate=row(1,"OOS")
    try:
        evaluate_walk_forward(rows+[duplicate])
    except ValueError as exc:
        assert "Duplicate" in str(exc)
    else:
        raise AssertionError("duplicate IDs must fail")
