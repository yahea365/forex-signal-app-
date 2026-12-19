#!/usr/bin/env python3
"""Audit a multiweek Dukascopy Node bid/ask M1 sample; never modifies source history."""
from __future__ import annotations
import csv, hashlib, json, math, os, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA_DIR=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"dukascopy-probe"
PROBE_DATE=date.fromisoformat(os.getenv("PROBE_DATE","2026-10-01"))
NEXT_DATE=date.fromisoformat(os.getenv("PROBE_TO","2026-12-01"))
if NEXT_DATE <= PROBE_DATE:
    raise ValueError("PROBE_TO must be later than PROBE_DATE.")
SYMBOLS={"eurusd":0.0001,"gbpusd":0.0001,"usdjpy":0.01}
SIDES=("bid","ask")

def percentile(values,p):
    if not values:return None
    values=sorted(values)
    return values[min(len(values)-1,max(0,math.ceil(p*len(values))-1))]

def load(path):
    rows=[];malformed=0
    with path.open(newline="",encoding="utf-8-sig") as handle:
        reader=csv.DictReader(handle)
        required={"timestamp","open","high","low","close"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"{path.name}: missing columns {sorted(required-set(reader.fieldnames or []))}")
        for raw in reader:
            try:
                row={"timestamp":int(raw["timestamp"])}
                for key in ("open","high","low","close"):
                    row[key]=float(raw[key])
                volume=raw.get("volume")
                row["volume"]=float(volume) if volume not in (None,"") else None
                if row["timestamp"]<=0 or not all(math.isfinite(row[k]) and row[k]>0 for k in ("open","high","low","close")):
                    raise ValueError("non-finite or non-positive")
                if row["high"]<max(row["open"],row["close"],row["low"]) or row["low"]>min(row["open"],row["close"],row["high"]):
                    raise ValueError("invalid OHLC envelope")
                rows.append(row)
            except (TypeError,ValueError,KeyError):
                malformed+=1
    rows.sort(key=lambda x:x["timestamp"])
    stamps=[x["timestamp"] for x in rows]
    duplicates=len(stamps)-len(set(stamps))
    unique={x["timestamp"]:x for x in rows}
    ordered=[unique[t] for t in sorted(unique)]
    flats=sum(x["open"]==x["high"]==x["low"]==x["close"] for x in ordered)
    zero_volume=sum(x["volume"]==0 for x in ordered if x["volume"] is not None)
    gaps=sum(b-a!=60000 for a,b in zip(sorted(unique),sorted(unique)[1:]))
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    observed_dates={datetime.fromtimestamp(x["timestamp"]/1000,tz=timezone.utc).date() for x in ordered}
    expected_weekdays=[PROBE_DATE+timedelta(days=i) for i in range((NEXT_DATE-PROBE_DATE).days)
                       if (PROBE_DATE+timedelta(days=i)).weekday()<5]
    weekdays_without_rows=[d.isoformat() for d in expected_weekdays if d not in observed_dates]
    return ordered,{"file":path.name,"sha256":digest,"rows":len(rows),"unique_timestamps":len(unique),
      "malformed_rows":malformed,"duplicate_timestamps":duplicates,
      "flat_rows":flats,"zero_volume_rows":zero_volume,"non_one_minute_intervals":gaps,
      "first_timestamp_ms":ordered[0]["timestamp"] if ordered else None,
      "last_timestamp_ms":ordered[-1]["timestamp"] if ordered else None,
      "observed_utc_dates":len(observed_dates),
      "weekday_dates_without_rows":weekdays_without_rows,
      "status":"PASS_SAMPLE_PARSE" if ordered and malformed==0 and duplicates==0 else "REVIEW_REQUIRED"}

