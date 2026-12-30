"""Formal historical candidate *requirements* and independent proof coverage.

Production-only: exact calendar cutoffs, approved point-in-time prefixes, and
complete frozen zone/obstacle catalogs are prerequisites. Never look backward
from today's zone list, infer no-signal from empty/unverified inputs, or turn
OHLC-only/hypothetical diagnostics into executable decisions.

This module intentionally does not create CandidateInventory from unverifiable
evidence. It produces exhaustive REQUIREMENTS from verified catalogs, validates
actual PA/G adapter results against every slot, and requires the existing
transactional replay verifier for active-event transitions. A final live
candidate/quote enumerator remains not implemented where evidence is missing.
"""
from __future__ import annotations
from dataclasses import dataclass,field,asdict
import hashlib,json
from typing import Any,Mapping
import pandas as pd
from src.patterns import valid_bar,pinbar,engulfing
from src.production.data.quality import MINIMUM,CHECKS
from src.production.pa import ZoneEvidence,ObstacleEvidence
from src.production.integration.pa_adapter import historical_prefix_digests,historical_prefix_digest_series
from src.production.integration.g_adapter import GAdapterResult

@dataclass(frozen=True)
class CatalogZone:
    zone:ZoneEvidence
    parent:ZoneEvidence
    linked_parent_id:str
    link_verified:bool|None
    freeze_proof_id:str

@dataclass(frozen=True)
class VerifiedCutoffCatalog:
    instrument_id:str
    snapshot_id:str
    timeframe:str
    as_of:Any
    rules_hash:str
    prefix_digests:Mapping[str,str]
    evidence_id:str
    origin:str
    zones:tuple[CatalogZone,...]
    obstacles:tuple[ObstacleEvidence,...]
    zone_set_complete:bool|None
    obstacle_set_complete:bool|None
    role_star_parent_verified:bool|None
    revisions_verified:bool|None

@dataclass(frozen=True)
class VerifiedCalendar:
    instrument_id:str
    timeframe:str
    cutoff:Any
    expected_bar_ends:tuple[Any,...]
    evidence_id:str
    source_id:str
    verified:bool|None
    latest_expected_complete_verified:bool|None
    continuity_verified:bool|None

@dataclass(frozen=True)
class CandidateSlot:
    slot_id:str
    method:str
    instrument_id:str
    snapshot_id:str
    timeframe:str
    cutoff:str
    rules_hash:str
    direction:str
    rule:str
    signal_idx:int
    pattern_start_idx:int
    prior_as_of:str
    prior_evidence_id:str
    signal_evidence_id:str
    prior_prefix_digests:Mapping[str,str]
    signal_prefix_digests:Mapping[str,str]
    zone_id:str|None
    zone_version:Any
    zone_freeze_proof_id:str|None

@dataclass(frozen=True)
class AdapterEvaluation:
    """Actual result + explicit independently verified archive reference.

    evaluator_verified cannot be set merely because result JSON exists. The
    provenance must be the actual adapter invocation from reviewed sources.
    Missing/incomplete/UNKNOWN adapter results never prove coverage.
    """
    slot_id:str
    adapter_result:Any
    evidence_ref:str
    evidence_sha256:str
    evaluator_verified:bool|None

def _utc(x):
    try:
        t=pd.Timestamp(x)
        return None if pd.isna(t) or t.tz is None else t.tz_convert("UTC")
    except (ValueError,TypeError):return None

def _iso(x):
    t=_utc(x)
    return None if t is None else t.isoformat()

def _digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),default=str,
                                     ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def _check_str(x):return isinstance(x,str) and bool(x.strip())

def _sha(x):return isinstance(x,str) and len(x)==64 and all(c in "0123456789abcdef" for c in x)

def _positive(x):
    try:return pd.notna(x) and not isinstance(x,bool) and 0<float(x)<float("inf")
    except (ValueError,TypeError):return False

def _fail(reasons,*,scope=None):
    return {"status":"NOT_RUN","formal_exhaustive":False,"live_inventory_ready":False,
            "reasons":list(dict.fromkeys(reasons)),"scope":scope,"cutoffs":[],"slots":[],
            "requirements_verified":False}

def catalog_from_verified_snapshot(snapshot,*,rules_hash):
    """Bridge independently reviewed FormalSnapshot, never build today's
    structure retroactively. Other structure statuses fail closed.
    """
    from src.production.structure.formal_replay import FormalSnapshot
    if (not isinstance(snapshot,FormalSnapshot) or snapshot.status!="VERIFIED_HORIZONTAL_CASE"
            or snapshot.structure_verified is not True or snapshot.obstacle_set_verified is not True
            or not _check_str(snapshot.evidence_reference) or not _check_str(snapshot.registry_batch_id)
            or not snapshot.proof_bound()
            or not _check_str(rules_hash)):
        raise ValueError("VERIFIED_HISTORICAL_FORMAL_SNAPSHOT_REQUIRED")
    lookup={z.zone_id:z for z in snapshot.zones}
    if len(lookup)!=len(snapshot.zones):
        raise ValueError("DUPLICATE_FORMAL_ZONE_IDS")
    zone_items=[]
    for z in snapshot.zones:
        # Only verified 3.5+ M/W linked zones are potential PA/G parents.
        # Other independently audited zones remain in the obstacle universe.
        if not z.associated_mn_w1 or z.timeframe not in {"MN","W1",snapshot.execution_timeframe}:
            continue
        parent=z if z.timeframe in {"MN","W1"} else lookup.get(z.parent_zone_id)
        if parent is None:
            raise ValueError("VERIFIED_FORMAL_ZONE_PARENT_MISSING")
        zone_items.append(CatalogZone(ZoneEvidence.from_structure(z,source_verified=True),
             ZoneEvidence.from_structure(parent,source_verified=True),parent.zone_id,True,
             snapshot.zone_proof_id(z.zone_id)))
    return VerifiedCutoffCatalog(snapshot.instrument_id,snapshot.snapshot_id,snapshot.execution_timeframe,
        snapshot.as_of,rules_hash,dict(snapshot.prefix_digests),snapshot.evidence_reference,
        "REBUILT_FROM_APPROVED_PREFIX",tuple(zone_items),tuple(snapshot.obstacles),True,True,True,True)

