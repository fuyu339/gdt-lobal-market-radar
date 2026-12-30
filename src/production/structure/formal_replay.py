"""Narrow, fail-closed formal historical horizontal-structure replay.

This closes a specific evidence boundary, not the remaining independent
method implementations. An independent reviewer must attest exact approved
prefixes, complete obstacle/method sets, and exact star/role/parent evidence.
An absent audit is NOT an audited negative. Historical replay is rebuilt at
a real audit time; candidate registry never receives a backdated known_at.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from hashlib import sha256
from typing import Mapping
import json
import math
import pandas as pd

from src.patterns import valid_bar
from src.production.data.quality import MINIMUM,CHECKS
from src.production.integration.pa_adapter import HistoricalPAEvidence,historical_prefix_digests
from src.production.pa import ZoneEvidence,ObstacleEvidence
from . import build_market_snapshot,cluster_price_candidates,record_cluster_versions,_utc

METHODS=("horizontal","density","impulse_origin","trendline","channel","gap","fibonacci")
FORMAL_TFS=("MN","W1","D1","H4")

def _digest(o):
    return sha256(json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False,default=str).encode()).hexdigest()

def _valid_ref(r):return isinstance(r,str) and bool(r.strip())

@dataclass(frozen=True)
class ChronologyReview:
    timeframe:str
    prefix_sha256:str
    reference:str
    independently_verified:bool
    continuity_verified:bool
    period_cutoffs_verified:bool
    point_in_time_revisions_verified:bool
    same_price_scale_cross_timeframe_verified:bool
    decision_at:object|None=None
    availability_sha256:str|None=None

@dataclass(frozen=True)
class MethodReview:
    timeframe:str
    method:str
    prefix_sha256:str
    set_sha256:str
    outcome:str # EXACT_HORIZONTAL_SET or NO_VALID_OBSTACLES
    reference:str
    independently_verified:bool

@dataclass(frozen=True)
class ZoneReview:
    zone_id:str
    zone_sha256:str
    stars:float
    independent_test_count:int
    parent_zone_id:str|None
    reaction_and_role_verified:bool
    independent_cross_period_verified:bool
    reference:str

@dataclass(frozen=True)
class FormalSnapshot:
    snapshot_id:str
    instrument_id:str
    as_of:object
    execution_timeframe:str
    prefix_digests:Mapping[str,str]
    zones:tuple
    direction_by_tf:Mapping[str,str]
    status:str
    structure_verified:bool
    obstacle_set_verified:bool
    screen_eligible:bool
    reasons:tuple[str,...]
    evidence_reference:str|None=None
    registry_batch_id:str|None=None
    higher_retracement:float|None=None
    higher_structure_verified:bool|None=None
    proof_manifest:str|None=None
    decision_at:object|None=None
    availability_digests:Mapping[str,str]|None=None
    actual_verified_at:object|None=None
    registry_known_at:object|None=None
    clock_scope:str|None=None

    def proof_bound(self):
        """Integrity check of returned immutable audit manifest (not auth)."""
        if not self.proof_manifest or not self.evidence_reference:return False
        try:
            m=json.loads(self.proof_manifest)
            return (_digest(m)==self.evidence_reference and m.get("data_snapshot")==self.snapshot_id
                    and m.get("instrument_id")==self.instrument_id and m.get("cutoff")==str(self.as_of)
                    and m.get("prefixes")==dict(self.prefix_digests) and m.get("registry_batch")==self.registry_batch_id
                    and m.get("decision_at")==str(self.decision_at)
                    and m.get("availability_digests")==dict(self.availability_digests or {})
                    and m.get("actual_verified_at")==str(self.actual_verified_at)
                    and m.get("registry_known_at")==str(self.registry_known_at)
                    and m.get("clock_scope")==self.clock_scope
                    and self.clock_scope in {"EXACT_CLOSE_DEFAULT","EXPLICIT_DECISION_DEADLINE"}
                    and _utc(self.as_of)<=_utc(self.decision_at)<=_utc(self.actual_verified_at)<=_utc(self.registry_known_at)
                    and m.get("execution_timeframe")==self.execution_timeframe and m.get("direction_by_tf")==dict(self.direction_by_tf)
                    and m.get("screen_eligible") is self.screen_eligible
                    and m.get("status")==self.status
                    and m.get("structure_verified") is self.structure_verified
                    and m.get("obstacle_set_verified") is self.obstacle_set_verified
                    and "higher_retracement" in m and m["higher_retracement"]==self.higher_retracement
                    and "higher_structure_verified" in m and m["higher_structure_verified"] is self.higher_structure_verified
                    and m.get("reasons")==list(self.reasons)
                    and len({z.zone_id for z in self.zones})==len(self.zones)
                    and m.get("zone_order")==[z.zone_id for z in self.zones]
                    and m.get("zone_digests")=={z.zone_id:_digest(asdict(z)) for z in self.zones})
        except (TypeError,ValueError,KeyError):return False

    @property
    def obstacles(self):
        if not self.obstacle_set_verified or not self.proof_bound():return ()
        return tuple(ObstacleEvidence.from_structure(z,evidence_verified=True) for z in self.zones)

    def zone_proof_id(self,zone_id):
        if not self.structure_verified or not self.proof_bound():
            raise ValueError("verified structure proof missing")
        z=next((z for z in self.zones if z.zone_id==zone_id),None)
        if z is None:raise ValueError("zone absent from exact prefix")
        return _digest([self.evidence_reference,asdict(z)])

    @property
    def obstacle_set_proof_id(self):
        if not self.obstacle_set_verified or not self.proof_bound():
            return None
        return _digest([self.evidence_reference,[asdict(o) for o in self.obstacles]])


def _decision_deadline(cutoff,decision_at):
    """Explicit availability deadline; never infer a delay from bar timestamps."""
    if decision_at is None:return cutoff
    deadline=_utc(decision_at)
    if deadline<cutoff:raise ValueError("DECISION_BEFORE_MARKET_CLOSE")
    if deadline>pd.Timestamp.now(tz="UTC"):raise ValueError("ACTUAL_DECISION_IN_FUTURE")
    return deadline


def _availability_digests(prefix,cutoff,deadline):
    # The legacy OHLC prefix digest does not bind revision_published_at.
    # Keep a second independent binding, including actual availability fields
    # if supplied. Missing values remain absent, never guessed.
    keys=("published_at","revision_published_at","retrieved_at")
    return {tf:_digest([str(cutoff),str(deadline),[
        [str(_utc(i)),{k:str(_utc(r[k])) for k in keys if k in f}]
        for i,r in f.iterrows()]]) for tf,f in prefix.items()}


def _approved_prefix(frames,asset,cutoff,execution_timeframe,*,decision_at=None):
    reasons=[]; prefix={}
    try:deadline=_decision_deadline(cutoff,decision_at)
    except (ValueError,TypeError):return prefix,["ACTUAL_DECISION_CLOCK_INVALID"]
    checks=asset.get("data_checks",{})
    if asset.get("common_data_pass") is not True or asset.get("quality_grade") not in {"S","A","B"} or asset.get("checks_passed")!=5 or set(checks)!=set(CHECKS) or not all(checks[k] is True for k in CHECKS):
        reasons.append("APPROVED_DATA_5_OF_5_MISSING")
    if execution_timeframe not in set(asset.get("required_execution",())) or execution_timeframe not in ("D1","H4"):
        reasons.append("EXECUTION_PERIOD_NOT_APPROVED")
    needed={"MN","W1","D1",execution_timeframe}|set(asset.get("required_structure",()))|set(asset.get("required_execution",()))
    if not needed.issubset(frames) or not needed.issubset(FORMAL_TFS):reasons.append("APPROVED_PERIOD_SET_MISSING")
    for tf in sorted(needed):
        if tf not in frames or tf not in MINIMUM:continue
        f=frames[tf]; meta=asset.get("periods",{}).get(tf,{})
        if not isinstance(f,pd.DataFrame) or meta.get("approved") is not True or not meta.get("source_id"):
            reasons.append(tf+"_APPROVED_SOURCE_MISSING");continue
        cols={"bar_start","bar_end","published_at","instrument_id","timeframe","source_id","open","high","low","close","is_closed"}
        if not cols.issubset(f.columns) or not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None or not f.index.is_monotonic_increasing or not f.index.is_unique or f.index.hasnans:
            reasons.append(tf+"_SOURCE_CHRONOLOGY_INVALID");continue
        x=f.loc[f.index.tz_convert("UTC")<=cutoff]
        if len(x)<MINIMUM[tf]:reasons.append(tf+"_HISTORICAL_WARMUP_INSUFFICIENT");continue
        if not x.instrument_id.eq(asset.get("instrument_id")).all() or not x.timeframe.eq(tf).all() or not x.source_id.eq(meta["source_id"]).all():
            reasons.append(tf+"_SOURCE_IDENTITY_MISMATCH");continue
        previous=None; clear=True
        for ix,row in x.iterrows():
            try:
                start,end,publication=(_utc(row[c]) for c in ("bar_start","bar_end","published_at"))
                if start>=end or end!=_utc(ix) or not end<=publication<=deadline or (decision_at is None and publication!=end) or (previous is not None and start<previous) or not valid_bar(row):
                    clear=False;break
                # If present, revision availability is additional evidence, not
                # interchangeable with the publication timestamp of final values.
                revised=publication
                if "revision_published_at" in x:
                    revised=_utc(row["revision_published_at"])
                    if not publication<=revised<=deadline or (decision_at is None and revised>end):
                        clear=False;break
                if decision_at is not None and "retrieved_at" in x and not revised<=_utc(row["retrieved_at"])<=deadline:
                    clear=False;break
                if any(c in x and row[c] is not True and row[c]!=1 for c in ("archive_allowed","production_allowed")):
                    clear=False;break
                previous=end
            except (ValueError,TypeError,KeyError):
                clear=False;break
        if not clear:
            reasons.append(tf+"_POINT_IN_TIME_SOURCE_OR_BAR_INVALID");continue
        prefix[tf]=x
    return prefix,reasons


def inspect_formal_prefix(frames,asset,as_of,execution_timeframe="D1",*,decision_at=None):
    """Produce an unsigned audit challenge, never formal qualification."""
    cutoff=_utc(as_of)
    prefix,reasons=_approved_prefix(frames,asset,cutoff,execution_timeframe,decision_at=decision_at)
    if reasons:return {"status":"BLOCKED","reasons":tuple(reasons)}
    deadline=_decision_deadline(cutoff,decision_at)
    try:availability=_availability_digests(prefix,cutoff,deadline)
    except (ValueError,TypeError):return {"status":"BLOCKED","reasons":("AVAILABILITY_PROVENANCE_INVALID",)}
    hashes=historical_prefix_digests(prefix,cutoff)
    market=build_market_snapshot(prefix,cutoff,asset_class=asset.get("asset_class","FX"),data_qualified=True,execution_tf=execution_timeframe)
    candidates={tf:tuple(z for z in market["zones"][tf] if "horizontal" in z.evidence_types) for tf in prefix}
    setdigests={tf:_digest([asdict(z) for z in sorted(zs,key=lambda z:z.zone_id)]) for tf,zs in candidates.items()}
    # All reviewed alternatives must be explicit. The actual candidate list
    # remains available to independent reviewers, never inferred negative.
    methoddigests={}
    for tf in prefix:
        for method in METHODS:
            if method=="horizontal":value=setdigests[tf]
            else:
                value=_digest([asdict(z) for z in sorted(market["zones"][tf],key=lambda z:z.zone_id) if method in z.evidence_types])
            methoddigests[(tf,method)]=value
    active=tuple(z for tf in sorted(candidates) for z in candidates[tf] if z.active and z.role_status=="VALID")
    return {"status":"AUDIT_REQUIRED","reasons":(),"prefix_digests":hashes,
            "method_set_digests":methoddigests,"zones":active,"zone_digests":{z.zone_id:_digest(asdict(z)) for z in active},
            "market":market,"prefixes":prefix,"decision_at":deadline,"market_as_of":cutoff,
            "availability_digests":availability,"availability_scope":"EXPLICIT_DECISION_DEADLINE" if decision_at is not None else "EXACT_CLOSE_DEFAULT"}


def build_verified_snapshot(frames,asset,snapshot_id,as_of,execution_timeframe,*,
                            chronology_reviews=(),method_reviews=(),zone_reviews=(),
                            registry=None,verified_at=None,decision_at=None):
    """Build reviewed narrow-case proof. Passing means this explicit audited
    case's structural evidence is verified, NOT production market coverage.
    """
    cutoff=_utc(as_of)
    challenge=inspect_formal_prefix(frames,asset,cutoff,execution_timeframe,decision_at=decision_at)
    reasons=list(challenge["reasons"]);prefix=challenge.get("prefix_digests",{})
    if not snapshot_id or not asset.get("instrument_id"):reasons.append("APPROVED_SNAPSHOT_ID_MISSING")
    def blocked():
        return FormalSnapshot(snapshot_id,asset.get("instrument_id",""),cutoff,execution_timeframe,prefix,(),{},"BLOCKED",False,False,False,tuple(dict.fromkeys(reasons)))
    if reasons:return blocked()
    deadline=challenge["decision_at"];availability=challenge["availability_digests"]
    chronology_reviews=tuple(chronology_reviews);method_reviews=tuple(method_reviews);zone_reviews=tuple(zone_reviews)
    chron={r.timeframe:r for r in chronology_reviews}
    methods={(r.timeframe,r.method):r for r in method_reviews}
    reviewzones={r.zone_id:r for r in zone_reviews}
    if len(chron)!=len(tuple(chronology_reviews)) or set(chron)!=set(prefix):
        reasons.append("CHRONOLOGY_REVIEW_SET_INCOMPLETE")
    for tf,digest in prefix.items():
        r=chron.get(tf)
        if r is None or r.prefix_sha256!=digest or not _valid_ref(r.reference) or not all(v is True for v in (r.independently_verified,r.continuity_verified,r.period_cutoffs_verified,r.point_in_time_revisions_verified,r.same_price_scale_cross_timeframe_verified)):
            reasons.append(tf+"_CHRONOLOGY_INDEPENDENT_PROOF_MISSING")
        elif decision_at is not None:
            try:bound=_utc(r.decision_at)==deadline and r.availability_sha256==availability[tf]
            except (ValueError,TypeError):bound=False
            if not bound:reasons.append(tf+"_DECISION_AVAILABILITY_PROOF_MISSING")
    expected_methods=set(challenge["method_set_digests"])
    if len(methods)!=len(tuple(method_reviews)) or set(methods)!=expected_methods:
        reasons.append("METHOD_REVIEW_SET_INCOMPLETE")
    for key,digest in challenge["method_set_digests"].items():
        tf,method=key;r=methods.get(key)
        outcome="EXACT_HORIZONTAL_SET" if method=="horizontal" else "NO_VALID_OBSTACLES"
        if r is None or r.prefix_sha256!=prefix[tf] or r.set_sha256!=digest or r.outcome!=outcome or r.independently_verified is not True or not _valid_ref(r.reference):
            reasons.append(tf+"_"+method+"_INDEPENDENT_COMPLETE_SET_PROOF_MISSING")
    # Threshold geometry is not a reviewed negative. While §12.4 formal
    # completion remains undefined, a nonempty impulse set prevents an actual
    # complete method-set assertion. Keep the old intentionally isolated
    # synthetic contract-transport fixture (no market or real completion
    # claim) distinct from actual-source evidence. Both input provenance and
    # the explicitly synthetic reviewer references must match.
    impulse_periods=[tf for tf in prefix if any("impulse_origin" in z.evidence_types
                    for z in challenge["market"]["zones"][tf])]
    synthetic_contract=(
        asset.get("synthetic_contract_transport_only") is True and asset.get("instrument_id")=="TEST"
        and all(asset["periods"][tf].get("source_id")=="SYNTHETIC_ISOLATED_APPROVAL_FIXTURE"
                and challenge["prefixes"][tf].source_id.eq("SYNTHETIC_ISOLATED_APPROVAL_FIXTURE").all() for tf in prefix)
        and all(_valid_ref(r.reference) and r.reference.startswith("SYNTHETIC-INDEPENDENT-") for r in (*chronology_reviews,*method_reviews,*zone_reviews)))
    if impulse_periods and not synthetic_contract:
        reasons.extend(tf+"_IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED" for tf in impulse_periods)
    zones=challenge["zones"]
    if len(reviewzones)!=len(tuple(zone_reviews)) or set(reviewzones)!=set(challenge["zone_digests"]):
        reasons.append("ZONE_REVIEW_SET_INCOMPLETE")
    active_by_id={z.zone_id:z for z in zones}
    for z in zones:
        r=reviewzones.get(z.zone_id)
        if r is None or r.zone_sha256!=challenge["zone_digests"][z.zone_id] or r.stars!=z.zone_stars or r.independent_test_count!=z.test_count or r.parent_zone_id!=z.parent_zone_id or r.reaction_and_role_verified is not True or r.independent_cross_period_verified is not True or not _valid_ref(r.reference):
            reasons.append("EXACT_ZONE_STAR_ROLE_PARENT_REVIEW_MISSING:"+z.zone_id)
        if z.evidence_types!=("horizontal",):
            reasons.append("ROLE_CONVERSION_FUSION_REQUIRES_SEPARATE_VERIFICATION")
        if z.parent_zone_id:
            parent=active_by_id.get(z.parent_zone_id)
            if parent is None or parent.timeframe not in ("MN","W1") or parent.kind!=z.kind or parent.zone_stars<3.5 or min(parent.zone_upper,z.zone_upper)<=max(parent.zone_lower,z.zone_lower):
                reasons.append("PARENT_OVERLAP_PROOF_INVALID:"+z.zone_id)
    # Narrow supported registry case: exact reviewed horizontal members have
    # no merging ambiguity; every merge still needs separately reconstructed
    # point-in-time cluster evidence and a different verification pathway.
    clusters=[]
    for tf in prefix:
        zz=[z for z in zones if z.timeframe==tf]
        if not zz:continue
        atr=challenge["market"]["periods"][tf]["atr20"]
        if atr is None or atr<=0:
            reasons.append(tf+"_ATR_UNAVAILABLE");continue
        c=cluster_price_candidates(zz,atr)
        if c["rejected"] or any(len(g)!=1 for g in c["clusters"]):
            reasons.append(tf+"_HISTORICAL_MERGED_ZONE_REPLAY_NOT_VERIFIED")
        clusters.extend(c["clusters"])
    if registry is None or verified_at is None:
        reasons.append("ACTUAL_VERIFICATION_REGISTRY_MISSING")
    else:
        try:
            verified=_utc(verified_at)
            if verified<deadline:reasons.append("VERIFICATION_TIME_PRECEDES_DECISION_CLOCK")
            if verified>pd.Timestamp.now(tz="UTC"):reasons.append("ACTUAL_VERIFICATION_TIME_IN_FUTURE")
        except (ValueError,TypeError):reasons.append("INVALID_ACTUAL_VERIFICATION_TIME")
    if reasons:return blocked()
    clustering={"status":"CANDIDATE_GEOMETRY_ONLY","clusters":tuple(clusters),"rejected":()}
    candidates=record_cluster_versions(clustering,cutoff)
    mapping={c.constituent_ids[0]:k for k,c in candidates.items()}
    links={mapping[z.zone_id]:mapping[z.parent_zone_id] for z in zones if z.parent_zone_id}
    scope="formal-reviewed-prefix:"+asset["instrument_id"]+":"+snapshot_id+":"+cutoff.isoformat()
    try:
        # Registry records acquisition/verification NOW, not historical bar-end.
        # Both legacy/default and explicit two-clock modes stamp insertion
        # now. An earlier caller-reviewed timestamp is an attestation, not
        # proof of when this registry actually learned the version. Repeated
        # equal content records distinct actual batches but not new versions.
        known_at=pd.Timestamp.now(tz="UTC")
        batch=registry.append(scope,clustering,known_at,parent_links=links)
        if batch is None or not batch["batch_id"]:raise ValueError("registry write not confirmed")
        persisted={x["zone_id"]:x for x in batch["zones"]}
        if set(persisted)!=set(mapping.values()):raise ValueError("registry membership mismatch")
        for z in zones:
            rr=persisted[mapping[z.zone_id]]
            if (tuple(rr["constituent_ids"])!=(z.zone_id,) or rr["zone_lower"]!=z.zone_lower or rr["zone_upper"]!=z.zone_upper or rr["parent_zone_id"]!=(mapping[z.parent_zone_id] if z.parent_zone_id else None) or rr["formal_eligible"] is not False):
                raise ValueError("registry frozen geometry or parent mismatch")
    except (ValueError,TypeError,AttributeError,KeyError) as exc:
        reasons.append("EXACT_CANDIDATE_REGISTRY_PERSISTENCE_FAILED:"+type(exc).__name__)
        return blocked()
    directions={tf:p["direction"] for tf,p in challenge["market"]["periods"].items() if tf in prefix}
    verified_screen=bool(challenge["market"]["screen_candidate"])
    proof={"data_snapshot":snapshot_id,"instrument_id":asset["instrument_id"],"prefixes":prefix,"cutoff":str(cutoff),
           "actual_verified_at":str(_utc(verified_at)),"registry_known_at":str(known_at),"registry_scope":scope,
           "decision_at":str(deadline),"availability_digests":availability,
           "clock_scope":challenge["availability_scope"],
           "execution_timeframe":execution_timeframe,"direction_by_tf":directions,"screen_eligible":verified_screen,
           "status":"VERIFIED_HORIZONTAL_CASE","structure_verified":True,"obstacle_set_verified":True,
           "higher_retracement":None,"higher_structure_verified":None,"reasons":[],"zone_order":[z.zone_id for z in zones],
           "chronology":[asdict(chron[k]) for k in sorted(chron)],"methods":[asdict(methods[k]) for k in sorted(methods)],
           "zones":[asdict(reviewzones[k]) for k in sorted(reviewzones)],"zone_digests":challenge["zone_digests"],
           "registry_batch":batch["batch_id"],
           "impulse_completion_scope":"SYNTHETIC_CONTRACT_TRANSPORT_ONLY_NOT_REAL_COMPLETION_PROOF" if impulse_periods else "NO_RAW_IMPULSE_THRESHOLD_CANDIDATES"}
    manifest=json.dumps(proof,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=str,allow_nan=False)
    ref=_digest(json.loads(manifest))

    return FormalSnapshot(snapshot_id,asset["instrument_id"],cutoff,execution_timeframe,prefix,zones,directions,
                          "VERIFIED_HORIZONTAL_CASE",True,True,verified_screen,(),ref,batch["batch_id"],proof_manifest=manifest,
                          decision_at=deadline,availability_digests=availability,actual_verified_at=_utc(verified_at),registry_known_at=known_at,clock_scope=challenge["availability_scope"])
    

def build_historical_pa_evidence(prior,signal,zone_id,pattern_name):
    """Pack exact replay result for PA adapter; unknown retracement remains
    unknown. Adapter independently checks exact pattern timing and prefix hashes.
    """
    if prior.status!="VERIFIED_HORIZONTAL_CASE" or signal.status!="VERIFIED_HORIZONTAL_CASE" or not prior.structure_verified or not signal.structure_verified or not prior.obstacle_set_verified or not signal.obstacle_set_verified or not prior.proof_bound() or not signal.proof_bound():
        raise ValueError("prior and signal snapshots require independently reviewed structural evidence")
    if (prior.snapshot_id,prior.instrument_id,prior.execution_timeframe)!=(signal.snapshot_id,signal.instrument_id,signal.execution_timeframe) or _utc(prior.as_of)>=_utc(signal.as_of):
        raise ValueError("historical snapshots identity or timing mismatch")
    if pattern_name not in ("PINBAR","ENGULFING"):
        raise ValueError("explicit formal pattern required")
    lookup={z.zone_id:z for z in prior.zones};z=lookup.get(zone_id) if zone_id is not None else None
    if zone_id is not None and z is None:raise ValueError("zone not known at prior cutoff")
    parent=None
    if z is not None:
        parent=z if z.timeframe in ("MN","W1") and z.zone_stars>=3.5 else lookup.get(z.parent_zone_id)
        if parent is None or parent.zone_stars<3.5 or not z.associated_mn_w1:
            raise ValueError("qualifying frozen higher timeframe parent missing")
    obstacles=signal.obstacles
    return HistoricalPAEvidence(prior.snapshot_id,prior.instrument_id,prior.execution_timeframe,pattern_name,
        prior.as_of,signal.as_of,prior.prefix_digests,signal.prefix_digests,
        ZoneEvidence.from_structure(z,source_verified=True) if z else None,
        ZoneEvidence.from_structure(parent,source_verified=True) if parent else None,
        obstacles,parent.zone_id if parent else None,"REBUILT_FROM_APPROVED_PREFIX",
        _digest([prior.evidence_reference,signal.evidence_reference]),True,True if parent else None,True,True,
        signal.direction_by_tf,signal.higher_retracement,signal.higher_structure_verified,True)


def _verified_exec_index(snapshot,execution_bars):
    """Require the exact snapshot's execution-prefix digest and cutoff."""
    from src.production.integration.formal_v2_clock import V2VerifiedSnapshot
    tf=snapshot.execution_timeframe
    if type(snapshot) is V2VerifiedSnapshot:
        if snapshot.status!="VERIFIED_V2_TYPED_CASE":raise ValueError("V2 actual snapshot unverified")
    elif not snapshot.structure_verified or snapshot.status!="VERIFIED_HORIZONTAL_CASE" or not snapshot.proof_bound():
        raise ValueError("formal structural snapshot not verified")
    idx=pd.DatetimeIndex(execution_bars.index)
    if idx.tz is None or not idx.is_unique or not idx.is_monotonic_increasing:
        raise ValueError("execution index must be chronological aware")
    ix=idx.tz_convert("UTC").get_indexer([_utc(snapshot.as_of)])[0]
    if ix<0:raise ValueError("snapshot cutoff is not an exact execution close")
    digest=historical_prefix_digests({tf:execution_bars},snapshot.as_of).get(tf)
    if snapshot.prefix_digests.get(tf)!=digest:
        raise ValueError("execution prefix mismatch")
    return int(ix)


