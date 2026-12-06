import validate_walkforward_step25 as v


def test_utc_hour_and_sessions():
    from datetime import datetime, timezone
    ts=int(datetime(2026,1,1,8,0,tzinfo=timezone.utc).timestamp()*1000)
    assert v.utc_hour(ts)==8
    assert v.session_name(8)=='LONDON_07_11_UTC'
    assert v.session_name(23)=='ROLLOVER_22_23_UTC'


def test_spread_and_session_gates_are_fail_closed_at_threshold():
    paired=[{'ts':0,'a_open':1.1002,'b_open':1.1000},
            {'ts':int(8*3600*1000),'a_open':1.1002,'b_open':1.1000}]
    sigs=[{'entry_i':0},{'entry_i':1}]
    kept,rejected=v.gate_signals(paired,sigs,'EUR/USD',use_spread=True,use_session=True)
    assert kept==[sigs[1]]
    assert rejected=={'spread':0,'session':1}


def test_walkforward_bounds_cover_six_nonoverlap_blocks():
    folds=v.fold_bounds(1000)
    assert len(folds)==6
    assert folds[0][1]==400
    assert all(folds[i][2]==folds[i+1][1] for i in range(5))
    assert folds[-1][2]==1000


def test_block_bootstrap_ci_is_deterministic_and_requires_minimum_sample():
    vals=[float((i%7)-3) for i in range(50)]
    a=__import__('step26_diagnostics').block_bootstrap_mean_ci(vals,reps=200,seed=12)
    b=__import__('step26_diagnostics').block_bootstrap_mean_ci(vals,reps=200,seed=12)
    assert a==b
    assert a[0] <= a[1]
    assert __import__('step26_diagnostics').block_bootstrap_mean_ci(vals[:19]) is None
