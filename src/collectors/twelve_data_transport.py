"""Opt-in private Twelve Data REST collection, fail closed by default.

No account/credential creation, CLI, ambient secret reads or default network.
An independently established scope and supported secret binding must precede
any real request; local fixture callables exercise the protocol without it.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path
import json, os, re, stat, tempfile
try:import fcntl
except ImportError:fcntl=None
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler
from .twelve_data_bounded import ENDPOINT, CORE, windows, qa_response

UTC=timezone.utc
# Local conservative usage ceilings, not a statement of actual vendor usage.
MINUTE_LIMIT=7
DAY_LIMIT=790
REPO_ROOT=Path(__file__).resolve().parents[2]


def _canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def _sha(value):return sha256(_canonical(value)).hexdigest()

def _aware(value):
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None:raise ValueError("UTC_CLOCK_REQUIRED")
    return value.astimezone(UTC)

def _parse(value):return _aware(datetime.fromisoformat(value))

def _hash(value):return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value) is not None


@dataclass(frozen=True)
class Scope:
    """Evidence identifiers refer to separately verified decisions, not self-grants."""
    account_entitlement_sha256:str
    data_license_sha256:str
    safe_secret_binding_sha256:str
    symbols:tuple[str,...]
    intervals:tuple[str,...]
    verified_until:datetime
    private_cloud_processing:bool=False
    automated_batch:bool=False
    private_retention:bool=False
    account_verified:bool=False
    license_verified:bool=False
    secret_binding_verified:bool=False
    retention_deletion_verified:bool=False
    allow_daily_radar:bool=False
    allow_publication:bool=False
    output_clock_contract_sha256:str=""
    output_clock_verified:bool=False
    user_authorization_sha256:str=""
    user_authorized:bool=False
    no_training_sha256:str=""
    ai_service_no_training_verified:bool=False
    retention_control_sha256:str=""
    retention_control_verified:bool=False
    platform_network_binding_sha256:str=""
    platform_network_binding_verified:bool=False
    secret_bound_https_origin:str=""
    private_output_root:str=""

    def check(self,window,now,*,fixture=False):
        if not all(_hash(x) for x in (self.account_entitlement_sha256,self.data_license_sha256,self.safe_secret_binding_sha256,self.output_clock_contract_sha256)):
            raise PermissionError("INDEPENDENT_SCOPE_PROOFS_MISSING")
        if not all(x is True for x in (self.account_verified,self.license_verified,self.secret_binding_verified,self.private_cloud_processing,self.automated_batch,self.private_retention,self.retention_deletion_verified,self.output_clock_verified)) or self.allow_daily_radar is not False or self.allow_publication is not False:
            raise PermissionError("ACCOUNT_LICENSE_SAFE_BINDING_OR_RETENTION_BLOCKED")
        if fixture is not True:
            if not all(_hash(x) for x in (self.user_authorization_sha256,self.no_training_sha256,self.retention_control_sha256,self.platform_network_binding_sha256)):
                raise PermissionError("REAL_ACTIVATION_PROOFS_MISSING")
            if (not all(x is True for x in (self.user_authorized,self.ai_service_no_training_verified,self.retention_control_verified,self.platform_network_binding_verified))
                or self.secret_bound_https_origin!=ENDPOINT or not isinstance(self.private_output_root,str)
                or not self.private_output_root or not Path(self.private_output_root).is_absolute()):
                raise PermissionError("REAL_ACTIVATION_USER_NO_TRAINING_RETENTION_OR_PLATFORM_BINDING_BLOCKED")
        if _aware(now)>_aware(self.verified_until):raise PermissionError("SCOPE_EXPIRED")
        if (window.symbol not in self.symbols or window.interval not in self.intervals
            or window.symbol not in CORE or window not in windows(window.symbol,window.interval)):
            raise PermissionError("HISTORICAL_WINDOW_OUTSIDE_APPROVED_PLAN")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def _fixture_request_geometry(window):
    """Synthetic request-shape evidence only, no executable HTTP request.

    The value is an invented fixed test placeholder. Do not pass a real
    credential here. Provider binding must supply its own verified restricted
    transport when such an adapter is separately approved and implemented.
    """
    if window.symbol not in CORE or window not in windows(window.symbol,window.interval):
        raise PermissionError("HISTORICAL_WINDOW_OUTSIDE_APPROVED_PLAN")
    return {"url":ENDPOINT+"/time_series?"+urlencode(window.parameters()),
            "headers":{"Authorization":"apikey SYNTHETIC_FIXTURE_ONLY","Accept":"application/json"},
            "redirect_allowed":False,"network":"NOT_RUN"}


class HttpTransport:
    """Intentionally dormant until a verified platform-bound adapter exists.

    No current supported domain-bound secret/network interface is established.
    Rather than create an ambient or direct proxy bypass, there is no network
    opener, no user-injectable real client, and no reading of a secret getter.
    Caller-provided booleans or hashes do not activate this transport. Future
    activation requires a separately reviewed actual platform integration
    that preserves existing network policy and exact HTTPS origin.
    """
    def __init__(self,*,enable=False,secret_getter=None):
        # Compatibility with the dormant preparation API: neither argument
        # grants network access; discard the getter without calling/storing.
        self.enabled=False

    def fetch(self,window,*,scope,now):
        if not isinstance(scope,Scope):raise PermissionError("INDEPENDENT_SCOPE_REQUIRED")
        scope.check(window,now)
        raise PermissionError("PLATFORM_DOMAIN_BOUND_TRANSPORT_NOT_IMPLEMENTED")


@dataclass(frozen=True)
class FixtureTransport:
    """Inert JSON fixture only. No arbitrary callable/client is executed."""
    payload:bytes


def _fixture_fetch(fixture,window):
    if type(fixture) is not FixtureTransport or type(fixture.payload) is not bytes:
        raise ValueError("INERT_JSON_FIXTURE_REQUIRED")
    if len(fixture.payload)>8*1024*1024:raise ValueError("FIXTURE_BODY_LIMIT_EXCEEDED")
    try:
        item=json.loads(fixture.payload)[_sha(asdict(window))]
        kind=item["kind"]
    except (KeyError,TypeError,ValueError,UnicodeError):
        raise ValueError("FIXTURE_WINDOW_MISSING_OR_INVALID") from None
    errors={"HTTP_429":"SOURCE_QUOTA_STOP","NETWORK_FAILURE":"SOURCE_TRANSPORT_BLOCKED",
            "INVALID_CREDENTIAL":"SAFE_BINDING_VALUE_UNAVAILABLE","REDIRECT":"SOURCE_REDIRECT_BLOCKED"}
    if not isinstance(kind,str):raise ValueError("FIXTURE_RESPONSE_INVALID")
    if kind in errors:raise RuntimeError(errors[kind])
    if kind!="OK" or not isinstance(item.get("response"),dict):raise ValueError("FIXTURE_RESPONSE_INVALID")
    return item["response"]


_QA_CODES=frozenset(("UNREGISTERED_WINDOW","SOURCE_METADATA_OR_ROW_COUNT_INVALID",
    "DAILY_DATE_OUTSIDE_PROSPECTIVE_QA_WINDOW","INTRADAY_TIMESTAMP_OUTSIDE_PROSPECTIVE_QA_WINDOW",
    "DUPLICATE_OR_CONFLICTING_TIMESTAMP","OHLC_ABSENT_OR_NONNUMERIC","OHLC_ENVELOPE_INVALID"))

def _safe_qa(response,window):
    # Unknown parser exceptions can include response values. Keep only
    # fixed reason codes; never propagate raw data or URL details in logs.
    try:return qa_response(response,window)
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as e:
        code=str(e) if type(e) is ValueError and str(e) in _QA_CODES else "SOURCE_RESPONSE_QA_INVALID"
        raise ValueError(code) from None


def _plan(symbol,interval):return [asdict(w) for w in windows(symbol,interval)]


_PAGES_DIRECTORY_NAMES=frozenset(("pages","gh-pages","_site","public","docs","site","library","chatgpt-library","backups","backup","artifacts","results","reports"))
_PAGES_MARKERS=(".nojekyll","CNAME","_config.yml",".github")

def _check_private_ancestry(path,root=REPO_ROOT):
    # Check unresolved ancestors first: resolve() alone hides symlink ancestry.
    p=Path(path).absolute()
    if ".." in p.parts or any(x.is_symlink() for x in (p,*p.parents)):
        raise ValueError("PRIVATE_CHECKPOINT_SYMLINK_ANCESTRY_REFUSED")
    p=p.resolve()
    if p.is_relative_to(Path(root).resolve()):
        raise ValueError("PRIVATE_CHECKPOINT_OUTSIDE_REPOSITORY_REQUIRED")
    for a in (p,*p.parents):
        marker=a/".git"
        # Managed scratch can contain a truly empty .git directory marker.
        # A real nonempty repository or linked worktree pointer is rejected,
        # even if the source checkout belongs to some other project.
        if marker.is_symlink() or (marker.exists() and not marker.is_dir()):
            raise ValueError("PRIVATE_CHECKPOINT_GIT_WORKTREE_REFUSED")
        if marker.is_dir():
            try:nonempty=next(marker.iterdir(),None) is not None
            except OSError:raise PermissionError("PRIVATE_CHECKPOINT_GIT_MARKER_UNVERIFIED") from None
            if nonempty:raise ValueError("PRIVATE_CHECKPOINT_GIT_WORKTREE_REFUSED")
        if (a/"HEAD").is_file() and (a/"objects").is_dir() and ((a/"refs").is_dir() or (a/"config").is_file()):
            raise ValueError("PRIVATE_CHECKPOINT_GIT_WORKTREE_REFUSED")
        if a.name.lower() in _PAGES_DIRECTORY_NAMES or any((a/m).exists() or (a/m).is_symlink() for m in _PAGES_MARKERS):
            raise ValueError("PRIVATE_CHECKPOINT_PAGES_OR_PUBLIC_TREE_REFUSED")
    return p


def _private_location(path,root=REPO_ROOT,*,fixture=False,scope=None):
    p=_check_private_ancestry(path,root)
    if fixture is not True:
        # Real storage must be an independently approved *existing* root
        # with contract deletion controls. Do not silently create/approve it.
        if (not isinstance(scope,Scope) or scope.retention_control_verified is not True
            or not _hash(scope.retention_control_sha256) or not scope.private_output_root
            or _check_private_ancestry(scope.private_output_root,root)!=p or not p.exists()):
            raise PermissionError("VERIFIED_PRIVATE_OUTPUT_ROOT_REQUIRED")
        if os.name=="nt":raise PermissionError("PRIVATE_OUTPUT_ROOT_ACTUAL_ACL_UNVERIFIED")
    elif not p.exists():
        p.mkdir(mode=0o700,parents=True)
    # Check again after creation; no real parent traversals or public roots.
    if _check_private_ancestry(p,root)!=p or not p.is_dir() or p.is_symlink():
        raise PermissionError("PRIVATE_CHECKPOINT_DIRECTORY_ACCESS_UNSAFE")
    if os.name!="nt":
        info=p.stat()
        if stat.S_IMODE(info.st_mode)!=0o700 or (hasattr(os,"geteuid") and info.st_uid!=os.geteuid()):
            raise PermissionError("PRIVATE_CHECKPOINT_DIRECTORY_ACCESS_UNSAFE")
    return p


def _account_lock(path):
    """Persistent inode + OS process lock, no stale-lock unlink/recreation.

    On process death the OS releases the lock. Never remove the lock file:
    deleting it while another process waits could create distinct inodes.
    Unsupported OS/no-follow semantics fail closed.
    """
    if fcntl is None or not hasattr(os,"O_NOFOLLOW") or not hasattr(os,"geteuid"):
        raise PermissionError("OS_PRIVATE_CHECKPOINT_LOCK_UNSUPPORTED")
    flags=os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|getattr(os,"O_CLOEXEC",0)
    try:fd=os.open(path,flags,0o600)
    except OSError:raise PermissionError("PRIVATE_CHECKPOINT_LOCK_OPEN_REFUSED") from None
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)!=0o600 or info.st_uid!=os.geteuid() or info.st_nlink!=1:
            raise PermissionError("PRIVATE_CHECKPOINT_LOCK_ACCESS_UNSAFE")
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError("PRIVATE_CHECKPOINT_ALREADY_RUNNING") from None
        except OSError:raise PermissionError("OS_PRIVATE_CHECKPOINT_LOCK_UNSUPPORTED") from None
        try:linked=path.lstat()
        except OSError:raise PermissionError("PRIVATE_CHECKPOINT_LOCK_INODE_CHANGED") from None
        if not stat.S_ISREG(linked.st_mode) or (linked.st_dev,linked.st_ino)!=(info.st_dev,info.st_ino):
            raise PermissionError("PRIVATE_CHECKPOINT_LOCK_INODE_CHANGED")
        return fd
    except BaseException:
        os.close(fd);raise


def _atomic(path,value):
    if path.is_symlink():raise ValueError("PRIVATE_CHECKPOINT_SYMLINK_REFUSED")
    fd,name=tempfile.mkstemp(prefix=".checkpoint-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(_canonical(value));f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def _read(path):
    if path.is_symlink() or (os.name!="nt" and stat.S_IMODE(path.stat().st_mode)&0o077):
        raise PermissionError("PRIVATE_CHECKPOINT_FILE_ACCESS_UNSAFE")
    try:
        envelope=json.loads(path.read_bytes())
        payload=envelope["payload"]
        if envelope["sha256"]!=_sha(payload):raise ValueError
        return payload
    except (ValueError,KeyError,TypeError):raise ValueError("PRIVATE_CHECKPOINT_INTEGRITY_INVALID") from None


def _save(path,payload):_atomic(path,{"payload":payload,"sha256":_sha(payload)})


def _quota(state,now):
    # Persist each attempted request before transport: failures count locally.
    # Rolling 24h is conservative across unknown provider reset timezone.
    # Local ceilings cannot certify concurrent/other API usage; vendor 429
    # immediately stops. Use monotonic actual UTC chronology, never auto-wait.
    calls=[_parse(t) for t in state["attempts"]]
    if calls and now<calls[-1]:raise ValueError("CHECKPOINT_CLOCK_REVERSED")
    if sum(t>now-timedelta(seconds=60) for t in calls)>=MINUTE_LIMIT or sum(t>now-timedelta(days=1) for t in calls)>=DAY_LIMIT:
        raise RuntimeError("LOCAL_RESERVED_QUOTA_STOP")
    state["attempts"]=[t.isoformat() for t in calls if t.date()>=now.date()-timedelta(days=1)]
    state["attempts"].append(now.isoformat())


def collect_private(symbol,interval,*,checkpoint_dir,scope,transport=None,clock=None,refresh=False,fixture=False):
    """Resume bounded exact windows, preserve revisions, never auto-retry.

    Real mode is unimplemented. Fixture path accepts only inert JSON, separate from network.
    Complete window receipts mean bounded geometry QA only, not available
    historical release clocks, NY17/calendar, bid/ask, formal research or fills.
    The initial quota ledger is local-only and cannot establish provider-wide usage.
    """
    if transport is None:raise PermissionError("TRANSPORT_NOT_AUTHORIZED")
    if fixture is True:
        if type(transport) is not FixtureTransport:raise ValueError("INERT_JSON_FIXTURE_REQUIRED")
    else:
        # No public constructor, injected subclass or arbitrary true flags can
        # activate the currently unimplemented real platform integration.
        raise PermissionError("PLATFORM_DOMAIN_BOUND_TRANSPORT_NOT_IMPLEMENTED")
    if not isinstance(scope,Scope):raise PermissionError("INDEPENDENT_SCOPE_REQUIRED")
    planned=windows(symbol,interval)
    clock=clock or (lambda:datetime.now(UTC))
    scope.check(planned[0],_aware(clock()),fixture=fixture)
    directory=_private_location(checkpoint_dir,fixture=fixture,scope=scope)
    plan=_plan(symbol,interval)
    lane="SYNTHETIC_FIXTURE_ONLY"
    account=scope.account_entitlement_sha256
    identity=_sha({"lane":lane,"account":account,"plan":plan})
    # One account/lane private root must be shared by all symbols and periods.
    account_prefix=lane.lower()+"-"+account
    lock=directory/(account_prefix+".lock")
    usage_path=directory/(account_prefix+"-quota.json")
    fd=_account_lock(lock)
    path=directory/(account_prefix+"-"+identity+".json")
    try:
        ledger=_read(usage_path) if usage_path.exists() else {"lane":lane,"account":account,"attempts":[]}
        if ledger.get("lane")!=lane or ledger.get("account")!=account:raise ValueError("CHECKPOINT_ACCOUNT_SCOPE_MISMATCH")
        if path.exists():
            state=_read(path)
            if state.get("plan_sha256")!=identity or state.get("lane")!=lane or state.get("account")!=account or state.get("plan")!=plan:raise ValueError("CHECKPOINT_SCOPE_MISMATCH")
        else:state={"lane":lane,"account":account,"plan_sha256":identity,"plan":plan,"windows":{}}
        if not isinstance(state.get("windows"),dict) or set(state["windows"])-{str(i) for i in range(len(planned))}:raise ValueError("CHECKPOINT_WINDOW_INDEX_INVALID")
        for i,window in enumerate(planned):
            now=_aware(clock());scope.check(window,now,fixture=fixture)
            k=str(i);old=state["windows"].get(k)
            if old is not None:
                if not isinstance(old,list) or not old:raise ValueError("CHECKPOINT_REVISION_INVALID")
                for rev in old:
                    if rev.get("data_sha256")!=_sha(rev["response"]):raise ValueError("CHECKPOINT_REVISION_HASH_MISMATCH")
                    _safe_qa(rev["response"],window)
                if not refresh:continue
            _quota(ledger,now);_save(usage_path,ledger)
            raw=_fixture_fetch(transport,window)
            # The independently verified output clock contract is required
            # before requesting. If response explicitly contradicts UTC for
            # intraday, abort before timestamps/price interpretation.
            if window.interval!="1day" and isinstance(raw,dict):
                meta=raw.get("meta",{})
                if isinstance(meta,dict) and "timezone" in meta and meta["timezone"] not in ("UTC","Etc/UTC"):
                    raise ValueError("INTRADAY_OUTPUT_CLOCK_CONFLICT")
            # Guard timestamps across every row before any OHLC processing.
            qa=_safe_qa(raw,window)
            # Preserve raw response's reviewed source metadata & OHLC only.
            # Sort timestamps for idempotent duplicates across fetch ordering.
            rows=[{x:r[x] for x in ("datetime","open","high","low","close")} for r in raw["values"]]
            rows.sort(key=lambda r:r["datetime"])
            meta={x:raw["meta"][x] for x in ("symbol","interval","exchange_timezone","timezone") if x in raw["meta"]}
            response={"status":"ok","meta":meta,"values":rows}
            digest=_sha(response)
            if old and old[-1]["data_sha256"]==digest:continue
            receipt={"revision":len(old or []),"retrieved_at_utc":now.isoformat(),"data_sha256":digest,"response":response,"qa":qa}
            state["windows"][k]=[*old,receipt] if old else [receipt]
            _save(path,state)
        final=[revs[-1] for revs in state["windows"].values()]
        stamps=[r["datetime"] for rev in final for r in rev["response"]["values"]]
        if len(set(stamps))!=len(stamps):raise ValueError("DUPLICATE_TIMESTAMP_ACROSS_PAGES")
        return {"status":"COMPLETE_BOUNDED_GEOMETRY_QA_ONLY","lane":lane,"plan_sha256":identity,"windows":len(final),"rows":len(stamps),"revisions":sum(len(v) for v in state["windows"].values()),
                "quote":"SINGLE_SOURCE_COMPOSITE_OHLC_NOT_VERIFIED_BID_ASK","daily_close":"SOURCE_NATIVE_NOT_VERIFIED_NY17",
                "calendar":"UNKNOWN","data_actual_known_at":"UNKNOWN","private_only":True,"daily_radar_permission":False,"public_report_permission":False,"retention":"DELETE_PER_CONTRACT_IN_CONTROLLED_PRIVATE_ROOT_NO_LIBRARY_OR_PUBLIC_BACKUP","formal_OHLC":False,"formal_research":False,"actual_fill":"NOT_RUN","actual_cost":"NOT_RUN","M5":"LOCKED"}
    finally:os.close(fd)

def purge_private_source(checkpoint_dir,*,account_entitlement_sha256,approved_contract_deletion=False,fixture=False,scope=None):
    """Explicit contract-directed deletion of this tool's files only.

    Never claims OS-level secure erasure or deletion of external copies/DBs.
    Other storage and backups must remain under separately verified control;
    prohibit unmanageable Library/public backups before real intake.
    """
    if approved_contract_deletion is not True or not _hash(account_entitlement_sha256):
        raise PermissionError("CONTRACT_DELETION_AUTHORIZATION_REQUIRED")
    lane="synthetic_fixture_only" if fixture is True else "private_historical_qa"
    if fixture is not True:
        raise PermissionError("REAL_RETENTION_DELETION_BINDING_NOT_IMPLEMENTED")
    d=_private_location(checkpoint_dir,fixture=fixture,scope=scope);prefix=lane+"-"+account_entitlement_sha256
    lock=d/(prefix+".lock")
    fd=_account_lock(lock)
    try:
        files=list(d.glob(prefix+"-*.json"))
        for f in files:
            if f.is_symlink():raise ValueError("PRIVATE_CHECKPOINT_SYMLINK_REFUSED")
            state=_read(f)
            if state.get("account")!=account_entitlement_sha256 or state.get("lane","").lower()!=lane:
                raise ValueError("CHECKPOINT_ACCOUNT_SCOPE_MISMATCH")
        for f in files:f.unlink()
        return {"status":"CONTROLLED_SOURCE_FILES_UNLINKED","count":len(files),"external_copies":"NOT_VERIFIED","secure_erasure":"NOT_VERIFIED"}
    finally:os.close(fd)