def authenticate_cutoff_catalog(catalog,clock,frames,asset,*,snapshot_id,timeframe,
                                market_as_of,latest_decision_at,rules_hash):
    """Resolve a demanded catalog against an actual stored two-clock snapshot.

    This verifies the narrow existing FormalSnapshot transport only, not
    seven-method completion or slot-to-birth mapping. No backdated registry
    replay or caller-stated completeness flags can substitute for the stored
    version. Return metadata-only receipt; never a live qualification.
    """
    from src.production.integration.pa_adapter import verify_snapshot_clock
    market=_utc(market_as_of);deadline=_utc(latest_decision_at)
    scope={"instrument_id":asset.get("instrument_id"),"snapshot_id":snapshot_id,
           "timeframe":timeframe,"market_as_of":_iso(market),"latest_decision_at":_iso(deadline),
           "rules_hash":rules_hash}
    def result(reason,**details):
        return {"status":"BLOCKED","catalog_binding_verified":False,
                "formal_exhaustive":False,"live_inventory_ready":False,
                "scope":scope,"reason":reason,**details}
    if (market is None or deadline is None or market>deadline or not _check_str(rules_hash)
            or not isinstance(catalog,VerifiedCutoffCatalog)):
        return result("AUTHENTICATED_CATALOG_SCOPE_OR_TYPE_INVALID")
    if (catalog.instrument_id,catalog.snapshot_id,catalog.timeframe,_utc(catalog.as_of),catalog.rules_hash)!=(
        asset.get("instrument_id"),snapshot_id,timeframe,market,rules_hash):
        return result("AUTHENTICATED_CATALOG_SCOPE_MISMATCH")
    # Independently read the actual registry batch and rehash approved market
    # prefix/availability at the snapshot's own decision deadline.
    snapshot=verify_snapshot_clock(clock,frames,snapshot_id=snapshot_id,instrument_id=asset.get("instrument_id"),
        timeframe=timeframe,market_as_of=market,latest_decision_at=deadline)
    if snapshot is None:return result("ACTUAL_CATALOG_REGISTRY_OR_AVAILABILITY_CLOCK_UNVERIFIED")
    try:
        expected=catalog_from_verified_snapshot(snapshot,rules_hash=rules_hash)
        # Full equality matters: caller may otherwise omit one nearer
        # obstacle or change a version while keeping a valid source digest.
        if catalog!=expected:return result("AUTHENTICATED_CATALOG_PAYLOAD_MISMATCH")
        binding={"scope":scope,"catalog_sha256":_digest(asdict(expected)),
                 "snapshot_proof_id":snapshot.evidence_reference,
                 "registry_batch_id":snapshot.registry_batch_id,
                 "registry_known_at":_iso(snapshot.registry_known_at),
                 "snapshot_decision_at":_iso(snapshot.decision_at),
                 "catalog_consumption_decision_at":_iso(clock.decision_at)}
        return {"status":"CATALOG_BINDING_VERIFIED","catalog_binding_verified":True,
                "formal_exhaustive":False,"live_inventory_ready":False,
                "scope":scope,**binding,"binding_sha256":_digest(binding),
                "reason":"SLOT_BIRTH_TRANSITION_AND_LIVE_INVENTORY_STILL_SEPARATE"}
    except (ValueError,TypeError,AttributeError,KeyError) as ex:
        return result("AUTHENTICATED_CATALOG_RECONSTRUCTION_FAILED:"+type(ex).__name__)


