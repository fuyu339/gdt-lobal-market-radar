"""Private POSIX OHLC custody; no network, secrets, or formal data admission.

This is a storage layer for an independently authorized bounded response.
Failure/retry and provider usage ledgers remain in the transport layer.
Local deletion and process restart are testable; provider/back-end snapshot
erasure and cloud reset persistence are not asserted by this module.
"""
from contextlib import closing,contextmanager
from dataclasses import dataclass,asdict
from datetime import datetime,timezone
from decimal import Decimal
from hashlib import sha256
import json,os,sqlite3,stat,re
from pathlib import Path

from .twelve_data_transport import _check_private_ancestry,_account_lock,_aware,_hash,_safe_qa
from .twelve_data_bounded import windows,Window
from .twelve_window_quality import audit_window_metadata

UTC=timezone.utc
APP_ID=1195656277
DB_NAME="twelve-custody.sqlite"

@dataclass(frozen=True)
class CustodyGrant:
    """Evidence references supplied only after independent authorization review."""
    private_root:str
    scope_sha256:str
    license_sha256:str
    account_entitlement_sha256:str
    user_authorization_sha256:str
    no_training_sha256:str
    delete_control_sha256:str
    accepted_at:datetime
    expires_at:datetime
    symbols:tuple[str,...]
    intervals:tuple[str,...]
    private_persistence_approved:bool=False
    fixture_only:bool=True

    def check(self,root,now,*,fixture):
        if type(fixture) is not bool or self.fixture_only is not fixture:
            raise PermissionError("FIXTURE_REAL_CUSTODY_MIX_REFUSED")
        if self.private_persistence_approved is not True or not all(_hash(x) for x in (
            self.scope_sha256,self.license_sha256,self.account_entitlement_sha256,self.user_authorization_sha256,
            self.no_training_sha256,self.delete_control_sha256)):
            raise PermissionError("CUSTODY_INDEPENDENT_SCOPE_EVIDENCE_REQUIRED")
        if not _aware(self.accepted_at)<=_aware(now)<=_aware(self.expires_at):
            raise PermissionError("CUSTODY_GRANT_NOT_CURRENT")
        if _check_private_ancestry(self.private_root)!=root:
            raise PermissionError("CUSTODY_ROOT_MISMATCH")
        if not self.symbols or not self.intervals:raise PermissionError("EMPTY_CUSTODY_SCOPE")

def _json(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def _sha(v):return sha256(v).hexdigest()
def _unique(seq):
    out={}
    for k,v in seq:
        if k in out:raise ValueError("DUPLICATE_JSON_FIELD")
        out[k]=v
    return out

def _safe_root(root):
    p=_check_private_ancestry(root)
    info=p.stat()
    if not p.is_dir() or p.is_symlink() or stat.S_IMODE(info.st_mode)!=0o700 or info.st_uid!=os.geteuid():
        raise PermissionError("OWNER_PRIVATE_EXISTING_ROOT_REQUIRED")
    return p

def _safe_file(f):
    st=f.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)!=0o600):
        raise PermissionError("UNSAFE_CUSTODY_FILE")

SCHEMA="""
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE pages(window_id TEXT NOT NULL,revision INTEGER NOT NULL,symbol TEXT NOT NULL,interval TEXT NOT NULL,
    start_label TEXT NOT NULL,end_label TEXT NOT NULL,received_at_utc TEXT NOT NULL,
    body_sha256 TEXT NOT NULL,row_sha256 TEXT NOT NULL,qa_json TEXT NOT NULL,raw_source_body BLOB,
    PRIMARY KEY(window_id,revision));
CREATE TABLE bars(window_id TEXT NOT NULL,revision INTEGER NOT NULL,stamp TEXT NOT NULL,
    o TEXT NOT NULL,h TEXT NOT NULL,l TEXT NOT NULL,c TEXT NOT NULL,
    PRIMARY KEY(window_id,revision,stamp),FOREIGN KEY(window_id,revision) REFERENCES pages(window_id,revision));
CREATE TABLE identities(symbol TEXT NOT NULL,interval TEXT NOT NULL,stamp TEXT NOT NULL,window_id TEXT NOT NULL,
    PRIMARY KEY(symbol,interval,stamp));
"""
EXPECTED={("meta","table"),("pages","table"),("bars","table"),("identities","table")}

