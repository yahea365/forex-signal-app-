"""Conservative, non-executing recommendation labels for forecast panels."""
from __future__ import annotations

def statistical_recommendation(horizon):
    up=float(horizon.get("model_probability_up_pct") or 0)
    down=float(horizon.get("model_probability_down_pct") or 0)
    flat=float(horizon.get("model_probability_flat_pct") or 100)
    quality=float(horizon.get("model_quality_score") or 0)
    regime=str(horizon.get("regime") or "UNKNOWN")
    calibration=str(horizon.get("calibration") or "NOT_CALIBRATED").upper()
    samples=int(horizon.get("calibration_samples") or 0)
    metrics=horizon.get("calibration_metrics") if isinstance(horizon.get("calibration_metrics"),dict) else {}
    ece=metrics.get("ece_pct")
    brier=metrics.get("brier_score")
    # Directional labels are withheld until the model has a real, sufficiently
    # large out-of-sample calibration ledger with acceptable reliability.
    calibrated=(calibration=="CALIBRATED" and samples>=100
                and isinstance(ece,(int,float)) and ece<=10.0
                and isinstance(brier,(int,float)) and brier<=0.25)
    side="WAIT"
    reason="تا تکمیل کالیبراسیون و آزمون مستقل، پیش‌بینی فقط پژوهشی است."
    if calibrated:
        reason="برتری احتمالاتی کافی وجود ندارد."
        if quality>=45 and regime!="STRESS":
            if up>=60 and up-down>=15 and flat<35:
                side="BUY"; reason="مدل کالیبره‌شده از آستانه پژوهشی عبور کرده است."
            elif down>=60 and down-up>=15 and flat<35:
                side="SELL"; reason="مدل کالیبره‌شده از آستانه پژوهشی عبور کرده است."
    return {"action":side,"label":{"BUY":"تمایل خرید","SELL":"تمایل فروش","WAIT":"انتظار"}[side],
            "reason":reason,"type":"STATISTICAL_BIAS","executable":False,
            "warning":"خروجی آزمایشی و کالیبره‌نشده است؛ به‌تنهایی سیگنال ورود قطعی نیست."}

def ai_recommendation(horizon, reversal_risk_pct):
    if horizon.get("state")!="PREDICTION":
        return {"action":"WAIT","label":"انتظار","reason":horizon.get("reason","مدل تأیید نکرده است."),
                "type":"AI_RESEARCH_SIGNAL","executable":False}
    up=float(horizon.get("probability_up_pct") or 0)
    down=float(horizon.get("probability_down_pct") or 0)
    flat=float(horizon.get("probability_flat_pct") or 100)
    acc=float(horizon.get("validation_accuracy_pct") or 0)
    baseline=float(horizon.get("validation_baseline_pct") or 100)
    side="WAIT"; reason="مزیت آزمون زمانی یا اختلاف احتمال کافی نیست."
    if acc>=baseline+1.5 and float(reversal_risk_pct or 100)<60 and flat<42:
        if up>=55 and up-down>=10:
            side="BUY"; reason="مدل جهت صعود را در آزمون زمانی تأیید کرده و ریسک برگشت پایین‌تر است."
        elif down>=55 and down-up>=10:
            side="SELL"; reason="مدل جهت نزول را در آزمون زمانی تأیید کرده و ریسک برگشت پایین‌تر است."
    return {"action":side,"label":{"BUY":"تمایل خرید","SELL":"تمایل فروش","WAIT":"انتظار"}[side],
            "reason":reason,"type":"AI_RESEARCH_SIGNAL","executable":False,
            "warning":"مدل هنوز کالیبره نشده؛ این توصیه پژوهشی است، نه تضمین سود یا سفارش معاملاتی."}
