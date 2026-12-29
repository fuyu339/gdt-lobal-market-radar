"""User-controlled Windows-local Twelve Data collector, separate from Dot.

Stdlib only. Default/offline plan never authenticates. Real collection needs
local Windows console, user-reviewed paid-free entitlement and data rights,
an exact private storage root and explicit interactive acceptance; no account
creation, auto-start, environment/argv credential, export or cloud handoff.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from hashlib import sha256
import argparse
import getpass
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3
import ssl
import stat
import sys
from urllib.parse import urlencode
import warnings

from .twelve_data_bounded import CORE, METADATA_SYMBOLS, ENDPOINT, CUT, PERIOD, ROW_LIMIT, windows
from .twelve_data_transport import FixtureTransport, _fixture_fetch, _safe_qa, _sha
from .windows_twelve_network_guard import require_no_configured_proxy

HOST="api.twelvedata.com"
PORT=443
MINUTE_LIMIT=7
DAY_LIMIT=790
MAX_RESPONSE_BYTES=8*1024*1024
LANE_LOCAL="WINDOWS_USER_LOCAL_PRIVATE_QA"
LANE_FIXTURE="SYNTHETIC_OFFLINE_ONLY"
DB_NAME="twelve-private.sqlite3"
LOCK_NAME="twelve-private.lock"
ROOT=Path(__file__).resolve().parents[2]
INTERVALS=("1day","1h","4h")
UTC=timezone.utc
DENIED_NAMES=frozenset(("pages","gh-pages","_site","public","docs","site","library","chatgpt-library",
    "backups","backup","artifacts","results","reports","onedrive","dropbox","google drive","icloud drive","shared"))
SAFE_STOP_CODES=frozenset(("SOURCE_QUOTA_STOP","SOURCE_TRANSPORT_BLOCKED","SAFE_BINDING_VALUE_UNAVAILABLE",
    "SOURCE_REDIRECT_BLOCKED","SOURCE_HTTP_BLOCKED","SOURCE_BODY_LIMIT_EXCEEDED","SOURCE_JSON_INVALID",
    "SOURCE_RESPONSE_QA_INVALID","SOURCE_METADATA_OR_ROW_COUNT_INVALID","DAILY_DATE_OUTSIDE_PROSPECTIVE_QA_WINDOW",
    "INTRADAY_TIMESTAMP_OUTSIDE_PROSPECTIVE_QA_WINDOW","DUPLICATE_OR_CONFLICTING_TIMESTAMP",
    "OHLC_ABSENT_OR_NONNUMERIC","OHLC_ENVELOPE_INVALID","INTRADAY_OUTPUT_CLOCK_CONFLICT",
    "DUPLICATE_TIMESTAMP_ACROSS_WINDOWS","SOURCE_STORAGE_ATOMIC_FAILURE","FIXTURE_WINDOW_MISSING_OR_INVALID","FIXTURE_RESPONSE_INVALID",
    "LOCAL_ATTEMPT_CLOCK_REVERSED","SOURCE_AUTHORIZATION_STOP_AFTER_REQUEST",
    "LOCAL_PROXY_CONFIGURED_STOP","LOCAL_PROXY_CONFIGURATION_UNVERIFIED","PROBE_PLAN_OR_QUOTA_UNVERIFIED",
    "PROBE_SYMBOL_METADATA_UNVERIFIED","PROBE_EARLIEST_METADATA_UNVERIFIED","PROBE_METADATA_RESPONSE_BLOCKED"))
ACCEPTANCE_FLAGS=(
    "user_explicitly_authorizes_this_local_collection",
    "basic_free_plan_entitlement_verified_no_charge",
    "official_private_historical_research_license_verified",
    "upstream_quote_and_batch_download_rights_verified",
    "provider_output_clock_contract_verified",
    "local_private_storage_permission_and_acl_verified",
    "retention_and_all_copies_deletion_control_verified",
    "no_ai_model_training_or_cloud_processing",
    "no_public_report_daily_radar_or_redistribution",
    "no_unapproved_data_handoff_or_uncontrolled_backup",
    "single_account_shared_local_quota_root_confirmed",
)
EVIDENCE_FIELDS=("account_entitlement_evidence_sha256","data_license_evidence_sha256",
                 "output_clock_evidence_sha256","retention_control_evidence_sha256")

CLI_REASON_CODES=frozenset(('ACCEPTANCE_CLOCK_INVALID', 'DUPLICATE_TIMESTAMP_ACROSS_WINDOWS', 'EXISTING_ABSOLUTE_PRIVATE_ROOT_REQUIRED', 'INERT_JSON_FIXTURE_REQUIRED', 'INTRADAY_OUTPUT_CLOCK_CONFLICT', 'LOCAL_ACCEPTANCE_EVIDENCE_OR_AUTHORIZATION_MISSING', 'LOCAL_ACCEPTANCE_FILE_LIMIT', 'LOCAL_ACCEPTANCE_JSON_INVALID', 'LOCAL_ACCEPTANCE_MUST_BE_IN_PRIVATE_ROOT', 'LOCAL_ACCEPTANCE_NOT_CURRENT', 'LOCAL_ACCEPTANCE_PRIVATE_ROOT_MISMATCH', 'LOCAL_ACCEPTANCE_PROVIDER_PLAN_INVALID', 'LOCAL_ACCEPTANCE_SCHEMA_INVALID', 'LOCAL_ACCEPTANCE_SCOPE_INVALID', 'LOCAL_ACCEPTANCE_SYMBOL_INTERVAL_NOT_APPROVED', 'LOCAL_ATTEMPT_CLOCK_REVERSED', 'LOCAL_CREDENTIAL_INPUT_ABORTED', 'LOCAL_CREDENTIAL_UNAVAILABLE', 'LOCAL_EXPLICIT_COLLECTION_DECLINED', 'LOCAL_EXPLICIT_PROBE_DECLINED', 'LOCAL_PRIVATE_FIXED_DRIVE_UNVERIFIED', 'LOCAL_PROBE_STEP_UNAPPROVED', 'LOCAL_PROBE_SYMBOL_UNAPPROVED', 'LOCAL_REQUEST_OUTSIDE_FROZEN_WINDOWS', 'LOCAL_RESERVED_QUOTA_STOP', 'LOCAL_WINDOWS_INTERACTIVE_CONSOLE_REQUIRED', 'PRIVATE_BAR_IDENTITY_MISMATCH', 'PRIVATE_COLLECTOR_ALREADY_RUNNING_OR_LOCK_UNAVAILABLE', 'PRIVATE_DB_ACCESS_UNSAFE', 'PRIVATE_DB_CHANGED_BEFORE_OPEN', 'PRIVATE_DB_INTEGRITY_BLOCKED', 'PRIVATE_DB_JOURNAL_MODE_BLOCKED', 'PRIVATE_DB_REPARSE_OR_NONFILE_REFUSED', 'PRIVATE_DB_REPARSE_REFUSED', 'PRIVATE_DB_SCHEMA_IDENTITY_BLOCKED', 'PRIVATE_DB_SCHEMA_VERSION_MISMATCH', 'PRIVATE_LOCK_ACCESS_UNSAFE', 'PRIVATE_LOCK_IDENTITY_CHANGED', 'PRIVATE_LOCK_OPEN_REFUSED', 'PRIVATE_LOCK_OS_UNSUPPORTED', 'PRIVATE_LOCK_REPARSE_REFUSED', 'PRIVATE_PAGE_HASH_MISMATCH', 'PRIVATE_PAGE_PROVENANCE_INVALID', 'PRIVATE_ROOT_FIXTURE_MODE_UNSAFE', 'PRIVATE_ROOT_GIT_MARKER_UNVERIFIED', 'PRIVATE_ROOT_GIT_OR_WORKTREE_REFUSED', 'PRIVATE_ROOT_LINK_OR_REPARSE_REFUSED', 'PRIVATE_ROOT_OUTSIDE_REPOSITORY_REQUIRED', 'PRIVATE_ROOT_PUBLIC_OR_UNCONTROLLED_SYNC_REFUSED', 'REAL_PRIVATE_ROOT_WINDOWS_ONLY', 'REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY', 'REGULAR_LOCAL_ACCEPTANCE_FILE_REQUIRED', 'SAFE_BINDING_VALUE_UNAVAILABLE', 'SOURCE_AUTHORIZATION_STOP_AFTER_REQUEST', 'SOURCE_BODY_LIMIT_EXCEEDED', 'SOURCE_HTTP_BLOCKED', 'SOURCE_JSON_INVALID', 'SOURCE_QUOTA_STOP', 'SOURCE_REDIRECT_BLOCKED', 'SOURCE_STORAGE_ATOMIC_FAILURE', 'SOURCE_TRANSPORT_BLOCKED', 'SYNTHETIC_REAL_LANE_MIX_REFUSED', 'UTC_CLOCK_REQUIRED'))


def _aware(value):
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("UTC_CLOCK_REQUIRED")
    return value.astimezone(UTC)

def _canonical(value):return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()

def _hash(value):return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value) is not None

def _parse_date(value):
    try:return _aware(datetime.fromisoformat(value))
    except (TypeError,ValueError,OverflowError):raise ValueError("ACCEPTANCE_CLOCK_INVALID") from None

def _us(t):return int(_aware(t).timestamp()*1_000_000)


def acceptance_template():
    """No credentials or personal identifiers. Fill only after actual review."""
    return {"schema":"GDT-WINDOWS-TWELVE-LOCAL-1","provider":ENDPOINT,"plan":"BASIC_FREE_ONLY",
            "private_root_absolute":"REPLACE_WITH_EXISTING_LOCAL_PRIVATE_ROOT",
            "approved_symbols":[],"approved_intervals":[],
            "accepted_at_utc":"REPLACE_WITH_ACTUAL_AWARE_TIMESTAMP",
            "verified_until_utc":"REPLACE_WITH_ACTUAL_ENTITLEMENT_EXPIRY",
            **{k:"" for k in EVIDENCE_FIELDS},**{k:False for k in ACCEPTANCE_FLAGS}}


def _check_acceptance(a,root,now,symbol=None,interval=None):
    if not isinstance(a,dict) or set(a)!=set(acceptance_template()):
        raise PermissionError("LOCAL_ACCEPTANCE_SCHEMA_INVALID")
    if a["schema"]!="GDT-WINDOWS-TWELVE-LOCAL-1" or a["provider"]!=ENDPOINT or a["plan"]!="BASIC_FREE_ONLY":
        raise PermissionError("LOCAL_ACCEPTANCE_PROVIDER_PLAN_INVALID")
    if not all(a[k] is True for k in ACCEPTANCE_FLAGS) or not all(_hash(a[k]) for k in EVIDENCE_FIELDS):
        raise PermissionError("LOCAL_ACCEPTANCE_EVIDENCE_OR_AUTHORIZATION_MISSING")
    now=_aware(now);start=_parse_date(a["accepted_at_utc"]);end=_parse_date(a["verified_until_utc"])
    if not start<=now<=end:raise PermissionError("LOCAL_ACCEPTANCE_NOT_CURRENT")
    p=a["private_root_absolute"]
    if not isinstance(p,str) or not Path(p).is_absolute() or Path(p).resolve()!=root:
        raise PermissionError("LOCAL_ACCEPTANCE_PRIVATE_ROOT_MISMATCH")
    ss,ii=a["approved_symbols"],a["approved_intervals"]
    if (not isinstance(ss,list) or not ss or not all(isinstance(v,str) and v in CORE for v in ss)
        or len(set(ss))!=len(ss) or not isinstance(ii,list) or not ii
        or not all(isinstance(v,str) and v in INTERVALS for v in ii) or len(set(ii))!=len(ii)):
        raise PermissionError("LOCAL_ACCEPTANCE_SCOPE_INVALID")
    if symbol is not None and (symbol not in ss or interval not in ii):
        raise PermissionError("LOCAL_ACCEPTANCE_SYMBOL_INTERVAL_NOT_APPROVED")


def _is_link_or_reparse(path):
    if path.is_symlink():return True
    try:info=path.lstat()
    except FileNotFoundError:return False
    return bool(getattr(info,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))


def _is_windows():return os.name=="nt"


def _windows_fixed_local_drive(p):
    # Reject UNC/network/mapped/removable drives before real storage. This
    # is a local filesystem check, not a claim about sync or user ACLs.
    if not _is_windows() or not p.drive or p.drive.startswith(("\\","//")):
        return False
    try:
        import ctypes
        fn=ctypes.windll.kernel32.GetDriveTypeW
        fn.argtypes=[ctypes.c_wchar_p];fn.restype=ctypes.c_uint
        return fn(str(p.anchor))==3
    except (AttributeError,OSError,TypeError):return False


def _private_root(path,*,fixture=False):
    original=Path(path)
    if not original.is_absolute() or ".." in original.parts:
        raise PermissionError("EXISTING_ABSOLUTE_PRIVATE_ROOT_REQUIRED")
    if any(_is_link_or_reparse(a) for a in (original,*original.parents)):
        raise PermissionError("PRIVATE_ROOT_LINK_OR_REPARSE_REFUSED")
    p=original.resolve()
    if not p.is_dir() or p.is_relative_to(ROOT):
        raise PermissionError("PRIVATE_ROOT_OUTSIDE_REPOSITORY_REQUIRED")
    for a in (p,*p.parents):
        marker=a/".git"
        if _is_link_or_reparse(marker) or (marker.exists() and not marker.is_dir()):
            raise PermissionError("PRIVATE_ROOT_GIT_OR_WORKTREE_REFUSED")
        if marker.is_dir():
            try:nonempty=next(marker.iterdir(),None) is not None
            except OSError:raise PermissionError("PRIVATE_ROOT_GIT_MARKER_UNVERIFIED") from None
            if nonempty:raise PermissionError("PRIVATE_ROOT_GIT_OR_WORKTREE_REFUSED")
        if (a/"HEAD").is_file() and (a/"objects").is_dir() and ((a/"refs").is_dir() or (a/"config").is_file()):
            raise PermissionError("PRIVATE_ROOT_GIT_OR_WORKTREE_REFUSED")
        n=a.name.lower()
        if (n in DENIED_NAMES or n.startswith(("onedrive -","icloud","gdt-library"))
            or any((a/m).exists() or _is_link_or_reparse(a/m) for m in (".nojekyll","CNAME","_config.yml",".github"))):
            raise PermissionError("PRIVATE_ROOT_PUBLIC_OR_UNCONTROLLED_SYNC_REFUSED")
    if fixture is not True:
        if not _is_windows():raise PermissionError("REAL_PRIVATE_ROOT_WINDOWS_ONLY")
        if not _windows_fixed_local_drive(p):raise PermissionError("LOCAL_PRIVATE_FIXED_DRIVE_UNVERIFIED")
    if os.name!="nt":
        info=p.stat()
        if stat.S_IMODE(info.st_mode)!=0o700 or info.st_uid!=os.geteuid():
            raise PermissionError("PRIVATE_ROOT_FIXTURE_MODE_UNSAFE")
    # Windows ACL cannot be independently verified by POSIX mode. Local
    # user acceptance requires checking actual ACL and backup/delete control.
    for suffix in ("","-journal","-wal","-shm"):
        f=p/(DB_NAME+suffix)
        if _is_link_or_reparse(f) or (f.exists() and not f.is_file()):
            raise PermissionError("PRIVATE_DB_REPARSE_OR_NONFILE_REFUSED")
    return p


def _read_acceptance(path):
    p=Path(path)
    if not p.is_file() or any(_is_link_or_reparse(a) for a in (p,*p.parents)):
        raise PermissionError("REGULAR_LOCAL_ACCEPTANCE_FILE_REQUIRED")
    if p.stat().st_size>65536:raise ValueError("LOCAL_ACCEPTANCE_FILE_LIMIT")
    try:
        def unique(pairs):
            d={}
            for k,v in pairs:
                if k in d:raise ValueError
                d[k]=v
            return d
        return json.loads(p.read_bytes(),object_pairs_hook=unique)
    except (ValueError,UnicodeError,TypeError):raise ValueError("LOCAL_ACCEPTANCE_JSON_INVALID") from None


def _windows_lock(fd):
    # Windows implementation is actual OS lock only on Windows. Nonblocking
    # byte-range lock requires one byte and seek to its start. The persistent
    # inode/filesystem object is never unlinked.
    import msvcrt
    if os.fstat(fd).st_size==0:
        os.lseek(fd,0,os.SEEK_SET);os.write(fd,b"\0");os.fsync(fd)
    os.lseek(fd,0,os.SEEK_SET)
    try:msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
    except OSError:raise RuntimeError("PRIVATE_COLLECTOR_ALREADY_RUNNING_OR_LOCK_UNAVAILABLE") from None


@contextmanager
def _lock(root,*,fixture=False):
    path=root/LOCK_NAME
    if _is_link_or_reparse(path):raise PermissionError("PRIVATE_LOCK_REPARSE_REFUSED")
    flags=os.O_CREAT|os.O_RDWR|getattr(os,"O_BINARY",0)|getattr(os,"O_NOINHERIT",0)|getattr(os,"O_CLOEXEC",0)
    if os.name!="nt":
        if fixture is not True or not hasattr(os,"O_NOFOLLOW"):
            raise PermissionError("PRIVATE_LOCK_OS_UNSUPPORTED")
        flags|=os.O_NOFOLLOW
    try:fd=os.open(path,flags,0o600)
    except OSError:raise PermissionError("PRIVATE_LOCK_OPEN_REFUSED") from None
    try:
        st=os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or _is_link_or_reparse(path)):
            raise PermissionError("PRIVATE_LOCK_ACCESS_UNSAFE")
        if os.name=="nt":_windows_lock(fd)
        else:
            if stat.S_IMODE(st.st_mode)!=0o600 or st.st_uid!=os.geteuid():
                raise PermissionError("PRIVATE_LOCK_ACCESS_UNSAFE")
            try:
                import fcntl
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except (ImportError,OSError):raise RuntimeError("PRIVATE_COLLECTOR_ALREADY_RUNNING_OR_LOCK_UNAVAILABLE") from None
        linked=path.lstat()
        if _is_link_or_reparse(path) or (st.st_dev,st.st_ino)!=(linked.st_dev,linked.st_ino):
            raise PermissionError("PRIVATE_LOCK_IDENTITY_CHANGED")
        yield
    finally:
        # OS releases on close or process death; never unlink lock path.
        os.close(fd)


SCHEMA="""
create table if not exists meta (key text primary key,value text not null);
create table if not exists attempts (
    id integer primary key, requested_us integer not null,
    symbol text not null, interval text not null, window_id text not null,
    outcome text not null
);
create index if not exists idx_attempt_time on attempts(requested_us);
create table if not exists pages (
    window_id text not null, revision integer not null check(revision>=0),
    symbol text not null, interval text not null,
    start_date text not null, end_date text not null,
    observed_at_utc text not null, data_sha256 text not null,
    row_count integer not null check(row_count>0 and row_count<=5000),
    primary key(window_id,revision)
);
create table if not exists bar_identity (
    symbol text not null, interval text not null, stamp text not null,
    window_id text not null, primary key(symbol,interval,stamp)
);
create table if not exists bars (
    window_id text not null, revision integer not null, stamp text not null,
    open text not null, high text not null, low text not null, close text not null,
    primary key(window_id,revision,stamp),
    foreign key(window_id,revision) references pages(window_id,revision)
);
"""


@contextmanager
def _db(root,lane):
    p=root/DB_NAME
    if _is_link_or_reparse(p):raise PermissionError("PRIVATE_DB_REPARSE_REFUSED")
    # Reserve an owner-private file before SQLite creates it. No truncate.
    if not p.exists():
        flags=os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOINHERIT",0)|getattr(os,"O_NOFOLLOW",0)
        try:os.close(os.open(p,flags,0o600))
        except FileExistsError:raise PermissionError("PRIVATE_DB_CHANGED_BEFORE_OPEN") from None
    st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or _is_link_or_reparse(p):
        raise PermissionError("PRIVATE_DB_ACCESS_UNSAFE")
    if os.name!="nt" and (stat.S_IMODE(st.st_mode)!=0o600 or st.st_uid!=os.geteuid()):
        raise PermissionError("PRIVATE_DB_ACCESS_UNSAFE")
    conn=sqlite3.connect(p,timeout=5,isolation_level=None)
    try:
        conn.execute("pragma foreign_keys=ON");conn.execute("pragma trusted_schema=OFF")
        conn.execute("pragma synchronous=FULL")
        # Refuse a wrong-lane or unknown SQLite database before schema writes
        # or journal conversion; a brand-new/empty interrupted initialization
        # may be initialized safely in one transaction.
        objects=set(conn.execute("select name,type from sqlite_schema where name not like 'sqlite_%'"))
        app_id=conn.execute("pragma application_id").fetchone()[0]
        expected={("meta","table"),("attempts","table"),("idx_attempt_time","index"),
                  ("pages","table"),("bar_identity","table"),("bars","table")}
        if objects:
            if objects!=expected or app_id!=1195656276:
                raise ValueError("PRIVATE_DB_SCHEMA_IDENTITY_BLOCKED")
            metadata=dict(conn.execute("select key,value from meta"))
            if metadata.get("lane")!=lane:raise PermissionError("SYNTHETIC_REAL_LANE_MIX_REFUSED")
            if metadata!={"lane":lane,"version":"1"}:raise ValueError("PRIVATE_DB_SCHEMA_VERSION_MISMATCH")
        elif app_id!=0:raise ValueError("PRIVATE_DB_SCHEMA_IDENTITY_BLOCKED")
        if conn.execute("pragma quick_check").fetchone()!=("ok",) or conn.execute("pragma foreign_key_check").fetchone() is not None:
            raise ValueError("PRIVATE_DB_INTEGRITY_BLOCKED")
        if conn.execute("pragma journal_mode=DELETE").fetchone()!=("delete",):
            raise RuntimeError("PRIVATE_DB_JOURNAL_MODE_BLOCKED")
        if not objects:
            with _transaction(conn):
                conn.execute("pragma application_id=1195656276")
                for stmt in SCHEMA.split(";"):
                    if stmt.strip():conn.execute(stmt)
                conn.execute("insert into meta values ('lane',?)",(lane,))
                conn.execute("insert into meta values ('version','1')")
        yield conn
    finally:conn.close()


@contextmanager
def _transaction(c):
    c.execute("begin immediate")
    try:
        yield
        c.execute("commit")
    except BaseException:
        if c.in_transaction:c.execute("rollback")
        raise


def _attempt_registered(c,symbol,interval,wid,now):
    stamp=_us(now)
    with _transaction(c):
        last=c.execute("select max(requested_us) from attempts").fetchone()[0]
        if last is not None and stamp<last:raise ValueError("LOCAL_ATTEMPT_CLOCK_REVERSED")
        recent=c.execute("select count(*) from attempts where requested_us>?",(stamp-60_000_000,)).fetchone()[0]
        daily=c.execute("select count(*) from attempts where requested_us>?",(stamp-86_400_000_000,)).fetchone()[0]
        if recent>=MINUTE_LIMIT or daily>=DAY_LIMIT:raise RuntimeError("LOCAL_RESERVED_QUOTA_STOP")
        cur=c.execute("insert into attempts(requested_us,symbol,interval,window_id,outcome) values (?,?,?,?,?)",(stamp,symbol,interval,wid,"PENDING"))
        return cur.lastrowid


def _attempt(c,w,now):
    return _attempt_registered(c,w.symbol,w.interval,_sha(asdict(w)),now)

def _mark_stop(c,attempt,code):
    with _transaction(c):
        c.execute("update attempts set outcome=? where id=? and outcome='PENDING'",(code,attempt))


def _rows(raw,w):
    if isinstance(raw,dict) and raw.get("status")=="error":
        code=raw.get("code")
        if type(code) in (int,str) and str(code)=="429":raise RuntimeError("SOURCE_QUOTA_STOP")
        if type(code) in (int,str) and str(code) in ("401","403"):raise RuntimeError("SAFE_BINDING_VALUE_UNAVAILABLE")
        raise RuntimeError("SOURCE_HTTP_BLOCKED")
    if w.interval!="1day" and isinstance(raw,dict) and isinstance(raw.get("meta"),dict):
        m=raw["meta"]
        if "timezone" in m and m["timezone"] not in ("UTC","Etc/UTC"):
            raise ValueError("INTRADAY_OUTPUT_CLOCK_CONFLICT")
    # Reuse original bounded QA; it verifies every timestamp before any OHLC.
    _safe_qa(raw,w)
    rows=[(r["datetime"],*(str(Decimal(str(r[k]))) for k in ("open","high","low","close"))) for r in raw["values"]]
    rows.sort()
    return rows


def _persist(c,w,rows,now,attempt):
    wid=_sha(asdict(w));digest=_sha(rows)
    with _transaction(c):
        old=c.execute("select revision,data_sha256 from pages where window_id=? order by revision desc limit 1",(wid,)).fetchone()
        if old and old[1]==digest:
            c.execute("update attempts set outcome='SUCCESS_SAME' where id=? and outcome='PENDING'",(attempt,));return
        rev=old[0]+1 if old else 0
        c.execute("insert into pages values(?,?,?,?,?,?,?,?,?)",(wid,rev,w.symbol,w.interval,w.start_date,w.end_date,_aware(now).isoformat(),digest,len(rows)))
        for row in rows:
            existing=c.execute("select window_id from bar_identity where symbol=? and interval=? and stamp=?",(w.symbol,w.interval,row[0])).fetchone()
            if existing and existing[0]!=wid:raise ValueError("DUPLICATE_TIMESTAMP_ACROSS_WINDOWS")
            if not existing:c.execute("insert into bar_identity values(?,?,?,?)",(w.symbol,w.interval,row[0],wid))
            c.execute("insert into bars values(?,?,?,?,?,?,?)",(wid,rev,*row))
        c.execute("update attempts set outcome='SUCCESS' where id=? and outcome='PENDING'",(attempt,))


def _aggregate(c):
    # Do not expose raw rows, observed timestamps, source metadata or digests.
    pages=c.execute("select count(distinct window_id),count(*) from pages").fetchone()
    latest=c.execute("select coalesce(sum(p.row_count),0) from pages p where revision=(select max(q.revision) from pages q where q.window_id=p.window_id)").fetchone()[0]
    counts=dict(c.execute("select outcome,count(*) from attempts group by outcome").fetchall())
    return {"completed_windows":pages[0],"page_revisions":pages[1],"latest_geometry_rows":latest,"attempt_outcomes":counts,
            "quote":"SINGLE_SOURCE_COMPOSITE_OHLC_NOT_VERIFIED_BID_ASK","daily_close":"SOURCE_NATIVE_NOT_VERIFIED_NY17",
            "calendar":"UNKNOWN","actual_historical_known_at":"UNKNOWN","formal_OHLC":False,"formal_research":False,
            "B_daily_radar":False,"C_publication":False,"M5":"LOCKED","actual_fill":"NOT_RUN","actual_cost":"NOT_RUN"}


def _request_target(w):
    # Fixed provider path. Prohibit unregistered intervals, symbols, dates,
    # implicit latest, metadata/current price and arbitrary URLs.
    if w.symbol not in CORE or w not in windows(w.symbol,w.interval):
        raise PermissionError("LOCAL_REQUEST_OUTSIDE_FROZEN_WINDOWS")
    return "/time_series?"+urlencode(w.parameters())


def _verified_tls_context():
    # create_default_context() honors SSLKEYLOGFILE on some Python versions.
    # Do not write TLS key material, even if that environment variable exists.
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode=ssl.CERT_REQUIRED
    context.check_hostname=True
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    return context


_LIVE_CAPABILITY=object()


class _WindowsHttps:
    """Only local interactive Windows collector may instantiate this.

    This is not a cloud adapter. Direct TLS on the user's own Windows network
    uses no ambient proxy, URL credential, redirect or debug log. If their
    environment requires a proxy, stop; don't bypass any network controls.
    """
    def __init__(self,capability,secret,acceptance,root):
        if not _is_windows() or capability is not _LIVE_CAPABILITY:
            raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
        if not isinstance(secret,str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}",secret):
            raise PermissionError("LOCAL_CREDENTIAL_UNAVAILABLE")
        self._secret=secret
        self._acceptance=acceptance
        self._root=root

    def fetch(self,w,now):
        if not _is_windows() or not self._secret:raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
        _check_acceptance(self._acceptance,self._root,now,w.symbol,w.interval)
        target=_request_target(w)
        require_no_configured_proxy()
        # http.client has no automatic redirect, cookies or proxy use. This
        # reads no user proxy credential or token file/environment variable.
        conn=None
        try:
            conn=http.client.HTTPSConnection(HOST,PORT,timeout=20,context=_verified_tls_context())
            conn.set_debuglevel(0)
            conn.request("GET",target,headers={"Authorization":"apikey "+self._secret,"Accept":"application/json","User-Agent":"GDT-Windows-Local-Research"})
            with conn.getresponse() as response:
                status=response.status
                if status==429:raise RuntimeError("SOURCE_QUOTA_STOP")
                if status in (401,403):raise RuntimeError("SAFE_BINDING_VALUE_UNAVAILABLE")
                if 300<=status<400:raise RuntimeError("SOURCE_REDIRECT_BLOCKED")
                if status!=200:raise RuntimeError("SOURCE_HTTP_BLOCKED")
                body=response.read(MAX_RESPONSE_BYTES+1)
        except (http.client.HTTPException,TimeoutError,OSError,ssl.SSLError):
            # External exceptions can include values or connection details.
            raise RuntimeError("SOURCE_TRANSPORT_BLOCKED") from None
        finally:
            if conn is not None:conn.close()
        if len(body)>MAX_RESPONSE_BYTES:raise ValueError("SOURCE_BODY_LIMIT_EXCEEDED")
        try:
            def unique(pairs):
                out={}
                for k,v in pairs:
                    if k in out:raise ValueError
                    out[k]=v
                return out
            return json.loads(body,object_pairs_hook=unique,parse_int=str,parse_float=str,
                              parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        except (ValueError,UnicodeError,TypeError):raise ValueError("SOURCE_JSON_INVALID") from None

    def close(self):self._secret=None


def _verify_window(c,w):
    wid=_sha(asdict(w))
    revisions=c.execute("select revision,symbol,interval,start_date,end_date,data_sha256,row_count from pages where window_id=? order by revision",(wid,)).fetchall()
    for i,(rev,symbol,interval,start,end,digest,count) in enumerate(revisions):
        if (rev!=i or (symbol,interval,start,end)!=(w.symbol,w.interval,w.start_date,w.end_date)
            or not _hash(digest)):
            raise ValueError("PRIVATE_PAGE_PROVENANCE_INVALID")
        rows=c.execute("select stamp,open,high,low,close from bars where window_id=? and revision=? order by stamp",(wid,rev)).fetchall()
        if len(rows)!=count or _sha(rows)!=digest:
            raise ValueError("PRIVATE_PAGE_HASH_MISMATCH")
        # Validate persisted historic timestamps using the same immutable
        # planner/QA before reusing any row. No report data emitted.
        raw={"status":"ok","meta":{"symbol":symbol,"interval":interval},
             "values":[dict(zip(("datetime","open","high","low","close"),row)) for row in rows]}
        _safe_qa(raw,w)
        for row in rows:
            if c.execute("select window_id from bar_identity where symbol=? and interval=? and stamp=?",(symbol,interval,row[0])).fetchone()!=(wid,):
                raise ValueError("PRIVATE_BAR_IDENTITY_MISMATCH")
    return bool(revisions)


def _safe_code(e):
    if isinstance(e,sqlite3.Error):return "SOURCE_STORAGE_ATOMIC_FAILURE"
    if type(e) in (ValueError,RuntimeError,PermissionError):
        text=str(e)
        if text in SAFE_STOP_CODES:return text
    return "SOURCE_RESPONSE_QA_INVALID"


def _run(root,*,symbol,interval,fixture,transport,clock,acceptance=None,refresh=False):
    if fixture is True:
        if type(transport) is not FixtureTransport:raise ValueError("INERT_JSON_FIXTURE_REQUIRED")
        lane=LANE_FIXTURE
    else:
        if not _is_windows() or type(transport) is not _WindowsHttps:
            raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
        lane=LANE_LOCAL
        _check_acceptance(acceptance,root,clock(),symbol,interval)
    planned=windows(symbol,interval)
    with _lock(root,fixture=fixture),_db(root,lane) as c:
        for w in planned:
            now=_aware(clock())
            if fixture is not True:_check_acceptance(acceptance,root,now,w.symbol,w.interval)
            _request_target(w)  # validate before charging or request
            if _verify_window(c,w) and not refresh:continue
            # Attempt commits before any fixture/network activity; a killed
            # process leaves PENDING counted. No automatic wait/retry.
            attempt=_attempt(c,w,now)
            try:
                raw=_fixture_fetch(transport,w) if fixture is True else transport.fetch(w,now)
                received=_aware(clock())
                if received<now:raise ValueError("LOCAL_ATTEMPT_CLOCK_REVERSED")
                if fixture is not True:
                    try:_check_acceptance(acceptance,root,received,w.symbol,w.interval)
                    except PermissionError:raise RuntimeError("SOURCE_AUTHORIZATION_STOP_AFTER_REQUEST") from None
                rows=_rows(raw,w)
                _persist(c,w,rows,received,attempt)
            except Exception as e:
                code=_safe_code(e)
                # If storage itself fails, PENDING remains counted. No
                # fabricated success, raw exception, response or secret.
                try:_mark_stop(c,attempt,code)
                except sqlite3.Error:raise RuntimeError("SOURCE_STORAGE_ATOMIC_FAILURE") from None
                raise RuntimeError(code) from None
        return {"status":"COMPLETE_BOUNDED_GEOMETRY_QA_ONLY","lane":lane,**_aggregate(c)}


def collect_fixture(root,*,symbol,interval,transport,clock=None,refresh=False):
    """Independent offline test entry, inert JSON only, no real network/secret."""
    root=_private_root(Path(root),fixture=True)
    return _run(root,symbol=symbol,interval=interval,fixture=True,transport=transport,
                clock=clock or (lambda:datetime.now(UTC)),refresh=refresh)


def _local_secret():
    if not _is_windows() or not sys.stdin.isatty() or not sys.stderr.isatty():
        raise PermissionError("LOCAL_WINDOWS_INTERACTIVE_CONSOLE_REQUIRED")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            return getpass.getpass("Twelve Data API key (local only; never echoed): ")
    except (getpass.GetPassWarning,EOFError,KeyboardInterrupt):
        raise PermissionError("LOCAL_CREDENTIAL_INPUT_ABORTED") from None


def plan_summary():
    return {"status":"OFFLINE_PLAN_ONLY","provider":ENDPOINT,"plan":"BASIC_FREE_ONLY",
            "symbols":list(CORE),"intervals":list(INTERVALS),"M5":"LOCKED",
            "cutoff_exclusive_utc":CUT.isoformat(),"windows":[{"symbol":s,"interval":i,"count":len(windows(s,i)),
            "first_start":windows(s,i)[0].start_date,"last_end":windows(s,i)[-1].end_date} for s in CORE for i in INTERVALS],
            "local_reserved_attempts_per_minute":MINUTE_LIMIT,"local_reserved_attempts_rolling24h":DAY_LIMIT,
            "real_network":"NOT_RUN","formal_OHLC":False,"formal_research":False}


def _status_only(root):
    p=root/DB_NAME
    if not p.exists():return {"status":"NOT_STARTED","M5":"LOCKED"}
    with _lock(root):
        if _is_link_or_reparse(p) or not p.is_file():raise PermissionError("PRIVATE_DB_REPARSE_REFUSED")
        # mode=ro and query_only; never initialize/mutate a DB in status mode.
        db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=5,isolation_level=None)
        try:
            db.execute("pragma query_only=ON");db.execute("pragma trusted_schema=OFF")
            objects=set(db.execute("select name,type from sqlite_schema where name not like 'sqlite_%'"))
            expected={("meta","table"),("attempts","table"),("idx_attempt_time","index"),("pages","table"),("bar_identity","table"),("bars","table")}
            if objects!=expected or db.execute("pragma application_id").fetchone()[0]!=1195656276:
                raise ValueError("PRIVATE_DB_SCHEMA_IDENTITY_BLOCKED")
            if dict(db.execute("select key,value from meta"))!={"lane":LANE_LOCAL,"version":"1"}:
                raise PermissionError("SYNTHETIC_REAL_LANE_MIX_REFUSED")
            if db.execute("pragma quick_check").fetchone()!=("ok",) or db.execute("pragma foreign_key_check").fetchone() is not None:
                raise ValueError("PRIVATE_DB_INTEGRITY_BLOCKED")
            return {"status":"LOCAL_PRIVATE_AGGREGATE_ONLY",**_aggregate(db)}
        finally:db.close()


def _local_cli(args):
    if not _is_windows():raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
    root=_private_root(args.private_root)
    if args.action=="probe":
        from .windows_twelve_metadata_probe import local_probe
        return local_probe(root,args.symbol)
    if args.acceptance.resolve().parent!=root:raise PermissionError("LOCAL_ACCEPTANCE_MUST_BE_IN_PRIVATE_ROOT")
    a=_read_acceptance(args.acceptance)
    now=datetime.now(UTC)
    if args.action=="status":
        _check_acceptance(a,root,now)
        return _status_only(root)
    _check_acceptance(a,root,now,args.symbol,args.interval)
    require_no_configured_proxy()
    # Make the human affirm immediately on their local terminal. This does
    # not substitute for official source permission; actual evidence is theirs.
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise PermissionError("LOCAL_WINDOWS_INTERACTIVE_CONSOLE_REQUIRED")
    phrase="I AUTHORIZE LOCAL PRIVATE HISTORICAL COLLECTION"
    if input("Review official entitlement, license, deletion controls and bounded plan; type "+phrase+" to continue: ").strip()!=phrase:
        raise PermissionError("LOCAL_EXPLICIT_COLLECTION_DECLINED")
    key=_local_secret()
    transport=None
    try:
        transport=_WindowsHttps(_LIVE_CAPABILITY,key,a,root)
        del key
        return _run(root,symbol=args.symbol,interval=args.interval,fixture=False,transport=transport,
                    clock=lambda:datetime.now(UTC),acceptance=a,refresh=args.refresh)
    finally:
        if transport is not None:transport.close()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action")
    sub.add_parser("plan")
    sub.add_parser("acceptance-template",help="Print blank local-only review template; contains no key.")
    q=sub.add_parser("probe",help="Local user-controlled metadata only, no price request.")
    q.add_argument("--private-root",required=True,type=Path)
    q.add_argument("--symbol",choices=METADATA_SYMBOLS,required=True)
    for action in ("collect","status"):
        q=sub.add_parser(action)
        q.add_argument("--private-root",required=True,type=Path)
        q.add_argument("--acceptance",required=True,type=Path)
        if action=="collect":
            q.add_argument("--symbol",choices=CORE,required=True)
            q.add_argument("--interval",choices=INTERVALS,required=True)
            q.add_argument("--refresh",action="store_true",help="Explicitly re-request bounded completed windows; preserve changed revisions.")
    args=p.parse_args(argv)
    try:
        result=acceptance_template() if args.action=="acceptance-template" else plan_summary() if args.action in (None,"plan") else _local_cli(args)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 2 if result.get("status","").startswith("METADATA_PROBE_STOPPED") else 0
    except (PermissionError,ValueError,RuntimeError,sqlite3.Error,EOFError,KeyboardInterrupt,OSError) as e:
        # No external exception text or paths. Fixed known codes only.
        text=str(e) if type(e) in (ValueError,RuntimeError,PermissionError) else ""
        # Only the explicitly enumerated internal reason codes are reportable.
        # Never allow a malicious provider/user string just by its shape.
        allowed=text in SAFE_STOP_CODES or text in CLI_REASON_CODES
        print(json.dumps({"status":"BLOCKED_OR_STOPPED","reason":text if allowed else "LOCAL_OPERATION_STOPPED","M5":"LOCKED"}))
        return 2


if __name__=="__main__":raise SystemExit(main())