def authenticate_historical_catalogs(frames,asset,*,snapshot_id,cutoff,rules_hash,catalogs,catalog_clocks):
    """Authenticate exact last-32 catalog receipt scope before formal binding.

    A prior market-close catalog might be used as the pre-pattern/pre-touch
    freeze by the next execution bar. Absent an independently known intrabar
    touch time, reuse the PA/G adapters' conservative next-bar-start ceiling.
    A newly rebuilt historical catalog that became known now cannot prove
    it was already registered before that earlier touch.
    """
    required={};reasons=[];bindings=[];root_readiness=[]
    c=_utc(cutoff)
    scope={"instrument_id":asset.get("instrument_id"),"snapshot_id":snapshot_id,
           "cutoff":_iso(c),"rules_hash":rules_hash}
    if (c is None or not _check_str(rules_hash) or not isinstance(catalogs,Mapping)
            or not asset.get("required_execution")):
        return {"status":"BLOCKED","catalog_map_verified":False,"formal_exhaustive":False,
                "live_inventory_ready":False,"scope":scope,"required_catalog_count":0,
                "verified_catalog_count":0,"bindings":[],"reasons":["AUTHENTICATED_CATALOG_MAP_SCOPE_INVALID"]}
    try:
        for tf in sorted(set(asset["required_execution"])):
            f=frames[tf]
            if (not isinstance(f,pd.DataFrame) or len(f)<32 or "bar_start" not in f
                    or not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None
                    or not f.index.is_monotonic_increasing or not f.index.is_unique):
                raise ValueError("BAD_REQUIRED_EXECUTION_FRAME:"+tf)
            for j in range(len(f)-32,len(f)):
                market=_utc(f.index[j])
                deadline=(_utc(f.iloc[j+1]["bar_start"]) if j+1<len(f) else c)
                if market is None or deadline is None or not market<=deadline<=c:
                    raise ValueError("BAD_CATALOG_CONSUMPTION_BOUND:"+tf)
                required[(tf,market.isoformat())]=(market,deadline,j+1<len(f))
    except (ValueError,TypeError,AttributeError,KeyError) as ex:
        return {"status":"BLOCKED","catalog_map_verified":False,"formal_exhaustive":False,
                "live_inventory_ready":False,"scope":scope,"required_catalog_count":len(required),
                "verified_catalog_count":0,"bindings":[],"reasons":["AUTHENTICATED_CATALOG_MAP_SCOPE_INVALID:"+str(ex)]}
    clocks=catalog_clocks if isinstance(catalog_clocks,Mapping) else {}
    if set(catalogs)!=set(required):reasons.append("AUTHENTICATED_CATALOG_EXACT_SCOPE_MISSING_OR_EXTRA")
    if set(clocks)!=set(required):reasons.append("AUTHENTICATED_CATALOG_CLOCK_SCOPE_MISSING_OR_EXTRA")
    for (tf,key),(market,deadline,has_next_bar) in required.items():
        # Exact time arithmetic only: a positive interval is not proof that
        # the source was actually available during it or that the venue had
        # a session gap. The existing next-bar-start ceiling is unchanged.
        row={"timeframe":tf,"market_as_of":key,"consuming_deadline":_iso(deadline),
             "deadline_kind":"NEXT_BAR_START" if has_next_bar else "LATEST_DECISION_CUTOFF",
             "time_budget_seconds":(deadline-market).total_seconds(),
             "catalog_present":(tf,key) in catalogs,"clock_present":(tf,key) in clocks,
             "original_catalog_by_deadline_verified":False}
        if not row["catalog_present"] or not row["clock_present"]:
            reason="AUTHENTICATED_CATALOG_OR_CLOCK_MISSING"
        else:
            b=authenticate_cutoff_catalog(catalogs[tf,key],clocks[tf,key],frames,asset,
                snapshot_id=snapshot_id,timeframe=tf,market_as_of=market,latest_decision_at=deadline,rules_hash=rules_hash)
            if b["catalog_binding_verified"] is not True:reason=b["reason"]
            else:
                reason=None;bindings.append(b)
                row.update(original_catalog_by_deadline_verified=True,original_registry_known_at=b["registry_known_at"],
                           original_catalog_digest=b["catalog_sha256"])
        if reason:reasons.append(tf+"@"+key+":"+reason)
        row["original_reason"]=reason
        root_readiness.append(row)
    verified=not reasons and len(bindings)==len(required)
    return {"status":"CATALOG_MAP_VERIFIED" if verified else "BLOCKED",
            "catalog_map_verified":verified,"formal_exhaustive":False,"live_inventory_ready":False,
            "scope":scope,"required_catalog_count":len(required),"verified_catalog_count":len(bindings),
            "bindings":bindings,"reasons":reasons,
            "root_readiness":root_readiness,"root_readiness_sha256":_digest(root_readiness),
            "binding_set_sha256":_digest([b["binding_sha256"] for b in bindings])}


def _data_errors(frames,asset,snapshot_id,cutoff):
    errors=[]
    if not snapshot_id or not _check_str(asset.get("instrument_id")):errors.append("APPROVED_SNAPSHOT_IDENTITY_MISSING")
    if asset.get("quality_grade") not in {"S","A","B"} or asset.get("checks_passed")!=5 or asset.get("common_data_pass") is not True:
        errors.append("PRODUCTION_5_5_DATA_GATE_UNVERIFIED")
    checks=asset.get("data_checks") or {}
    if set(checks)!=set(CHECKS) or not all(checks.get(k) is True for k in CHECKS):
        errors.append("NECESSARY_DATA_CHECK_RECEIPTS_MISSING")
    needed=set(asset.get("required_structure",()))|set(asset.get("required_execution",()))
    if not asset.get("required_execution"):errors.append("NO_EXECUTION_TIMEFRAME")
    if not needed.issubset(frames):errors.append("REQUIRED_APPROVED_FRAME_MISSING")
    for tf,f in frames.items():
        meta=(asset.get("periods") or {}).get(tf) or {}
        if tf not in MINIMUM or meta.get("approved") is not True or not meta.get("source_id"):
            errors.append(tf+"_APPROVED_SOURCE_MISSING");continue
        if not isinstance(f,pd.DataFrame) or not {"bar_start","bar_end","published_at","source_id","instrument_id","timeframe",
              "open","high","low","close","is_closed"}.issubset(f.columns):
            errors.append(tf+"_PROVENANCE_COLUMNS_MISSING");continue
        if (not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None or f.index.hasnans
                or not f.index.is_monotonic_increasing or not f.index.is_unique or not len(f)):
            errors.append(tf+"_INVALID_CHRONOLOGY");continue
        if len(f)<MINIMUM[tf] or f.index[-1].tz_convert("UTC")>cutoff:
            errors.append(tf+"_HISTORY_SHORT_OR_AFTER_CUTOFF")
        if not (f.source_id.eq(meta["source_id"]).all() and f.instrument_id.eq(asset.get("instrument_id")).all()
                and f.timeframe.eq(tf).all()):
            errors.append(tf+"_IDENTITY_SOURCE_MISMATCH")
        prev=None
        for t,r in f.iterrows():
            start,end,pub=(_utc(r[k]) for k in ("bar_start","bar_end","published_at"))
            if (start is None or end is None or pub is None or end!=_utc(t) or start>=end
                    or prev is not None and start<prev or not valid_bar(r)):
                errors.append(tf+"_INVALID_COMPLETE_BAR");break
            # This producer shares PA adapter's conservative known-at-close
            # contract. Delayed publication requires an independently verified
            # availability mapping; not implemented here.
            if pub!=end:
                errors.append(tf+"_AVAILABILITY_MAPPING_NOT_RUN");break
            if "revision_published_at" in r and (_utc(r["revision_published_at"]) is None or _utc(r["revision_published_at"])>end):
                errors.append(tf+"_RETROSPECTIVE_REVISION_AVAILABILITY_NOT_RUN");break
            prev=end
    return errors

