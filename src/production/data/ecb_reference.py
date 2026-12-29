"""Official ECB reference-only archive for priority EURUSD and USDJPY.

ECB rates are for information purposes only, not executable prices or OHLC.
The USDJPY value is our cross-ratio JPY per EUR / USD per EUR.
No formal production data gate can consume this reference table.
"""
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import argparse,hashlib,json,sqlite3,urllib.request,xml.etree.ElementTree as ET
from decimal import Decimal
from contextlib import closing

URL="https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml"
ATTRIBUTION="European Central Bank (ECB), euro foreign exchange reference rates; EURUSD direct, USDJPY calculated cross-rate, information only. ECB does not endorse this product."
RIGHTS="https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html"

def observations(blob:bytes,as_of:datetime,earliest:date):
    if as_of.tzinfo is None:raise ValueError("as_of must be timezone-aware")
    cutoff=as_of.astimezone(ZoneInfo("Europe/Berlin")).date()
    root=ET.fromstring(blob)
    rows=[];seen=set()
    for node in root.iter():
        stamp=node.attrib.get("time")
        if not stamp:continue
        d=date.fromisoformat(stamp)
        # Exclude today's local date conservatively, regardless of publication time.
        if d<earliest or d>=cutoff:continue
        vals={}
        for c in node:
            if "currency" in c.attrib and "rate" in c.attrib:
                if c.attrib["currency"] in vals:raise ValueError("duplicate currency")
                x=Decimal(c.attrib["rate"])
                if not x.is_finite() or x<=0:raise ValueError("invalid observed rate")
                vals[c.attrib["currency"]]=x
        if not {"USD","JPY"}<=vals.keys():continue
        if d in seen:raise ValueError("duplicate observation day")
        seen.add(d)
        rows.extend([(d.isoformat(),"G04","EUR/USD",str(vals["USD"]),"direct ECB USD per EUR"),
                     (d.isoformat(),"G08","USD/JPY",str(vals["JPY"]/vals["USD"]),"derived JPY/EUR divided by USD/EUR")])
    return sorted(rows)

def save(db_path,rows,as_of,source_hash):
    p=Path(db_path);p.parent.mkdir(parents=True,exist_ok=True)
    snapshot=hashlib.sha256(json.dumps([as_of.isoformat(),source_hash,rows],separators=(",",":")).encode()).hexdigest()
    with closing(sqlite3.connect(p)) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS ecb_reference_snapshots(snapshot_id TEXT PRIMARY KEY, fetched_at TEXT, source_sha256 TEXT, source_url TEXT, attribution TEXT);
        CREATE TABLE IF NOT EXISTS ecb_reference_observations(snapshot_id TEXT, reference_date TEXT, instrument_id TEXT, symbol TEXT, reference_value TEXT, provenance TEXT, PRIMARY KEY(snapshot_id,reference_date,instrument_id));
        """)
        db.execute("INSERT OR IGNORE INTO ecb_reference_snapshots VALUES(?,?,?,?,?)",(snapshot,as_of.isoformat(),source_hash,URL,ATTRIBUTION))
        db.executemany("INSERT OR IGNORE INTO ecb_reference_observations VALUES(?,?,?,?,?,?)",[(snapshot,*r) for r in rows])
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    return snapshot

def main():
    p=argparse.ArgumentParser();p.add_argument("--start",default="2015-01-01");p.add_argument("--db",default="data/ecb_reference.sqlite");p.add_argument("--manifest",default="data/manifests/priority_ecb_reference.json");args=p.parse_args()
    with urllib.request.urlopen(URL,timeout=20) as res:
        if res.status!=200:raise RuntimeError("ECB source unavailable")
        blob=res.read(32*1024*1024+1)
    if len(blob)>32*1024*1024:raise ValueError("response too large")
    as_of=datetime.now(timezone.utc);src=hashlib.sha256(blob).hexdigest();rows=observations(blob,as_of,date.fromisoformat(args.start))
    if not rows:raise ValueError("no valid reference observations")
    snapshot=save(args.db,rows,as_of,src)
    out={"snapshot_id":snapshot,"source_url":URL,"attribution":ATTRIBUTION,"source_rights":RIGHTS,"source_sha256":src,"fetched_at":as_of.isoformat(),
         "status":"REFERENCE_ONLY_NOT_MARKET_OHLC","total_observations":len(rows),"formal_approved_candles":0,"instruments":[]}
    for iid in ("G04","G08"):
        r=[x for x in rows if x[1]==iid]
        out["instruments"].append({"instrument_id":iid,"symbol":r[0][2],"reference_observations":len(r),"first_date":r[0][0],"last_date":r[-1][0],"kind":"DAILY_REFERENCE","market_ohlc_obtained":False,"production_eligible":False})
    path=Path(args.manifest);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(out,ensure_ascii=False))
if __name__=="__main__":main()
