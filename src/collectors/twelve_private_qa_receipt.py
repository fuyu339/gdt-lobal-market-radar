"""Metadata-only, manually controlled QA handoff; NOT data qualification.

No network, raw-price reads, automatic file transfer, public exports or
brokerage interaction. A private aggregate review is distinct from a raw
data licence. Receipt validation cannot establish the truth of local claims.
"""
from __future__ import annotations
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
import hashlib, json, re, sqlite3, stat
from pathlib import Path
from .twelve_data_bounded import CORE, CUT, PERIOD, ROW_LIMIT, windows
from .twelve_private_routing import TwelvePrivateEvidence, route_allowed

SCHEMA="GDT_TWELVE_PRIVATE_QA_METADATA_1"
LOCAL="WINDOWS_USER_LOCAL_PRIVATE_QA"
FIXTURE="SYNTHETIC_OFFLINE_ONLY"
APP_ID=1195656276
SHA=re.compile(r"[0-9a-f]{64}\Z")
FMT="%Y-%m-%d %H:%M:%S"
PERMITTED_DEST="DELETE_CONTROLLED_PRIVATE_PROCESS"
MAX_METADATA_BYTES=131072
KEYS={"schema","lane","scope","rows","total_latest_rows","formal_OHLC","formal_research","M5","metadata_sha256"}
ROW_KEYS={"window_id","symbol","interval","planned_start","planned_end","latest_revision","revision_count","row_count","first","last"}
WINDOWS={}

def _canonical(v):
    return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def _sha(v):return hashlib.sha256(_canonical(v)).hexdigest()
for _s in CORE:
    for _i in ("1day","1h","4h"):
        for _w in windows(_s,_i):
            WINDOWS[_sha(asdict(_w))]=_w

@dataclass(frozen=True)
class ReviewedMetadataHandoff:
    """Evidence review is external; caller flags are NOT permission evidence."""
    route_evidence:TwelvePrivateEvidence
    same_owner_private_recipient:bool=False
    receipt_scope_reviewed:bool=False
    local_user_explicit_export:bool=False
    provider_aggregate_retention_reviewed:bool=False

    def allow(self):
        return (type(self.route_evidence) is TwelvePrivateEvidence
            and all(x is True for x in (self.same_owner_private_recipient,self.receipt_scope_reviewed,
                self.local_user_explicit_export,self.provider_aggregate_retention_reviewed))
            and route_allowed(data_kind="NON_RECONSTRUCTIBLE_AGGREGATE",destination=PERMITTED_DEST,
                evidence=self.route_evidence))

def _stamp(raw,w):
    # No arbitrary user text crosses the boundary. Reject invalid/M5 first.
    if type(raw) is not str:raise ValueError("QA_METADATA_DATE_INVALID")
    try:
        if w.interval=="1day":
            q=date.fromisoformat(raw)
            if q.isoformat()!=raw or not date.fromisoformat(w.start_date)<=q<=date.fromisoformat(w.end_date):raise ValueError
        else:
            q=datetime.strptime(raw,FMT).replace(tzinfo=timezone.utc)
            lo=datetime.strptime(w.start_date,FMT).replace(tzinfo=timezone.utc)
            hi=datetime.strptime(w.end_date,FMT).replace(tzinfo=timezone.utc)
            if q.strftime(FMT)!=raw or not lo<=q<=hi or q+PERIOD[w.interval]>=CUT:raise ValueError
        return q
    except (TypeError,ValueError,OverflowError):raise ValueError("QA_METADATA_DATE_OUTSIDE_FIXED_WINDOW") from None

def _int(v,lo,hi):
    return type(v) is int and lo<=v<=hi