def _zone_ok(z,t):
    if not isinstance(z,ZoneEvidence) or z.source_verified is not True or z.active is not True:
        return False
    known=[_utc(z.created_at),_utc(z.confirmed_at)]
    return (all(x is not None and x<=t for x in known)
            and _check_str(z.zone_id) and z.zone_version not in (None,"")
            and z.kind in {"support","resistance"} and _positive(z.zone_lower)
            and _positive(z.zone_upper) and z.zone_lower<=z.zone_upper)

def _parent_ok(item,t):
    z,p=item.zone,item.parent
    return (isinstance(item,CatalogZone) and _zone_ok(z,t) and _zone_ok(p,t)
        and item.link_verified is True and _check_str(item.freeze_proof_id)
        and item.linked_parent_id==p.zone_id and p.timeframe in {"MN","W1"}
        and p.zone_stars in {3.5,4,4.5,5} and z.kind==p.kind and z.associated_mn_w1 is True
        and ((z.zone_id==p.zone_id and z.zone_stars==p.zone_stars) if z.timeframe in {"MN","W1"}
             else z.parent_stars==p.zone_stars))

def _catalog_error(catalog,tf,t,asset,frames,snapshot_id,rules_hash,prefix_expected):
    if catalog is None:return "HISTORICAL_CATALOG_MISSING"
    if not isinstance(catalog,VerifiedCutoffCatalog):return "HISTORICAL_CATALOG_TYPE_INVALID"
    if (catalog.instrument_id!=asset["instrument_id"] or catalog.timeframe!=tf
        or catalog.snapshot_id!=snapshot_id or catalog.rules_hash!=rules_hash or _utc(catalog.as_of)!=t):
        return "HISTORICAL_CATALOG_SCOPE_OR_ASOF_MISMATCH"
    if (catalog.origin not in {"PERSISTED_HISTORICAL_SNAPSHOT","REBUILT_FROM_APPROVED_PREFIX"}
        or not _check_str(catalog.evidence_id)
        or catalog.zone_set_complete is not True or catalog.obstacle_set_complete is not True
        or catalog.role_star_parent_verified is not True or catalog.revisions_verified is not True):
        return "HISTORICAL_CATALOG_COMPLETENESS_OR_REVISION_EVIDENCE_UNVERIFIED"
    for period in set(asset.get("required_structure",()))|{tf}:
        if int((frames[period].index.tz_convert("UTC")<=t).sum())<MINIMUM[period]:
            return "HISTORICAL_CATALOG_WARMUP_INSUFFICIENT"
    if dict(catalog.prefix_digests)!=prefix_expected:
        return "HISTORICAL_CATALOG_PREFIX_DIGEST_MISMATCH"
    ids=set()
    for item in catalog.zones:
        if not isinstance(item,CatalogZone) or not _parent_ok(item,t):
            return "HISTORICAL_CATALOG_ZONE_OR_MW_PARENT_UNVERIFIED"
        z=item.zone
        if z.timeframe not in {"MN","W1",tf}:return "CROSS_EXECUTION_TIMEFRAME_ZONE_NOT_VERIFIED"
        k=(z.zone_id,str(z.zone_version))
        if k in ids or any(z.zone_id==x[0] for x in ids):
            return "HISTORICAL_CATALOG_DUPLICATE_OR_CONFLICTING_ZONE_VERSION"
        ids.add(k)
    ids=set()
    for o in catalog.obstacles:
        if not isinstance(o,ObstacleEvidence):return "HISTORICAL_OBSTACLE_TYPE_INVALID"
        times=[_utc(o.confirmed_at),_utc(o.created_at)]
        if (not _check_str(o.obstacle_id) or o.obstacle_id in ids or o.valid is not True
                or o.evidence_verified is not True or any(x is None or x>t for x in times)
                or not _positive(o.lower) or not _positive(o.upper) or o.lower>o.upper):
            return "HISTORICAL_OBSTACLE_EVIDENCE_INVALID_OR_FUTURE"
        ids.add(o.obstacle_id)
    return None

