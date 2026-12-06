"""Conservative quality gate for offline two-source historical quote comparisons.

This module evaluates observed metrics only. It never infers live freshness,
authenticity, or signal eligibility from historical CSV files.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite
from typing import Any


@dataclass(frozen=True)
class QualityThresholds:
    min_reference_rows: int = 100
    min_matched_rows: int = 100
    min_reference_coverage: float = 0.98
    min_broker_coverage: float = 0.98
    max_reference_unmatched_ratio: float = 0.02
    max_broker_unmatched_ratio: float = 0.02
    max_mean_abs_mid_difference_pips: float = 0.5
    max_peak_abs_mid_difference_pips: float = 1.5
    max_mean_abs_spread_difference_pips: float = 0.5
    max_time_difference_ms: int = 1000
    warning_fraction: float = 0.80

    def validate(self) -> None:
        for name in ("min_reference_rows", "min_matched_rows", "max_time_difference_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        for name in (
            "min_reference_coverage", "min_broker_coverage",
            "max_reference_unmatched_ratio", "max_broker_unmatched_ratio",
            "max_mean_abs_mid_difference_pips", "max_peak_abs_mid_difference_pips",
            "max_mean_abs_spread_difference_pips", "warning_fraction",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
                raise ValueError(f"{name} must be finite numeric")
        for name in ("min_reference_coverage", "min_broker_coverage",
                     "max_reference_unmatched_ratio", "max_broker_unmatched_ratio",
                     "warning_fraction"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        for name in ("max_mean_abs_mid_difference_pips",
                     "max_peak_abs_mid_difference_pips",
                     "max_mean_abs_spread_difference_pips"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative")


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if isfinite(result) else None


def evaluate_quote_quality(
    comparison_report: dict[str, Any],
    *,
    thresholds: QualityThresholds | None = None,
    now_timestamp_ms: int | None = None,
    max_quote_age_ms: int | None = None,
) -> dict[str, Any]:
    """Evaluate Step 36 report. Optional clock inputs assess age explicitly.

    PASS/WARNING/REJECT_WAIT describe historical data quality only.
    signal_eligible remains False because Step 36 reports are offline.
    """
    limits = thresholds or QualityThresholds()
    limits.validate()
    if not isinstance(comparison_report, dict):
        raise ValueError("comparison_report must be an object")
    if comparison_report.get("is_live") is not False:
        raise ValueError("only explicitly offline Step 36 reports are accepted")
    if comparison_report.get("execution_enabled") is not False:
        raise ValueError("execution-enabled reports are not accepted")
    symbols = comparison_report.get("symbols")
    if not isinstance(symbols, dict) or not symbols:
        raise ValueError("comparison report has no symbols")

    age_check_enabled = now_timestamp_ms is not None or max_quote_age_ms is not None
    if age_check_enabled:
        if (isinstance(now_timestamp_ms, bool) or not isinstance(now_timestamp_ms, int)
                or now_timestamp_ms < 0):
            raise ValueError("now_timestamp_ms and max_quote_age_ms must be supplied together")
        if (isinstance(max_quote_age_ms, bool) or not isinstance(max_quote_age_ms, int)
                or max_quote_age_ms < 0):
            raise ValueError("now_timestamp_ms and max_quote_age_ms must be supplied together")

    per_symbol: dict[str, Any] = {}
    statuses: list[str] = []
    for symbol, metrics in symbols.items():
        if not isinstance(metrics, dict):
            raise ValueError(f"{symbol}: metrics must be an object")
        ref_n = metrics.get("reference_rows")
        broker_n = metrics.get("broker_rows")
        matched = metrics.get("matched_rows")
        ints = (ref_n, broker_n, matched)
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in ints):
            raise ValueError(f"{symbol}: row counts must be non-negative integers")
        if matched > min(ref_n, broker_n):
            raise ValueError(f"{symbol}: matched_rows exceeds source row count")

        ref_cov = matched / ref_n if ref_n else 0.0
        broker_cov = matched / broker_n if broker_n else 0.0
        ref_unmatched = 1 - ref_cov if ref_n else 1.0
        broker_unmatched = 1 - broker_cov if broker_n else 1.0
        mean_mid = _number(metrics.get("mean_abs_mid_difference_pips"))
        peak_mid = _number(metrics.get("max_abs_mid_difference_pips"))
        mean_spread = _number(metrics.get("mean_abs_spread_difference_pips"))
        time_diff = metrics.get("max_abs_time_difference_ms")

        reasons: list[str] = []
        warnings: list[str] = []
        if ref_n < limits.min_reference_rows:
            reasons.append("INSUFFICIENT_REFERENCE_ROWS")
        if matched < limits.min_matched_rows:
            reasons.append("INSUFFICIENT_MATCHED_QUOTES")
        if ref_cov < limits.min_reference_coverage:
            reasons.append("REFERENCE_COVERAGE_BELOW_MINIMUM")
        if broker_cov < limits.min_broker_coverage:
            reasons.append("BROKER_COVERAGE_BELOW_MINIMUM")
        if ref_unmatched > limits.max_reference_unmatched_ratio:
            reasons.append("REFERENCE_MISSING_RATIO_TOO_HIGH")
        if broker_unmatched > limits.max_broker_unmatched_ratio:
            reasons.append("BROKER_UNMATCHED_RATIO_TOO_HIGH")
        if mean_mid is None or peak_mid is None or mean_spread is None:
            reasons.append("COMPARISON_METRICS_UNAVAILABLE")
        else:
            if mean_mid > limits.max_mean_abs_mid_difference_pips:
                reasons.append("MEAN_MID_DIFFERENCE_TOO_HIGH")
            if peak_mid > limits.max_peak_abs_mid_difference_pips:
                reasons.append("PEAK_MID_DIFFERENCE_TOO_HIGH")
            if mean_spread > limits.max_mean_abs_spread_difference_pips:
                reasons.append("MEAN_SPREAD_DIFFERENCE_TOO_HIGH")
        if isinstance(time_diff, bool) or not isinstance(time_diff, int):
            reasons.append("TIME_DIFFERENCE_UNAVAILABLE")
        elif time_diff > limits.max_time_difference_ms:
            reasons.append("SOURCE_TIME_SKEW_TOO_HIGH")

        # Near-limit metrics are warnings, even when still inside hard limits.
        if not reasons:
            checks = [
                (ref_cov, limits.min_reference_coverage, "REFERENCE_COVERAGE_NEAR_LIMIT", True),
                (broker_cov, limits.min_broker_coverage, "BROKER_COVERAGE_NEAR_LIMIT", True),
                (mean_mid, limits.max_mean_abs_mid_difference_pips, "MEAN_MID_DIFFERENCE_NEAR_LIMIT", False),
                (peak_mid, limits.max_peak_abs_mid_difference_pips, "PEAK_MID_DIFFERENCE_NEAR_LIMIT", False),
                (mean_spread, limits.max_mean_abs_spread_difference_pips, "SPREAD_DIFFERENCE_NEAR_LIMIT", False),
                (time_diff, limits.max_time_difference_ms, "TIME_SKEW_NEAR_LIMIT", False),
            ]
            for value, bound, code, is_min in checks:
                if value is not None and bound > 0:
                    ratio = value / bound
                    if (ratio <= limits.warning_fraction if is_min
                            else ratio >= limits.warning_fraction):
                        warnings.append(code)

        age_ms = None
        if age_check_enabled:
            last_ts = comparison_report.get("reference_last_timestamp_utc_ms")
            if last_ts is None:
                # Step 36 reports last timestamp per file only inside validation metadata,
                # so use explicit per-symbol value if a caller enriches the report.
                last_ts = metrics.get("reference_last_timestamp_utc_ms")
            if isinstance(last_ts, int) and not isinstance(last_ts, bool):
                age_ms = now_timestamp_ms - last_ts
                if age_ms < 0:
                    reasons.append("REFERENCE_TIMESTAMP_IN_FUTURE")
                elif age_ms > max_quote_age_ms:
                    reasons.append("REFERENCE_DATA_TOO_OLD")
            else:
                warnings.append("FRESHNESS_NOT_MEASURABLE_FROM_COMPARISON_REPORT")

        status = "REJECT_WAIT" if reasons else ("WARNING" if warnings else "PASS")
        statuses.append(status)
        per_symbol[symbol] = {
            "status": status,
            "reference_coverage": round(ref_cov, 6),
            "broker_coverage": round(broker_cov, 6),
            "reference_unmatched_ratio": round(ref_unmatched, 6),
            "broker_unmatched_ratio": round(broker_unmatched, 6),
            "mean_abs_mid_difference_pips": mean_mid,
            "max_abs_mid_difference_pips": peak_mid,
            "mean_abs_spread_difference_pips": mean_spread,
            "max_abs_time_difference_ms": time_diff,
            "reference_age_ms": age_ms,
            "reasons": reasons,
            "warnings": warnings,
        }

    overall = ("REJECT_WAIT" if "REJECT_WAIT" in statuses
               else "WARNING" if "WARNING" in statuses else "PASS")
    return {
        "schema_version": "1.0",
        "status": overall,
        "symbols": per_symbol,
        "thresholds": asdict(limits),
        "is_live": False,
        "analysis_eligible": overall == "PASS",
        "signal_eligible": False,
        "execution_enabled": False,
        "freshness_assessed": age_check_enabled,
        "interpretation": (
            "Historical comparison quality only. This result does not authenticate either source "
            "or establish live-feed freshness, broker parity, profitability, or signal eligibility."
        ),
    }
