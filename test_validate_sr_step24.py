import validate_sr_step24 as v


def candle(i, o, h, l, c):
    return {'ts': i*900000, 'open':o, 'high':h, 'low':l, 'close':c}


def test_data_audit_clean_pair():
    rows=[]
    for i in range(4):
        b=candle(i,1.0,1.001,0.999,1.0)
        rows.append({'ts':b['ts'], **{f'b_{k}':b[k] for k in ('open','high','low','close')},
                     **{f'a_{k}':b[k]+.0001 for k in ('open','high','low','close')}})
    a=v.data_audit(rows)
    assert a['bars']==4 and a['duplicate_timestamps']==0 and a['non_15m_gaps']==0
    assert a['bad_ohlc']==0


def test_metrics_empty_and_nonempty():
    assert v.metrics([])['n']==0
    m=v.metrics([{'net':2.0},{'net':-1.0},{'net':1.0}])
    assert m['n']==3 and m['net_pips']==2 and m['pf']==3


def test_sr_filter_preserves_signal_when_history_insufficient():
    bars=[candle(i,1.0,1.001,0.999,1.0) for i in range(10)]
    sig=[{'i':5,'entry_i':6,'atr':.001,'strategy':'SCALP','side':'BUY'}]
    kept, blocked=v.apply_sr_gates(bars,sig)
    assert kept==sig and not blocked