def _calendar_error(c,tf,cutoff,asset,f):
    if c is None:return "VERIFIED_EXECUTION_CALENDAR_MISSING"
    if not isinstance(c,VerifiedCalendar) or c.instrument_id!=asset["instrument_id"] or c.timeframe!=tf or _utc(c.cutoff)!=cutoff:
        return "VERIFIED_CALENDAR_SCOPE_MISMATCH"
    if c.verified is not True or c.latest_expected_complete_verified is not True or c.continuity_verified is not True or not _check_str(c.evidence_id) or not _check_str(c.source_id):
        return "LATEST_COMPLETE_CALENDAR_EVIDENCE_UNVERIFIED"
    ends=[_utc(x) for x in c.expected_bar_ends]
    if any(x is None for x in ends) or len(ends)<32 or ends!=sorted(set(ends)) or ends[-1]>cutoff:
        return "CALENDAR_EXPECTED_30_PLUS_TWO_PRIOR_CUTOFFS_INVALID"
    if len(f)<32 or ends[-32:]!=list(f.index[-32:].tz_convert("UTC")):
        return "CALENDAR_32_EXPECTED_CUTOFFS_DO_NOT_MATCH_APPROVED_BARS"
    return None

def _slot(method,asset,tf,i,start,prior,signal,rule,d,item,snapshot_id,rules_hash):
    z=item.zone if item else None
    payload=[method,asset["instrument_id"],snapshot_id,tf,_iso(signal.as_of),rules_hash,d,rule,
             _iso(prior.as_of),z.zone_id if z else None,z.zone_version if z else None]
    return CandidateSlot(_digest(payload),method,asset["instrument_id"],snapshot_id,tf,_iso(signal.as_of),
        rules_hash,d,rule,i,start,_iso(prior.as_of),prior.evidence_id,signal.evidence_id,
        dict(prior.prefix_digests),dict(signal.prefix_digests),z.zone_id if z else None,
        z.zone_version if z else None,item.freeze_proof_id if item else None)

def enumerate_historical_requirements(frames:Mapping[str,pd.DataFrame],asset:Mapping,*,snapshot_id,
                                     cutoff,rules_hash,calendars:Mapping[str,VerifiedCalendar],
                                     catalogs:Mapping[tuple[str,str],VerifiedCutoffCatalog]):
    """Enumerate an exhaustive *superset* of required PA/G checks per close.

    Each execution period's last 30 calendar-verified completed cutoffs and
    preceding two catalogs are mandatory. PA tests each core direction/pattern
    and all same-role verified prior zones (or an explicit no-zone slot).
    G tests both legal paths for every prior role zone at every cutoff. This
    is not event eligibility; stale/invalid/out-of-range candidates must be
    adjudicated by actual adapters. Ongoing event births/transitions need the
    independent replay verifier; they cannot be proved by fresh slots alone.
    """
    c=_utc(cutoff)
    scope={"instrument_id":asset.get("instrument_id"),"snapshot_id":snapshot_id,"cutoff":_iso(cutoff),"rules_hash":rules_hash}
    if c is None or not _check_str(rules_hash):return _fail(["AWARE_CUTOFF_AND_RULES_HASH_REQUIRED"],scope=scope)
    errs=_data_errors(frames,asset,snapshot_id,c)
    if errs:return _fail(errs,scope=scope)
    for tf in asset["required_execution"]:
        err=_calendar_error(calendars.get(tf),tf,c,asset,frames[tf])
        if err:errs.append(tf+":"+err)
    if errs:return _fail(errs,scope=scope)
    # Validate EVERY input catalog before enumerating, even on no-pattern days.
    # Missing a cutoff never means an empty zone set or no signal.
    all_cutoffs={t for tf in asset["required_execution"] for t in frames[tf].index[-32:].tz_convert("UTC")}
    try:prefix_expected=historical_prefix_digest_series(frames,all_cutoffs)
    except (ValueError,TypeError,KeyError) as ex:return _fail(["HISTORICAL_PREFIX_DIGEST_ERROR:"+type(ex).__name__],scope=scope)
    for tf in asset["required_execution"]:
        f=frames[tf]
        for t in f.index[-32:].tz_convert("UTC"):
            try:err=_catalog_error(catalogs.get((tf,t.isoformat())),tf,t,asset,frames,snapshot_id,rules_hash,prefix_expected[t.isoformat()])
            except (ValueError,TypeError,AttributeError,KeyError) as ex:err="HISTORICAL_CATALOG_CONTRACT_ERROR:"+type(ex).__name__
            if err:errs.append(f"{tf}@{t.isoformat()}:{err}")
    if errs:return _fail(errs,scope=scope)
    slots=[];cutoffs=[]
    for tf in sorted(set(asset["required_execution"])):
        f=frames[tf]
        for i in range(len(f)-30,len(f)):
            t=_iso(f.index[i]); signal=catalogs[tf,t]
            prev=catalogs[tf,_iso(f.index[i-1])]
            block=[]
            for d,kind in (("long","support"),("short","resistance")):
                patterns=[]
                if pinbar(f.iloc[i],d):patterns.append(("PINBAR",i))
                if engulfing(f.iloc[i-1],f.iloc[i],d):patterns.append(("ENGULFING",i-1))
                for pattern,start in patterns:
                    # Entire combination must use the catalog from BEFORE its
                    # first candle. Using i-1 for engulfing is future leakage.
                    prior=catalogs[tf,_iso(f.index[start-1])]
                    matches=[x for x in prior.zones if x.zone.kind==kind]
                    for x in sorted(matches,key=lambda a:a.zone.zone_id) or [None]:
                        block.append(_slot("PA",asset,tf,i,start,prior,signal,pattern,d,x,snapshot_id,rules_hash))
            for item in sorted(prev.zones,key=lambda x:x.zone.zone_id):
                rules=(("G1","long"),("G4","short")) if item.zone.kind=="support" else (("G2","short"),("G3","long"))
                for rule,d in rules:
                    block.append(_slot("G",asset,tf,i,i,prev,signal,rule,d,item,snapshot_id,rules_hash))
            by_method={m:[s.slot_id for s in block if s.method==m] for m in ("PA","G")}
            cutoffs.append({"timeframe":tf,"as_of":t,"source_snapshot_id":snapshot_id,"prefix_digests":dict(signal.prefix_digests),
                            "required_slot_ids":by_method,"catalog_evidence_id":signal.evidence_id,
                            "no_slot_basis":{"PA":"NO_CORE_PATTERN" if not by_method["PA"] else None,
                                             "G":"NO_PRIOR_ROLE_ZONE" if not by_method["G"] else None},
                            "active_event_transition_proof":"NOT_RUN"})
            slots.extend(block)
    if len({x.slot_id for x in slots})!=len(slots):return _fail(["DUPLICATE_REQUIREMENT_SLOT_ID"],scope=scope)
    # These requirements are deterministic but no evaluation has been executed.
    return {"status":"REQUIREMENTS_VERIFIED_ADAPTER_EVALUATIONS_NOT_RUN","requirements_verified":True,
            "formal_exhaustive":False,"live_inventory_ready":False,"reasons":[],
            "scope":scope,"cutoffs":cutoffs,"slots":slots,
            "requirements_sha256":_digest({"scope":scope,"cutoffs":cutoffs,"slots":[asdict(s) for s in slots]})}

