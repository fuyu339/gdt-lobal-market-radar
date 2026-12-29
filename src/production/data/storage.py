"""Separate append-only production SQLite. Restricted providers store metadata only."""
from __future__ import annotations
import hashlib,json,sqlite3,os,stat
from pathlib import Path
from contextlib import closing

def stable(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(o):return hashlib.sha256(stable(o).encode()).hexdigest()
SCHEMA="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS snapshots(snapshot_id TEXT PRIMARY KEY,as_of TEXT NOT NULL,config_hash TEXT NOT NULL,manifest_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS instruments(snapshot_id TEXT REFERENCES snapshots(snapshot_id),instrument_id TEXT NOT NULL,metadata_json TEXT NOT NULL,PRIMARY KEY(snapshot_id,instrument_id));
CREATE TABLE IF NOT EXISTS raw(id INTEGER PRIMARY KEY,snapshot_id TEXT REFERENCES snapshots(snapshot_id),instrument_id TEXT NOT NULL,source_id TEXT NOT NULL,timeframe TEXT NOT NULL,bar_start TEXT NOT NULL,revision INTEGER NOT NULL,content_hash TEXT NOT NULL,payload_json TEXT NOT NULL,UNIQUE(snapshot_id,instrument_id,source_id,timeframe,bar_start,revision));
CREATE TABLE IF NOT EXISTS bars(snapshot_id TEXT REFERENCES snapshots(snapshot_id),instrument_id TEXT NOT NULL,source_id TEXT NOT NULL,timeframe TEXT NOT NULL,bar_start TEXT NOT NULL,bar_end TEXT NOT NULL,revision INTEGER NOT NULL,payload_json TEXT NOT NULL,PRIMARY KEY(snapshot_id,instrument_id,timeframe,bar_start));
CREATE TABLE IF NOT EXISTS quality(snapshot_id TEXT REFERENCES snapshots(snapshot_id),instrument_id TEXT NOT NULL,grade TEXT NOT NULL,checks_passed INTEGER NOT NULL,eligible INTEGER NOT NULL,quality_json TEXT NOT NULL,PRIMARY KEY(snapshot_id,instrument_id));
CREATE TABLE IF NOT EXISTS source_log(snapshot_id TEXT REFERENCES snapshots(snapshot_id),instrument_id TEXT NOT NULL,source_id TEXT NOT NULL,record_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS repairs(snapshot_id TEXT REFERENCES snapshots(snapshot_id),instrument_id TEXT NOT NULL,bar_start TEXT NOT NULL,prior_revision INTEGER,new_revision INTEGER,detail_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS macro_reference(snapshot_id TEXT REFERENCES snapshots(snapshot_id),instrument_id TEXT NOT NULL,trade_date TEXT NOT NULL,observed_value REAL NOT NULL,source_id TEXT NOT NULL,PRIMARY KEY(snapshot_id,instrument_id,trade_date,source_id));
CREATE INDEX IF NOT EXISTS raw_revision_lookup ON raw(instrument_id,source_id,timeframe,bar_start,revision DESC,id DESC);
CREATE VIEW IF NOT EXISTS approved_bars AS SELECT b.* FROM bars b JOIN quality q USING(snapshot_id,instrument_id) WHERE q.eligible=1 AND q.checks_passed=5 AND q.grade IN ('S','A','B');
"""
def _safe_db_path(path,*,create=False):
    """Private regular DB only. Never follow symlinked ancestors/files, hardlinks,
    device files, or SQLite URI-like filename substitution. Do not chmod a
    linked or foreign-owner file. Caller owns its trusted directory hierarchy.
    """
    p=Path(path)
    if ".." in p.parts or str(p).startswith("file:") or str(p)==":memory:":raise ValueError("unsafe database path")
    p=Path(os.path.abspath(p))
    for parent in reversed(p.parents):
        if parent.exists() or parent.is_symlink():
            st=parent.lstat()
            if not stat.S_ISDIR(st.st_mode):raise ValueError("unsafe database parent")
        elif create:parent.mkdir(mode=0o700)
        else:return None
    if not create and not p.exists() and not p.is_symlink():return None
    def checked(st):
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid():
            raise ValueError("database must be a single-link regular file owned by current user")
    # Refuse unsafe pre-existing sidecars before SQLite opens/recovers.
    for suffix in ("-journal","-wal","-shm"):
        side=Path(str(p)+suffix)
        if side.is_symlink() or side.exists():
            st=side.lstat();checked(st)
            if stat.S_IMODE(st.st_mode)!=0o600:raise ValueError("unsafe database sidecar permissions")
    if not create:
        st=p.lstat();checked(st)
        if stat.S_IMODE(st.st_mode)!=0o600:raise ValueError("private database permissions must be 0600")
        return p
    if p.exists() or p.is_symlink():checked(p.lstat())
    flags=os.O_RDWR|os.O_NOFOLLOW
    try:fd=os.open(p,flags|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:fd=os.open(p,flags)
    try:
        st=os.fstat(fd);checked(st)
        os.fchmod(fd,0o600)
        post=p.lstat();checked(post)
        if (st.st_dev,st.st_ino)!=(post.st_dev,post.st_ino):raise ValueError("database path changed before open")
    finally:os.close(fd)
    return p

def connect(path):
    """Return initialized owner-private connection; caller must close it."""
    p=_safe_db_path(path,create=True)
    db=sqlite3.connect(p.as_uri()+"?mode=rw",uri=True)
    try:
        _safe_db_path(p,create=False)
        db.executescript(SCHEMA)
    except BaseException:
        db.close()
        raise
    return db
def save_snapshot(path,manifest,approved_records=(),reference_rows=()):
    """Only true approved source/config data enter bars; metadata is never OHLC."""
    # Verify per-asset gate and each row's explicit archival permission.
    from src.production.costs import contains_synthetic_evidence
    records=list(approved_records);refs=list(reference_rows)
    if any(contains_synthetic_evidence(x) for x in (manifest,records,refs)) or any(
        isinstance(r.get(k),str) and r[k].upper().startswith("SYNTHETIC_")
        for r in [*manifest["assets"],*records,*refs] for k in ("instrument_id","source_id")):
        raise ValueError("explicit synthetic evidence forbidden in production SQLite")
    index={a["instrument_id"]:a for a in manifest["assets"]}
    for row in records:
        a=index[row["instrument_id"]]
        if not (row.get("archive_allowed") is True and row.get("production_allowed") is True and
                a["common_data_pass"] is True and a["checks_passed"]==5 and
                a["periods"][row["timeframe"]]["approved"] is True):
            raise ValueError("cannot persist unauthorized or unqualified production bars")
    sid=digest({"manifest":{k:v for k,v in manifest.items() if k!="snapshot_id"},"bars":records,"macro":refs});manifest["snapshot_id"]=sid
    with closing(connect(path)) as db:
        if db.execute("select 1 from snapshots where snapshot_id=?",(sid,)).fetchone():
            return sid
        with db:
            db.execute("insert into snapshots values (?,?,?,?)",(sid,manifest["as_of"],manifest["config_hash"],stable(manifest)))
            for a in manifest["assets"]:
                iid=a["instrument_id"];db.execute("insert into instruments values(?,?,?)",(sid,iid,stable(a)))
                db.execute("insert into quality values(?,?,?,?,?,?)",(sid,iid,a["quality_grade"],a["checks_passed"],int(a["common_data_pass"]),stable({k:a[k] for k in ("data_checks","status","periods")})))
            for log in manifest["source_log"]:db.execute("insert into source_log values (?,?,?,?)",(sid,log["instrument_id"],log["source_id"],stable(log)))
            for r in records:
                ident=(r["instrument_id"],r["source_id"],r["timeframe"],r["bar_start"])
                h=digest({k:v for k,v in r.items() if k not in ("retrieved_at","revision")})
                prior=db.execute("select revision,content_hash,payload_json from raw where instrument_id=? and source_id=? and timeframe=? and bar_start=? order by revision desc,id desc limit 1",ident).fetchone()
                rev=prior[0] if prior and prior[1]==h else prior[0]+1 if prior else 0
                payload=stable(dict(r,revision=rev))
                db.execute("insert into raw(snapshot_id,instrument_id,source_id,timeframe,bar_start,revision,content_hash,payload_json) values(?,?,?,?,?,?,?,?)",(sid,*ident,rev,h,payload))
                db.execute("insert into bars values(?,?,?,?,?,?,?,?)",(sid,*ident,r["bar_end"],rev,payload))
                if prior and prior[1]!=h:db.execute("insert into repairs values(?,?,?,?,?,?)",(sid,r["instrument_id"],r["bar_start"],prior[0],rev,stable({"prior_content_hash":prior[1],"new_content_hash":h,"recompute_from":r["bar_start"],"old_version_preserved":True})))
            for r in refs:db.execute("insert into macro_reference values(?,?,?,?,?)",(sid,r["instrument_id"],r["trade_date"],r["value"],r["source_id"]))
        return sid

def load_bars(path,snapshot_id,instrument_id,timeframe):
    p=_safe_db_path(path,create=False)
    if p is None:return []
    db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
    try:return [json.loads(x[0]) for x in db.execute("select payload_json from approved_bars where snapshot_id=? and instrument_id=? and timeframe=? order by bar_start",(snapshot_id,instrument_id,timeframe))]
    finally:db.close()
