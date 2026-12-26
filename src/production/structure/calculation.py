"""Ch10–16 calculation on explicitly reviewed method evidence.

The evidence-provider boundary is intentional: calculations do not certify
market data, identify mechanical gaps from prices alone, attest independent
reaction identity, or grant formal strategy eligibility. Candidate generators
and formal replay/registry remain separate.
"""
from dataclasses import dataclass,replace
import math
import pandas as pd
from . import (ProductionZone,Reaction,WEIGHTS,cluster_price_candidates,
               _local_stars,_overlap,_utc,_id,position_C,position_T,basis_recency_key)
METHODS=("horizontal","density","impulse_origin","trendline","channel","gap","fibonacci")
RULES=("10.1","12.2–12.9","13.1","14.2–14.5","15.1–15.4","16.1")

@dataclass(frozen=True)
class ReviewedMethodEvidence:
    zone:ProductionZone
    method:str
    reference:str
    independently_verified:bool
    # Global market reaction IDs (same event across periods MUST reuse ID).
    reaction_ids:tuple[str,...]=()
    # Primary support/resistance or obstacle reviewed as active at cutoff.
    role_verified:bool=False

@dataclass(frozen=True)
class ReviewedPeriod:
    timeframe:str
    frame:pd.DataFrame
    atr20:float
    direction:str
    structure_strength:float
    slope_strength:float
    retracement_strength:float
    complete_methods:tuple[str,...]
    data_reference:str
    chronology_verified:bool=False
    structure_reference:str=""

def _valid_number(x,lo=0.,hi=100.):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and lo<=x<=hi

def _fuse(period,evidence,cutoff):
    if set(period.complete_methods)!=set(METHODS) or not period.chronology_verified or not period.data_reference or not period.structure_reference:
        raise ValueError("complete independently reviewed period/method coverage required")
    f=period.frame
    if not len(f) or not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None or not f.index.is_unique or not f.index.is_monotonic_increasing or _utc(f.index[-1])>cutoff:
        raise ValueError("invalid historical cutoff")
    if "is_closed" not in f or not f.is_closed.isin([True,1]).all():raise ValueError("complete bar evidence required")
    if not _valid_number(period.atr20,1e-15,float("inf")) or not all(_valid_number(x) for x in (period.structure_strength,period.slope_strength,period.retracement_strength)):
        raise ValueError("verified ATR and R components required")
    by_id={};ids={}
    for e in evidence:
        z=e.zone
        if e.method=="impulse_origin" or "impulse_origin" in z.evidence_types:
            raise ValueError("IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED")
        if e.method not in METHODS or not e.reference or not e.independently_verified or not e.role_verified or z.timeframe!=period.timeframe or not z.active or z.role_status!="VALID" or z.kind not in ("support","resistance"):
            raise ValueError("unverified method/role")
        if z.zone_id in by_id or _utc(z.confirmed_at)>cutoff or _utc(z.created_at)>cutoff:
            raise ValueError("duplicate or future evidence")
        if len(e.reaction_ids)!=len(z.reactions) or len(set(e.reaction_ids))!=len(e.reaction_ids) or not all(e.reaction_ids):
            raise ValueError("exact independent reaction identity required")
        for rid,r in zip(e.reaction_ids,z.reactions):
            if r.state!="CONFIRMED" or r.available_idx is None or r.available_idx>=len(f) or not 0<=r.anchor_idx<r.confirmed_idx<=r.available_idx or _utc(r.last_observed_at)>cutoff or _utc(r.confirmed_at)>cutoff or r.reaction_atr is None or r.reaction_atr<.5:
                raise ValueError("unconfirmed reaction")
            if _utc(f.index[r.anchor_idx])!=_utc(r.anchor_at) or _utc(f.index[r.confirmed_idx])!=_utc(r.confirmed_at):
                raise ValueError("reaction anchor mismatch")
            if rid in ids and ids[rid]!=r.anchor_idx:raise ValueError("same-period event identity conflict")
            ids[rid]=r.anchor_idx
        by_id[z.zone_id]=e
    result=cluster_price_candidates([e.zone for e in evidence],period.atr20)
    if result["rejected"]:raise ValueError("candidate exceeds maximum width; separate evidence review needed")
    output=[];event_sets={}
    for group in result["clusters"]:
        members=[by_id[z.zone_id] for z in group]
        if all(e.method=="fibonacci" for e in members):continue
        if any(e.method=="fibonacci" for e in members):
            nonfib=[e.zone for e in members if e.method!="fibonacci"]
            if not nonfib:continue
            if any(min(max(0.,e.zone.zone_lower-z.zone_upper,z.zone_lower-e.zone.zone_upper) for z in nonfib)>.25*period.atr20 for e in members if e.method=="fibonacci"):
                raise ValueError("Fibonacci not within confirmed structure tolerance")
        # Keep latest 5 structural evidence records; separately dedup reaction
        # events across methods; distinct timestamps <5 same-period bars not
        # independently counted.
        recent=sorted(members,key=lambda e:basis_recency_key(e.zone),reverse=True)[:5]
        event_map={}
        for e in recent:
            for rid,r in zip(e.reaction_ids,e.zone.reactions):
                if rid not in event_map or r.reaction_atr>event_map[rid].reaction_atr:event_map[rid]=r
        unique={}
        for rid,r in sorted(event_map.items(),key=lambda pair:(pair[1].anchor_idx,pair[0])):
            if not unique or r.anchor_idx-max(x.anchor_idx for x in unique.values())>=5:unique[rid]=r
        reactions=tuple(unique.values());count=len(reactions)
        methods=tuple(sorted(set(e.method for e in recent)))
        first=min(_utc(e.zone.first_recognized_at or e.zone.created_at) for e in recent)
        # New merged calculation is known now, never pretend it existed at the
        # first constituent anchor. Registry must version it across cutoffs.
        z=ProductionZone(_id(period.timeframe,group[0].kind,tuple(sorted(e.zone.zone_id for e in members)),"reviewed-cluster"),period.timeframe,group[0].kind,
            min(g.zone_lower for g in group),max(g.zone_upper for g in group),tuple(r.anchor_at for r in reactions),cutoff,cutoff,len(f)-1,len(f)-1,count,
            max((r.reaction_atr for r in reactions),default=None),_local_stars(period.timeframe,count) if count else 2.,evidence_types=methods,
            last_test_at=reactions[-1].anchor_at if reactions else None,reactions=reactions,anchor_confirmation_dates=tuple(r.confirmed_at for r in reactions),first_recognized_at=first)
        output.append(z);event_sets[z.zone_id]=unique
    return output,event_sets

