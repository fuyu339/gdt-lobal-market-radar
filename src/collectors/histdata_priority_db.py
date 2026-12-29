"""Persist private diagnostic OHLC with immutable content-addressed snapshots."""
import argparse,hashlib,json,sqlite3,re,os,stat
from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing
SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS diagnostic_snapshots(
 snapshot_id TEXT PRIMARY KEY,instrument_id TEXT NOT NULL,symbol TEXT NOT NULL,timeframe TEXT NOT NULL,
 archive_period TEXT NOT NULL,source_id TEXT NOT NULL,source_sha256 TEXT NOT NULL,
 candidate_file_sha256 TEXT NOT NULL,created_at TEXT NOT NULL,count INTEGER NOT NULL,
 diagnostic_only INTEGER NOT NULL CHECK(diagnostic_only=1),formal_eligible INTEGER NOT NULL CHECK(formal_eligible=0));
CREATE TABLE IF NOT EXISTS diagnostic_bars(
 snapshot_id TEXT NOT NULL REFERENCES diagnostic_snapshots(snapshot_id),bar_start TEXT NOT NULL,bar_end TEXT NOT NULL,
 trade_date TEXT NOT NULL,open REAL NOT NULL,high REAL NOT NULL,low REAL NOT NULL,close REAL NOT NULL,
 source_revision INTEGER NOT NULL,payload_json TEXT NOT NULL,PRIMARY KEY(snapshot_id,bar_start));
"""
SINGLE_ARCHIVE_NAME=re.compile(r"priority-fx-(EURUSD|USDJPY|XAUUSD)-([0-9]{4}(?:[0-9]{2})?)-(MN|W1|D1|H4)-([a-f0-9]{12})\.json")
INSTRUMENTS={"EURUSD":"G04","USDJPY":"G08","XAUUSD":"G11"}

def _prepare_private_file(path):
    """Restrict permissions before SQLite creates a schema or writes a row.
    Preserve private permissions on early failures, even with permissive umask.
    Never follow a symlink or write through a hard-linked/nonregular file.
    """
    path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    if path.is_symlink():
        raise ValueError("private database symlink")
    fd=os.open(path,os.O_RDWR|os.O_CREAT|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0),0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
            raise ValueError("private database must be an exclusive regular file")
        os.fchmod(fd,0o600)
    finally:
        os.close(fd)

def run(candidate,dbpath):
    dbpath=Path(dbpath);_prepare_private_file(dbpath)
    with closing(sqlite3.connect(dbpath)) as db:
        db.executescript(SCHEMA)
        # Strict single-M1 archive filename only. Quote-pair/spread receipts,
        # composite union artifacts and private strategy outputs have separate
        # schemas and must never enter this diagnostic table.
        files=sorted(path for path in Path(candidate).glob("priority-fx-*.json")
            if SINGLE_ARCHIVE_NAME.fullmatch(path.name));ingested=[]
        for path in files:
            if path.is_symlink() or not path.is_file():
                raise ValueError("private candidate must be a regular nonsymlink file")
            text=path.read_bytes();content_hash=hashlib.sha256(text).hexdigest();obj=json.loads(text)
            # A composite lineage is not a single archive SHA. Keep union
            # diagnostics separate from these immutable single-source rows.
            if obj.get("archive_lineage") is not None:
                continue
            if obj.get("diagnostic_only") is not True or obj.get("formal_eligible") is not False or obj.get("private_usage_only") is not True:raise ValueError("permissions boundary")
            symbol,period,tf,prefix=SINGLE_ARCHIVE_NAME.fullmatch(path.name).groups()
            source_sha=obj.get("source_sha256")
            if (obj.get("instrument_id"),obj.get("symbol"),obj.get("archive_period"),obj.get("timeframe"),obj.get("source_id")) != (INSTRUMENTS[symbol],symbol,period,tf,"histdata_ny17_bid_m1_diagnostic") or not isinstance(source_sha,str) or not re.fullmatch(r"[a-f0-9]{64}",source_sha) or not source_sha.startswith(prefix):
                raise ValueError("candidate archive identity mismatch")
            sid=hashlib.sha256((source_sha+content_hash).encode()).hexdigest()
            with db:
                if not db.execute("select 1 from diagnostic_snapshots where snapshot_id=?",(sid,)).fetchone():
                    db.execute("insert into diagnostic_snapshots values(?,?,?,?,?,?,?,?,?,?,?,?)",(sid,obj["instrument_id"],obj["symbol"],obj["timeframe"],obj["archive_period"],obj["source_id"],obj["source_sha256"],content_hash,datetime.now(timezone.utc).isoformat(),len(obj["bars"]),1,0))
                    for r in obj["bars"]:
                        db.execute("insert into diagnostic_bars values(?,?,?,?,?,?,?,?,?,?)",(sid,r["bar_start"],r["bar_end"],r["trade_date"],r["open"],r["high"],r["low"],r["close"],r["revision"],json.dumps(r,ensure_ascii=False,sort_keys=True,separators=(",",":"))))
            actual=db.execute("select count(*) from diagnostic_bars where snapshot_id=?",(sid,)).fetchone()[0]
            if actual!=len(obj["bars"]):raise ValueError("persisted count mismatch")
            ingested.append({"snapshot_id":sid,"instrument_id":obj["instrument_id"],"symbol":obj["symbol"],"timeframe":obj["timeframe"],"archive_period":obj["archive_period"],"source_sha256":obj["source_sha256"],"candidate_file_sha256":content_hash,"rows":actual,"formal_eligible":False})
        integrity=db.execute("pragma integrity_check").fetchone()[0]
        total=db.execute("select count(*) from diagnostic_bars").fetchone()[0];count=db.execute("select count(*) from diagnostic_snapshots").fetchone()[0]
    return {"database_path":str(dbpath),"integrity_check":integrity,"diagnostic_snapshot_count":count,"diagnostic_rows":total,"formal_approved_rows":0,"snapshots":ingested}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--candidate",default="data/candidate");p.add_argument("--db",default="data/priority_fx_candidate.sqlite");p.add_argument("--manifest",default="data/manifests/priority_fx_database.json");args=p.parse_args()
    obj=run(args.candidate,args.db);path=Path(args.manifest);path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n");print(json.dumps({k:v for k,v in obj.items() if k!="snapshots"}),flush=True)
