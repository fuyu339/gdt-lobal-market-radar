"""Private HistData priority diagnostic ingestion. No formal research/production gate changes.

Read immutable authorized historical ZIPs created by official download form.
Do not disclose private quote rows. Derive NY17 session candidates only from
valid observed prices; exact duplicate records isolated in auditable copy.
Source-specific session calendar/quote-side/current rights remain unresolved.
"""
from __future__ import annotations
import argparse,hashlib,io,json,math,re,zipfile
from datetime import datetime,timezone
from pathlib import Path
import pandas as pd
import numpy as np
UTC=timezone.utc
SYMBOLS={"EURUSD":"G04","USDJPY":"G08","XAUUSD":"G11"}
COLS=["open","high","low","close"]

def sha(b):return hashlib.sha256(b).hexdigest()
def safe_json(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"

def analyze_zip(path:Path,as_of:datetime):
    blob=path.read_bytes();source_hash=sha(blob)
    match=re.fullmatch(r"(EURUSD|USDJPY|XAUUSD)-(\d{4}(?:\d{2})?)-([a-f0-9]+)\.zip",path.name)
    if not match:raise ValueError("unexpected archive identity")
    sym,period,prefix=match.groups()
    if not source_hash.startswith(prefix):raise ValueError("private archive filename hash mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name=f"DAT_ASCII_{sym}_M1_{period}.csv"; member=z.getinfo(name)
        if member.file_size>120*1024*1024:raise ValueError("inflated size cap")
        with z.open(member) as f:
            df=pd.read_csv(f,sep=";",header=None,names=["t",*COLS,"unused_volume"],dtype=str)
        status_file=f"DAT_ASCII_{sym}_M1_{period}.txt"
        status_blob=z.read(status_file) if status_file in z.namelist() else b""
    original=len(df)
    if not df.t.str.startswith(period,na=False).all(): raise ValueError("source timestamp outside archive period")
    original_inversions=int((df.t.iloc[1:].to_numpy()<df.t.iloc[:-1].to_numpy()).sum())
    # Preserve raw ZIP and exact source-row positions. Equality across all
    # original fields is required; conflicting minute records are not merged.
    df["source_row_number"]=range(1,len(df)+1)
    key=["t",*COLS,"unused_volume"]
    exact_redundant=df.duplicated(subset=key,keep="first")
    exact_rows=int(exact_redundant.sum())
    exact_positions=df.loc[exact_redundant,"source_row_number"].astype(int).tolist()
    df=df.loc[~exact_redundant].copy()
    ts=pd.to_datetime(df.t,format="%Y%m%d %H%M%S",errors="coerce").dt.tz_localize("Etc/GMT+5").dt.tz_convert("America/New_York")
    if ts.isna().any():raise ValueError("unparsed timestamp; cannot safely isolate affected session")
    observed_inversions=int((ts.diff()<pd.Timedelta(0)).sum())
    # Sorting a distinct, fully timestamped source record is only order repair,
    # not a modified OHLC value. Explicit audit marker and original hash remain.
    df["ts"]=ts
    df=df.sort_values(["ts","source_row_number"],kind="stable")
    local=df.ts.dt.tz_localize(None)
    daily_labels=local.dt.normalize()+pd.to_timedelta((local.dt.hour>=17).astype(int),unit="D")
    h4_labels=(local-pd.Timedelta(hours=1)).dt.floor("4h")+pd.Timedelta(hours=1)
    df["D1_label"]=daily_labels;df["H4_label"]=h4_labels
    for x in COLS:df[x]=pd.to_numeric(df[x],errors="coerce")
    finite=np.isfinite(df[COLS]).all(axis=1);valid=(finite&(df[COLS]>0).all(axis=1)&(df.low<=df[["open","close"]].min(axis=1))&(df.high>=df[["open","close"]].max(axis=1))&(df.high>=df.low))
    conflict=df.ts.duplicated(keep=False)
    invalid=(~valid)|conflict
    # Preserve audit of invalid minutes, don't use surrounding affected buckets.
    affected_d1=set(df.loc[invalid,"D1_label"])
    affected_h4=set(df.loc[invalid,"H4_label"])
    source_minutes=df.loc[~invalid].copy()
    now=pd.Timestamp(as_of).tz_convert("America/New_York")
    audit={"source_file":path.name,"source_sha256":source_hash,"zip_bytes":len(blob),"csv_bytes":member.file_size,
           "source_status_file_sha256":sha(status_blob) if status_blob else None,
           "provider_gap_report_entries":status_blob.count(b"Gap of "),
           "raw_minute_rows":original,"exact_redundant_minute_rows":exact_rows,
           "exact_redundant_source_line_numbers":exact_positions,
           "remaining_timestamp_conflict_rows":int(conflict.sum()),"remaining_invalid_ohlc_rows":int((~valid).sum()),
           "original_order_inversions":original_inversions,"order_inversions_after_exact_dedup":observed_inversions,
           "valid_minute_rows":len(source_minutes),"first_timestamp":df.ts.iloc[0].isoformat(),"last_timestamp":df.ts.iloc[-1].isoformat()}
    periods={};period_audits={}
    for timeframe,label,affected in (("D1","D1_label",affected_d1),("H4","H4_label",affected_h4)):
        # Vectorized source aggregation; exact same observed rows and field
        # semantics as per-group calculation, without per-minute Python loops.
        work=source_minutes[[label,"ts",*COLS]].copy()
        work["_gap_minutes"]=work.groupby(label,sort=False).ts.diff().dt.total_seconds()/60
        work["_gap_gt_one"]=work["_gap_minutes"]>1
        buckets=work.groupby(label,sort=True).agg(
            o=("open","first"),h=("high","max"),l=("low","min"),c=("close","last"),
            first=("ts","first"),last=("ts","last"),minute_count=("ts","size"),
            gap_count=("_gap_gt_one","sum"),max_gap=("_gap_minutes","max"))
        keys=list(buckets.index)
        rows=[];excluded={"affected_invalid_bucket":0,"unclosed":0,"archive_edge_partial":0,"weekend_session":0,"ambiguous_boundary":0}
        for i,(k,group) in enumerate(buckets.iterrows()):
            # Edges might be incomplete across archive files. Never silently
            # assume they contain the missing adjacent file.
            if i==0 or i==len(keys)-1:
                excluded["archive_edge_partial"]+=1;continue
            if k in affected:
                excluded["affected_invalid_bucket"]+=1;continue
            try:
                if timeframe=="D1":
                    end=(k+pd.Timedelta(hours=17)).tz_localize("America/New_York")
                    start=(k-pd.Timedelta(days=1)+pd.Timedelta(hours=17)).tz_localize("America/New_York")
                    trade_day=k.date()
                else:
                    start=k.tz_localize("America/New_York");end=(k+pd.Timedelta(hours=4)).tz_localize("America/New_York")
                    trade_day=(k.normalize()+pd.Timedelta(days=int(k.hour>=17))).date()
            except (ValueError,TypeError):excluded["ambiguous_boundary"]+=1;continue
            if trade_day.weekday()>=5:
                excluded["weekend_session"]+=1;continue
            if end>now:
                excluded["unclosed"]+=1;continue
            # Real source observed minute count and missing minute gaps, not a
            # fake expected venue calendar. Missing market-period information
            # remains explicitly UNVERIFIED even where source appears complete.
            elapsed=int((end-start).total_seconds()//60)
            count=int(group["minute_count"]);first=group["first"];last=group["last"]
            if first<start or last+pd.Timedelta(minutes=1)>end:raise ValueError("bucket boundary mismatch")
            row={"instrument_id":SYMBOLS[sym],"symbol":sym,"source_id":"histdata_ny17_bid_m1_diagnostic",
                 "timeframe":timeframe,"bar_start":start.isoformat(),"bar_end":end.isoformat(),"trade_date":trade_day.isoformat(),
                 "timezone":"America/New_York","open":float(group["o"]),"high":float(group["h"]),"low":float(group["l"]),"close":float(group["c"]),
                 "volume":None,"turnover":None,"price_unit":"USD/troy_oz" if sym=="XAUUSD" else "JPY/USD" if sym=="USDJPY" else "USD/EUR",
                 "bid_ask_type":"BID","adjustment_type":"NONE","contract_id":"SPOT" if sym=="XAUUSD" else None,
                 "is_closed":1,"retrieved_at":as_of.isoformat(),"revision":1 if exact_rows or observed_inversions else 0,
                 "minute_count":count,"wall_clock_minutes":elapsed,"observed_minute_fraction_diagnostic":count/elapsed if elapsed else None,
                 "first_observed_minute":first.isoformat(),"last_observed_minute":last.isoformat(),
                 "gap_count_gt_1min":int(group["gap_count"]),"max_gap_minutes":float(group["max_gap"]) if pd.notna(group["max_gap"]) else 0,
                 "calendar_complete":"UNVERIFIED","source_sha256":source_hash,"diagnostic_only":True}
            rows.append(row)
        periods[timeframe]=rows
        period_audits[timeframe]={"candidate_buckets":len(keys),"structurally_valid_candidates":len(rows),"excluded":excluded}
    # Complete calendar periods are not established even from valid candidate
    # D1s; aggregate only interior groups for non-formal historical diagnosis.
    for tf in ("W1","MN"):
        drows=periods["D1"]
        groups={}
        for r in drows:
            t=pd.Timestamp(r["trade_date"])
            key=(t-pd.Timedelta(days=t.weekday())).date().isoformat() if tf=="W1" else t.replace(day=1).date().isoformat()
            groups.setdefault(key,[]).append(r)
        out=[]
        ordered=sorted(groups)
        for i,k in enumerate(ordered):
            if i==0 or i==len(ordered)-1:continue
            rs=groups[k];t=pd.Timestamp(k)
            expected_end=t+pd.Timedelta(days=7) if tf=="W1" else (t.replace(day=28)+pd.Timedelta(days=4)).replace(day=1)
            # Explicit calendar completeness unknown; source observed data only.
            out.append(dict(rs[0],timeframe=tf,bar_start=rs[0]["bar_start"],bar_end=rs[-1]["bar_end"],trade_date=k,
                open=rs[0]["open"],high=max(x["high"] for x in rs),low=min(x["low"] for x in rs),close=rs[-1]["close"],
                minute_count=sum(x["minute_count"] for x in rs),wall_clock_minutes=sum(x["wall_clock_minutes"] for x in rs),
                observed_minute_fraction_diagnostic=sum(x["minute_count"] for x in rs)/sum(x["wall_clock_minutes"] for x in rs),
                first_observed_minute=rs[0]["first_observed_minute"],last_observed_minute=rs[-1]["last_observed_minute"],
                gap_count_gt_1min=sum(x["gap_count_gt_1min"] for x in rs),max_gap_minutes=max(x["max_gap_minutes"] for x in rs),
                observed_daily_candidates=len(rs),period_expected_end=expected_end.date().isoformat()))
        periods[tf]=out;period_audits[tf]={"candidate_periods":len(ordered),"structurally_valid_candidates":len(out),"archive_outer_groups_excluded":min(2,len(ordered)),"calendar_complete":"UNVERIFIED"}
    return sym,period,audit,periods,period_audits

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--raw",default="data/raw/histdata");p.add_argument("--out",default="data/candidate");p.add_argument("--manifest",default="data/manifests/priority_fx_probe.json");p.add_argument("--match",default="*.zip");p.add_argument("--append",action="store_true")
    args=p.parse_args();now=datetime.now(UTC);out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    dest=Path(args.manifest);evidence=[]
    if args.append and dest.exists():
        prior=json.loads(dest.read_text());evidence=prior.get("evidence_rows",prior.get("evidence",[]))
    for path in sorted(Path(args.raw).glob(args.match)):
        if not path.name.startswith(tuple(SYMBOLS)):continue
        try:
            sym,period,audit,periods,period_audits=analyze_zip(path,now)
            for tf,rows in periods.items():
                obj={"symbol":sym,"instrument_id":SYMBOLS[sym],"timeframe":tf,"source_id":"histdata_ny17_bid_m1_diagnostic","source_sha256":audit["source_sha256"],"archive_period":period,"diagnostic_only":True,"formal_eligible":False,"private_usage_only":True,
                     "qualification":"Private historical computation on source observed M1; calendar, current-report use, point-in-time spread and spot identity independent verification incomplete",
                     "bars":rows}
                dest=out/f"priority-fx-{sym}-{period}-{tf}-{audit['source_sha256'][:12]}.json"
                text=safe_json(obj);dest.write_text(text);dest.chmod(0o600)
                summary={"instrument_id":SYMBOLS[sym],"symbol":sym,"timeframe":tf,"archive_period":period,"source_id":"histdata_ny17_bid_m1_diagnostic",
                         "interface_status":"OFFICIAL_FORM_DOWNLOAD_VERIFIED","data_obtained":True,
                         "candidate_count":len(rows),"archived_count":len(rows),"structurally_valid_count":len(rows),"formal_approved_count":0,
                         "history_start":rows[0]["bar_start"] if rows else None,"history_end":rows[-1]["bar_end"] if rows else None,
                         "source_url":f"https://www.histdata.com/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/{sym.lower()}/{period[:4]}"+(f"/{period[4:]}" if len(period)>4 else ""),
                         "source_sha256":audit["source_sha256"],"local_private_path":str(dest),"local_candidate_sha256":sha(text.encode()),
                         "license_private_historical":"SUPPORTED_OFFICIAL_DOWNLOAD_AND_BACKTEST_IMPORT","license_private_local_current":"UNKNOWN","license_public_derived":"UNKNOWN",
                         "data_quality_grade":"C" if rows else "E","formal_eligible":False,"calendar_complete":"UNVERIFIED",
                         "validation_blockers":["provider-specific venue calendar/minute missing sessions unknown","bid-only and spread/cost/actual spot identity not independently verified","history limited to archive period(s), no five-year formal coverage","current automated report/public derivative permission not established"],
                         "aggregation_audit":period_audits[tf]}
                evidence.append(summary)
            print(sym,period,audit["raw_minute_rows"],"duplicates removed",audit["exact_redundant_minute_rows"],"conflict",audit["remaining_timestamp_conflict_rows"],"invalid",audit["remaining_invalid_ohlc_rows"],{k:len(v) for k,v in periods.items()},flush=True)
            # Metadata only, no source prices in manifest.
            evidence.append({"instrument_id":SYMBOLS[sym],"symbol":sym,"timeframe":"M1","archive_period":period,"source_id":"histdata_ny17_bid_m1_diagnostic","interface_status":"OFFICIAL_FORM_DOWNLOAD_VERIFIED","data_obtained":True,
                             "candidate_count":audit["raw_minute_rows"],"archived_count":audit["raw_minute_rows"],"structurally_valid_count":audit["valid_minute_rows"],"formal_approved_count":0,
                             "source_sha256":audit["source_sha256"],"local_private_path":str(path),"history_start":audit["first_timestamp"],"history_end":audit["last_timestamp"],
                             "license_private_historical":"SUPPORTED_OFFICIAL_DOWNLOAD_AND_BACKTEST_IMPORT","license_private_local_current":"UNKNOWN","license_public_derived":"UNKNOWN","formal_eligible":False,"audit":audit})
        except Exception as ex:
            print(path.name,"BLOCKED",str(ex),flush=True)
            parsed=re.fullmatch(r"(EURUSD|USDJPY|XAUUSD)-(\d{4}(?:\d{2})?)-[a-f0-9]+\.zip",path.name)
            if parsed:
                sym,period=parsed.groups();body=path.read_bytes()
                for tf in ("MN","W1","D1","H4"):
                    evidence.append({"instrument_id":SYMBOLS[sym],"symbol":sym,"timeframe":tf,"archive_period":period,
                        "source_file":path.name,"source_id":"histdata_ny17_bid_m1_diagnostic","interface_status":"OFFICIAL_FORM_EMPTY_RESPONSE" if not body else "BLOCKED_DECODE",
                        "data_obtained":False,"candidate_count":0,"archived_count":0,"structurally_valid_count":0,"formal_approved_count":0,
                        "history_start":None,"history_end":None,"source_sha256":sha(body),"response_bytes":len(body),
                        "license_private_historical":"SUPPORTED_OFFICIAL_DOWNLOAD_AND_BACKTEST_IMPORT","license_private_local_current":"UNKNOWN","license_public_derived":"UNKNOWN",
                        "formal_eligible":False,"validation_blockers":["empty response or invalid ZIP, no current data obtained"],"error":str(ex)[:200]})
            else:evidence.append({"source_file":path.name,"interface_status":"BLOCKED_DECODE","formal_eligible":False,"error":str(ex)[:500]})
    manifest={"created_at":now.isoformat(),"status":"PRIVATE_DIAGNOSTIC_ONLY","formal_approved_count":0,
              "note":"Per-source per-period metadata; no price rows, no formal signal/backtest authorization. Retain private files securely, do not commit.",
              "evidence_rows":evidence}
    dest=Path(args.manifest);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(safe_json(manifest))
    print(dest, len(evidence),flush=True)
if __name__=="__main__":main()
