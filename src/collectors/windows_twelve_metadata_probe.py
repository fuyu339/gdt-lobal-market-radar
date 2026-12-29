"""Separate user-operated Windows metadata probe only. No OHLC or quote route."""
from dataclasses import dataclass
from datetime import datetime,timezone
import http.client,json,re,ssl,sys
from urllib.parse import urlencode
from . import windows_twelve_data_local as c
from .twelve_data_bounded import METADATA_SYMBOLS
from .windows_twelve_network_guard import require_no_configured_proxy


def targets(symbol):
    if symbol not in METADATA_SYMBOLS:raise PermissionError("LOCAL_PROBE_SYMBOL_UNAPPROVED")
    return [("api_usage","/api_usage"),
            ("symbol_search","/symbol_search?"+urlencode({"symbol":symbol,"show_plan":"true"})),
            *[("earliest:"+i,"/earliest_timestamp?"+urlencode({"symbol":symbol,"interval":i,**({"timezone":"UTC"} if i!="1day" else {})})) for i in c.INTERVALS]]


_CAPABILITY=object()
class _ProbeHttps:
    def __init__(self,capability,secret,symbol):
        if not c._is_windows() or capability is not _CAPABILITY:raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
        if symbol not in METADATA_SYMBOLS or not isinstance(secret,str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,128}",secret):
            raise PermissionError("LOCAL_CREDENTIAL_UNAVAILABLE")
        self._secret=secret;self.symbol=symbol
    def close(self):self._secret=None
    def fetch(self,step):
        if not c._is_windows() or not self._secret:raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
        route=dict(targets(self.symbol))
        if step not in route:raise PermissionError("LOCAL_PROBE_STEP_UNAPPROVED")
        require_no_configured_proxy()
        conn=None
        try:
            conn=http.client.HTTPSConnection(c.HOST,c.PORT,timeout=20,context=c._verified_tls_context())
            conn.set_debuglevel(0);conn.request("GET",route[step],headers={"Authorization":"apikey "+self._secret,"Accept":"application/json","User-Agent":"GDT-Windows-Local-Metadata"})
            with conn.getresponse() as r:
                status=r.status
                if status==429:raise RuntimeError("SOURCE_QUOTA_STOP")
                if status in (401,403):raise RuntimeError("SAFE_BINDING_VALUE_UNAVAILABLE")
                if 300<=status<400:raise RuntimeError("SOURCE_REDIRECT_BLOCKED")
                if status!=200:raise RuntimeError("SOURCE_HTTP_BLOCKED")
                body=r.read(c.MAX_RESPONSE_BYTES+1)
        except (http.client.HTTPException,TimeoutError,OSError,ssl.SSLError):
            raise RuntimeError("SOURCE_TRANSPORT_BLOCKED") from None
        finally:
            if conn is not None:conn.close()
        if len(body)>c.MAX_RESPONSE_BYTES:raise ValueError("SOURCE_BODY_LIMIT_EXCEEDED")
        try:
            def unique(pairs):
                out={}
                for k,v in pairs:
                    if k in out:raise ValueError
                    out[k]=v
                return out
            return json.loads(body,object_pairs_hook=unique,parse_int=str,parse_float=str)
        except (ValueError,UnicodeError,TypeError):raise ValueError("SOURCE_JSON_INVALID") from None


@dataclass(frozen=True)
class ProbeFixture:
    payload:bytes

def _fixture_fetch(f,step):
    if type(f) is not ProbeFixture or type(f.payload) is not bytes or len(f.payload)>c.MAX_RESPONSE_BYTES:raise ValueError("INERT_JSON_FIXTURE_REQUIRED")
    try:return json.loads(f.payload)[step]
    except (ValueError,TypeError,KeyError,UnicodeError):raise ValueError("PROBE_METADATA_RESPONSE_BLOCKED") from None


def _integer(v):
    if type(v) is int and v>=0:return v
    if type(v) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,8})",v):return int(v)
    raise ValueError("PROBE_PLAN_OR_QUOTA_UNVERIFIED")