@contextmanager
def _db(root,grant,fixture,now):
    p=_safe_root(root);grant.check(p,now,fixture=fixture)
    # Serialize opening/tagging/writing and ensure interrupted process leaves
    # no new holdout or public copy. Lock inode stays to prevent split locks.
    lock=_account_lock(p/"custody.lock")
    conn=None
    try:
        for suffix in ("","-journal","-wal","-shm"):
            f=p/(DB_NAME+suffix)
            if f.exists() or f.is_symlink():_safe_file(f)
        path=p/DB_NAME
        if not path.exists():
            os.close(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600))
        _safe_file(path)
        conn=sqlite3.connect(path,isolation_level=None,timeout=5)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA secure_delete=ON")
        objects=set(conn.execute("SELECT name,type FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"))
        app=conn.execute("PRAGMA application_id").fetchone()[0]
        identity={"lane":"SYNTHETIC_ONLY" if fixture else "ACTUAL_PRIVATE_QA_ONLY",
                  "scope_sha256":grant.scope_sha256,"account_entitlement_sha256":grant.account_entitlement_sha256,
                  "schema":"1"}
        if objects:
            if app!=APP_ID or objects!=EXPECTED or dict(conn.execute("SELECT key,value FROM meta"))!=identity:
                raise PermissionError("CUSTODY_DB_SCOPE_SCHEMA_OR_LANE_MISMATCH")
        elif app!=0:raise PermissionError("CUSTODY_DB_UNKNOWN_APPLICATION")
        if conn.execute("PRAGMA quick_check").fetchone()!=("ok",) or conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("CUSTODY_INTEGRITY_BLOCKED")
        if conn.execute("PRAGMA journal_mode=DELETE").fetchone()!=("delete",):raise ValueError("CUSTODY_JOURNAL_MODE_BLOCKED")
        if not objects:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(f"PRAGMA application_id={APP_ID}")
                for s in SCHEMA.split(";"):
                    if s.strip():conn.execute(s)
                conn.executemany("INSERT INTO meta VALUES (?,?)",identity.items())
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK");raise
        yield conn
    finally:
        if conn is not None:conn.close()
        os.close(lock)

_SAFE_META_KEYS={"symbol","interval","currency_base","currency_quote","type","exchange","exchange_timezone","timezone","currency","mic_code"}
def _raw_safe_shape(data):
    # Strictly vetted provider response schema only. Unrecognized metadata can
    # be omitted while preserving source SHA and exact OHLC fields; no key
    # or arbitrary user-supplied string included in a saved provider body.
    if set(data)!={"meta","values","status"}:return False
    meta=data.get("meta")
    if not isinstance(meta,dict) or not set(meta)<=_SAFE_META_KEYS:return False
    if any(not isinstance(v,str) or len(v)>48 or re.search(r"[A-Za-z0-9_-]{24,}",v) or not all(c.isalnum() or c in " /_.-:+()" for c in v) for v in meta.values()):return False
    if any(set(r)!={"datetime","open","high","low","close"} for r in data["values"]):return False
    return True

