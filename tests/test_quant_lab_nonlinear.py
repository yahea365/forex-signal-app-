from app.quant_lab.nonlinear_diagnostics import (
    analyze_predictability, permutation_entropy, lyapunov_divergence_proxy,
)


def _snapshot(n=260):
    rows=[]
    p=1.08
    for i in range(n):
        change=0.00003 if i % 4 else -0.00002
        old=p; p += change
        rows.append({"ts":(i+1)*900000,"open":old,"high":max(old,p)+0.00005,
                     "low":min(old,p)-0.00005,"close":p})
    return {"bars":{"EURUSD":{"M15":rows}}}


def test_permutation_entropy_is_bounded():
    values=[((i*17)%23)/1000 for i in range(120)]
    result=permutation_entropy(values)
    assert result is not None and 0 <= result <= 1


def test_short_history_returns_unknown():
    result=analyze_predictability(_snapshot(80),"EURUSD")
    assert result["state"]=="UNKNOWN"
    assert result["trade_gate"]=="NOT_APPLIED"


def test_nonlinear_diagnostics_are_advisory_only():
    result=analyze_predictability(_snapshot(),"EURUSD")
    assert result["trade_gate"]=="ADVISORY_ONLY_NOT_CONNECTED"
    assert "lyapunov_divergence_slope_proxy" in result
