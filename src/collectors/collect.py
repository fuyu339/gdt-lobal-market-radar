"""Public-source probe + local candidate collection. Fail closed for formal research.

Run: python -m src.collectors.collect --start 2015-01-01 --until YYYY-MM-DD
"""
from __future__ import annotations
import argparse, concurrent.futures, hashlib, json, urllib.parse, urllib.request
import urllib.error
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src.storage.market_db import connect, canonical, digest, store_snapshot
from src.validators.bars import inspect_bars, weekdays

ROOT=Path(__file__).resolve().parents[2]
MAX_RESPONSE=4*1024*1024


def load_config():
    instruments=json.loads((ROOT/"config/instruments.json").read_text())
    sources=json.loads((ROOT/"config/data_sources.json").read_text())
    return instruments,sources


def fetch(url, instrument_id, source_id, timeout=12):
    t=datetime.now(timezone.utc)
    log={"instrument_id":instrument_id,"source_id":source_id,"url":url,
         "retrieved_at":t.isoformat(),"status":"ERROR"}
    if urllib.parse.urlsplit(url).hostname == "datafeed.dukascopy.com" or source_id == "dukascopy_bid_d1":
        log.update(status="BLOCKED_PERMISSION",network_request=False,
                   error="Legacy Dukascopy automated API access has no documented provider grant")
        return None,log
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers={
              "User-Agent":"Mozilla/5.0 GDT-Research-Source-Probe"}), timeout=timeout) as res:
            blob=res.read(MAX_RESPONSE+1)
            log.update(http_status=res.status,response_bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest())
            if len(blob)>MAX_RESPONSE:
                log["error"]="response size exceeds safety cap"
                return None,log
            log["status"]="HTTP_OK"
            return blob,log
    except (OSError,TimeoutError,urllib.error.URLError) as e:
        if isinstance(e,urllib.error.HTTPError): log["http_status"]=e.code
        log["error"]=str(e)[:220]
        return None,log


def download_dukascopy(instr,start,until,as_of,probes_only=False):
    """Legacy automated datafeed access is disabled pending a documented provider grant.

    Swiss website terms prohibit automated retrieval and construction of
    databases absent express written permission. The advertised free manual
    research export does not grant access to the legacy binary API. Keep old
    snapshots and decoder as audit evidence; this path never makes a request.
    """
    source_id="dukascopy_bid_d1"
    reason="BLOCKED_PERMISSION: legacy automated access and database rights not established; official website terms prohibit unauthorized automated retrieval, database creation and redistribution"
    q={"candidate_count":0,"valid_count":0,"rejected_count":0,"first_date":None,"last_date":None,
       "coverage":None,"status":"BLOCKED_PERMISSION","grade":"E","research_eligible":False,
       "calendar_verified":False,"cutoff_verified":False,"history_minimum_met":False,
       "warmup_bars":0,"warmup_minimum_met":False,"tested_years":0,"reasons":[reason]}
    logs=[{"instrument_id":instr["instrument_id"],"source_id":source_id,
           "url":"https://www.dukascopy.com/swiss/english/legal-pages/terms-of-use/",
           "status":"BLOCKED_PERMISSION","retrieved_at":datetime.now(timezone.utc).isoformat(),
           "network_request":False,"error":reason}]
    return {"instrument_id":instr["instrument_id"],"source_id":source_id,"valid":[],"rejected":[],"quality":q},logs


def probe_etf(instr,start,until,as_of):
    """Probe a small sample only; no archival when source copying is restricted."""
    source_id="eastmoney_d1"
    sample_start=max(start,until-timedelta(days=28))
    query=urllib.parse.urlencode({
        "secid":instr["eastmoney_secid"],"fields1":"f1,f2,f3,f4,f5,f6",
        "fields2":"f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt":101,"fqt":0,"beg":sample_start.strftime("%Y%m%d"),"end":until.strftime("%Y%m%d")
    })
    url="https://push2his.eastmoney.com/api/qt/stock/kline/get?"+query
    blob,log=fetch(url,instr["instrument_id"],source_id)
    count=valid=0;first=last=None;identity=False
    if blob is not None:
        try:
            data=json.loads(blob)["data"]; identity=(data["code"]==instr["symbol"]
                       and str(data["market"])==instr["eastmoney_secid"].split(".")[0])
            if not identity: raise ValueError("symbol or market mismatch")
            sample=[]
            from zoneinfo import ZoneInfo
            sh=ZoneInfo("Asia/Shanghai")
            for line in data["klines"]:
                d,o,c,h,l,v,amt,*_=line.split(",")
                day=date.fromisoformat(d)
                op=datetime.combine(day,datetime.min.time(),sh)+timedelta(hours=9,minutes=30)
                end=datetime.combine(day,datetime.min.time(),sh)+timedelta(hours=15)
                sample.append({"trade_date":d,"timeframe":"D1","timezone":"Asia/Shanghai",
                               "bar_start":op.isoformat(),"bar_end":end.isoformat(),
                               "open":float(o),"high":float(h),"low":float(l),"close":float(c),
                               "volume":float(v),"turnover":float(amt),"is_closed":int(end<=as_of)})
            good,bad,diagnostic=inspect_bars(sample,as_of)
            count=len(sample);valid=len(good);first=diagnostic["first_date"];last=diagnostic["last_date"]
            log.update(status="PROBE_OK_NOT_ARCHIVED",rows_seen=count,structurally_valid=valid,
                       first_date=first,last_date=last,identity_verified=identity,
                       rejected_reasons=diagnostic["rejected_reasons"])
        except (KeyError,ValueError,TypeError) as exc: log.update(status="DECODE_FAILED",error=str(exc)[:160])
    q={"candidate_count":count,"valid_count":0,"probe_valid_count":valid,
       "first_date":first,"last_date":last,"coverage":None,"status":"BLOCKED",
       "grade":"C" if count else "E","research_eligible":False,
       "reasons":["provider legal statement restricts copying; only in-memory sample tested, no archival",
                  "historical unadjusted prices, as-of adjustment factors, corporate actions and calendar not verified",
                  "no public data redistribution permission"],"identity_verified":identity}
    return {"instrument_id":instr["instrument_id"],"source_id":source_id,"valid":[],"rejected":[],"quality":q},[log]