def persist_bounded_response(root,grant,w,raw,*,received_at,fixture=False):
    """Store the exact source SHA, normalized rows, and vetted original source
    body transactionally. An unchanged response does not create a revision.
    No approved private custody grant means no real data store creation.
    """
    try: allowed=type(w) is Window and w in windows(w.symbol,w.interval)
    except ValueError: allowed=False
    if not allowed:raise PermissionError("CUSTODY_WINDOW_OUTSIDE_FIXED_PLAN")
    if type(grant) is not CustodyGrant:raise PermissionError("CUSTODY_GRANT_REQUIRED")
    if w.symbol not in grant.symbols or w.interval not in grant.intervals:raise PermissionError("CUSTODY_WINDOW_OUTSIDE_GRANT")
    if type(raw) is not bytes or len(raw)>8*1024*1024:raise ValueError("CUSTODY_SOURCE_BODY_LIMIT")
    now=_aware(received_at);p=_safe_root(root);grant.check(p,now,fixture=fixture)
    try:payload=json.loads(raw,object_pairs_hook=_unique,parse_float=str,parse_int=str,
                           parse_constant=lambda _:(_ for _ in ()).throw(ValueError("INVALID_CONSTANT")))
    except (ValueError,UnicodeError,TypeError):raise ValueError("CUSTODY_SOURCE_JSON_INVALID") from None
    _safe_qa(payload,w)
    qa=audit_window_metadata(payload,w,raw_body_sha256=_sha(raw))
    rows=sorted((z["datetime"],*(str(Decimal(str(z[k]))) for k in ("open","high","low","close"))) for z in payload["values"])
    wid=_sha(_json(asdict(w)));row_sha=_sha(_json(rows));body_sha=_sha(raw)
    with _db(p,grant,fixture,now) as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            old=c.execute("SELECT revision,body_sha256,row_sha256,raw_source_body FROM pages WHERE window_id=? ORDER BY revision DESC LIMIT 1",(wid,)).fetchone()
            if old and old[1:3]==(body_sha,row_sha):
                # A repeated identical request is still source evidence. Never
                # drop the hashes required by the recovery inventory, or assert
                # a retained raw body that the store cannot independently verify.
                retained=old[3] is not None
                if retained and _sha(old[3])!=body_sha:
                    raise ValueError("CUSTODY_REOPEN_DIGEST_MISMATCH")
                stored=c.execute("SELECT stamp,o,h,l,c FROM bars WHERE window_id=? AND revision=? ORDER BY stamp",(wid,old[0])).fetchall()
                if _sha(_json(stored))!=row_sha:
                    raise ValueError("CUSTODY_REOPEN_DIGEST_MISMATCH")
                c.execute("COMMIT");return {"status":"UNCHANGED_NO_REVISION","window_id":wid,"row_count":len(rows),"revision":old[0],
                    "source_body_sha256":body_sha,"normalized_sha256":row_sha,"raw_body_retained":retained,
                    "formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}
            rev=old[0]+1 if old else 0
            c.execute("INSERT INTO pages VALUES (?,?,?,?,?,?,?,?,?,?,?)",(wid,rev,w.symbol,w.interval,w.start_date,w.end_date,now.isoformat(),
                      body_sha,row_sha,_json(qa).decode(),raw if _raw_safe_shape(payload) else None))
            for row in rows:
                existing=c.execute("SELECT window_id FROM identities WHERE symbol=? AND interval=? AND stamp=?",(w.symbol,w.interval,row[0])).fetchone()
                if existing and existing[0]!=wid:raise ValueError("CUSTODY_CROSS_WINDOW_DUPLICATE")
                if not existing:c.execute("INSERT INTO identities VALUES (?,?,?,?)",(w.symbol,w.interval,row[0],wid))
                c.execute("INSERT INTO bars VALUES (?,?,?,?,?,?,?)",(wid,rev,*row))
            c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:c.execute("ROLLBACK")
            raise
    return {"status":"PERSISTED_PRIVATE_QA_ONLY","window_id":wid,"row_count":len(rows),"revision":rev,
            "source_body_sha256":body_sha,"normalized_sha256":row_sha,"raw_body_retained":_raw_safe_shape(payload),
            "formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}

def verify_private_store(root,grant,*,now,fixture=False):
    """Reopen process-independent physical database; no prices returned."""
    with _db(root,grant,fixture,now) as c:
        pages=c.execute("SELECT window_id,revision,body_sha256,row_sha256,raw_source_body FROM pages ORDER BY window_id,revision").fetchall()
        latest={}
        for wid,rev,body_sha,row_sha,raw in pages:
            bars=c.execute("SELECT stamp,o,h,l,c FROM bars WHERE window_id=? AND revision=? ORDER BY stamp",(wid,rev)).fetchall()
            if _sha(_json(bars))!=row_sha or (raw is not None and _sha(raw)!=body_sha):
                raise ValueError("CUSTODY_REOPEN_DIGEST_MISMATCH")
            latest[wid]=len(bars)
        return {"status":"PRIVATE_CUSTODY_INTEGRITY_AND_HASH_REOPEN_PASS","revision_count":len(pages),
                "completed_windows":len(latest),"latest_rows":sum(latest.values()),"raw_body_count":sum(x[4] is not None for x in pages),
                "physical_backend_erasure_verified":False,"cross_cloud_reset_verified":False,
                "formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}

def delete_custody(root,*,scope_sha256,approved_contract_deletion=False):
    """Deletion is allowed even after entitlement expiry. Retains the lock inode.
    This confirms local file unlink only, not physical/snapshot erasure.
    """
    if approved_contract_deletion is not True or not _hash(scope_sha256):raise PermissionError("EXPLICIT_EXACT_SCOPE_DELETION_REQUIRED")
    p=_safe_root(root);lock=_account_lock(p/"custody.lock")
    try:
        path=p/DB_NAME
        if not path.exists():return {"status":"NO_LOCAL_STORE","physical_backend_erasure_verified":False}
        _safe_file(path)
        with closing(sqlite3.connect(f"file:{path}?mode=ro",uri=True)) as c:
            if c.execute("PRAGMA application_id").fetchone()!=(APP_ID,) or c.execute("SELECT value FROM meta WHERE key='scope_sha256'").fetchone()!=(scope_sha256,):
                raise PermissionError("CUSTODY_DELETE_SCOPE_MISMATCH")
        targets=[p/(DB_NAME+x) for x in ("","-journal","-wal","-shm")]
        for f in targets:
            if f.exists() or f.is_symlink():_safe_file(f)
        for f in targets:
            if f.exists():f.unlink()
        dfd=os.open(p,os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
        return {"status":"LOCAL_FILES_REMOVED","all_local_DB_paths_absent":all(not x.exists() for x in targets),
                "physical_backend_erasure_verified":False,"external_backup_erasure_verified":False}
    finally:os.close(lock)
