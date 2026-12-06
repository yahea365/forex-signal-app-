"""Offline OHLC candle-time and snapshot contract audit, steps 156-165.

All timestamps are treated as Unix epoch milliseconds (UTC) only after the
numeric magnitude and cadence checks pass. CSVs do not declare provider timezone,
bar-label convention, or session calendar; those remain NOT_VERIFIED.
No live feed, signals, or orders are involved.
"""
from __future__ import annotations
import csv, hashlib, json, math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Iterable

TF_MS = {"M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}
REQ = ("timestamp", "open", "high", "low", "close")


def load_bars(path: str | Path) -> tuple[list[dict[str, Any]], str]:
    p = Path(path); raw = p.read_bytes(); out=[]
    with p.open(newline="", encoding="utf-8-sig") as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or not set(REQ).issubset(reader.fieldnames):
            raise ValueError("OHLC_REQUIRED_COLUMNS_MISSING")
        for row in reader:
            try:
                ts=int(row["timestamp"]); vals={k:float(row[k]) for k in REQ[1:]}
            except (TypeError, ValueError, KeyError, OverflowError):
                continue
            if ts < 100_000_000_000 or not all(math.isfinite(x) for x in vals.values()): continue
            if vals['high'] < max(vals['open'], vals['close'], vals['low']) or vals['low'] > min(vals['open'], vals['close'], vals['high']): continue
            out.append({"timestamp":ts, **vals})
    return out, hashlib.sha256(raw).hexdigest()



def load_bars_prefix(path: str | Path, fraction: float = 0.80) -> tuple[list[dict[str, Any]], str, int, int]:
    """Read/analyze only the first fraction of CSV data rows.

    First pass counts physical records without parsing their values; second pass
    parses and hashes only header + selected prefix records. The excluded tail
    is never supplied to any analytical function.
    """
    if not 0 < fraction < 1: raise ValueError("PREFIX_FRACTION_MUST_BE_BETWEEN_ZERO_AND_ONE")
    p=Path(path)
    with p.open('rb') as f: total_records=max(0,sum(1 for _ in f)-1)
    selected=int(total_records*fraction)
    with p.open('rb') as f:
        prefix=[f.readline()]
        prefix.extend(f.readline() for _ in range(selected))
    raw=b''.join(prefix)
    import io
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not reader.fieldnames or not set(REQ).issubset(reader.fieldnames): raise ValueError("OHLC_REQUIRED_COLUMNS_MISSING")
    out=[]
    for row in reader:
        try: ts=int(row['timestamp']); vals={k:float(row[k]) for k in REQ[1:]}
        except (TypeError,ValueError,KeyError,OverflowError): continue
        if ts<100_000_000_000 or not all(math.isfinite(x) for x in vals.values()): continue
        if vals['high']<max(vals['open'],vals['close'],vals['low']) or vals['low']>min(vals['open'],vals['close'],vals['high']): continue
        out.append({'timestamp':ts,**vals})
    return out,hashlib.sha256(raw).hexdigest(),total_records,selected

def infer_cadence(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ts=[int(r['timestamp']) for r in rows]
    diffs=[b-a for a,b in zip(ts,ts[1:]) if b>a]
    if not diffs: return {"status":"NOT_VERIFIED", "median_interval_ms":None, "interval_counts":{}, "strictly_increasing":False}
    counts=Counter(diffs); med=int(median(diffs)); mode, mode_n=counts.most_common(1)[0]
    return {"status":"PASS" if ts==sorted(set(ts)) else "WAIT", "median_interval_ms":med,
            "mode_interval_ms":mode, "mode_fraction":mode_n/len(diffs),
            "interval_counts":{str(k):v for k,v in sorted(counts.items())},
            "strictly_increasing":ts==sorted(set(ts))}


def audit_time_semantics(rows: list[dict[str, Any]], timeframe: str) -> dict[str, Any]:
    if timeframe not in TF_MS: raise ValueError("UNKNOWN_TIMEFRAME")
    c=infer_cadence(rows); expected=TF_MS[timeframe]
    ts=[int(r['timestamp']) for r in rows]
    exact=[x for x in ts if x % expected == 0]
    # UTC epoch alignment supports a bar-open convention hypothesis, not proof.
    return {"timeframe":timeframe, "expected_interval_ms":expected,
            "observed_median_interval_ms":c['median_interval_ms'],
            "interval_mode_ms":c.get('mode_interval_ms'),
            "interval_mode_fraction":c.get('mode_fraction'),
            "epoch_boundary_aligned_fraction":len(exact)/len(ts) if ts else 0.0,
            "timestamp_unit":"UNIX_EPOCH_MILLISECONDS_CANDIDATE" if ts and min(ts)>=100_000_000_000 else "NOT_VERIFIED",
            "timezone":"UTC_FOR_NUMERIC_CONVERSION_ONLY",
            "bar_label_convention":"NOT_VERIFIED_PROVIDER_METADATA_ABSENT",
            "open_time_hypothesis":"CONSISTENT" if ts and len(exact)==len(ts) else "NOT_VERIFIED",
            "cadence_status":c['status'], "strictly_increasing":c['strictly_increasing']}


def audit_gaps(rows: list[dict[str, Any]], timeframe: str) -> dict[str, Any]:
    if timeframe not in TF_MS: raise ValueError("UNKNOWN_TIMEFRAME")
    ts=[int(r['timestamp']) for r in rows]; exp=TF_MS[timeframe]
    gaps=[]
    for a,b in zip(ts,ts[1:]):
        d=b-a
        if d>exp:
            start=datetime.fromtimestamp(a/1000,timezone.utc).isoformat()
            end=datetime.fromtimestamp(b/1000,timezone.utc).isoformat()
            # A weekend overlap is only a calendar hint; it does not prove that
            # the gap is expected or that a provider session is correct.
            day=datetime.fromtimestamp(a/1000,timezone.utc).date()
            end_day=datetime.fromtimestamp(b/1000,timezone.utc).date()
            weekend=False
            cursor=day
            while cursor<=end_day:
                if cursor.weekday()>=5: weekend=True; break
                cursor=cursor.fromordinal(cursor.toordinal()+1)
            gaps.append({"from_ms":a,"to_ms":b,"missing_expected_bars":max(0,d//exp-1),
                         "duration_ms":d,"from_utc":start,"to_utc":end,
                         "weekend_overlap_candidate":weekend,"classification":"WEEKEND_OVERLAP_CANDIDATE" if weekend else "UNCLASSIFIED_GAP"})
    return {"timeframe":timeframe,"expected_interval_ms":exp,"gap_count":len(gaps),
            "weekend_overlap_candidate_count":sum(x['weekend_overlap_candidate'] for x in gaps),
            "unclassified_gap_count":sum(not x['weekend_overlap_candidate'] for x in gaps),
            "total_missing_expected_bars_estimate":sum(x['missing_expected_bars'] for x in gaps),
            "largest_gap_ms":max((x['duration_ms'] for x in gaps),default=0),
            "gaps_preview":gaps[:100],"session_calendar":"NOT_VERIFIED_NO_PROVIDER_CALENDAR",
            "timezone_label":"UTC_CONVERSION_ONLY_NOT_PROVIDER_TIMEZONE"}


def aggregate_ohlc(rows: list[dict[str, Any]], target_tf: str) -> list[dict[str, Any]]:
    """Aggregate only complete, contiguous M15 buckets using real rows."""
    if target_tf not in ("H1","H4"): raise ValueError("TARGET_MUST_BE_H1_OR_H4")
    width=TF_MS[target_tf]; grouped={}
    for r in rows:
        ts=int(r['timestamp']); bucket=ts//width*width
        grouped.setdefault(bucket,[]).append(r)
    out=[]; need=width//TF_MS['M15']
    for bucket, group in sorted(grouped.items()):
        group=sorted(group,key=lambda x:x['timestamp'])
        if len(group)!=need: continue
        expected=[bucket+i*TF_MS['M15'] for i in range(need)]
        if [int(x['timestamp']) for x in group]!=expected: continue
        out.append({"timestamp":bucket,"open":group[0]['open'],"high":max(x['high'] for x in group),
                    "low":min(x['low'] for x in group),"close":group[-1]['close']})
    return out


def compare_aggregated(lower_m15: list[dict[str, Any]], higher: list[dict[str, Any]], target_tf: str,
                       tolerance: float=1e-10) -> dict[str, Any]:
    agg=aggregate_ohlc(lower_m15,target_tf); idx={int(x['timestamp']):x for x in higher}
    agg_idx={int(x['timestamp']):x for x in agg}
    common=sorted(set(agg_idx)&set(idx)); diffs=[]; bucket_diffs=0; exact_buckets=0
    for ts in common:
        a=agg_idx[ts]; b=idx[ts]
        local=[abs(float(a[k])-float(b[k])) for k in ('open','high','low','close')]
        diffs.extend(local)
        if max(local)>tolerance: bucket_diffs+=1
        else: exact_buckets+=1
    return {"target_timeframe":target_tf,"aggregated_complete_buckets":len(agg),"higher_rows":len(higher),
            "matched_buckets":len(common),"unmatched_aggregated":len(agg)-len(common),
            "unmatched_higher":len(set(idx)-set(x['timestamp'] for x in agg)),
            "max_abs_ohlc_difference":max(diffs,default=None),"median_abs_ohlc_difference":median(diffs) if diffs else None,
            "fields_compared":len(diffs),"exact_matching_buckets":exact_buckets,"mismatching_buckets":bucket_diffs,
            "exact_within_tolerance":bool(diffs) and max(diffs)<=tolerance,
            "tolerance":tolerance,"status":"PASS" if diffs and max(diffs)<=tolerance else "NOT_VERIFIED_OR_MISMATCH",
            "source_authentication":False,"interpretation":"A mismatch cannot identify whether provider, bar construction, session, or timestamp conventions caused it."}


def snapshot_contract(snapshot: Any, *, required_fields: tuple[str,...]=( "symbol","timestamp_ms","timeframe","price","data_status")) -> dict[str, Any]:
    if not isinstance(snapshot,dict): return {"status":"WAIT","reason":"SNAPSHOT_NOT_OBJECT","missing_fields":list(required_fields)}
    missing=[k for k in required_fields if k not in snapshot or snapshot[k] is None]
    if missing: return {"status":"WAIT","reason":"SNAPSHOT_FIELDS_MISSING","missing_fields":missing}
    if snapshot.get('data_status')!="FRESH_AUTHENTICATED": return {"status":"WAIT","reason":"DATA_NOT_FRESH_AND_AUTHENTICATED","missing_fields":[]}
    if snapshot.get('execution_enabled') is True or snapshot.get('orders_sent',0)!=0:
        return {"status":"WAIT","reason":"EXECUTION_INVARIANT_VIOLATION","missing_fields":[]}
    return {"status":"CONTRACT_VALID_FOR_READ_ONLY_REVIEW","missing_fields":[],"signal_authorized":False,"execution_enabled":False,"orders_sent":0}


def freshness_gate(*, timestamp_ms: Any, now_ms: Any, max_age_ms: int, authenticated: bool, complete: bool) -> dict[str, Any]:
    blockers=[]
    if any(isinstance(x,bool) or not isinstance(x,int) or x<0 for x in (timestamp_ms,now_ms,max_age_ms)):
        blockers.append('INVALID_CLOCK_OR_TIMESTAMP')
    else:
        age=now_ms-timestamp_ms
        if age<0: blockers.append('FUTURE_TIMESTAMP')
        elif age>max_age_ms: blockers.append('STALE_DATA')
    if not authenticated: blockers.append('SOURCE_NOT_AUTHENTICATED')
    if not complete: blockers.append('INCOMPLETE_DATA')
    return {"status":"READY_FOR_READ_ONLY_REVIEW" if not blockers else "WAIT","blockers":blockers,
            "signal_authorized":False,"execution_enabled":False,"orders_sent":0}


def audit_dataset(path: Path, timeframe: str) -> dict[str, Any]:
    rows,digest=load_bars(path)
    return {"file":path.name,"sha256":digest,"accepted_rows":len(rows),
            "time_semantics":audit_time_semantics(rows,timeframe),"gaps":audit_gaps(rows,timeframe)}


def build_batch_report(history_dir: Path) -> dict[str, Any]:
    # Use the overlapping Sep-Dec 2026 M15/H1/H4 files. For every file, audit
    # only the first 80% (60% Train + 20% Validation); final 20% is not passed
    # to cadence, gap, aggregation, or comparison functions.
    files={
      'EURUSD_M15':'eurusd-m15-bid-2026-09-01-2026-12-04T20-08.csv',
      'GBPUSD_M15':'gbpusd-m15-bid-2026-09-01-2026-12-04T20-08.csv',
      'EURUSD_H1':'eurusd-h1-bid-2026-09-01-2026-12-04T07-18.csv',
      'GBPUSD_H1':'gbpusd-h1-bid-2026-09-01-2026-12-04T07-18.csv',
      'EURUSD_H4':'eurusd-h4-bid-2026-09-01-2026-12-03T21-07.csv',
      'GBPUSD_H4':'gbpusd-h4-bid-2026-09-01-2026-12-03T21-07.csv',
    }
    datasets={}; loaded={}
    for key,name in files.items():
        tf=key.split('_')[1]; p=history_dir/name
        if not p.exists(): datasets[key]={"status":"NOT_VERIFIED_FILE_MISSING","file":name}; continue
        rows,digest,total_records,selected_records=load_bars_prefix(p,0.80)
        loaded[key]=rows
        datasets[key]={"file":name,"audited_prefix_sha256":digest,"accepted_rows_in_audited_prefix":len(rows),
                       "excluded_final_20_percent_rows_not_evaluated":total_records-selected_records,
                       "audited_partition":"FIRST_80_PERCENT_ONLY_TRAIN_PLUS_VALIDATION",
                       "time_semantics":audit_time_semantics(rows,tf),"gaps":audit_gaps(rows,tf)}
    comparisons={}
    for sym in ('EURUSD','GBPUSD'):
        m=loaded.get(sym+'_M15',[])
        for tf in ('H1','H4'):
            h=loaded.get(sym+'_'+tf,[])
            comparisons[f'{sym}_M15_TO_{tf}']=compare_aggregated(m,h,tf) if m and h else {"status":"NOT_VERIFIED_MISSING_INPUT"}
    return {"schema":"candle-time-audit-156-165-v1","status":"OFFLINE_AUDIT_ONLY",
            "datasets":datasets,"aggregation_comparisons":comparisons,
            "partition_policy":"ONLY_FIRST_80_PERCENT_OF_EACH_FILE; FINAL_20_PERCENT_NOT_EVALUATED",
            "snapshot_contract_tests":"IMPLEMENTED_UNIT_TESTS_ONLY",
            "provider_timezone":"NOT_VERIFIED","session_calendar":"NOT_VERIFIED",
            "live_feed":"NOT_VERIFIED","locked_test_accessed":False,"holdout_evaluated":False,
            "strategy_status":"RESEARCH_HOLD","execution_enabled":False,"orders_sent":0}


def write_report(report: dict[str, Any], json_path: Path) -> None:
    json_path.write_text(json.dumps(report,indent=2,sort_keys=True),encoding='utf-8')
