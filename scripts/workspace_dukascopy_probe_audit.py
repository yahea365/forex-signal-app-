#!/usr/bin/env python3
"""Audit a one-day Dukascopy Node bid/ask M1 sample; never modifies source history."""
from __future__ import annotations
import csv, hashlib, json, math, os, sys
from datetime import date, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA_DIR=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"dukascopy-probe"
PROBE_DATE=date.fromisoformat(os.getenv("PROBE_DATE","2026-11-03"))
NEXT_DATE=PROBE_DATE+timedelta(days=1)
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
    return ordered,{"file":path.name,"sha256":digest,"rows":len(rows),"unique_timestamps":len(unique),
      "malformed_rows":malformed,"duplicate_timestamps":duplicates,
      "flat_rows":flats,"zero_volume_rows":zero_volume,"non_one_minute_intervals":gaps,
      "first_timestamp_ms":ordered[0]["timestamp"] if ordered else None,
      "last_timestamp_ms":ordered[-1]["timestamp"] if ordered else None,
      "status":"PASS_SAMPLE_PARSE" if ordered and malformed==0 and duplicates==0 else "REVIEW_REQUIRED"}

def main():
    report={"schema_version":"1.0","research_only":True,"execution_enabled":False,
      "source":"Dukascopy public data accessed through dukascopy-node CLI",
      "package_version":"1.52.0","timeframe":"M1","requested_from":PROBE_DATE.isoformat(),
      "requested_to_exclusive":NEXT_DATE.isoformat(),"timestamps":"Unix milliseconds UTC",
      "symbols":{},"limitations":["One day is a parser/source-access probe, not strategy validation.",
      "A Dukascopy feed is not automatically equivalent to the user's broker execution feed.",
      "Do not merge with existing repository data until provenance, OHLC conventions, and overlapping-price differences are reviewed."]}
    failed=False
    for symbol,pip in SYMBOLS.items():
        sides={};side_rows={};symbol_failed=False
        for side in SIDES:
            path=DATA_DIR/f"{symbol}-m1-{side}-{PROBE_DATE.isoformat()}-{NEXT_DATE.isoformat()}.csv"
            if not path.exists():
                raise FileNotFoundError(f"Expected download missing: {path}")
            rows,audit=load(path);sides[side]=audit;side_rows[side]={r["timestamp"]:r for r in rows}
            symbol_failed |= audit["status"]!="PASS_SAMPLE_PARSE"
        common=sorted(set(side_rows["bid"])&set(side_rows["ask"]))
        spreads=[];crossed=0
        for stamp in common:
            bid=side_rows["bid"][stamp];ask=side_rows["ask"][stamp]
            if ask["open"]<bid["open"] or ask["close"]<bid["close"]:crossed+=1
            spreads.append((ask["close"]-bid["close"])/pip)
        report["symbols"][symbol]={"bid":sides["bid"],"ask":sides["ask"],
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
