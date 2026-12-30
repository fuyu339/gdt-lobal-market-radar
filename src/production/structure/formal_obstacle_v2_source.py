"""V2-only strict, read-only source closure. Does not modify frozen V1.
No source grant, certificate, market data or network authorization is created.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from contextlib import closing
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlsplit
import json, sqlite3, math
import pandas as pd
from .actual_proof import ActualProofRequest, ActualSourceAuthorization, Blocked, _require, _utc, _sha, _calendar_24h
from .period_scope import review_periods
from src.production.data.entitlements import load_matrix, evaluate
from src.production.data.pipeline import load_config
from src.production.data.storage import _safe_db_path, digest
from src.production.data.quality import CHECKS, MINIMUM
from src.production.integration.pa_adapter import historical_prefix_digests
from .formal_replay import _availability_digests
TF=("MN","W1","D1","H4")
PURPOSE="PRIVATE_DAILY_RADAR"
UTC=timezone.utc

def _official_evidence(url):
    """Syntactic evidence-link check; the reviewed canonical matrix is authority."""
    try:
        u=urlsplit(url)
        return u.scheme=="https" and bool(u.hostname) and not u.username and not u.password
    except (TypeError,ValueError):return False

def _grant_clock(v):
    # Preserve the existing actual-proof exact timestamp contract, including
    # submicrosecond evidence and explicit timezone requirements.
    import pandas as pd
    t=pd.Timestamp(v)
    if pd.isna(t) or t.tz is None:raise ValueError("aware timestamp required")
    return t.tz_convert("UTC")

def grant_duration(row,decision,purpose="PRIVATE_DAILY_RADAR"):
    """Check dated or explicitly evidenced open-ended scope, never infer infinity.

    A perpetual/open-ended grant is not an author strategy rule. A canonical
    reviewer must explicitly record the official duration evidence URL and
    reference; no expiry field alone is not evidence. All grant states remain
    subject to actual revocation/revalidation from the canonical matrix.
    """
    try:
        decision=_grant_clock(decision)
        p=row["purposes"][purpose]
        evidence=tuple(row.get("source_evidence_urls") or ())
        if not evidence or not all(_official_evidence(u) for u in evidence):return "OFFICIAL_EVIDENCE_MISSING"
        start,verified=_grant_clock(p["effective_from"]),_grant_clock(p["verified_at"])
        if start>decision or verified>decision:return "NOT_YET_EFFECTIVE_OR_VERIFIED"
        duration=p.get("duration_kind","DATED")
        if duration=="DATED":
            until=_grant_clock(p["valid_until"])
            if until<start:return "INVALID_DATED_SCOPE"
            return "VERIFIED_DATED" if decision<=until else "EXPIRED"
        if duration not in {"PERPETUAL_EXPLICIT","OPEN_ENDED_EXPLICIT"}:return "DURATION_KIND_UNSUPPORTED"
        url=p.get("official_duration_evidence_url");reference=p.get("official_duration_reference")
        if (p.get("valid_until") is not None or not _official_evidence(url) or url not in evidence
            or not isinstance(reference,str) or not reference.strip()):return "EXPLICIT_OPEN_ENDED_EVIDENCE_MISSING_OR_CONFLICT"
        return "VERIFIED_"+duration
    except (KeyError,TypeError,ValueError,OverflowError):return "DURATION_OR_VERIFICATION_DATE_MISSING"

def dated_grant(row,decision,purpose="PRIVATE_DAILY_RADAR"):
    """Compatibility name for explicit time-bounded or documented open scope."""
    return grant_duration(row,decision,purpose) in {"VERIFIED_DATED","VERIFIED_PERPETUAL_EXPLICIT","VERIFIED_OPEN_ENDED_EXPLICIT"}

_grant_duration=grant_duration
_dated_grant=dated_grant

def dt(v):
    if isinstance(v,datetime): d=v
    elif isinstance(v,str):d=datetime.fromisoformat(v.replace("Z","+00:00"))
    else:raise TypeError("timestamp must be a datetime or ISO string")
    if d.tzinfo is None or d.utcoffset() is None:raise ValueError("timestamp must be timezone-aware")
    return d.astimezone(UTC)

def validate_bars(rows,as_of,*,expected_starts=None):
    """OHLC validity & completeness; authoritative calendar provided by caller."""
    as_of=dt(as_of); good=[]; bad=[]
    # Duplicate identity, ordering and expected session coverage must share
    # the same UTC instant key. Invalid timestamps stay row-local failures.
    keyed=[]
    for r in rows:
        try:start=dt(r.get("bar_start"))
        except (ValueError,TypeError,OverflowError):start=None
        keyed.append((r,start))
    dates=Counter(start for _,start in keyed if start is not None)
    order=True; previous=None; jumps=[]
    for r,start in keyed:
        why=[]
        try:
            if start is None:raise ValueError("invalid bar start")
            if dates[start]>1:why.append("duplicate_start")
            end=dt(r["bar_end"])
            if previous and start<previous: order=False
            previous=start
            if end<=start:why.append("invalid_time_bounds")
            if end>as_of or r.get("is_closed")!=1:why.append("incomplete")
            publication=dt(r["published_at"]) if r.get("published_at") not in (None,"","UNKNOWN") else None
            revised=dt(r["revision_published_at"]) if r.get("revision_published_at") not in (None,"","UNKNOWN") else None
            if publication is not None:
                if publication<end:why.append("publication_before_close")
                if publication>as_of:why.append("not_available_as_of")
            if revised is not None:
                if revised<end or (publication is not None and revised<publication):why.append("revision_publication_order_invalid")
                if revised>as_of:why.append("revision_not_available_as_of")
            if r.get("retrieved_at") not in (None,"","UNKNOWN"):
                retrieved=dt(r["retrieved_at"])
                if retrieved<max(x for x in (end,publication,revised) if x is not None):why.append("retrieval_before_availability")
            if not r.get("timezone"):why.append("missing_timezone")
            o,h,l,c=(float(r[x]) for x in ("open","high","low","close"))
            if not all(math.isfinite(x) for x in (o,h,l,c)):why.append("nonfinite")
            elif not (l<=min(o,c) and h>=max(o,c) and h>=l):why.append("invalid_ohlc")
            if r.get("volume") not in (None,"UNKNOWN","N/A"):
                vol=float(r["volume"])
                if not math.isfinite(vol) or vol<0:why.append("invalid_volume")
                if vol==0 and o==h==l==c:why.append("zero_volume_flat_placeholder")
            if not r.get("source_id") or not r.get("instrument_id"):why.append("missing_provenance")
        except (ValueError,TypeError,KeyError,OverflowError):why.append("malformed")
        (bad if why else good).append(dict(r,validation_reasons=why))
    good.sort(key=lambda r:dt(r["bar_start"]))
    starts={dt(r["bar_start"]) for r in good}
    expected={dt(x) for x in expected_starts} if expected_starts is not None else None
    missing=sorted(x.isoformat() for x in expected-starts) if expected is not None else []
    unexpected=sorted(x.isoformat() for x in starts-expected) if expected is not None else []
    for a,b in zip(good,good[1:]):
        ca,cb=float(a["close"]),float(b["close"])
        if ca and abs((cb-ca)/abs(ca))>0.15:jumps.append(b["bar_start"])
    # Never delete real jumps or fabricate missing bars.
    return good,bad,{"valid":len(good),"rejected":len(bad),"rejected_reasons":dict(Counter(reason for r in bad for reason in r["validation_reasons"])),
        "time_order":order,"calendar_known":expected is not None,"missing":missing,"unexpected":unexpected,
        "coverage":len(starts&expected)/len(expected) if expected else None,"jump_flags":jumps,
        "continuity_verified":expected is not None and not missing and not unexpected and order and not bad}

@dataclass(frozen=True)
class ActualAttentionRequest:
    """Initial current scan evidence, independent of trade event and direction."""
    db_path:str|Path
    snapshot_id:str
    instrument_id:str
    execution_tf:str
    market_as_of:object
    decision_at:object

def _source_authorizations(matrix,instrument,decision):
    results=[]
    for r in matrix["rows"]:
        if r.get("instrument_id")!=instrument:continue
        p=r.get("purposes",{}).get(PURPOSE,{})
        v=evaluate(matrix,instrument,r["source_id"],PURPOSE,data_kind="MARKET_OHLC",quality_passed=True)
        duration=_grant_duration(r,decision) if p.get("scope")=="FORMAL_OHLC_EXPLICIT_GRANT" else "NOT_APPLICABLE"
        exact=sum(x.get("instrument_id")==instrument and x.get("source_id")==r["source_id"] for x in matrix["rows"])==1
        permission=(exact and r.get("data_kind")=="MARKET_OHLC" and p.get("rights_state")=="SUPPORTED_LIMITED"
                    and p.get("scope")=="FORMAL_OHLC_EXPLICIT_GRANT" and _dated_grant(r,decision))
        results.append(ActualSourceAuthorization(instrument,r["source_id"],r.get("data_kind","UNKNOWN"),
            p.get("rights_state","UNKNOWN"),p.get("scope","UNKNOWN"),duration,r.get("formal_quality_status","UNKNOWN"),
            v["reason"],bool(permission),bool(permission and v["allowed"] and v["formal_eligible"])))
    return tuple(results)

def _source_calendar_contract(asset,source_id,source_config):
    """Exact existing adapter boundary implementation, NOT venue availability.

    Binance Spot REST documentation defines default UTC kline intervals and
    UTC start/end query clocks. The current repository adapter requests that
    default and normalizes the inclusive close timestamp to an exclusive
    bar end; W1/MN are completed UTC D1 aggregations. No other source can
    borrow this convention merely by labelling a price CRYPTO_SPOT or UTC.
    This does not attest provider rights, actual traded history/listing,
    exchange downtime, source publication time, or market completeness.
    """
    if source_id!="binance_spot_rest":return None
    pair={"G15":("BTC/USDT","BTCUSDT"),"G16":("ETH/USDT","ETHUSDT")}.get(asset.get("instrument_id"))
    configured=(source_config.get("sources") or {}).get(source_id) or {}
    if (pair is None or asset.get("asset_class")!="CRYPTO_SPOT" or asset.get("exchange")!="Binance"
        or asset.get("timezone")!="UTC" or asset.get("currency")!="USDT" or asset.get("price_unit")!="USDT/base_unit"
        or asset.get("symbol")!=pair[0] or (asset.get("provider_symbols") or {}).get("binance")!=pair[1]
        or source_id not in asset.get("source_candidates",())
        or configured.get("base")!="https://data-api.binance.vision"
        or configured.get("docs")!="https://developers.binance.com/en/docs/products/spot/rest-api"):
        return None
    return {"contract_version":"BINANCE_SPOT_REST_DEFAULT_UTC_BOUNDARIES_V1",
            "source_id":source_id,"instrument_id":asset["instrument_id"],"symbol":pair[0],"provider_symbol":pair[1],
            "exchange":"Binance","timezone":"UTC","price_unit":"USDT/base_unit","contract_id":"SPOT","adjustment_type":"NONE",
            "native_klines":("H4","D1"),"derived_completed_utc_daily":("W1","MN"),
            "boundary_policy":"UTC_CONTIGUOUS_EXPECTED_BUCKETS_ONLY",
            "official_reference":"https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market",
            "actual_calendar_verified":False,"formal_eligible":False}

def _source_calendar_expected_starts(frame,tf,cutoff,asset,source_id,source_config):
    """Validate row metadata and UTC interval coverage for an exact adapter.

    Rebuild the canonical adapter contract instead of trusting a caller's
    supplied matching result. Tests may use fictional timestamp/identity
    metadata; no OHLC source grant or verified market history follows.
    """
    contract=_source_calendar_contract(asset,source_id,source_config)
    _require(contract is not None,"SOURCE_SPECIFIC_CALENDAR_RESOLVER_NOT_IMPLEMENTED")
    required=("instrument_id","source_id","timeframe","timezone","price_unit","contract_id","adjustment_type","trade_date","bar_start","bar_end")
    _require(all(k in frame for k in required) and not frame.empty,tf+"_SOURCE_CALENDAR_ROW_METADATA_MISSING")
    for k in ("instrument_id","source_id","timezone","price_unit","contract_id","adjustment_type"):
        _require(frame[k].notna().all() and frame[k].eq(contract[k]).all(),tf+"_SOURCE_CALENDAR_DEFINITION_MISMATCH:"+k)
    _require(frame.timeframe.notna().all() and frame.timeframe.eq(tf).all(),tf+"_SOURCE_CALENDAR_PERIOD_MISMATCH")
    starts=_calendar_24h(frame,tf,_utc(cutoff))
    _require(all(_utc(end)==_utc(i) for i,end in zip(frame.index,frame.bar_end)),
             tf+"_SOURCE_CALENDAR_CLOSE_IDENTITY_MISMATCH")
    _require(frame.trade_date.notna().all() and list(frame.trade_date)==[start.date().isoformat() for start in starts],
             tf+"_SOURCE_CALENDAR_TRADE_DATE_MISMATCH")
    return starts

def _utc_nested_prefix_receipt(frames,cutoff,decision_at,instrument_id,source_id):
    """Independent 24/7 UTC prefix and exact cross-period OHLC component.

    Works on already loaded rows; no database, permission or actual-use grant
    is created. Missing H4 coverage for any upper bar remains unverified,
    rather than accepting a matching partial candle as exact aggregation.
    """
    cut,decision=_utc(cutoff),_utc(decision_at)
    fields=("open","high","low","close")
    out={"lane":"UTC_PREFIX_NESTING_COMPONENT_ONLY","instrument_id":instrument_id,"source_id":source_id,
         "cutoff":str(cut),"decision_at":str(decision),"verified":False,"coverage_complete":False,
         "overlap_status":"NOT_RUN","periods":{},"reasons":[]}
    try:
        _require(cut<=decision and set(frames)==set(TF),"NESTING_CLOCK_OR_PERIOD_SCOPE_INVALID")
        for tf,f in frames.items():
            _require(not f.empty and isinstance(f.index,pd.DatetimeIndex) and f.index.tz is not None
                and f.index.is_unique and f.index.is_monotonic_increasing,tf+"_NESTING_INDEX_INVALID")
            _require(f.instrument_id.eq(instrument_id).all() and f.source_id.eq(source_id).all()
                and f.timeframe.eq(tf).all() and f.is_closed.isin([True,1]).all(),tf+"_NESTING_SOURCE_IDENTITY_INVALID")
            _calendar_24h(f,tf,cut)
            for end,r in f.iterrows():
                pub=_utc(r["published_at"]);rev=_utc(r["revision_published_at"]) if "revision_published_at" in f else pub if r.get("revision")==0 else None
                _require(_utc(r["bar_end"])==_utc(end) and rev is not None and end<=pub<=rev<=_utc(r["retrieved_at"])<=decision,
                         tf+"_NESTING_AVAILABILITY_INVALID")
                o,h,l,c=map(float,(r[k] for k in fields))
                _require(all(math.isfinite(x) and x>0 for x in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h,tf+"_NESTING_OHLC_INVALID")
        raw=frames["H4"];step=pd.Timedelta(hours=4);first=_utc(raw.iloc[0]["bar_start"])
        for tf in ("MN","W1","D1"):
            f=frames[tf];matched=0;uncovered=0;mismatch=0
            for end,r in f.iterrows():
                start=_utc(r["bar_start"]);end=_utc(end)
                if start<first:
                    uncovered+=1;continue
                parts=raw.iloc[raw.index.searchsorted(start,side="right"):raw.index.searchsorted(end,side="right")]
                if len(parts)!=int((end-start)/step) or parts.empty or _utc(parts.index[0])!=start+step or _utc(parts.index[-1])!=end:
                    uncovered+=1;continue
                aggregate=(float(parts.open.iloc[0]),float(parts.high.max()),float(parts.low.min()),float(parts.close.iloc[-1]))
                if aggregate!=tuple(float(r[k]) for k in fields):mismatch+=1
                else:matched+=1
            disposition=("MISMATCH_ON_OVERLAP" if mismatch else "NO_COMPLETE_OVERLAP" if not matched else
                         "EXACT_OVERLAP_PARTIAL" if uncovered else "EXACT_OVERLAP_COMPLETE")
            out["periods"][tf]={"rows":len(f),"matched":matched,"uncovered":uncovered,"mismatch":mismatch,
                                "coverage_complete":uncovered==0,"overlap_status":disposition}
            if uncovered:out["reasons"].append(tf+"_INCOMPLETE_H4_NESTING_COVERAGE")
            if mismatch:out["reasons"].append(tf+"_EXACT_H4_AGGREGATION_MISMATCH")
        out["periods"]["H4"]={"rows":len(raw),"matched":len(raw),"uncovered":0,"mismatch":0,
                             "coverage_complete":True,"overlap_status":"EXACT_OVERLAP_COMPLETE"}
        periods=tuple(out["periods"].values())
        out["coverage_complete"]=all(v["coverage_complete"] for v in periods)
        out["overlap_status"]=("MISMATCH_ON_OVERLAP" if any(v["mismatch"] for v in periods) else
                               "NO_COMPLETE_OVERLAP_FOR_ONE_OR_MORE_PERIODS" if any(not v["matched"] for v in periods) else
                               "EXACT_OVERLAP_COMPLETE" if out["coverage_complete"] else "EXACT_OVERLAP_PARTIAL")
        out["prefix_digests"]=historical_prefix_digests(frames,cut)
        out["availability_digests"]=_availability_digests(frames,cut,decision)
        out["verified"]=not out["reasons"]
    except (Blocked,ValueError,TypeError,KeyError,AttributeError,OverflowError) as ex:
        out["reasons"].append(str(ex) if isinstance(ex,Blocked) else "NESTING_COMPONENT_UNVERIFIED:"+type(ex).__name__)
    out["receipt_sha256"]=_sha(out)
    return out

def _read_approved(request,asset,config,matrix,granted,market,decision,native_calendar=None):
    path=_safe_db_path(request.db_path,create=False)
    _require(path is not None,"APPROVED_DATABASE_UNAVAILABLE")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        meta=db.execute("SELECT * FROM snapshots WHERE snapshot_id=?",(request.snapshot_id,)).fetchone()
        _require(meta is not None,"SNAPSHOT_NOT_FOUND")
        manifest=json.loads(meta["manifest_json"])
        _require(meta["config_hash"]==digest([*config,matrix])==manifest["config_hash"]
            and manifest["snapshot_id"]==request.snapshot_id and manifest["version"]=="v4.2-production"
            and _utc(meta["as_of"])==_utc(manifest["as_of"])<=decision,"SNAPSHOT_CONFIG_OR_DECISION_MISMATCH")
        matched=[a for a in manifest["assets"] if a["instrument_id"]==request.instrument_id]
        arow=db.execute("SELECT metadata_json FROM instruments WHERE snapshot_id=? AND instrument_id=?",(request.snapshot_id,request.instrument_id)).fetchone()
        qrow=db.execute("SELECT * FROM quality WHERE snapshot_id=? AND instrument_id=?",(request.snapshot_id,request.instrument_id)).fetchone()
        _require(len(matched)==1 and arow is not None and qrow is not None,"SNAPSHOT_ASSET_OR_QUALITY_MISSING")
        a=matched[0]
        _require(a==json.loads(arow[0]) and all(a.get(k)==v for k,v in asset.items()) and a.get("common_data_pass") is True
            and qrow["eligible"]==1 and qrow["checks_passed"]==a.get("checks_passed")==5 and qrow["grade"]==a.get("quality_grade") in {"S","A","B"}
            and set(a.get("data_checks",{}))==set(CHECKS) and all(v is True for v in a["data_checks"].values())
            and json.loads(qrow["quality_json"])=={k:a[k] for k in ("data_checks","status","periods")},"APPROVED_ASSET_QUALITY_SCOPE_MISMATCH")
        required=set(asset["required_structure"])|set(asset["required_execution"])
        periods=review_periods(request.instrument_id,required)
        source_ids={a["periods"][tf]["source_id"] for tf in periods}
        _require(len(source_ids)==1 and source_ids<=granted and all(a["periods"][tf]["approved"] is True for tf in periods),"EXACT_PERIOD_SOURCE_RIGHTS_OR_APPROVAL_MISSING")
        # Exact source contract: a UTC crypto label cannot authorize a
        # different provider, archive or venue's bar calendar.
        source=next(iter(source_ids));contract=_source_calendar_contract(asset,source,config[1])
        schedule=None
        if native_calendar is not None:
            from .formal_native_fx_calendar import parse_registered
            schedule=parse_registered(native_calendar,asset=asset,source_id=source,config=config,matrix=matrix,
                                       snapshot_id=request.snapshot_id,market=market,decision=decision)
            contract=schedule['contract']
        _require(contract is not None,"SOURCE_SPECIFIC_CALENDAR_RESOLVER_NOT_IMPLEMENTED")
        frames={}
        for tf in periods:
            rows=db.execute("""SELECT b.*,r.content_hash,r.payload_json AS original
                    FROM approved_bars b JOIN raw r ON r.snapshot_id=b.snapshot_id
                      AND r.instrument_id=b.instrument_id AND r.source_id=b.source_id
                      AND r.timeframe=b.timeframe AND r.bar_start=b.bar_start AND r.revision=b.revision
                    WHERE b.snapshot_id=? AND b.instrument_id=? AND b.timeframe=? ORDER BY b.bar_start""",
                    (request.snapshot_id,request.instrument_id,tf)).fetchall()
            count=db.execute("SELECT count(*) FROM approved_bars WHERE snapshot_id=? AND instrument_id=? AND timeframe=?",
                    (request.snapshot_id,request.instrument_id,tf)).fetchone()[0]
            _require(len(rows)==count and len(rows)>=MINIMUM[tf],tf+"_APPROVED_RAW_MEMBERSHIP_OR_WARMUP_MISSING")
            raw=[]
            for r in rows:
                v=json.loads(r["payload_json"])
                _require(r["original"]==r["payload_json"] and r["content_hash"]==digest({k:x for k,x in v.items() if k not in ("retrieved_at","revision")})
                    and all(r[k]==v[k] for k in ("instrument_id","source_id","timeframe","bar_start","bar_end","revision"))
                    and v["source_id"]==source and v["archive_allowed"] is True and v["production_allowed"] is True
                    and v["price_unit"]==asset["price_unit"] and v["timezone"]==asset["timezone"]
                    and v.get("adjustment_type") not in (None,"UNKNOWN")
                    and not any(isinstance(v.get(k),str) and v[k].startswith("SYNTHETIC_") for k in ("source_id","instrument_id")),
                    tf+"_RAW_PAYLOAD_OR_SOURCE_DEFINITION_MISMATCH")
                end=_utc(v["bar_end"]);pub=_utc(v["published_at"])
                # Revision availability must be explicit for revised content.
                rev=_utc(v["revision_published_at"]) if "revision_published_at" in v else pub if v["revision"]==0 else None
                ret=_utc(v["retrieved_at"])
                _require(rev is not None and end<=pub<=rev<=ret<=decision and end<=market,tf+"_ACTUAL_AVAILABILITY_OR_PREFIX_MISMATCH")
                _require(all(math.isfinite(float(v[k])) and float(v[k])>0 for k in ("open","high","low","close")),tf+"_NONPOSITIVE_OR_NONFINITE_PRICE")
                raw.append(v)
            f=pd.DataFrame(raw);f.index=pd.DatetimeIndex([_utc(v["bar_end"]) for v in raw])
            _require(f.index.is_unique and f.index.is_monotonic_increasing,tf+"_DUPLICATE_OR_NONMONOTONIC_BAR")
            if schedule is None:
                expected=_source_calendar_expected_starts(f,tf,market,asset,source,config[1])
            else:
                from .formal_native_fx_calendar import expected_starts
                expected=expected_starts(f,tf,schedule)
            _,bad,q=validate_bars(raw,decision.to_pydatetime(),expected_starts=expected)
            _require(not bad and q["continuity_verified"],tf+"_INDEPENDENT_OHLC_CALENDAR_VALIDATION_FAILED")
            frames[tf]=f
    if schedule is not None:
        from .formal_native_fx_calendar import exact_h4_nesting
        _require(exact_h4_nesting(frames,schedule),"NATIVE_FX_COMPLETE_H4_NESTING_UNVERIFIED")
    return frames,source

def _approved_current_source(request,market,decision,stage,*,native_calendar=None):
    """One exact source/rights boundary for both initial and event scans."""
    config=load_config();matrix=load_matrix()
    matches=[a for a in config[0]["instruments"] if a["instrument_id"]==request.instrument_id]
    _require(len(matches)==1 and request.execution_tf in matches[0]["required_execution"],"CONFIGURED_ASSET_OR_EXECUTION_SCOPE_INVALID")
    if isinstance(request,ActualProofRequest):
        _require(bool(request.zone_id) and bool(request.snapshot_id),"MISSING_EXACT_FREEZE_OR_SNAPSHOT_ID")
    else:
        _require(bool(request.snapshot_id),"MISSING_EXACT_SNAPSHOT_ID")
    asset=matches[0];authorizations=_source_authorizations(matrix,request.instrument_id,decision)
    allowed={r.source_id for r in authorizations if r.permission_scope_verified}
    _require(bool(allowed),"EXACT_DATED_FORMAL_PRIVATE_SOURCE_GRANT_MISSING")
    stage("PRIVATE_SOURCE_SCOPE",verified=True,matrix_sha256=digest(matrix),source_ids=tuple(sorted(allowed)))
    granted={r.source_id for r in authorizations if r.matrix_producer_ready}
    _require(bool(granted),"SOURCE_MATRIX_QUALITY_INTAKE_GATE_UNVERIFIED")
    if native_calendar is None:
        calendar_contracts={source:c for source in granted if (c:=_source_calendar_contract(asset,source,config[1])) is not None}
    else:
        from .formal_native_fx_calendar import canonical_contract
        calendar_contracts={source:c for source in granted if (c:=canonical_contract(asset,source,config[1])) is not None}
    _require(bool(calendar_contracts),"SOURCE_SPECIFIC_CALENDAR_RESOLVER_NOT_IMPLEMENTED")
    stage("SOURCE_CALENDAR_ADAPTER_SCOPE",adapter_scope_verified=True,actual_calendar_verified=False,
          source_contract_sha256=tuple((source,_sha(c)) for source,c in sorted(calendar_contracts.items())))
    frames,source=_read_approved(request,asset,config,matrix,granted,market,decision,**({} if native_calendar is None else {'native_calendar':native_calendar}))
    return frames,source,calendar_contracts[source]
