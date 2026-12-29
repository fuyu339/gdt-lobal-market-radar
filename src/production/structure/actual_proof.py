"""ACTUAL-only full-scope evidence producer, independent of narrow FormalSnapshot.

No caller-supplied OHLC, independent flags, calendars, hashes or synthetic
fixture are accepted. Read only from the approved DB after a fresh exact-pair
rights check; use raw records, deterministic calendar and independent geometry
and scope recomputation. A local matching registry geometry is NOT yet a
market-prefix/actual-known-time signer. The typed result never conveys formal
trade eligibility; an unresolved stage stays explicitly BLOCKED. No I/O writes.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict
from hashlib import sha256
from pathlib import Path
from contextlib import closing
from collections import Counter
from urllib.parse import urlsplit
import json,sqlite3,math
import pandas as pd
from src.production.data.entitlements import load_matrix,evaluate
from src.production.data.pipeline import load_config
from src.production.data.storage import _safe_db_path,digest
from src.production.data.quality import CHECKS,MINIMUM,validate_bars
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.structure.formal_replay import _availability_digests

TF=("MN","W1","D1","H4")
PURPOSE="PRIVATE_DAILY_RADAR"

def _utc(v):
    t=pd.Timestamp(v)
    if pd.isna(t) or t.tzinfo is None:raise ValueError("aware timestamp required")
    return t.tz_convert("UTC")

def _sha(v):
    return sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=str,allow_nan=False).encode()).hexdigest()

@dataclass(frozen=True)
class ActualProofRequest:
    db_path: str|Path
    snapshot_id:str
    instrument_id:str
    execution_tf:str
    # Both roots are exact execution closes; decision is actual observed
    # deadline, not a historical simulated timestamp or a guessed bar-end.
    market_as_of:object
    freeze_market_as_of:object
    signal_start:object
    decision_at:object
    prior_decision_at:object
    zone_id:str
    registry:object|None=None
    registry_scope:str|None=None

@dataclass(frozen=True)
class ActualScopedProof:
    request_scope:tuple
    status:str
    stages:tuple
    reasons:tuple
    proof_sha256:str
    lane:str="ACTUAL_READ_ONLY"
    formal_eligible:bool=False
    actual_runtime_ready:bool=False
    # Deliberately not FormalSnapshot; adapters cannot consume this type until
    # durable complete-source/registry and actual event/obstacle verification.
    def integrity_bound(self):
        return (self.lane=="ACTUAL_READ_ONLY" and self.formal_eligible is False
            and self.actual_runtime_ready is False
            and self.proof_sha256==_sha([self.request_scope,self.status,self.stages,self.reasons,self.lane,False,False]))

class Blocked(ValueError): pass

def _require(ok,reason):
    if not ok:raise Blocked(reason)

def _official_evidence(url):
    """Syntactic evidence-link check; the reviewed canonical matrix is authority."""
    try:
        u=urlsplit(url)
        return u.scheme=="https" and bool(u.hostname) and not u.username and not u.password
    except (TypeError,ValueError):return False

def _grant_duration(row,decision):
    """Check dated or explicitly evidenced open-ended scope, never infer infinity.

    A perpetual/open-ended grant is not an author strategy rule. A canonical
    reviewer must explicitly record the official duration evidence URL and
    reference; no expiry field alone is not evidence. All grant states remain
    subject to actual revocation/revalidation from the canonical matrix.
    """
    p=row["purposes"][PURPOSE]
    try:
        evidence=tuple(row.get("source_evidence_urls") or ())
        if not evidence or not all(_official_evidence(u) for u in evidence):return "OFFICIAL_EVIDENCE_MISSING"
        start,verified=_utc(p["effective_from"]),_utc(p["verified_at"])
        if start>decision or verified>decision:return "NOT_YET_EFFECTIVE_OR_VERIFIED"
        duration=p.get("duration_kind","DATED")
        if duration=="DATED":
            until=_utc(p["valid_until"])
            if until<start:return "INVALID_DATED_SCOPE"
            return "VERIFIED_DATED" if decision<=until else "EXPIRED"
        if duration not in {"PERPETUAL_EXPLICIT","OPEN_ENDED_EXPLICIT"}:return "DURATION_KIND_UNSUPPORTED"
        url=p.get("official_duration_evidence_url");reference=p.get("official_duration_reference")
        if (p.get("valid_until") is not None or not _official_evidence(url) or url not in evidence
            or not isinstance(reference,str) or not reference.strip()):return "EXPLICIT_OPEN_ENDED_EVIDENCE_MISSING_OR_CONFLICT"
        return "VERIFIED_"+duration
    except (KeyError,TypeError,ValueError):return "DURATION_OR_VERIFICATION_DATE_MISSING"

def _dated_grant(row,decision):
    """Compatibility name for explicit time-bounded or documented open scope."""
    return _grant_duration(row,decision) in {"VERIFIED_DATED","VERIFIED_PERPETUAL_EXPLICIT","VERIFIED_OPEN_ENDED_EXPLICIT"}

@dataclass(frozen=True)
class ActualSourceAuthorization:
    instrument_id:str
    source_id:str
    data_kind:str
    rights_state:str
    rights_scope:str
    duration_state:str
    matrix_quality_status:str
    policy_reason:str
    permission_scope_verified:bool
    matrix_producer_ready:bool
    # Current matrix evidence permits only an intake boundary, never actual
    # observed quality or an executable price/zone.
    actual_quality_status:str="NOT_RUN"
    formal_eligible:bool=False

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

def _granted_source_ids(matrix,instrument,decision):
    return {r.source_id for r in _source_authorizations(matrix,instrument,decision) if r.matrix_producer_ready}

def _verifier_limitations(asset):
    """Engineering support only, independent of instrument author eligibility."""
    required=set(asset["required_structure"])|set(asset["required_execution"])
    reasons=[]
    if required!=set(TF):reasons.append("FULL_VERIFIER_NON_FOUR_PERIOD_SCOPE_NOT_IMPLEMENTED")
    if asset["asset_class"]!="CRYPTO_SPOT" or asset["timezone"]!="UTC":reasons.append("VENUE_CALENDAR_RESOLVER_NOT_IMPLEMENTED")
    if asset["asset_class"]=="YIELD":reasons.append("NONPOSITIVE_YIELD_DOMAIN_NOT_SUPPORTED_BY_ACTUAL_VERIFIER")
    return tuple(reasons)

def preflight_actual_universe():
    """Metadata-only current check of exactly 61 core + 8 reserve assets.

    No DB/path argument, invented market close, signal, price, zone, calendar
    claim, or actual account access. Canonical metadata alone is read.
    """
    checked=pd.Timestamp.now(tz="UTC")
    config=load_config();matrix=load_matrix()
    assets=config[0]["instruments"]
    expected=[*(f"G{i:02d}" for i in range(1,38)),*(f"A{i:02d}" for i in range(1,25)),*(f"R{i:02d}" for i in range(1,9))]
    _require([a["instrument_id"] for a in assets]==expected,"FIXED_69_ASSET_UNIVERSE_MISMATCH")
    known=set(expected);_require(all(r["instrument_id"] in known for r in matrix["rows"]),"MATRIX_CONTAINS_UNCONFIGURED_ASSET")
    rows=[];all_sources=[]
    for a in assets:
        iid=a["instrument_id"];sources=_source_authorizations(matrix,iid,checked);all_sources.extend(sources)
        grants=tuple(r.source_id for r in sources if r.permission_scope_verified)
        ready=tuple(r.source_id for r in sources if r.matrix_producer_ready)
        limitations=_verifier_limitations(a)
        rows.append({"instrument_id":iid,"symbol":a["symbol"],"pool":a["pool"],"asset_class":a["asset_class"],
             "required_structure":tuple(a["required_structure"]),"required_execution":tuple(a["required_execution"]),
             "configured_execution_scope":"EXECUTION_PATH_CONFIGURED" if a["required_execution"] else "STRUCTURE_ONLY_BY_CONFIG",
             "private_source_rights_status":"VERIFIED_SCOPE" if grants else "BLOCKED_PERMISSION",
             "matrix_producer_intake_status":"READY_FOR_INDEPENDENT_ACTUAL_DATA_CHECK" if ready and not limitations else "BLOCKED",
             "source_grant_ids":grants,"matrix_intake_source_ids":ready,"verifier_limitations":limitations,
             "source_authorizations":tuple(asdict(x) for x in sources),
             "actual_ohlc_quality":"NOT_RUN","actual_geometry":"NOT_RUN","actual_runtime_ready":False,
             "formal_eligible":False,"eligibility":"UNKNOWN"})
    result={"status":"METADATA_PREFLIGHT_COMPLETE","checked_at":str(checked),"matrix_version":matrix.get("version"),
        "matrix_sha256":digest(matrix),"instrument_config_sha256":digest(config[0]),"lane":"ACTUAL_METADATA_ONLY",
        "fixed_asset_count":len(rows),"core_count":sum(r["pool"] in ("global","etf") for r in rows),"reserve_count":sum(r["pool"]=="reserve" for r in rows),
        "source_pair_count":len(all_sources),"rights_state_counts":dict(Counter(r.rights_state for r in all_sources)),
        "source_data_kind_counts":dict(Counter(r.data_kind for r in all_sources)),
        "market_ohlc_rights_state_counts":dict(Counter(r.rights_state for r in all_sources if r.data_kind=="MARKET_OHLC")),
        "source_scope_verified_count":sum(r.permission_scope_verified for r in all_sources),
        "asset_scope_verified_count":sum(bool(r["source_grant_ids"]) for r in rows),
        "asset_matrix_intake_ready_count":sum(r["matrix_producer_intake_status"]=="READY_FOR_INDEPENDENT_ACTUAL_DATA_CHECK" for r in rows),
        "verifier_limitation_counts":dict(Counter(k for r in rows for k in r["verifier_limitations"])),
        "configured_structure_only_count":sum(not r["required_execution"] for r in rows),
        "actual_data_db_opened":False,"live_requests":0,"actual_approved_ohlc_count":0,
        "actual_runtime_ready_count":0,"formal_eligible_count":0,"rows":rows}
    result["metadata_sha256"]=_sha(result)
    return result

def _calendar_24h(frame,tf,cutoff):
    """Exact UTC 24/7 closes, not generic weekdays; no exchange holiday guess."""
    if tf=="H4":offset=pd.offsets.Hour(4);latest=cutoff.floor("4h");first=frame.index[0].floor("4h")
    elif tf=="D1":offset=pd.offsets.Day();latest=cutoff.floor("D");first=frame.index[0].floor("D")
    elif tf=="W1":
        offset=pd.offsets.Week(weekday=0);latest=cutoff.floor("D")-pd.Timedelta(days=cutoff.weekday())
        first=frame.index[0].floor("D")-pd.Timedelta(days=frame.index[0].weekday())
    elif tf=="MN":
        offset=pd.offsets.MonthBegin();latest=cutoff.floor("D").replace(day=1)
        first=frame.index[0].floor("D").replace(day=1)
    else:raise Blocked("UNSUPPORTED_PERIOD")
    ends=pd.date_range(first,latest,freq=offset)
    _require(len(ends)==len(frame) and frame.index.equals(ends),tf+"_EXACT_UTC_CALENDAR_MISMATCH")
    expected_starts=[x-offset for x in ends]
    _require([_utc(x) for x in frame.bar_start]==expected_starts,tf+"_EXACT_UTC_SESSION_START_MISMATCH")
    return expected_starts

def _read_approved(request,asset,config,matrix,granted,market,decision):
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
        # Current independent reviewer requires all four periods; missing
        # optional H4 is an engineering scope limitation, not a rule upgrade.
        required=set(asset["required_structure"])|set(asset["required_execution"])
        _require(required==set(TF),"FULL_VERIFIER_NON_FOUR_PERIOD_SCOPE_NOT_IMPLEMENTED")
        source_ids={a["periods"][tf]["source_id"] for tf in TF}
        _require(len(source_ids)==1 and source_ids<=granted and all(a["periods"][tf]["approved"] is True for tf in TF),"EXACT_PERIOD_SOURCE_RIGHTS_OR_APPROVAL_MISSING")
        # Independently supported calendar resolver: UTC continuous crypto.
        # A licensed FX/ETF source still must await appropriate venue resolver.
        _require(asset["asset_class"]=="CRYPTO_SPOT" and asset["timezone"]=="UTC","VENUE_CALENDAR_RESOLVER_NOT_IMPLEMENTED")
        frames={};source=next(iter(source_ids))
        for tf in TF:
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
            expected=_calendar_24h(f,tf,market)
            _,bad,q=validate_bars(raw,decision.to_pydatetime(),expected_starts=expected)
            _require(not bad and q["continuity_verified"],tf+"_INDEPENDENT_OHLC_CALENDAR_VALIDATION_FAILED")
            frames[tf]=f
    return frames,source

def _registry_match(request,freeze,prior_deadline,full_rows):
    """Read exact existing versions; don't write and don't invent 'known_at'."""
    from src.production.structure.registry import ZoneRegistry
    if not isinstance(request.registry,ZoneRegistry) or not request.registry_scope:return None
    batch=request.registry.as_of(request.registry_scope,prior_deadline)
    if not batch or not freeze<=_utc(batch["known_at"])<=prior_deadline:return None
    child=full_rows.get(request.zone_id)
    parent=full_rows.get(child.get("actual_parent_id")) if child else None
    if child is None or parent is None:return None
    def find(row):
        aa=[x for x in batch["zones"] if (x["timeframe"],x["kind"],x["zone_lower"],x["zone_upper"],tuple(x["constituent_ids"]))==
            (row["timeframe"],row["kind"],*row["bounds"],tuple(row["constituents"]))]
        return aa[0] if len(aa)==1 else None
    x,y=find(child),find(parent)
    if not x or not y or x["parent_zone_id"]!=y["zone_id"] or x["parent_zone_version"]!=y["zone_version"]:return None
    if not all(_utc(r["first_known_at"])<=_utc(r["version_known_at"])<=_utc(batch["known_at"]) for r in (x,y)):return None
    return {"batch_id":batch["batch_id"],"known_at":batch["known_at"],"child_id":x["zone_id"],"child_version":x["zone_version"],"parent_id":y["zone_id"],"parent_version":y["zone_version"]}

def produce_actual_scoped_proof(request:ActualProofRequest)->ActualScopedProof:
    """Independent, no-write source-to-structure component verification.

    Current grants authorize no real market OHLC; returns BLOCKED prior to
    opening DB. Future source input can reach exact recomputation but the
    durable prefix-bound registry signer and actual first-obstacle/quote event
    producer remain explicit unmet integration dependencies.
    """
    if type(request) is not ActualProofRequest:raise TypeError("actual typed request required")
    stages=[];reasons=[]
    scope=tuple((k,str(getattr(request,k))) for k in ("snapshot_id","instrument_id","execution_tf","market_as_of","freeze_market_as_of","signal_start","decision_at","prior_decision_at","zone_id"))
    def stage(name,**kwargs):stages.append((name,kwargs))
    try:
        market,freeze,signal,decision,prior=map(_utc,(request.market_as_of,request.freeze_market_as_of,request.signal_start,request.decision_at,request.prior_decision_at))
        _require(freeze<signal<=market<=decision<=pd.Timestamp.now(tz="UTC") and freeze<=prior<decision,"TWO_CLOCK_SCOPE_INVALID")
        config=load_config();matrix=load_matrix()
        matches=[a for a in config[0]["instruments"] if a["instrument_id"]==request.instrument_id]
        _require(len(matches)==1 and request.execution_tf in matches[0]["required_execution"],"CONFIGURED_ASSET_OR_EXECUTION_SCOPE_INVALID")
        _require(bool(request.zone_id) and bool(request.snapshot_id),"MISSING_EXACT_FREEZE_OR_SNAPSHOT_ID")
        asset=matches[0];authorizations=_source_authorizations(matrix,request.instrument_id,decision)
        allowed={r.source_id for r in authorizations if r.permission_scope_verified}
        _require(bool(allowed),"EXACT_DATED_FORMAL_PRIVATE_SOURCE_GRANT_MISSING")
        stage("PRIVATE_SOURCE_SCOPE",verified=True,matrix_sha256=digest(matrix),source_ids=tuple(sorted(allowed)))
        granted={r.source_id for r in authorizations if r.matrix_producer_ready}
        _require(bool(granted),"SOURCE_MATRIX_QUALITY_INTAKE_GATE_UNVERIFIED")
        frames,source=_read_approved(request,asset,config,matrix,granted,market,decision)
        ex=frames[request.execution_tf];ix=ex.index.get_indexer([freeze,signal])
        _require(ix[0]>=0 and ix[1]==ix[0]+1,"EXACT_PRE_SIGNAL_EXECUTION_ROOT_MISMATCH")
        # Before first possible touch, not simply the event's later decision.
        # If finer touch timing is needed it is UNKNOWN, not a new strategy rule.
        _require(prior<=_utc(ex.iloc[ix[1]]["bar_start"]),"ACTUAL_PRE_TOUCH_TIME_UNKNOWN")
        stage("APPROVED_RAW_CALENDAR_SOURCE",verified=True,source_id=source,period_counts={t:len(f) for t,f in frames.items()},
            prefix_digests=historical_prefix_digests(frames,market),availability_digests=_availability_digests(frames,market,decision))
        used={t:f.loc[f.index<=freeze] for t,f in frames.items()}
        _require(all(len(f)>=MINIMUM[t] for t,f in used.items()),"FREEZE_WARMUP_INCOMPLETE")
        # The selected existing raw version must have been genuinely available
        # before the earlier actual decision; later revised rows cannot pass.
        for t,f in used.items():
            for _,r in f.iterrows():
                _require(_utc(r["retrieved_at"])<=prior and _utc(r.get("revision_published_at",r["published_at"]))<=prior,t+"_FREEZE_DATA_NOT_ACTUALLY_AVAILABLE")
        from src.production.structure.automatic import calculate_automatic_structure
        from src.production.structure.full_fusion_audit import audit_full_fused_candidate_roles
        from src.production.structure.reviewer import review_automatic_structure
        fresh=calculate_automatic_structure(used,freeze,execution_tf=request.execution_tf,event_frame=used["H4"],include_raw_evidence=True)
        independent=review_automatic_structure(used,freeze,instrument_id=request.instrument_id,event_frame=used["H4"],detected=fresh)
        _require(independent.proof_bound() and independent.raw_geometry_complete and len(independent.method_results)==28,"INDEPENDENT_ALL_METHOD_GEOMETRY_INCOMPLETE")
        full=audit_full_fused_candidate_roles(used,used["H4"],freeze,fresh,instrument_id=request.instrument_id,scope_zone_id=request.zone_id)
        scoped=full.get("scope_audit") or {}
        _require(scoped.get("complete_method_qualifications_verified") is True and scoped.get("complete_fusion_impact_closure_verified") is True,"RELEVANT_METHOD_OR_FULL_FUSION_SCOPE_UNRESOLVED")
        row=full["rows"].get(request.zone_id) or {}
        _require(row.get("timeframe")==request.execution_tf and row.get("parent_link_exact") is True and row.get("local_ledger_verified") is True and row.get("local_rating_exact") is True,"EXACT_CHILD_PARENT_OR_REACTION_LEDGER_UNVERIFIED")
        stage("INDEPENDENT_SCOPE",verified=True,raw_geometry_sha256=independent.proof_digest,
            full_fusion_sha256=full["proof_sha256"],detector_sha256=fresh["strategy_candidate_view"]["snapshot_digest"],
            freeze_prefix_digests=historical_prefix_digests(used,freeze),freeze_availability_digests=_availability_digests(used,freeze,prior))
        actual=_registry_match(request,freeze,prior,full["rows"])
        _require(actual is not None,"ACTUAL_DURABLE_CHILD_PARENT_VERSION_NOT_FOUND")
        stage("REGISTRY_GEOMETRY_VERSION_MATCH",verified=True,**actual)
        # Current registry batches commit membership and known time but lack
        # actual source-prefix and market-as-of binding. This is not a signer,
        # and scoped structure closure is not first-obstacle universe proof.
        reasons.extend(("REGISTRY_ACTUAL_PREFIX_COMMITMENT_REQUIRED","ACTUAL_INDEPENDENT_FIRST_OBSTACLE_AND_EVENT_PRODUCER_NOT_WIRED"))
    except Blocked as ex:reasons.append(str(ex))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,sqlite3.Error,OSError) as ex:
        # No raw price, file path or exception text in portable receipt.
        reasons.append("ACTUAL_PROOF_STAGE_UNVERIFIED:"+type(ex).__name__)
    status="BLOCKED";stages=tuple(stages);reasons=tuple(reasons)
    return ActualScopedProof(scope,status,stages,reasons,_sha([scope,status,stages,reasons,"ACTUAL_READ_ONLY",False,False]))

def reverify_actual_scoped_proof(request:ActualProofRequest,claimed:ActualScopedProof):
    """Do not treat a persisted hash or arbitrary dataclass as authority.

    Recompute from actual current inputs. A stale/edited claim is not accepted;
    even a matching blocked receipt does not authorize execution/publication.
    """
    fresh=produce_actual_scoped_proof(request)
    return {"receipt":fresh,"same_integrity_receipt":type(claimed) is ActualScopedProof and claimed.integrity_bound() and claimed==fresh,
            "actual_runtime_ready":False,"formal_eligible":False}