def validate_metadata(receipt,*,fixture=False):
    """Strict structural validator; no truth, rights or data qualification grant."""
    if type(receipt) is not dict or set(receipt)!=KEYS:raise ValueError("QA_METADATA_SCHEMA_INVALID")
    if (receipt["schema"]!=SCHEMA or receipt["lane"]!=(FIXTURE if fixture else LOCAL)
        or receipt["scope"]!="BOUNDED_GEOMETRY_QA_METADATA_ONLY"
        or receipt["formal_OHLC"] is not False or receipt["formal_research"] is not False
        or receipt["M5"]!="LOCKED"):raise ValueError("QA_METADATA_SCOPE_INVALID")
    if type(receipt["rows"]) is not list or not 0<=len(receipt["rows"])<=len(WINDOWS):
        raise ValueError("QA_METADATA_ROWS_INVALID")
    seen=set();count=0
    for row in receipt["rows"]:
        if type(row) is not dict or set(row)!=ROW_KEYS:raise ValueError("QA_METADATA_ROW_SCHEMA_INVALID")
        wid=row["window_id"]
        if type(wid) is not str or wid not in WINDOWS or wid in seen:raise ValueError("QA_METADATA_UNKNOWN_OR_DUPLICATE_WINDOW")
        w=WINDOWS[wid];seen.add(wid)
        if (row["symbol"],row["interval"],row["planned_start"],row["planned_end"])!=(w.symbol,w.interval,w.start_date,w.end_date):
            raise ValueError("QA_METADATA_PLAN_MISMATCH")
        if not _int(row["row_count"],1,ROW_LIMIT) or not _int(row["latest_revision"],0,789) or row["revision_count"]!=row["latest_revision"]+1 or type(row["revision_count"]) is not int:
            raise ValueError("QA_METADATA_COUNT_INVALID")
        a,b=_stamp(row["first"],w),_stamp(row["last"],w)
        if a>b or ((row["row_count"]==1)!=(a==b)):raise ValueError("QA_METADATA_RANGE_INVALID")
        # Count cannot exceed theoretical timestamps (even before holidays).
        possible=(b-a).days+1 if w.interval=="1day" else int((b-a)/PERIOD[w.interval])+1
        if row["row_count"]>possible:raise ValueError("QA_METADATA_COUNT_EXCEEDS_RANGE")
        count+=row["row_count"]
    if not _int(receipt["total_latest_rows"],0,ROW_LIMIT*len(WINDOWS)) or count!=receipt["total_latest_rows"]:
        raise ValueError("QA_METADATA_TOTAL_INVALID")
    if not isinstance(receipt["metadata_sha256"],str) or SHA.fullmatch(receipt["metadata_sha256"]) is None or _sha({k:v for k,v in receipt.items() if k!="metadata_sha256"})!=receipt["metadata_sha256"]:
        raise ValueError("QA_METADATA_HASH_MISMATCH")
    if len(_canonical(receipt))>MAX_METADATA_BYTES:raise ValueError("QA_METADATA_SIZE_LIMIT")
    return {"status":"RECEIVED_UNVERIFIED_PRIVATE_QA_METADATA", "window_count":len(seen),
            "row_count_claim":count,"formal_OHLC":False,"formal_research":False,"M5":"LOCKED",
            "source_prices_recomputed":False,"account_rights_verified":False}