def calculate_reviewed_structure(periods:dict,evidence:dict,as_of,*,execution_tf="D1"):
    """Compute merged geometry, independent stars, parent links and exact score.

    Inputs must contain review evidence for all seven methods, including
    explicit reviewed negatives. Output calculation_complete may be true,
    formal_eligible is ALWAYS false until upstream source and durable freeze
    verification are integrated. No real-market source is fabricated.
    """
    cutoff=_utc(as_of)
    if set(periods)!=set(WEIGHTS) or set(evidence)!=set(WEIGHTS):raise ValueError("four reviewed periods required")
    zones={};events={}
    for t,p in periods.items():
        if p.timeframe!=t:raise ValueError("period identity mismatch")
        zones[t],es=_fuse(p,evidence[t],cutoff);events.update(es)
    upgrades={}
    for m in zones["MN"]:
        for w in zones["W1"]:
            if m.kind!=w.kind:continue
            union=dict(events[m.zone_id])
            for k,r in events[w.zone_id].items():
                if k not in union or r.reaction_atr>union[k].reaction_atr:union[k]=r
            n=len(union);strong=any(_utc(r.anchor_at)>=cutoff-pd.DateOffset(months=12) and r.reaction_atr>=1.5 for r in union.values())
            overlap=_overlap(m,w)
            gap=max(0.,m.zone_lower-w.zone_upper,w.zone_lower-m.zone_upper)
            rating=5. if overlap>=.5 and n>=3 and strong else 4.5 if overlap>=.5 and n>=2 else 4. if gap<=periods["W1"].atr20 and m.test_count and w.test_count else 0.
            for z in (m,w):upgrades[z.zone_id]=max(upgrades.get(z.zone_id,z.zone_stars),rating,z.zone_stars)
    for t in ("MN","W1"):zones[t]=[replace(z,zone_stars=upgrades.get(z.zone_id,z.zone_stars)) for z in zones[t]]
    parents=[z for t in ("MN","W1") for z in zones[t] if z.zone_stars>=3.5]
    for t in ("D1","H4"):
        for i,z in enumerate(zones[t]):
            candidates=[p for p in parents if p.kind==z.kind and _overlap(z,p)>0]
            if candidates:
                p=max(candidates,key=lambda x:(x.zone_stars,_overlap(z,x),x.test_count,x.zone_id))
                zones[t][i]=replace(z,parent_zone_id=p.zone_id,parent_stars=p.zone_stars)
    # Exact C/T/R/S weights, H4 displayed but contributes zero.
    scores={};nearest={}
    for t,p in periods.items():
        price=float(p.frame.close.iloc[-1]);z=min(zones[t],key=lambda z:(max(0.,z.zone_lower-price,price-z.zone_upper),-z.zone_stars,z.zone_id)) if zones[t] else None
        nearest[t]=z;C=position_C(z,price,p.atr20)["C"];T=position_T(z,p.frame)
        R=.4*p.structure_strength+.3*p.slope_strength+.3*p.retracement_strength
        S=None if C is None or T is None else .4*C+.3*T+.3*R
        scores[t]={"C":C,"T":T,"R":R,"S":S}
    m,w,d=[nearest[t] for t in ("MN","W1","D1")]
    bonus=8 if m and w and d and m.kind==w.kind==d.kind and min(_overlap(m,w),_overlap(m,d),_overlap(w,d))>=.5 else 5 if m and w and m.kind==w.kind and _overlap(m,w)>=.5 else 0
    attention=None if any(scores[t]["S"] is None for t in ("MN","W1","D1")) else min(100.,sum(WEIGHTS[t]*scores[t]["S"] for t in ("MN","W1","D1"))+bonus)
    divergence={periods["MN"].direction,periods["W1"].direction}=={"UP","DOWN"}
    if divergence and attention is not None:attention=min(attention,64.)
    return {"calculation_complete":attention is not None,"zones":zones,"scores":scores,"attention":attention,"confluence_bonus":bonus,"mn_w1_divergence":divergence,
            "formal_eligible":False,"status":"REVIEWED_INPUT_CALCULATION_ONLY","rule_ids":RULES,
            "limitations":("actual method identification/coverage independently reviewed upstream","durable merged version registry not integrated","nonoverlap parent relations require explicit verification","formal data and strategy gates remain separate")}