def _adapter_actual_digest(result):
    if isinstance(result,GAdapterResult):
        return _digest(asdict(result))
    if isinstance(result,Mapping):
        return _digest(result)
    raise ValueError("ACTUAL_ADAPTER_RESULT_TYPE_INVALID")

def _receipt_error(receipt,slot):
    if not isinstance(receipt,AdapterEvaluation) or receipt.slot_id!=slot.slot_id:
        return "EVALUATION_TYPE_OR_SLOT_ID_MISMATCH"
    if receipt.evaluator_verified is not True or not _check_str(receipt.evidence_ref) or not _sha(receipt.evidence_sha256):
        return "ACTUAL_ADAPTER_ARCHIVE_VERIFICATION_MISSING"
    try:
        if _adapter_actual_digest(receipt.adapter_result)!=receipt.evidence_sha256:
            return "ACTUAL_ADAPTER_ARCHIVE_DIGEST_MISMATCH"
    except (ValueError,TypeError):return "ACTUAL_ADAPTER_ARCHIVE_ENCODING_INVALID"
    r=receipt.adapter_result
    if slot.method=="PA":
        if not isinstance(r,Mapping) or r.get("status")!="RUN" or r.get("candidate_evaluated") is not True:
            return "PA_RUNTIME_ADAPTER_NOT_COMPLETED"
        data=r.get("result") or {}; p=r.get("provenance") or {}; z=(data.get("evidence") or {}).get("zone")
        if (p.get("snapshot_id")!=slot.snapshot_id or p.get("instrument_id")!=slot.instrument_id
                or p.get("analysis_cutoff")!=slot.cutoff or p.get("prior_as_of")!=slot.prior_as_of or p.get("signal_as_of")!=slot.cutoff
                or p.get("evidence_reference")!=_digest([slot.prior_evidence_id,slot.signal_evidence_id])
                or p.get("prior_prefix_digests")!=dict(slot.prior_prefix_digests)
                or p.get("signal_prefix_digests")!=dict(slot.signal_prefix_digests)):
            return "PA_RUNTIME_ADAPTER_CAUSAL_PROVENANCE_MISMATCH"
        if (data.get("direction")!=slot.direction or data.get("pattern")!=slot.rule or data.get("signal_idx")!=slot.signal_idx
                or data.get("pattern_start_idx")!=slot.pattern_start_idx
                or (z or {}).get("zone_id")!=slot.zone_id or (z or {}).get("zone_version")!=slot.zone_version
                or data.get("eligible") not in {"TRUE","FALSE"}):
            return "PA_RUNTIME_ADAPTER_RESULT_SCOPE_OR_OUTCOME_UNVERIFIED"
    else:
        if not isinstance(r,GAdapterResult) or r.status!="COMPLETE" or r.attempted is not True or r.eligible not in (True,False):
            return "G_RUNTIME_ADAPTER_NOT_COMPLETED"
        p=r.evidence;e=r.events.get(slot.rule)
        if (p.get("snapshot_id")!=slot.snapshot_id or p.get("path")!=slot.rule
                or _iso(p.get("cutoff"))!=slot.cutoff or p.get("zone_proof_id")!=slot.zone_freeze_proof_id):
            return "G_RUNTIME_ADAPTER_CAUSAL_PROVENANCE_MISMATCH"
        if e is None or e.direction!=slot.direction or e.timeframe!=slot.timeframe or e.zone_id!=slot.zone_id or e.zone_version!=slot.zone_version:
            return "G_RUNTIME_ADAPTER_RESULT_SCOPE_OR_OUTCOME_UNVERIFIED"
    return None