def _path(p):
    p=Path(p)
    if not p.is_absolute() or p.name!="twelve-private.sqlite3" or not p.is_file():raise ValueError("QA_METADATA_DB_PATH_INVALID")
    info=p.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise ValueError("QA_METADATA_DB_LINK_REFUSED")
    for q in [p,*p.parents]:
        x=q.lstat()
        if q.is_symlink() or getattr(x,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",1024):
            raise ValueError("QA_METADATA_SYMLINK_REFUSED")
    # Caller must stop the collector; do not infer consistency from a live
    # writer or open a hot WAL/rollback journal.
    if any(Path(str(p)+suffix).exists() for suffix in ("-journal","-wal","-shm")):raise ValueError("QA_METADATA_DATABASE_NOT_QUIESCENT")
    return p

def extract_windows_metadata(db_path,*,grant=None,fixture=False):
    """Read only non-price columns of a stopped local collector database.

    No provider response/price/digest export, no file write/upload. Real
    method requires external review; synthetic separate lane is for tests.
    """
    if fixture is not True and (type(grant) is not ReviewedMetadataHandoff or not grant.allow()):
        raise PermissionError("QA_METADATA_HANDOFF_REVIEW_REQUIRED")
    p=_path(db_path)
    # Restrict SQLite to known base tables; no views/virtual tables or
    # extension imports. Authorizer denies all raw OHLC columns even if a
    # future refactor accidentally asks for them. Use one read snapshot.
    allowed={"meta":{"key","value"},"pages":{"window_id","revision","symbol","interval","start_date","end_date","observed_at_utc","data_sha256","row_count"},
        "bars":{"window_id","revision","stamp"},"bar_identity":{"symbol","interval","stamp","window_id"}}
    def authorize(action,table,col,*_):
        if action==sqlite3.SQLITE_READ:
            return sqlite3.SQLITE_OK if table in allowed and col in allowed[table] else sqlite3.SQLITE_DENY
        if action in (sqlite3.SQLITE_SELECT,sqlite3.SQLITE_TRANSACTION):return sqlite3.SQLITE_OK
        if action==sqlite3.SQLITE_FUNCTION and col in ("count",):return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    with closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=0.5)) as c:
        c.execute("pragma query_only=ON")
        c.execute("pragma trusted_schema=OFF")
        if c.execute("pragma application_id").fetchone()!=(APP_ID,):raise ValueError("QA_METADATA_APPLICATION_ID_INVALID")
        kinds=c.execute("select name,type,sql from sqlite_schema where name in ('meta','pages','bars','bar_identity')").fetchall()
        if len(kinds)!=4 or any(t!="table" or not s or not s.lstrip().upper().startswith("CREATE TABLE") for _,t,s in kinds):raise ValueError("QA_METADATA_TABLES_INVALID")
        c.set_authorizer(authorize)
        c.execute("begin")
        meta=dict(c.execute("select key,value from meta"))
        if meta!={"lane":FIXTURE if fixture else LOCAL,"version":"1"}:raise ValueError("QA_METADATA_DB_LANE_INVALID")
        page_rows=c.execute("select window_id,revision,symbol,interval,start_date,end_date,observed_at_utc,data_sha256,row_count from pages order by window_id,revision").fetchall()
        if len(page_rows)>790*len(WINDOWS):raise ValueError("QA_METADATA_PAGE_LIMIT")
        out={}
        for wid,rev,sym,interval,start,end,observed,digest,n in page_rows:
            w=WINDOWS.get(wid)
            old=out.get(wid)
            if (w is None or (sym,interval,start,end)!=(w.symbol,w.interval,w.start_date,w.end_date)
                or not _int(rev,0,789) or rev!=(0 if old is None else old["latest_revision"]+1)
                or not _int(n,1,ROW_LIMIT) or type(digest) is not str or SHA.fullmatch(digest) is None):
                raise ValueError("QA_METADATA_PAGE_PROVENANCE_INVALID")
            try:
                received=datetime.fromisoformat(observed)
                if received.utcoffset()!=timezone.utc.utcoffset(None):raise ValueError
            except (ValueError,TypeError):raise ValueError("QA_METADATA_PAGE_CLOCK_INVALID") from None
            stamps=[r[0] for r in c.execute("select stamp from bars where window_id=? and revision=? order by stamp",(wid,rev))]
            if len(stamps)!=n or len(set(stamps))!=n:raise ValueError("QA_METADATA_STAMP_COUNT_MISMATCH")
            for s in stamps:
                _stamp(s,w)
                if c.execute("select window_id from bar_identity where symbol=? and interval=? and stamp=?",(sym,interval,s)).fetchone()!=(wid,):
                    raise ValueError("QA_METADATA_BAR_IDENTITY_MISMATCH")
            out[wid]={"window_id":wid,"symbol":sym,"interval":interval,"planned_start":start,"planned_end":end,
                "latest_revision":rev,"revision_count":rev+1,"row_count":n,"first":stamps[0],"last":stamps[-1]}
        # Return metadata, never the provider digest or any raw prices.
        r={"schema":SCHEMA,"lane":FIXTURE if fixture else LOCAL,"scope":"BOUNDED_GEOMETRY_QA_METADATA_ONLY",
            "rows":[out[k] for k in sorted(out)],"total_latest_rows":sum(x["row_count"] for x in out.values()),
            "formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}
        r["metadata_sha256"]=_sha(r)
        validate_metadata(r,fixture=fixture)
        return r
