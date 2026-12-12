import csv
from pathlib import Path
import pytest
from execution_data_audit_step91_95 import audit_bid_ask_pair, chronological_trade_folds, summarize_execution_trades


def write(path, rows):
    with path.open('w', newline='') as f:
        w=csv.writer(f); w.writerow(['timestamp','open','high','low','close']); w.writerows(rows)


def test_audit_aligned_bid_ask_and_spread(tmp_path):
    b=tmp_path/'b.csv'; a=tmp_path/'a.csv'
    write(b, [[900000,1.1,1.101,1.099,1.1],[1800000,1.1,1.101,1.099,1.1]])
    write(a, [[900000,1.1001,1.1011,1.0991,1.1001],[1800000,1.1002,1.1012,1.0992,1.1002]])
    out=audit_bid_ask_pair(b,a)
    assert out['status']=='PASS_DATA_INTEGRITY'
    assert out['matched_timestamps']==2
    assert out['spread_open_pips']['p50']==pytest.approx(1.5)


def test_audit_uses_jpy_pip_size_for_usdjpy(tmp_path):
    b=tmp_path/'jpy-b.csv'; a=tmp_path/'jpy-a.csv'
    write(b, [[900000,150.123,150.125,150.121,150.123]])
    write(a, [[900000,150.133,150.135,150.131,150.133]])
    out=audit_bid_ask_pair(b,a,pip_size=0.01)
    assert out['status']=='PASS_DATA_INTEGRITY'
    assert out['pip_size']==0.01
    assert out['spread_open_pips']['p50']==pytest.approx(1.0)


def test_audit_rejects_timestamp_mismatch(tmp_path):
    b=tmp_path/'b.csv'; a=tmp_path/'a.csv'
    write(b, [[900000,1.1,1.101,1.099,1.1]])
    write(a, [[1800000,1.1001,1.1011,1.0991,1.1001]])
    out=audit_bid_ask_pair(b,a)
    assert out['status']=='REJECT_DATA_INTEGRITY'
    assert out['missing_bid_timestamps']==1
    assert out['missing_ask_timestamps']==1


def test_audit_rejects_crossed_bid_ask(tmp_path):
    b=tmp_path/'b.csv'; a=tmp_path/'a.csv'
    write(b, [[900000,1.1,1.101,1.099,1.1]])
    write(a, [[900000,1.0999,1.1011,1.0991,1.1001]])
    assert audit_bid_ask_pair(b,a)['status']=='REJECT_DATA_INTEGRITY'


def test_audit_detects_bad_ohlc(tmp_path):
    b=tmp_path/'b.csv'; a=tmp_path/'a.csv'
    write(b, [[900000,1.1,1.09,1.099,1.1]])
    write(a, [[900000,1.1001,1.1011,1.0991,1.1001]])
    assert audit_bid_ask_pair(b,a)['bid_invalid_rows']==1


def test_folds_are_chronological_and_cover_all_trades():
    trades=[{'entry_ts':i,'exit_ts':i+1,'net':float(i)} for i in range(12)]
    folds=chronological_trade_folds(trades,6)
    assert [len(x) for x in folds]==[2]*6
    assert [v for fold in folds for v in fold]==list(map(float,range(12)))


def test_folds_reject_invalid_count():
    with pytest.raises(ValueError): chronological_trade_folds([],1)


def test_execution_summary_calculates_drawdown_and_pf():
    out=summarize_execution_trades([{'net':2},{'net':-1},{'net':-3},{'net':4}])
    assert out['trades']==4 and out['net_pips']==2
    assert out['profit_factor']==pytest.approx(1.5)
    assert out['max_drawdown_pips']==4