def audit_slot_evaluations(requirements,evaluations):
    """Missing/extra/duplicate receipts or UNKNOWN adapters block exhaustive proof.

    No caller booleans alone can fill an expected slot: the verifiable hash
    must be tied to an actual typed independent adapter result. Empty slot
    sets only count when full verified catalog enumeration proved that fact.
    This function still requires a separate transactional lifecycle receipt.
    """
    if not requirements.get("requirements_verified"):
        return {"status":"NOT_RUN","formal_exhaustive":False,"verified_slots":0,"reasons":["VERIFIED_REQUIREMENTS_MISSING"]}
    expected={s.slot_id:s for s in requirements["slots"]};seen={};errors=[]
    for r in evaluations:
        if not isinstance(r,AdapterEvaluation):
            errors.append("ACTUAL_ADAPTER_EVALUATION_TYPE_MISSING");continue
        if r.slot_id in seen:
            errors.append("DUPLICATE_SLOT_EVALUATION:"+r.slot_id);continue
        seen[r.slot_id]=r
        if r.slot_id not in expected:errors.append("EXTRA_SLOT_EVALUATION:"+r.slot_id)
    errors.extend("MISSING_SLOT_EVALUATION:"+k for k in sorted(set(expected)-set(seen)))
    verified=[]
    for k in sorted(set(expected)&set(seen)):
        err=_receipt_error(seen[k],expected[k])
        if err:errors.append(err+":"+k)
        else:verified.append(k)
    return {"status":"SLOT_COVERAGE_VERIFIED" if not errors else "PARTIAL" if verified else "NOT_RUN",
            "formal_exhaustive":False,"live_inventory_ready":False,"required_slots":len(expected),
            "verified_slots":len(verified),"verified_slot_ids":verified,"reasons":errors,
            "requirements_sha256":requirements.get("requirements_sha256"),
            "replay_proof":"NOT_RUN"}

def bind_verified_replay(requirements,evaluations,*,asset,frames,cutoff,rules_hash,replay_envelopes):
    """Only verified slot coverage + 30-bar transactional event proof can
    establish historical exhaustive coverage. Current live candidate contexts
    still need independent verified actual quote/cost and event-to-plan mapping.
    """
    coverage=audit_slot_evaluations(requirements,evaluations)
    if coverage["status"]!="SLOT_COVERAGE_VERIFIED":return coverage
    # Current lifecycle uses separate immutable event IDs (SHA of original
    # instrument/zone/path/signal) from PA/G runtime event strings. Until a
    # reviewed birth/transition mapping ties each nonempty slot to that exact
    # lifecycle record, do not claim exhaustive historical events.
    if requirements["slots"]:
        return {**coverage,"status":"PARTIAL","reasons":["SLOT_TO_EVENT_BIRTH_TRANSITION_MAPPING_NOT_RUN"]}
    scope=requirements["scope"]
    if (scope["instrument_id"]!=asset.get("instrument_id") or scope["rules_hash"]!=rules_hash or scope["cutoff"]!=_iso(cutoff)):
        return {**coverage,"status":"NOT_RUN","reasons":["REPLAY_SCOPE_NOT_REQUIREMENT_SCOPE"]}
    # replay_initial_30 currently starts with an empty active-event set.
    # Require explicit proof that no older active event was dropped; a
    # nonempty seed needs an extension of the replay verifier, NOT_RUN.
    if not replay_envelopes:
        return {**coverage,"status":"PARTIAL","reasons":["VERIFIED_30_BAR_ACTIVE_EVENT_TRANSITIONS_REQUIRED"]}
    for tf in asset.get("required_execution",()):
        env=(replay_envelopes if "schema_version" in replay_envelopes else replay_envelopes.get(tf)) or {}
        initial=env.get("initial_active_state") or {}
        first=frames[tf].index[-31]
        if (initial.get("no_older_active_events_verified") is not True
                or initial.get("active_event_ids")!=[] or not _check_str(initial.get("evidence_id"))
                or _utc(initial.get("as_of"))!=_utc(first)
                or initial.get("prefix_sha256")!=historical_prefix_digests({tf:frames[tf]},first)[tf]):
            return {**coverage,"status":"PARTIAL","reasons":["INITIAL_ACTIVE_EVENT_SEED_UNVERIFIED_OR_NONEMPTY_NOT_RUN:"+tf]}
    from src.production.integration.runner import _replay_receipts
    receipt=_replay_receipts(replay_envelopes,asset,frames,_utc(cutoff),rules_hash)
    if receipt["status"]!="COMPLETED":
        return {**coverage,"status":"PARTIAL","replay_proof":receipt,"reasons":["VERIFIED_30_BAR_ACTIVE_EVENT_TRANSITIONS_REQUIRED"]}
    # Bind method evidence IDs at every cutoff to this actual slot receipt set.
    # Full deterministic mapping from runtime events to persisted lifecycle
    # births/transitions is still independently required by producer.
    by_slot={r.slot_id:r for r in evaluations}
    for step in requirements["cutoffs"]:
        tf=step["timeframe"];t=step["as_of"]
        env=(replay_envelopes if "schema_version" in replay_envelopes else replay_envelopes.get(tf)) or {}
        actual=next((x for x in env.get("steps",[]) if _iso(x.get("as_of"))==t),None)
        if actual is None:
            return {**coverage,"status":"PARTIAL","replay_proof":receipt,"reasons":["REPLAY_STEP_REQUIREMENTS_MISMATCH"]}
        if actual.get("births"):
            return {**coverage,"status":"PARTIAL","replay_proof":receipt,
                    "reasons":["REPLAY_BIRTH_WITHOUT_ENUMERATED_CANDIDATE"]}
        for method in ("PA","G"):
            # Binding includes explicit no-slot proof via catalog/evidence id.
            ids=step["required_slot_ids"][method]
            proof=_digest({"method":method,"cutoff":t,"catalog":step["catalog_evidence_id"],
                "evaluations":[(k,by_slot[k].evidence_ref,by_slot[k].evidence_sha256) for k in sorted(ids)]})
            evidence=(actual.get("strategy_evaluations") or {}).get(method) or {}
            if not ids and evidence.get("outcome") not in {"NO_SIGNAL","INSUFFICIENT"}:
                return {**coverage,"status":"PARTIAL","replay_proof":receipt,"reasons":["EMPTY_VERIFIED_SLOT_OUTCOME_MISMATCH:"+tf+"@"+t+":"+method]}
            if evidence.get("inventory_coverage_sha256")!=proof:
                return {**coverage,"status":"PARTIAL","replay_proof":receipt,
                        "reasons":["REPLAY_METHOD_INVENTORY_COVERAGE_BINDING_MISSING:"+tf+"@"+t+":"+method]}
    return {**coverage,"status":"HISTORICAL_REQUIREMENTS_AND_REPLAY_VERIFIED",
            "historical_exhaustive":True,"formal_exhaustive":False,"live_inventory_ready":False,
            "replay_proof":receipt,"reasons":["LIVE_CANDIDATE_EVENT_CONTEXT_ENUMERATION_NOT_RUN"]}

