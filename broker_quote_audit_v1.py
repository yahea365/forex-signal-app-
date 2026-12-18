#!/usr/bin/env python3
"""Offline broker-vs-reference FX quote reconciliation.

Reads two CSV exports with symbol,timestamp,bid,ask columns. Timestamps must
be Unix epoch milliseconds or ISO-8601 strings with an explicit UTC offset.
This tool does not connect to brokers/providers, alter signals, or place orders.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

SUPPORTED = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}


class QuoteAuditError(ValueError):
    pass


def _timestamp_ms(raw: str) -> int:
    value = (raw or "").strip()
    if not value:
        raise QuoteAuditError("timestamp is empty")
    # Numeric timestamps are accepted only as plausible Unix epoch milliseconds.
    # Reject seconds/microseconds rather than silently misreading their unit.
    if value.lstrip("+-").isdigit():
        try:
            timestamp_ms = int(value)
        except ValueError as exc:
            raise QuoteAuditError("timestamp must be epoch-ms or ISO-8601") from exc
        min_epoch_ms = 946684800000   # 2000-01-01T00:00:00Z
        max_epoch_ms = 4102444800000  # 2100-01-01T00:00:00Z
        if not min_epoch_ms <= timestamp_ms < max_epoch_ms:
            raise QuoteAuditError("numeric timestamp must be plausible Unix epoch milliseconds (2000-2100)")
        return timestamp_ms
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError) as exc:
        raise QuoteAuditError("timestamp must be epoch-ms or ISO-8601") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise QuoteAuditError("ISO-8601 timestamp must include UTC offset")
    return int(dt.timestamp() * 1000)


def _symbol(raw: str) -> str:
    value = (raw or "").strip().upper().replace("/", "").replace("_", "")
    if value not in SUPPORTED:
        raise QuoteAuditError(f"unsupported symbol: {raw!r}")
    return value


def _positive_price(raw: str, label: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise QuoteAuditError(f"{label} is not numeric") from exc
    if not math.isfinite(value) or value <= 0:
        raise QuoteAuditError(f"{label} must be finite and positive")
    return value


def load_quote_csv(path: str | Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Load normalized quote CSV and report malformed/duplicate/order issues."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    diagnostics = {"rows_seen": 0, "rows_valid": 0, "invalid_rows": 0,
                   "duplicate_timestamps": 0, "out_of_order_rows": 0,
                   "crossed_quotes": 0, "malformed_rows": 0, "errors": []}
    seen: set[tuple[str, int]] = set()
    last_ts: dict[str, int] = {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, restkey="__extra_fields__", restval=None)
        required = {"symbol", "timestamp", "bid", "ask"}
        if not reader.fieldnames:
            raise QuoteAuditError("CSV requires columns: symbol,timestamp,bid,ask")
        normalized_headers = [str(name or "").strip().lower() for name in reader.fieldnames]
        if len(normalized_headers) != len(set(normalized_headers)):
            raise QuoteAuditError("CSV contains duplicate column names")
        if not required.issubset(set(normalized_headers)):
            raise QuoteAuditError("CSV requires columns: symbol,timestamp,bid,ask")
        header_map = dict(zip(reader.fieldnames, normalized_headers))
        for line_no, raw_row in enumerate(reader, start=2):
            diagnostics["rows_seen"] += 1
            row = {header_map.get(key, key): value for key, value in raw_row.items()
                   if key != "__extra_fields__"}
            try:
                if raw_row.get("__extra_fields__") is not None or any(
                        row.get(column) is None for column in required):
                    diagnostics["malformed_rows"] += 1
                    raise QuoteAuditError("row has extra or missing CSV fields")
                symbol = _symbol(row.get("symbol", ""))
                ts = _timestamp_ms(row.get("timestamp", ""))
                bid = _positive_price(row.get("bid", ""), "bid")
                ask = _positive_price(row.get("ask", ""), "ask")
                if ask < bid:
                    diagnostics["crossed_quotes"] += 1
                    raise QuoteAuditError("ask is below bid")
                key = (symbol, ts)
                if key in seen:
                    diagnostics["duplicate_timestamps"] += 1
                    raise QuoteAuditError("duplicate symbol timestamp")
                if symbol in last_ts and ts < last_ts[symbol]:
                    diagnostics["out_of_order_rows"] += 1
                last_ts[symbol] = ts
                seen.add(key)
                grouped[symbol].append({"ts": ts, "bid": bid, "ask": ask})
                diagnostics["rows_valid"] += 1
            except QuoteAuditError as exc:
                diagnostics["invalid_rows"] += 1
                if len(diagnostics["errors"]) < 20:
                    diagnostics["errors"].append({"line": line_no, "reason": str(exc)})
    for rows in grouped.values():
        rows.sort(key=lambda item: item["ts"])
    return dict(grouped), diagnostics


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def _audit_symbol(broker_rows: list[dict[str, Any]], ref_rows: list[dict[str, Any]],
                  tolerance_ms: int, pip_size: float) -> dict[str, Any]:
    lags, bid_diffs, ask_diffs, spread_diffs = [], [], [], []
    broker_index = 0
    ref_index = 0
    pip = float(pip_size)
    # Maximum-cardinality monotonic matching. Greedily choosing the nearest
    # reference quote can consume a quote needed by a later broker timestamp
    # and under-report coverage. With sorted unique timestamps, advance the
    # earlier side when outside tolerance; otherwise pair the earliest valid
    # pair. This preserves one-to-one order and maximizes match count.
    while broker_index < len(broker_rows) and ref_index < len(ref_rows):
        broker = broker_rows[broker_index]
        reference = ref_rows[ref_index]
        delta = reference["ts"] - broker["ts"]
        if delta < -tolerance_ms:
            ref_index += 1
            continue
        if delta > tolerance_ms:
            broker_index += 1
            continue

        lags.append(delta)
        bid_diffs.append(abs(reference["bid"] - broker["bid"]) / pip)
        ask_diffs.append(abs(reference["ask"] - broker["ask"]) / pip)
        broker_spread = (broker["ask"] - broker["bid"]) / pip
        ref_spread = (reference["ask"] - reference["bid"]) / pip
        spread_diffs.append(abs(ref_spread - broker_spread))
        broker_index += 1
        ref_index += 1
    matched = len(lags)
    coverage = matched / len(broker_rows) if broker_rows else 0.0
    return {
        "broker_quotes": len(broker_rows),
        "reference_quotes": len(ref_rows),
        "matched_quotes": matched,
        "unmatched_broker_quotes": len(broker_rows) - matched,
        "unmatched_reference_quotes": len(ref_rows) - matched,
        "broker_match_coverage": round(coverage, 6),
        "timestamp_lag_reference_minus_broker_ms_median": median(lags) if lags else None,
        "timestamp_lag_abs_ms_p95": _percentile([abs(x) for x in lags], 0.95),
        "bid_abs_difference_pips_mean": (sum(bid_diffs) / matched) if matched else None,
        "bid_abs_difference_pips_p95": _percentile(bid_diffs, 0.95),
        "ask_abs_difference_pips_mean": (sum(ask_diffs) / matched) if matched else None,
        "ask_abs_difference_pips_p95": _percentile(ask_diffs, 0.95),
        "spread_abs_difference_pips_mean": (sum(spread_diffs) / matched) if matched else None,
        "spread_abs_difference_pips_p95": _percentile(spread_diffs, 0.95),
        "broker_spread_pips_p50": (round(_percentile(
            [(r["ask"] - r["bid"]) / pip for r in broker_rows], 0.50), 6)
            if broker_rows else None),
        "broker_spread_pips_p95": (round(_percentile(
            [(r["ask"] - r["bid"]) / pip for r in broker_rows], 0.95), 6)
            if broker_rows else None),
    }


def audit_quote_files(broker_csv: str | Path, reference_csv: str | Path,
                      max_time_diff_ms: int = 1000,
                      minimum_match_coverage: float = 0.95) -> dict[str, Any]:
    if isinstance(max_time_diff_ms, bool) or not isinstance(max_time_diff_ms, int) or max_time_diff_ms < 0:
        raise QuoteAuditError("max_time_diff_ms must be a non-negative integer")
    if (isinstance(minimum_match_coverage, bool)
            or not isinstance(minimum_match_coverage, (int, float))
            or not math.isfinite(float(minimum_match_coverage))
            or not 0 < minimum_match_coverage <= 1):
        raise QuoteAuditError("minimum_match_coverage must be in (0, 1]")
    broker, broker_diag = load_quote_csv(broker_csv)
    reference, reference_diag = load_quote_csv(reference_csv)
    per_symbol = {}
    overall_ok = True
    for symbol in sorted(set(broker) | set(reference)):
        result = _audit_symbol(broker.get(symbol, []), reference.get(symbol, []), max_time_diff_ms, SUPPORTED[symbol])
        result["status"] = ("INSUFFICIENT_MATCHES" if result["matched_quotes"] < 2 else
                            "REVIEW_REQUIRED" if result["broker_match_coverage"] < minimum_match_coverage
                            else "MATCH_COVERAGE_OK_NOT_EXECUTION_VALIDATION")
        if result["status"] != "MATCH_COVERAGE_OK_NOT_EXECUTION_VALIDATION":
            overall_ok = False
        per_symbol[symbol] = result
    if broker_diag["invalid_rows"] or reference_diag["invalid_rows"]:
        overall_ok = False
    # Rows are sorted for deterministic matching, but source ordering anomalies
    # remain visible and require manual review rather than being silently hidden.
    if broker_diag["out_of_order_rows"] or reference_diag["out_of_order_rows"]:
        overall_ok = False
    return {
        "audit_type": "OFFLINE_BROKER_REFERENCE_QUOTE_RECONCILIATION",
        "execution_or_signal_readiness": False,
        "max_time_diff_ms": max_time_diff_ms,
        "minimum_match_coverage": minimum_match_coverage,
        "broker_input": broker_diag,
        "reference_input": reference_diag,
        "symbols": per_symbol,
        "overall_status": "MATCH_COVERAGE_OK_NOT_EXECUTION_VALIDATION" if overall_ok
                          else "REVIEW_REQUIRED",
        "overall_ok": overall_ok,
        "limitations": [
            "This is an offline comparison of supplied CSV files; no live provider or broker was contacted.",
            "Timestamp match coverage and quote differences do not prove executable fills or profitability.",
            "Out-of-order source rows are sorted for analysis but force REVIEW_REQUIRED.",
            "Numeric timestamps are accepted only as plausible Unix epoch milliseconds (2000-2100).",
            "The reference feed may use a different liquidity pool and quote construction.",
            "No commission, swap, slippage, rollover, or order execution is modeled here.",
            "A successful audit does not enable signals; market-context gates remain independent.",
        ],
    }


def _display(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "بله" if value else "خیر"
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return "نامعتبر"
        return f"{value:.{digits}f}" if isinstance(value, float) else str(value)
    return str(value)


def render_html_report(report: dict[str, Any]) -> str:
    """Render a self-contained, Persian, mobile-friendly offline audit report."""
    labels = {
        "EURUSD": "یورو / دلار آمریکا",
        "GBPUSD": "پوند / دلار آمریکا",
        "USDJPY": "دلار آمریکا / ین ژاپن",
        "MATCH_COVERAGE_OK_NOT_EXECUTION_VALIDATION": "پوشش تطبیق کافی؛ نه تأیید اجرای معامله",
        "REVIEW_REQUIRED": "نیازمند بازبینی",
        "INSUFFICIENT_MATCHES": "تعداد تطبیق کافی نیست",
    }

    def esc(value: Any) -> str:
        return html.escape(str(value), quote=True)

    status = str(report.get("overall_status", "REVIEW_REQUIRED"))
    status_text = labels.get(status, status)
    symbol_rows = []
    for symbol in ("EURUSD", "GBPUSD", "USDJPY"):
        item = report.get("symbols", {}).get(symbol, {})
        metrics = [
            ("تعداد قیمت بروکر", item.get("broker_quotes")),
            ("تعداد قیمت مرجع", item.get("reference_quotes")),
            ("تطبیق یک‌به‌یک", item.get("matched_quotes")),
            ("پوشش تطبیق بروکر", f"{100 * item.get('broker_match_coverage', 0):.2f}%" if isinstance(item.get("broker_match_coverage"), (int, float)) else None),
            ("میانگین اختلاف Bid (پیپ)", item.get("bid_abs_difference_pips_mean")),
            ("صدک ۹۵ اختلاف Bid (پیپ)", item.get("bid_abs_difference_pips_p95")),
            ("میانگین اختلاف Ask (پیپ)", item.get("ask_abs_difference_pips_mean")),
            ("صدک ۹۵ اختلاف Ask (پیپ)", item.get("ask_abs_difference_pips_p95")),
            ("میانه اختلاف زمانی (ms)", item.get("timestamp_lag_reference_minus_broker_ms_median")),
            ("صدک ۹۵ قدرمطلق اختلاف زمانی (ms)", item.get("timestamp_lag_abs_ms_p95")),
            ("میانه اسپرد بروکر (پیپ)", item.get("broker_spread_pips_p50")),
            ("صدک ۹۵ اسپرد بروکر (پیپ)", item.get("broker_spread_pips_p95")),
        ]
        cells = "".join(f"<tr><th>{esc(name)}</th><td>{esc(_display(value))}</td></tr>" for name, value in metrics)
        symbol_status = labels.get(str(item.get("status", "REVIEW_REQUIRED")), item.get("status", "نامشخص"))
        symbol_rows.append(
            f"<section class='card'><h2>{esc(labels[symbol])}</h2>"
            f"<p class='status'>{esc(symbol_status)}</p><table>{cells}</table></section>"
        )

    def diagnostics(title: str, data: dict[str, Any]) -> str:
        names = [
            ("ردیف‌های مشاهده‌شده", "rows_seen"), ("ردیف‌های معتبر", "rows_valid"),
            ("ردیف‌های نامعتبر", "invalid_rows"), ("ردیف‌های بدساختار", "malformed_rows"),
            ("زمان‌های تکراری", "duplicate_timestamps"), ("ردیف‌های خارج از ترتیب", "out_of_order_rows"),
            ("قیمت‌های متقاطع", "crossed_quotes"),
        ]
        rows = "".join(f"<tr><th>{esc(label)}</th><td>{esc(_display(data.get(key), 0))}</td></tr>" for label, key in names)
        errors = data.get("errors", [])
        error_html = "".join(
            f"<li>خط {esc(error.get('line', '?'))}: {esc(error.get('reason', 'خطای نامشخص'))}</li>"
            for error in errors if isinstance(error, dict)
        )
        return f"<section class='card'><h2>{esc(title)}</h2><table>{rows}</table><ul>{error_html}</ul></section>"

    limitations = report.get("limitations", [])
    limitation_html = "".join(f"<li>{esc(item)}</li>" for item in limitations)
    return """<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>گزارش ممیزی قیمت فارکس</title><style>
:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f3f5f8;color:#182230;font:16px/1.8 system-ui,Tahoma,sans-serif}
main{max-width:900px;margin:auto;padding:16px}.card{background:#fff;border:1px solid #e1e6ed;border-radius:14px;padding:16px;margin:14px 0;overflow-wrap:anywhere}
h1{font-size:1.45rem;margin:.3rem 0}h2{font-size:1.15rem;margin:.1rem 0 .5rem}.status{font-weight:700;color:#14532d}.warning{background:#fff7e6;border-right:4px solid #d97706;padding:12px;border-radius:8px}
table{width:100%;border-collapse:collapse}th,td{text-align:right;padding:8px;border-bottom:1px solid #edf0f3}th{font-weight:600;width:62%}ul{padding-right:22px}small{color:#596579}
</style></head><body><main>""" +         f"<h1>گزارش تطبیق آفلاین قیمت بروکر و منبع مرجع</h1><p class='status'>{esc(status_text)}</p>" +         "<p class='warning'><strong>هشدار:</strong> این گزارش فقط اختلاف و پوشش زمانی قیمت‌ها را می‌سنجد؛ تأیید اجرای سفارش، کیفیت سیگنال یا سودآوری نیست و هیچ سیگنالی را فعال نمی‌کند.</p>" +         "".join(symbol_rows) + diagnostics("کیفیت فایل بروکر", report.get("broker_input", {})) +         diagnostics("کیفیت فایل منبع مرجع", report.get("reference_input", {})) +         f"<section class='card'><h2>محدودیت‌ها</h2><ul>{limitation_html}</ul><small>آستانه اختلاف زمانی: {esc(_display(report.get('max_time_diff_ms'), 0))} میلی‌ثانیه | حداقل پوشش موردنیاز: {esc(_display(report.get('minimum_match_coverage'), 2))}</small></section>" +         "</main></body></html>"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("broker_csv")
    parser.add_argument("reference_csv")
    parser.add_argument("--max-time-diff-ms", type=int, default=1000)
    parser.add_argument("--minimum-match-coverage", type=float, default=0.95)
    parser.add_argument("--output", default="broker_quote_audit_report.json")
    parser.add_argument("--html-output", help="Optional self-contained Persian HTML report")
    args = parser.parse_args()
    report = audit_quote_files(args.broker_csv, args.reference_csv,
                               args.max_time_diff_ms, args.minimum_match_coverage)
    Path(args.output).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.html_output:
        Path(args.html_output).write_text(render_html_report(report), encoding="utf-8")
    print(json.dumps({"overall_status": report["overall_status"],
                      "output": args.output,
                      "html_output": args.html_output,
                      "execution_or_signal_readiness": False}, ensure_ascii=False))
    return 0 if report["overall_status"] == "MATCH_COVERAGE_OK_NOT_EXECUTION_VALIDATION" else 2


if __name__ == "__main__":
    raise SystemExit(main())
