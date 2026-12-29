"""FXCM official legacy D1 CSV archive candidate collector (private analysis only).

The provider documents years 2012–2018 only. Timestamp is UTC, but the
legacy bar-start/end semantics and historical trading calendar are not proven.
Preserve raw candidate bars; never present a formal backtest from this module.
"""
from __future__ import annotations
import argparse,csv,gzip,io,json
from datetime import datetime,timezone
from pathlib import Path
from contextlib import closing
from src.collectors.collect import load_config,fetch
from src.validators.bars import inspect_bars
from src.storage.market_db import connect,digest,store_snapshot

SYMBOLS={"EURUSD","GBPUSD","USDJPY","EURGBP"}
MAX_INFLATED=2*1024*1024

def decode(blob,inst,year,retrieved_at):
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as f:
        raw=f.read(MAX_INFLATED+1)
    if len(raw)>MAX_INFLATED: raise ValueError("decompressed file exceeds safety cap")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    expected={"DateTime"}|{f"{s}{x}" for s in ("Bid","Ask") for x in ("Open","High","Low","Close")}
    if set(reader.fieldnames or [])!=expected: raise ValueError("unexpected FXCM columns")
    sides={"Bid":[],"Ask":[]}
    for record in reader:
        stamp=datetime.strptime(record["DateTime"],"%m/%d/%Y %H:%M:%S.%f").replace(tzinfo=timezone.utc)
        if stamp.year!=year: raise ValueError("timestamp outside requested year")
        for side in sides:
            row={"instrument_id":inst["instrument_id"],"source_id":f"fxcm_{side.lower()}_d1","timeframe":"D1",
                 "bar_start":stamp.isoformat(),"bar_end":None,"timezone":"UTC","trade_date":stamp.date().isoformat(),
                 **{x.lower():float(record[side+x]) for x in ("Open","High","Low","Close")},
                 "volume":None,"turnover":None,"bid_ask_type":side.upper(),
                 "tick_size":inst.get("tick_size"),"adjustment_type":"NONE","adjustment_factor":None,
                 "is_closed":0,"retrieved_at":retrieved_at,"revision":0}
            sides[side].append(row)
    return sides

def run(args):
    ic,sc=load_config();instruments=ic["instruments"]
    wanted=set(args.instruments.split(","));years=[int(x) for x in args.years.split(",")]
    if not wanted<=SYMBOLS or not all(2012<=x<=2018 for x in years):
        raise ValueError("outside documented FXCM legacy source symbols/years")
    groups=[];logs=[];now=datetime.now(timezone.utc)
    for inst in instruments:
        if inst["symbol"] not in wanted: continue
        sides={"Bid":[],"Ask":[]}
        for year in years:
            url=f"https://candledata.fxcorporate.com/D1/{inst['symbol']}/{year}.csv.gz"
            blob,log=fetch(url,inst["instrument_id"],"fxcm_legacy_d1")
            if blob:
                try:
                    decoded=decode(blob,inst,year,log["retrieved_at"])
                    for side in sides:sides[side].extend(decoded[side])
                    log.update(status="DECODED_CANDIDATE",quote_day_rows=len(decoded["Bid"]),
                               first_timestamp=decoded["Bid"][0]["bar_start"] if decoded["Bid"] else None,
                               last_timestamp=decoded["Bid"][-1]["bar_start"] if decoded["Bid"] else None)
                except Exception as exc: log.update(status="DECODE_FAILED",error=str(exc)[:200])
            logs.append(log)
            print(inst["symbol"],year,log["status"],log.get("quote_day_rows",0),flush=True)
        for side,rows in sides.items():
            rows.sort(key=lambda r:r["trade_date"])
            good,bad,q=inspect_bars(rows,now)
            q.update(status="BLOCKED",grade="C" if rows else "E",research_eligible=False,
                     candidate_first_reported_date=rows[0]["trade_date"] if rows else None,
                     candidate_last_reported_date=rows[-1]["trade_date"] if rows else None,
                     timestamp_note="Exact provider DateTime stored in bar_start for traceability; start/end semantics unverified",
                     reasons=["legacy D1 archive 2012-2018 only; current five-year coverage insufficient",
                              "bar boundary and historical session calendar not verified",
                              "personal-use only, EULA currently links to a form; no public redistribution",
                              "bid/ask indicative Active Trader spreads, not actual execution costs"])
            groups.append({"instrument_id":inst["instrument_id"],"source_id":f"fxcm_{side.lower()}_d1",
                           "valid":good,"rejected":bad,"quality":q})
    with closing(connect(args.db)) as db:
        snap=store_snapshot(db,instruments,groups,logs,now.isoformat(),digest([ic,sc,"FXCM_LEGACY_CANDIDATE"]))
    manifest={"schema_version":1,"snapshot_id":snap,"status":"BLOCKED","research_eligible":False,
              "candidate_local_rows":sum(len(g["rejected"])+len(g["valid"]) for g in groups),
              "structurally_valid_local_rows":sum(len(g["valid"]) for g in groups),
              "formal_approved_rows":0,"source_log":logs,"created_at":now.isoformat(),
              "quote_day_rows":sum(x.get("quote_day_rows",0) for x in logs),
              "note":"Bid + ask archived separately as candidate sides. Count != number of distinct sessions. No publication license.",
              "instruments":[{"instrument_id":g["instrument_id"],"source_id":g["source_id"],**g["quality"]} for g in groups]}
    p=Path(args.manifest);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print("snapshot",snap,"quote day rows",manifest["quote_day_rows"],"formal researched rows",manifest["formal_approved_rows"])

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--db",default="data/market.sqlite")
    p.add_argument("--manifest",default="data/manifests/fxcm-legacy.json")
    p.add_argument("--instruments",default="EURUSD,GBPUSD,USDJPY,EURGBP")
    p.add_argument("--years",default="2016,2017,2018")
    run(p.parse_args())

if __name__=="__main__": main()