@dataclass(frozen=True)
class GRLifecycleComponentInput:
    """One exact nonempty G-R slot proof input; not an inventory certificate."""
    slot_id:str
    prior_clock:object
    signal_clock:object
    birth_step:dict
    transition_clocks:tuple=()
    transition_steps:tuple=()


def audit_gr_lifecycle_components(requirements,frames,components):
    """Independently recompute optional original G-R lifecycle components.

    Runtime must still establish ALL slot evaluations, initial active seed,
    complete historical transitions and current live candidate contexts.
    This diagnostic must never substitute a partial result for those gates.
    """
    from .historical_lifecycle_v2 import audit_actual_gr_replay_mapping
    def blocked(reason):return {'status':'NOT_RUN','reason':reason,'verified_components':0,'component_count':0,
       'components':[],'formal_exhaustive':False,'live_inventory_ready':False}
    try:
        if not requirements.get('requirements_verified') or type(components)is not tuple:
            return blocked('GR_LIFECYCLE_RECONSTRUCTED_REQUIREMENTS_REQUIRED')
        exact={s.slot_id:s for s in requirements['slots']}
        if len(exact)!=len(requirements['slots']) or requirements.get('requirements_sha256')!=_digest({
             'scope':requirements['scope'],'cutoffs':requirements['cutoffs'],'slots':[asdict(s) for s in requirements['slots']]}):
            return blocked('GR_LIFECYCLE_REQUIREMENT_DIGEST_MISMATCH')
        if not components:return blocked('GR_LIFECYCLE_COMPONENTS_NOT_SUPPLIED')
        seen=set();rows=[]
        for c in components:
            if type(c)is not GRLifecycleComponentInput or c.slot_id in seen or c.slot_id not in exact:
                return blocked('GR_LIFECYCLE_COMPONENT_SLOT_OUTSIDE_OR_DUPLICATED')
            seen.add(c.slot_id);slot=exact[c.slot_id]
            if slot.method!='G' or slot.rule not in ('G1','G2'):
                return blocked('GR_LIFECYCLE_COMPONENT_REVERSE_SLOT_REQUIRED')
            result=audit_actual_gr_replay_mapping(slot,frames,c.prior_clock,c.signal_clock,step=c.birth_step,
                                  transition_clocks=c.transition_clocks,transition_steps=c.transition_steps)
            verified=(result.get('lane')=='ACTUAL_HISTORICAL_TECHNICAL_ONLY' and result.get('actual_source_verified')is True
                      and result.get('slot_replay_binding_verified')is True)
            reason=result.get('reason')
            rows.append({'slot_id':slot.slot_id,'status':result.get('replay_mapping_status',result.get('status')),
                         'technical_mapping_verified':verified,'reason':reason if isinstance(reason,str) and reason.isascii() and reason.replace('_','').isalnum() else 'GR_LIFECYCLE_COMPONENT_UNVERIFIED'})
        n=sum(x['technical_mapping_verified'] for x in rows)
        return {'status':'COMPONENTS_VERIFIED_ONLY' if n==len(rows) else 'PARTIAL_OR_UNKNOWN','reason':'FULL_HISTORICAL_AND_LIVE_INVENTORY_REMAINS_SEPARATE',
                'component_count':len(rows),'verified_components':n,'components':rows,'formal_exhaustive':False,'live_inventory_ready':False}
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError):
        return blocked('GR_LIFECYCLE_COMPONENT_INPUT_INVALID')