def _check_response(raw):
    if not isinstance(raw,dict):raise ValueError("PROBE_METADATA_RESPONSE_BLOCKED")
    if raw.get("status")=="error":
        code=raw.get("code")
        if type(code) in (int,str) and str(code)=="429":raise RuntimeError("SOURCE_QUOTA_STOP")
        if type(code) in (int,str) and str(code) in ("401","403"):raise RuntimeError("SAFE_BINDING_VALUE_UNAVAILABLE")
        raise RuntimeError("PROBE_METADATA_RESPONSE_BLOCKED")
    if any(k in raw for k in ("values","price","quote","open","high","low","close")):raise ValueError("PROBE_METADATA_RESPONSE_BLOCKED")

def usage(raw,now):
    _check_response(raw)
    try:
        if not isinstance(raw["plan_category"],str) or raw["plan_category"].strip().lower()!="basic":raise ValueError
        nums={k:_integer(raw[k]) for k in ("current_usage","plan_limit","daily_usage","plan_daily_limit")}
        stamp=datetime.strptime(raw["timestamp"],"%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if stamp.strftime("%Y-%m-%d %H:%M:%S")!=raw["timestamp"] or abs((c._aware(now)-stamp).total_seconds())>120:raise ValueError
        if nums["plan_limit"]!=8 or nums["plan_daily_limit"]!=800 or nums["current_usage"]>8 or nums["daily_usage"]>800:raise ValueError
        return {"plan_category":"basic",**nums,"usage_timestamp_utc":stamp.isoformat()}
    except (KeyError,ValueError,TypeError,OverflowError):raise ValueError("PROBE_PLAN_OR_QUOTA_UNVERIFIED") from None

def symbol_metadata(raw,symbol):
    _check_response(raw)
    if raw.get("status")!="ok" or not isinstance(raw.get("data"),list):raise ValueError("PROBE_SYMBOL_METADATA_UNVERIFIED")
    matches=[r for r in raw["data"] if isinstance(r,dict) and r.get("symbol")==symbol]
    if len(matches)!=1:raise ValueError("PROBE_SYMBOL_METADATA_UNVERIFIED")
    row=matches[0]
    if any(k in row for k in ("values","price","quote","open","high","low","close")):raise ValueError("PROBE_METADATA_RESPONSE_BLOCKED")
    if not isinstance(row.get("access"),dict) or not isinstance(row["access"].get("plan"),str):raise ValueError("PROBE_SYMBOL_METADATA_UNVERIFIED")
    return {"exact_symbol_match":True,"minimum_plan":"BASIC_DIRECTORY" if row["access"]["plan"].strip().lower() in ("basic","basic+") else "HIGHER_OR_UNKNOWN_PLAN",
            "price_entitlement":"NOT_VERIFIED"}

def earliest(raw,interval):
    _check_response(raw)
    try:
        label=raw["datetime"]
        if not isinstance(label,str):raise ValueError
        fmt="%Y-%m-%d" if interval=="1day" and len(label)==10 else "%Y-%m-%d %H:%M:%S"
        stamp=datetime.strptime(label,fmt)
        if stamp.strftime(fmt)!=label:raise ValueError
        unix=raw["unix_time"]
        if type(unix) is int:pass
        elif type(unix) is str and re.fullmatch(r"-?[0-9]{1,12}",unix):unix=int(unix)
        else:raise ValueError
        if interval!="1day" and (fmt!="%Y-%m-%d %H:%M:%S" or int(stamp.replace(tzinfo=timezone.utc).timestamp())!=unix):raise ValueError
        return {"earliest_label":label,"clock":"SOURCE_NATIVE_DAILY_NOT_NY17" if interval=="1day" else "UTC_METADATA_ONLY",
                "pre_2022_available_label":stamp.date().isoformat()<"2022-01-01","actual_price_rows":"NOT_RUN"}
    except (KeyError,ValueError,TypeError,OverflowError,OSError):raise ValueError("PROBE_EARLIEST_METADATA_UNVERIFIED") from None


def _run(root,symbol,transport,clock,fixture=False):
    steps=targets(symbol)
    if fixture:
        if type(transport) is not ProbeFixture:raise ValueError("INERT_JSON_FIXTURE_REQUIRED")
        lane=c.LANE_FIXTURE
    else:
        if not c._is_windows() or type(transport) is not _ProbeHttps or transport.symbol!=symbol:raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
        lane=c.LANE_LOCAL
    result={"status":"METADATA_PROBE_ONLY","symbol":symbol,"earliest_metadata":{},"price_entitlement":"NOT_VERIFIED",
            "actual_price_rows":0,"probe_price_requests":0,"formal_OHLC":False,"formal_research":False,"M5":"LOCKED","B_daily_radar":False,"C_publication":False,"started_metadata_requests":0}
    with c._lock(root,fixture=fixture),c._db(root,lane) as db:
        # Reserve enough local capacity for the entire five-call sequence
        # before the first charged usage probe; attempt each under transaction.
        stamp=c._us(clock())
        last=db.execute("select max(requested_us) from attempts").fetchone()[0]
        if last is not None and stamp<last:raise ValueError("LOCAL_ATTEMPT_CLOCK_REVERSED")
        minute=db.execute("select count(*) from attempts where requested_us>?",(stamp-60_000_000,)).fetchone()[0]
        day=db.execute("select count(*) from attempts where requested_us>?",(stamp-86_400_000_000,)).fetchone()[0]
        if minute+len(steps)>c.MINUTE_LIMIT or day+len(steps)>c.DAY_LIMIT:
            result["status"]="METADATA_PROBE_STOPPED_LOCAL_QUOTA";return result
        for step,_ in steps:
            if not fixture:require_no_configured_proxy()
            now=c._aware(clock())
            att=c._attempt_registered(db,symbol,"probe:"+step,c._sha({"kind":"METADATA_PROBE","symbol":symbol,"step":step}),now)
            result["started_metadata_requests"]+=1
            try:
                raw=_fixture_fetch(transport,step) if fixture else transport.fetch(step)
                if step=="api_usage":result["usage"]=usage(raw,clock())
                elif step=="symbol_search":result["symbol_metadata"]=symbol_metadata(raw,symbol)
                else:result["earliest_metadata"][step.split(":",1)[1]]=earliest(raw,step.split(":",1)[1])
                c._mark_stop(db,att,"SUCCESS_METADATA")
            except Exception as e:
                code=c._safe_code(e)
                try:c._mark_stop(db,att,code)
                except Exception:raise RuntimeError("SOURCE_STORAGE_ATOMIC_FAILURE") from None
                raise RuntimeError(code) from None
            if step=="api_usage":
                q=result["usage"]
                # Four remaining calls + one reserve for ambiguity over
                # whether report includes its own usage request.
                if q["current_usage"]+5>c.MINUTE_LIMIT or q["daily_usage"]+5>c.DAY_LIMIT:
                    result["status"]="METADATA_PROBE_STOPPED_QUOTA";return result
            if step=="symbol_search" and result["symbol_metadata"]["minimum_plan"]!="BASIC_DIRECTORY":
                result["status"]="METADATA_PROBE_STOPPED_HIGHER_OR_UNKNOWN_PLAN";return result
    return result


def probe_fixture(root,symbol,transport,clock):
    return _run(c._private_root(root,fixture=True),symbol,transport,clock,fixture=True)


def local_probe(root,symbol):
    if not c._is_windows():raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
    require_no_configured_proxy()
    if not sys.stdin.isatty() or not sys.stderr.isatty():raise PermissionError("LOCAL_WINDOWS_INTERACTIVE_CONSOLE_REQUIRED")
    phrase="I AUTHORIZE BASIC LOCAL METADATA PROBE"
    notice=("Confirm existing free Basic account, no concurrent account use, dashboard usage <=2/min and <=785/day, verified local private ACL/storage/deletion, lawful metadata requests and permitted direct network. No prices or upgrade. Type "+phrase+" to continue: ")
    if input(notice).strip()!=phrase:raise PermissionError("LOCAL_EXPLICIT_PROBE_DECLINED")
    key=c._local_secret();transport=None
    try:
        transport=_ProbeHttps(_CAPABILITY,key,symbol);del key
        return _run(root,symbol,transport,lambda:datetime.now(timezone.utc))
    finally:
        if transport is not None:transport.close()