def build_g_zone_archive(snapshot,execution_bars,zone_id):
    """G prior-zone immutable archive from the exact verified freeze close."""
    from src.production.g import FrozenZone
    from src.production.integration.g_adapter import GZoneArchive,prefix_digest
    ix=_verified_exec_index(snapshot,execution_bars)
    z=next((z for z in snapshot.zones if z.zone_id==zone_id),None)
    if z is None or not z.associated_mn_w1:raise ValueError("eligible historical parent not verified")
    return GZoneArchive(FrozenZone.from_structure(z,execution_bars,frozen_idx=ix,valid=True),
        snapshot.zone_proof_id(zone_id),snapshot.instrument_id,snapshot.execution_timeframe,
        snapshot.as_of,execution_bars.index[ix],prefix_digest(execution_bars,ix),"causal_replay",True)


def build_g_obstacle_archive(snapshot,execution_bars):
    """G signal-time complete obstacle archive, mapping timestamps to exec indices."""
    from src.production.g import Obstacle
    from src.production.integration.g_adapter import GObstacleArchive,prefix_digest
    ix=_verified_exec_index(snapshot,execution_bars)
    if not snapshot.obstacle_set_verified:raise ValueError("signal obstacle universe unavailable")
    idx=pd.DatetimeIndex(execution_bars.index).tz_convert("UTC")
    result=[]
    from src.production.integration.formal_v2_clock import V2VerifiedSnapshot
    if type(snapshot) is V2VerifiedSnapshot:
        from src.production.structure.formal_obstacle_v2 import _rows
        for i,b,role,stars,kind,confirmed,created in _rows(snapshot.universe):
            pos=int(idx.searchsorted(max(_utc(created),_utc(confirmed)),side="left"))
            if pos>ix:raise ValueError("future V2 obstacle evidence")
            result.append(Obstacle(i,*b,role,stars,kind,True,pos,True))
        return GObstacleArchive(tuple(result),snapshot.obstacle_set_proof_id,snapshot.instrument_id,
            snapshot.execution_timeframe,ix,snapshot.as_of,execution_bars.index[ix],prefix_digest(execution_bars,ix),
            "causal_replay",True,True)
    for z in snapshot.zones:
        available=max(_utc(z.created_at),_utc(z.confirmed_at))
        pos=int(idx.searchsorted(available,side="left"))
        if pos>ix:raise ValueError("future obstacle evidence")
        result.append(Obstacle(z.zone_id,z.zone_lower,z.zone_upper,z.kind,z.zone_stars,
                               "horizontal",True,pos,True))
    return GObstacleArchive(tuple(result),snapshot.obstacle_set_proof_id,snapshot.instrument_id,
        snapshot.execution_timeframe,ix,snapshot.as_of,execution_bars.index[ix],prefix_digest(execution_bars,ix),
        "causal_replay",True,True)