def probe_yahoo(instr,until):
    """Probe only provider identity; no historic archive without data-use permission."""
    sym=instr.get("yahoo_symbol")
    if not sym: return None
    p2=int(datetime.combine(until+timedelta(days=1),datetime.min.time(),timezone.utc).timestamp())
    p1=p2-28*86400
    url="https://query1.finance.yahoo.com/v8/finance/chart/"+urllib.parse.quote(sym,safe="")+"?"+urllib.parse.urlencode({"period1":p1,"period2":p2,"interval":"1d"})
    blob,log=fetch(url,instr["instrument_id"],"yahoo_chart_d1")
    if blob is None: return log
    try:
        rec=json.loads(blob)["chart"]["result"][0];m=rec["meta"]
        if m["symbol"]!=sym or m["currency"]!=instr["currency"]:
            raise ValueError("Yahoo symbol or currency mismatch")
        if m.get("instrumentType")=="FUTURE": raise ValueError("futures proxy forbidden")
        ts=rec.get("timestamp",[])
        log.update(status="PROBE_OK_NOT_ARCHIVED",rows_seen=len(ts),
                   instrument_type=m.get("instrumentType"),provider_currency=m["currency"],
                   provider_timezone=m.get("exchangeTimezoneName"),
                   first_date=datetime.fromtimestamp(ts[0],timezone.utc).date().isoformat() if ts else None,
                   last_date=datetime.fromtimestamp(ts[-1],timezone.utc).date().isoformat() if ts else None)
    except (TypeError,ValueError,KeyError,IndexError) as exc:
        log.update(status="DECODE_FAILED",error=str(exc)[:160])
    return log


def run(args):
    ic,sc=load_config();instruments=ic["instruments"]
    start=date.fromisoformat(args.start);until=date.fromisoformat(args.until)
    if start>until: raise ValueError("start after until")
    as_of=datetime.now(timezone.utc)
    # Requested cutoff must not include currently unclosed UTC day.
    if until>=as_of.date(): until=as_of.date()-timedelta(days=1)
    cutoff=datetime.combine(until+timedelta(days=1),datetime.min.time(),timezone.utc)
    chosen=set(args.instruments.split(",")) if args.instruments else set()
    instruments=[x for x in instruments if not chosen or x["symbol"] in chosen]
    if not instruments: raise ValueError("no configured symbols matched")
    groups=[];logs=[]
    def work(instr):
        print(f"Testing {instr['symbol']} ...",flush=True)
        if instr["asset_class"]=="ETF":
            grp,log=probe_etf(instr,start,until,cutoff)
        else:
            grp,log=download_dukascopy(instr,start,until,cutoff,args.probes_only)
        if args.secondary_probes and instr["yahoo_symbol"]:
            extra=probe_yahoo(instr,until)
            if extra: log.append(extra)
        print(f"{instr['symbol']} {grp['quality']['status']} test rows={grp['quality']['candidate_count']} locally_valid={grp['quality']['valid_count']}",flush=True)
        return grp,log
    # Limit parallelism to avoid unnecessary load.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for grp,log in pool.map(work,instruments):
            groups.append(grp);logs.extend(log)
    db_path=Path(args.db);db_path.parent.mkdir(parents=True,exist_ok=True)
    with closing(connect(db_path)) as db:
        snapshot_id=store_snapshot(db,ic["instruments"],groups,logs,cutoff.isoformat(),digest([ic,sc]))
    manifest={"schema_version":1,"snapshot_id":snapshot_id,"created_at":as_of.isoformat(),
              "requested_start":args.start,"requested_until":args.until,"effective_until":until.isoformat(),
              "config_hash":digest([ic,sc]),"research_eligible":False,"status":"BLOCKED",
              "candidate_local_rows":sum(len(g["valid"])+len(g["rejected"]) for g in groups),
              "structurally_valid_local_rows":sum(len(g["valid"]) for g in groups),
              "formal_approved_rows":0,
              "instruments":[{"instrument_id":g["instrument_id"],"source_id":g["source_id"],**g["quality"]} for g in groups],
              "source_log":logs,
              "redistribution":"No raw data publication; local/private data-use permissions still need review"}
    out=Path(args.manifest);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:manifest[k] for k in ("snapshot_id","status","candidate_local_rows","structurally_valid_local_rows","formal_approved_rows")},ensure_ascii=False))
    return 0


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="data/market.sqlite")
    p.add_argument("--manifest",default="data/manifests/collection.json")
    p.add_argument("--start",default="2015-01-01")
    p.add_argument("--until",default=(datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat())
    p.add_argument("--instruments",help="comma-separated symbol subset (default all 10)")
    p.add_argument("--probes-only",action="store_true",help="only one yearly Dukascopy candidate file per symbol")
    p.add_argument("--secondary-probes",action="store_true",help="small Yahoo compatibility probe (not archived)")
    return run(p.parse_args())


if __name__=="__main__": raise SystemExit(main())