def aggregate_m1(rows, minutes):
    """Build only complete, contiguous UTC buckets; never fill missing minutes."""
    from collections import defaultdict
    interval_ms=minutes*60000
    buckets=defaultdict(list)
    for row in rows:
        start=(row["timestamp"]//interval_ms)*interval_ms
        buckets[start].append(row)
    result=[]
    for start,items in sorted(buckets.items()):
        items.sort(key=lambda x:x["timestamp"])
        if len(items)!=minutes or any(items[i]["timestamp"]-items[i-1]["timestamp"]!=60000 for i in range(1,minutes)):
            continue
        result.append({"timestamp":start,"open":items[0]["open"],
          "high":max(x["high"] for x in items),"low":min(x["low"] for x in items),
          "close":items[-1]["close"]})
    return result

def aggregate_m1_to_m15(rows):
    return aggregate_m1(rows,15)

def write_aggregated_history(symbol,side,rows):
    outputs={}
    for timeframe,minutes in (("M5",5),("M15",15),("H1",60),("H4",240),("D1",1440)):
        aggregated=aggregate_m1(rows,minutes)
        filename=f"{symbol}-{timeframe.lower()}-{side}-{PROBE_DATE.isoformat()}-{NEXT_DATE.isoformat()}.csv"
        target=DATA_DIR/filename
        with target.open("w",newline="",encoding="utf-8") as handle:
            writer=csv.DictWriter(handle,fieldnames=("timestamp","open","high","low","close"))
            writer.writeheader()
            writer.writerows(aggregated)
        outputs[timeframe]={"rows":len(aggregated),"file":filename,
          "first_timestamp_ms":aggregated[0]["timestamp"] if aggregated else None,
          "last_timestamp_ms":aggregated[-1]["timestamp"] if aggregated else None}
    return outputs

def compare_with_repository_m15(symbol,side,sample_rows,pip):
    import sys
    sys.path.insert(0,str(ROOT/"scripts"))
    import workspace_four_family_lab as lab
    symbol_key=symbol.upper()
    if symbol_key not in lab.PAIRS:
        return {"repository_file":None,"sample_m15_bars":len(aggregate_m1_to_m15(sample_rows)),
          "overlapping_m15_bars":0,"fields":{},"status":"NO_REPOSITORY_HISTORY"}
    pair=lab.PAIRS[symbol_key]
    file_name=pair[0] if side=="bid" else pair[1]
    repo_rows=lab.read_csv(lab.HISTORY/file_name)
    sample_bars=aggregate_m1_to_m15(sample_rows)
    repo_by_time={x["ts"]:x for x in repo_rows}
    matches=[]
    for sample in sample_bars:
        current=repo_by_time.get(sample["timestamp"])
        if current:
            matches.append({field:abs(sample[field]-current[field])/pip
              for field in ("open","high","low","close")})
    fields={}
    for field in ("open","high","low","close"):
        values=[x[field] for x in matches]
        fields[field]={"median_abs_diff_pips":__import__("statistics").median(values) if values else None,
          "p95_abs_diff_pips":percentile(values,.95),
          "max_abs_diff_pips":max(values) if values else None,
          "bars_over_0_1_pip":sum(x>.1 for x in values)}
    return {"repository_file":file_name,"sample_m15_bars":len(sample_bars),
      "overlapping_m15_bars":len(matches),"fields":fields,
      "status":"COMPARISON_AVAILABLE" if matches else "NO_OVERLAP"}

def main():
    report={"schema_version":"1.0","research_only":True,"execution_enabled":False,
      "source":"Dukascopy public data accessed through dukascopy-node CLI",
      "package_version":"1.52.0","timeframe":"M1","requested_from":PROBE_DATE.isoformat(),
      "requested_to_exclusive":NEXT_DATE.isoformat(),"timestamps":"Unix milliseconds UTC",
      "symbols":{},"limitations":["This multiweek source-access and aggregation audit is not strategy validation.",
      "A Dukascopy feed is not automatically equivalent to the user's broker execution feed.",
      "Do not merge with existing repository data until provenance, OHLC conventions, and overlapping-price differences are reviewed."]}
    failed=False
    for symbol,pip in SYMBOLS.items():
        sides={};side_rows={};raw_side_rows={};symbol_failed=False
        for side in SIDES:
            path=DATA_DIR/f"{symbol}-m1-{side}-{PROBE_DATE.isoformat()}-{NEXT_DATE.isoformat()}.csv"
            if not path.exists():
                raise FileNotFoundError(f"Expected download missing: {path}")
            rows,audit=load(path);sides[side]=audit;raw_side_rows[side]=rows;side_rows[side]={r["timestamp"]:r for r in rows}
            sides[side]["aggregated_complete_bars"]=write_aggregated_history(symbol,side,rows)
            symbol_failed |= audit["status"]!="PASS_SAMPLE_PARSE"
        common=sorted(set(side_rows["bid"])&set(side_rows["ask"]))
        spreads=[];crossed=0
        for stamp in common:
            bid=side_rows["bid"][stamp];ask=side_rows["ask"][stamp]
            if ask["open"]<bid["open"] or ask["close"]<bid["close"]:crossed+=1
            spreads.append((ask["close"]-bid["close"])/pip)
        cross_source={side:compare_with_repository_m15(symbol,side,raw_side_rows[side],pip) for side in SIDES}
        report["symbols"][symbol]={"bid":sides["bid"],"ask":sides["ask"],"repository_m15_comparison":cross_source,
          "matched_timestamps":len(common),"unmatched_bid":len(side_rows["bid"])-len(common),
          "unmatched_ask":len(side_rows["ask"])-len(common),"crossed_open_or_close":crossed,
          "median_close_spread_pips":__import__("statistics").median(spreads) if spreads else None,
          "p95_close_spread_pips":percentile(spreads,.95),
          "status":"PASS_SAMPLE_PARSE" if common and crossed==0 and not symbol_failed else "REVIEW_REQUIRED"}
        failed |= report["symbols"][symbol]["status"]!="PASS_SAMPLE_PARSE"
    report["overall_status"]="REVIEW_REQUIRED" if failed else "PASS_SAMPLE_PARSE_ONLY"
    out=DATA_DIR/"dukascopy_probe_audit.json"
    out.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({"overall_status":report["overall_status"],"symbols":{
      k:{"matched":v["matched_timestamps"],"median_spread_pips":v["median_close_spread_pips"],
         "p95_spread_pips":v["p95_close_spread_pips"],"status":v["status"]}
      for k,v in report["symbols"].items()},"audit_file":str(out)},indent=2))
    if failed:raise SystemExit(2)

if __name__=="__main__":main()
