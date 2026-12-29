"""Fail-closed authorization and a separate, derived-only public export.

This is policy plumbing, not a legal license determination. Explicitly verified
rights must be supplied independently by the source-review process. No API
in this module accepts private SQLite paths, private report HTML or raw rows.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime,timezone
from enum import Enum
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Mapping,Iterable
from urllib.parse import urlsplit
import html,json,os,re,tempfile,shutil,ipaddress

class Purpose(str,Enum):
    HISTORICAL_RESEARCH="HISTORICAL_RESEARCH"
    PRIVATE_AUTOMATED_CURRENT="PRIVATE_AUTOMATED_CURRENT"
    PUBLIC_DERIVED_REPORT="PUBLIC_DERIVED_REPORT"
    RAW_REDISTRIBUTION="RAW_REDISTRIBUTION"

class State(str,Enum):
    ALLOWED="ALLOWED"
    DENIED="DENIED"
    UNKNOWN="UNKNOWN"

@dataclass(frozen=True)
class ScopeGrant:
    source_id:str
    dataset_id:str
    purpose:Purpose
    state:State
    evidence_id:str
    terms_version:str
    terms_url:str
    verified_at:object
    effective_from:object
    valid_until:object
    obligations_satisfied:bool|None
    attribution_label:str|None=None
    attribution_url:str|None=None
    # For a documented perpetual license, valid_until must still be a dated
    # review/revalidation deadline. Never infer infinite permission from None.

@dataclass(frozen=True)
class SnapshotEvidence:
    snapshot_id:str
    source_id:str
    dataset_id:str
    instrument_id:str
    definition_id:str
    observed_as_of:object
    retrieved_at:object
    binding_verified:bool|None
    production_data_approved:bool|None=False
    reference_data_approved:bool|None=False

@dataclass(frozen=True)
class Authorization:
    state:State
    reason:str
    grant_id:str|None=None
    purpose:Purpose|None=None
    snapshot_id:str|None=None

@dataclass(frozen=True)
class UniverseAsset:
    instrument_id:str
    symbol:str
    name:str
    pool:str

@dataclass(frozen=True)
class PublicDerivedResult:
    """Explicitly recomputed public-eligible derived fact bundle.

    Not a private report row. Its exact approved source dependencies must be
    attested complete; never pass restricted inputs or a prior private rank.
    The initial export profile allows market summary scalars and public
    reference transformations only, deliberately no OHLC/quote/entry levels.
    """
    instrument_id:str
    kind:str  # MARKET_SUMMARY or REFERENCE_SUMMARY
    source_snapshot_ids:tuple[str,...]
    computed_as_of:object
    calculation_id:str
    input_scope:str  # PUBLIC_APPROVED_INPUTS
    dependencies_complete:bool|None
    derivation_verified:bool|None
    quality_grade:str|None
    necessary_checks:tuple[bool|None,...]
    values:Mapping

@dataclass(frozen=True)
class PublicExport:
    payload:dict
    content_sha256:str

_IDENTIFIER=re.compile(r"^[a-zA-Z0-9_.:-]{1,128}$")
_MARKET_STATUS={"UP","DOWN","SIDEWAYS","RANGE","UNKNOWN","NOT_RUN","NO_SIGNAL","INSUFFICIENT","WAIT_CONFIRM","WAIT_RETEST","WAIT_ENTRY","ELIGIBLE","INVALID","EXPIRED","MISSED","COMPLETED","CONFLICT","NOT_CALCULABLE","NOT_APPLICABLE","PATH_UNKNOWN"}
_MARKET_NUM={"attention":(0,100),"zone_stars":(0,5),"pa_score":(0,100),"g_score":(0,100),
             "rr_net":(0,1000)}
_MARKET_STATES={"MN_structure","W1_structure","D1_structure","H4_state","pa_status","g_status","formal_status"}
_REFERENCE_NUM={"change_1_pct":(-1e6,1e6),"change_5_pct":(-1e6,1e6),"change_20_pct":(-1e6,1e6),
                "change_60_pct":(-1e6,1e6),"change_120_pct":(-1e6,1e6),
                "spread_change_20_bp":(-1e6,1e6),"spread_change_60_bp":(-1e6,1e6),"spread_change_120_bp":(-1e6,1e6)}
_BOARD_KEYS=("global_attention","global_opportunities","etf_attention","etf_opportunities")
_PUBLIC_UNKNOWN_REASONS={
    "TYPED_DERIVED_RESULT_REQUIRED","PUBLIC_RECOMPUTATION_OR_DEPENDENCY_EVIDENCE_MISSING",
    "RESULT_AT_WRONG_ASOF","MIXED_OR_MISSING_SOURCE_SNAPSHOTS","EXACT_SNAPSHOT_BINDING_MISSING",
    "SNAPSHOT_PROVENANCE_OR_TIME_UNVERIFIED","EXACT_PURPOSE_PERMISSION_MISSING",
    "PERMISSION_EXPIRED_FUTURE_OR_UNVERIFIED","CONFLICTING_OR_DUPLICATE_ACTIVE_GRANTS",
    "PURPOSE_EXPLICITLY_DENIED","PURPOSE_PERMISSION_UNKNOWN","TERMS_EVIDENCE_UNVERIFIED",
    "SNAPSHOT_PREDATES_APPLICABLE_PERMISSION","LICENSE_CONDITIONS_UNVERIFIED","PUBLIC_ATTRIBUTION_UNVERIFIED",
    "FORMAL_DATA_QUALITY_NOT_ESTABLISHED","REFERENCE_DATA_APPROVAL_MISSING","UNSUPPORTED_DERIVED_KIND",
    "PUBLIC_PROFILE_FIELD_VALIDATION_FAILED","REFERENCE_DATE_AFTER_OBSERVATION",
    "DUPLICATE_DERIVED_BUNDLES","PUBLIC_APPROVED_RESULT_NOT_AVAILABLE"}

def _time(x):
    try:
        t=x if isinstance(x,datetime) else datetime.fromisoformat(str(x).replace("Z","+00:00"))
        if t.tzinfo is None:return None
        return t.astimezone(timezone.utc)
    except (ValueError,TypeError,OverflowError):return None

def _id(v):return isinstance(v,str) and bool(_IDENTIFIER.fullmatch(v))
def _label(v):
    # Source-reviewed labels only; disallow markup/URLs/control characters or
    # pathname-like data. This does not inspect arbitrary data values for safety.
    return isinstance(v,str) and 0<len(v)<=160 and not any(x in v for x in ("<",">","\\","\n","\r","\t","://","../")) and all(ord(c)>=32 for c in v)

def _safe_url(v):
    if not isinstance(v,str) or len(v)>1024:return False
    try:
        q=urlsplit(v)
        if q.hostname:
            try:
                if not ipaddress.ip_address(q.hostname).is_global:return False
            except ValueError:pass
            if q.hostname.lower().endswith((".local",".internal",".localhost")):return False
        # Strict public attribution profile: no query, fragment, basic auth or
        # local host. Legal evidence may contain queries internally but exported
        # citation must be reviewed as a clean public URL.
        return (q.scheme=="https" and bool(q.hostname) and "." in q.hostname
                and q.username is None and q.password is None and not q.query and not q.fragment
                and q.port in (None,443) and q.hostname not in {"localhost","127.0.0.1"})
    except ValueError:return False

def _hash(x):
    return sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def authorize(grants:Iterable[ScopeGrant],snapshot:SnapshotEvidence,purpose:Purpose,*,as_of)->Authorization:
    """Exact source+dataset+purpose. Rights and data quality are independent."""
    def out(state,reason,g=None):
        return Authorization(state,reason,g.evidence_id if g else None,purpose,snapshot.snapshot_id)
    if not isinstance(purpose,Purpose):raise TypeError("Purpose enum required")
    now=_time(as_of);obs=_time(snapshot.observed_as_of);retrieved=_time(snapshot.retrieved_at)
    if (not all(_id(x) for x in (snapshot.snapshot_id,snapshot.source_id,snapshot.dataset_id,snapshot.instrument_id,snapshot.definition_id))
            or snapshot.binding_verified is not True or None in (now,obs,retrieved) or not obs<=retrieved<=now):
        return out(State.UNKNOWN,"SNAPSHOT_PROVENANCE_OR_TIME_UNVERIFIED")
    exact=[g for g in grants if isinstance(g,ScopeGrant) and (g.source_id,g.dataset_id,g.purpose)==(snapshot.source_id,snapshot.dataset_id,purpose)]
    if not exact:return out(State.UNKNOWN,"EXACT_PURPOSE_PERMISSION_MISSING")
    active=[]
    for g in exact:
        start,end,checked=map(_time,(g.effective_from,g.valid_until,g.verified_at))
        if None in (start,end,checked) or not start<end or checked>now:continue
        if start<=now<end:active.append(g)
    if not active:return out(State.UNKNOWN,"PERMISSION_EXPIRED_FUTURE_OR_UNVERIFIED")
    if len(active)!=1:return out(State.UNKNOWN,"CONFLICTING_OR_DUPLICATE_ACTIVE_GRANTS")
    g=active[0]
    if g.state is State.DENIED:return out(State.DENIED,"PURPOSE_EXPLICITLY_DENIED",g)
    if g.state is not State.ALLOWED:return out(State.UNKNOWN,"PURPOSE_PERMISSION_UNKNOWN",g)
    if not _id(g.evidence_id) or not _label(g.terms_version) or not _safe_url(g.terms_url):
        return out(State.UNKNOWN,"TERMS_EVIDENCE_UNVERIFIED",g)
    if _time(g.effective_from)>retrieved:
        return out(State.UNKNOWN,"SNAPSHOT_PREDATES_APPLICABLE_PERMISSION",g)
    if g.obligations_satisfied is not True:
        return out(State.UNKNOWN,"LICENSE_CONDITIONS_UNVERIFIED",g)
    if purpose is Purpose.PUBLIC_DERIVED_REPORT and (not _label(g.attribution_label) or not _safe_url(g.attribution_url)):
        return out(State.UNKNOWN,"PUBLIC_ATTRIBUTION_UNVERIFIED",g)
    return out(State.ALLOWED,"EXACT_PERMISSION_VERIFIED",g)

def _number(v,bounds):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not isfinite(v) or not bounds[0]<=v<=bounds[1]:
        raise ValueError("INVALID_DERIVED_NUMBER")
    return v

def _sanitize_values(kind,values):
    """Strict safe scalar profile. Unknown keys are not silently serialized."""
    if not isinstance(values,Mapping):raise ValueError("INVALID_DERIVED_VALUES")
    if kind=="MARKET_SUMMARY":
        allowed=set(_MARKET_NUM)|_MARKET_STATES|{"formal_eligibility"}
        if set(values)-allowed:raise ValueError("UNSUPPORTED_OR_RAW_FIELD_IN_RESULT")
        safe={}
        for key,val in values.items():
            if val is None:safe[key]=None
            elif key in _MARKET_NUM:safe[key]=_number(val,_MARKET_NUM[key])
            elif key in _MARKET_STATES:
                if val not in _MARKET_STATUS:raise ValueError("INVALID_PUBLIC_STATUS")
                safe[key]=val
            else:
                if type(val) is not bool:raise ValueError("INVALID_FORMAL_STATUS")
                safe[key]=val
        # No formal eligibility asserted without both independently verified
        # strategy and current net RR public facts. Whole unknown is safer.
        if safe.get("formal_eligibility") is True and (
                safe.get("formal_status")!="ELIGIBLE" or (safe.get("rr_net") or 0)<1.5 or
                not ((safe.get("pa_status")=="ELIGIBLE" and (safe.get("pa_score") or 0)>=70) or (safe.get("g_status")=="ELIGIBLE" and (safe.get("g_score") or 0)>=70))):
            raise ValueError("FORMAL_DERIVED_ASSERTION_INCOMPLETE")
        return safe
    if kind=="REFERENCE_SUMMARY":
        if set(values)-set(_REFERENCE_NUM)-{"reference_type","reference_date"}:
            raise ValueError("UNSUPPORTED_OR_RAW_REFERENCE_FIELD")
        if values.get("reference_type") not in {"DAILY_REFERENCE","YIELD_REFERENCE","CASH_SPOT_REFERENCE","REFERENCE_CROSS_RATE"}:
            raise ValueError("REFERENCE_TYPE_MISSING")
        try:datetime.strptime(values["reference_date"],"%Y-%m-%d")
        except (KeyError,TypeError,ValueError):raise ValueError("REFERENCE_DATE_UNVERIFIED")
        return {key:(_number(val,_REFERENCE_NUM[key]) if key in _REFERENCE_NUM and val is not None else val) for key,val in values.items()}
    raise ValueError("UNKNOWN_DERIVED_RESULT_KIND")

def _registry(snapshots):
    by_id={}
    for s in snapshots:
        if not isinstance(s,SnapshotEvidence):raise TypeError("SnapshotEvidence required, not raw database rows")
        if s.snapshot_id in by_id:raise ValueError("AMBIGUOUS_SNAPSHOT_REGISTRY")
        by_id[s.snapshot_id]=s
    return by_id

def _public_result(candidate,asset,grants,registry,now):
    """Redact a whole fact bundle on any decisive authorization/lineage gap."""
    def denied(reason):return {"status":"UNKNOWN","reason":reason,"values":None,"provenance":None}
    if not isinstance(candidate,PublicDerivedResult):return denied("TYPED_DERIVED_RESULT_REQUIRED")
    if (candidate.instrument_id!=asset.instrument_id or candidate.input_scope!="PUBLIC_APPROVED_INPUTS"
            or candidate.dependencies_complete is not True or candidate.derivation_verified is not True
            or not _id(candidate.calculation_id)):
        return denied("PUBLIC_RECOMPUTATION_OR_DEPENDENCY_EVIDENCE_MISSING")
    t=_time(candidate.computed_as_of)
    if t is None or t!=now:return denied("RESULT_AT_WRONG_ASOF")
    # For this v1 profile a bundle is one instrument/one verified dataset
    # snapshot, avoiding cross-source, adjusted/unadjusted and stale mixing.
    if len(candidate.source_snapshot_ids)!=1:
        return denied("MIXED_OR_MISSING_SOURCE_SNAPSHOTS")
    sid=candidate.source_snapshot_ids[0];snap=registry.get(sid)
    if snap is None or snap.instrument_id!=asset.instrument_id:
        return denied("EXACT_SNAPSHOT_BINDING_MISSING")
    right=authorize(grants,snap,Purpose.PUBLIC_DERIVED_REPORT,as_of=now)
    if right.state is not State.ALLOWED:return denied(right.reason)
    if candidate.kind=="MARKET_SUMMARY":
        if (snap.production_data_approved is not True or candidate.quality_grade not in {"S","A","B"}
                or len(candidate.necessary_checks)!=5 or not all(x is True for x in candidate.necessary_checks)):
            return denied("FORMAL_DATA_QUALITY_NOT_ESTABLISHED")
    elif candidate.kind=="REFERENCE_SUMMARY":
        if snap.reference_data_approved is not True:return denied("REFERENCE_DATA_APPROVAL_MISSING")
    else:return denied("UNSUPPORTED_DERIVED_KIND")
    try:safe=_sanitize_values(candidate.kind,candidate.values)
    except (ValueError,TypeError):return denied("PUBLIC_PROFILE_FIELD_VALIDATION_FAILED")
    if candidate.kind=="REFERENCE_SUMMARY" and datetime.strptime(safe["reference_date"],"%Y-%m-%d").date()>_time(snap.observed_as_of).date():
        return denied("REFERENCE_DATE_AFTER_OBSERVATION")
    grant=next(g for g in grants if g.evidence_id==right.grant_id and g.purpose is Purpose.PUBLIC_DERIVED_REPORT and (g.source_id,g.dataset_id)==(snap.source_id,snap.dataset_id))
    return {"status":"COMPUTED","reason":None,"values":safe,"provenance":{
        "snapshot_id":snap.snapshot_id,"source_id":snap.source_id,"dataset_id":snap.dataset_id,
        "definition_id":snap.definition_id,"source_as_of":_time(snap.observed_as_of).isoformat(),
        "calculation_id":candidate.calculation_id,"grant_evidence_id":grant.evidence_id,
        "attribution_label":grant.attribution_label,"attribution_url":grant.attribution_url,
        "quality_grade":candidate.quality_grade if candidate.kind=="MARKET_SUMMARY" else None,
        "necessary_checks":list(candidate.necessary_checks) if candidate.kind=="MARKET_SUMMARY" else [],
        "input_scope":"PUBLIC_APPROVED_INPUTS","dependencies_complete":True,"derivation_verified":True,
        "computed_as_of":t.isoformat()}}

def production_universe(config_path=None):
    """Configuration-only identity metadata. No derived private report inputs."""
    p=Path(config_path) if config_path else Path(__file__).resolve().parents[3]/"config/production_instruments.json"
    data=json.loads(p.read_text(encoding="utf-8"))["instruments"]
    return tuple(UniverseAsset(r["instrument_id"],r["symbol"],r["name"],r["pool"]) for r in data)

def build_public_export(universe,candidates,grants,snapshots,*,as_of)->PublicExport:
    """Rebuild using verified derived bundles; never load private report/DB.
    Restricted and unknown results become unknown, not NO_SIGNAL or zero.
    """
    now=_time(as_of)
    if now is None:raise ValueError("Timezone-aware publication cutoff required")
    universe=tuple(universe);grants=tuple(grants);records=tuple(candidates)
    registry=_registry(snapshots)
    seen=set();rows=[]
    for asset in universe:
        if (not isinstance(asset,UniverseAsset) or not _id(asset.instrument_id) or not _label(asset.symbol)
                or not _label(asset.name) or asset.pool not in {"global","etf","reserve"} or asset.instrument_id in seen):
            raise ValueError("INVALID_PUBLIC_UNIVERSE_METADATA")
        seen.add(asset.instrument_id)
        row={"instrument_id":asset.instrument_id,"symbol":asset.symbol,"name":asset.name,"pool":asset.pool}
        for kind,key in (("MARKET_SUMMARY","market"),("REFERENCE_SUMMARY","reference")):
            entries=[r for r in records if isinstance(r,PublicDerivedResult) and r.instrument_id==asset.instrument_id and r.kind==kind]
            if len(entries)==1:row[key]=_public_result(entries[0],asset,grants,registry,now)
            else:row[key]={"status":"UNKNOWN","reason":"DUPLICATE_DERIVED_BUNDLES" if entries else "PUBLIC_APPROVED_RESULT_NOT_AVAILABLE","values":None,"provenance":None}
        rows.append(row)
    computed_market=sum(x["market"]["status"]=="COMPUTED" for x in rows)
    computed_reference=sum(x["reference"]["status"]=="COMPUTED" for x in rows)
    payload={"schema_version":"v4.2-public-derived-1","as_of":now.isoformat(),
             "status":"PARTIAL" if computed_market or computed_reference else "BLOCKED_PERMISSION_OR_EVIDENCE",
             "market_computed_count":computed_market,"reference_computed_count":computed_reference,
             "asset_rows":rows,"boards":{k:[] for k in _BOARD_KEYS},
             "board_status":"NOT_RUN_PUBLIC_RANKING_RECOMPUTATION_REQUIRED"}
    return PublicExport(payload,_hash(payload))

def build_redacted_public_export(*,as_of,universe=None):
    """Safe initial public shell; all market/reference outcomes UNKNOWN."""
    return build_public_export(production_universe() if universe is None else universe,(),(),(),as_of=as_of)

def _verify_export(export,grants,snapshots,as_of):
    # Defense in depth: publisher accepts the profile, not arbitrary HTML/JSON.
    if not isinstance(export,PublicExport) or _hash(export.payload)!=export.content_sha256:
        raise ValueError("PUBLIC_EXPORT_CONTENT_HASH_MISMATCH")
    p=export.payload;expected={"schema_version","as_of","status","market_computed_count",
        "reference_computed_count","asset_rows","boards","board_status"}
    if set(p)!=expected or p["schema_version"]!="v4.2-public-derived-1" or p["status"] not in {"PARTIAL","BLOCKED_PERMISSION_OR_EVIDENCE"} or p["boards"]!={k:[] for k in _BOARD_KEYS} or p["board_status"]!="NOT_RUN_PUBLIC_RANKING_RECOMPUTATION_REQUIRED":
        raise ValueError("UNSAFE_PUBLIC_EXPORT_SCHEMA")
    now=_time(as_of)
    if now is None or _time(p["as_of"]) is None or now<_time(p["as_of"]):raise ValueError("PUBLICATION_ASOF_INVALID")
    registry=_registry(snapshots);grants=tuple(grants)
    seen=set();counts={"market":0,"reference":0}
    for row in p["asset_rows"]:
        if set(row)!={"instrument_id","symbol","name","pool","market","reference"} or not _id(row["instrument_id"]) or not _label(row["symbol"]) or not _label(row["name"]) or row["pool"] not in {"global","etf","reserve"} or row["instrument_id"] in seen:
            raise ValueError("UNSAFE_PUBLIC_ASSET_METADATA")
        seen.add(row["instrument_id"])
        for kind,key in (("MARKET_SUMMARY","market"),("REFERENCE_SUMMARY","reference")):
            item=row[key]
            if set(item)!={"status","reason","values","provenance"}:raise ValueError("UNSAFE_PUBLIC_RESULT_SCHEMA")
            if item["status"]=="UNKNOWN":
                if item["values"] is not None or item["provenance"] is not None or item["reason"] not in _PUBLIC_UNKNOWN_REASONS:
                    raise ValueError("UNSAFE_UNKNOWN_RESULT_PAYLOAD")
                continue
            if item["status"]!="COMPUTED" or item["reason"] is not None:
                raise ValueError("UNSAFE_PUBLIC_RESULT_STATE")
            counts[key]+=1
            _sanitize_values(kind,item["values"])
            prov=item["provenance"]
            keys={"snapshot_id","source_id","dataset_id","definition_id","source_as_of","calculation_id","grant_evidence_id","attribution_label","attribution_url",
                  "quality_grade","necessary_checks","input_scope","dependencies_complete","derivation_verified","computed_as_of"}
            if not isinstance(prov,dict) or set(prov)!=keys or not _id(prov["calculation_id"]):
                raise ValueError("PUBLIC_PROVENANCE_INVALID")
            if prov["input_scope"]!="PUBLIC_APPROVED_INPUTS" or prov["dependencies_complete"] is not True or prov["derivation_verified"] is not True or _time(prov["computed_as_of"])!=_time(p["as_of"]):
                raise ValueError("PUBLIC_DERIVATION_EVIDENCE_UNVERIFIED")
            if kind=="MARKET_SUMMARY" and (prov["quality_grade"] not in {"S","A","B"} or len(prov["necessary_checks"])!=5 or not all(x is True for x in prov["necessary_checks"])):
                raise ValueError("PUBLIC_FORMAL_DATA_CHECKS_MISSING")
            if kind=="REFERENCE_SUMMARY" and (prov["quality_grade"] is not None or prov["necessary_checks"]!=[]):
                raise ValueError("REFERENCE_MUST_NOT_CLAIM_FORMAL_DATA_GRADE")
            snap=registry.get(prov["snapshot_id"])
            if snap is None or snap.instrument_id!=row["instrument_id"] or (snap.source_id,snap.dataset_id,snap.definition_id)!=tuple(prov[k] for k in ("source_id","dataset_id","definition_id")) or _time(snap.observed_as_of)!=_time(prov["source_as_of"]):
                raise ValueError("PUBLIC_SNAPSHOT_PROVENANCE_MISMATCH")
            if kind=="MARKET_SUMMARY" and snap.production_data_approved is not True or kind=="REFERENCE_SUMMARY" and snap.reference_data_approved is not True:
                raise ValueError("PUBLIC_INPUT_APPROVAL_REVOKED")
            right=authorize(grants,snap,Purpose.PUBLIC_DERIVED_REPORT,as_of=now)
            if right.state is not State.ALLOWED or right.grant_id!=prov["grant_evidence_id"]:
                raise ValueError("PUBLIC_PERMISSION_REVALIDATION_FAILED:"+right.reason)
            grant=next(g for g in grants if g.evidence_id==right.grant_id and g.purpose is Purpose.PUBLIC_DERIVED_REPORT and (g.source_id,g.dataset_id)==(snap.source_id,snap.dataset_id))
            if (prov["attribution_label"],prov["attribution_url"])!=(grant.attribution_label,grant.attribution_url):
                raise ValueError("PUBLIC_ATTRIBUTION_CHANGED")
    if p["status"]!=("PARTIAL" if sum(counts.values()) else "BLOCKED_PERMISSION_OR_EVIDENCE"):
        raise ValueError("PUBLIC_STATUS_INTEGRITY_FAILED")
    if counts["market"]!=p["market_computed_count"] or counts["reference"]!=p["reference_computed_count"]:
        raise ValueError("PUBLIC_COUNT_INTEGRITY_FAILED")

def render_public_html(payload):
    js=json.dumps(payload,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"
    return "<!DOCTYPE html><html lang='zh'><meta charset='utf-8'><title>v4.2 — Public Derived</title><body><h1>v4.2 — Public Derived</h1><p>Restricted results omitted. No trade instructions.</p><pre>"+html.escape(js)+"</pre></body></html>"

def archive_public_export(export:PublicExport,output_root,grants=(),snapshots=(),*,publication_as_of):
    """Local public candidate only. Write new immutable run, update pointer only
    after validation and complete writes. A failed operation never edits prior
    runs or pointer. This function does not deploy or contact any public site.
    """
    grants=tuple(grants);snapshots=tuple(snapshots)
    _verify_export(export,grants,snapshots,publication_as_of)
    root=Path(output_root);root.mkdir(parents=True,exist_ok=True)
    started=_time(publication_as_of)
    run_id=_hash([export.content_sha256,started.isoformat()])[:24]
    final=root/run_id
    if final.exists():raise FileExistsError("Public export already archived; old runs immutable")
    tmp=Path(tempfile.mkdtemp(prefix=".stage-",dir=root))
    pointer_tmp=None
    try:
        payload=export.payload
        js=json.dumps(payload,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n"
        (tmp/"report.json").write_text(js,encoding="utf-8")
        (tmp/"index.html").write_text(render_public_html(payload),encoding="utf-8")
        manifest={"run_id":run_id,"content_sha256":export.content_sha256,"publication_as_of":started.isoformat(),
                  "status":"LOCAL_PUBLIC_EXPORT_NOT_DEPLOYED","permissions_revalidated":True,"public_rankings_status":payload["board_status"]}
        (tmp/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        # Revalidate before making the version visible; recheck immutable content.
        _verify_export(export,tuple(grants),tuple(snapshots),publication_as_of)
        os.rename(tmp,final)
        pointer={**manifest,"relative_report":f"{run_id}/report.json","relative_html":f"{run_id}/index.html"}
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=root,prefix=".latest-",delete=False) as f:
            json.dump(pointer,f,ensure_ascii=False,indent=2);f.write("\n");pointer_tmp=Path(f.name)
        os.replace(pointer_tmp,root/"latest.json")
        return pointer
    finally:
        if tmp.exists():shutil.rmtree(tmp)
        if pointer_tmp is not None and pointer_tmp.exists():pointer_tmp.unlink()
