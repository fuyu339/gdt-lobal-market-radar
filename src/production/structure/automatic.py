"""Automatic OHLC candidate calculation, distinct from independent approval.

Ch12.1–12.9 automatic candidates, causal per-cutoff fusion, Ch13–15
calculation. Detection does not certify source continuity, mechanical
corporate actions, event independence, or role review. UNKNOWN remains
explicit. No output from this module is a formal trading opportunity.
"""
from dataclasses import replace,asdict
from hashlib import sha256
import json
import math
import pandas as pd

from src.indicators import compute_indicators
from . import (WEIGHTS, ProductionZone, _utc, _finite, production_pivots,
               _horizontal, _auxiliary, _reaction, cluster_price_candidates,
               _id, _local_stars, _overlap, _crossperiod, direction_and_R,
               attention_score, position_C, position_T, record_cluster_versions, basis_recency_key)
from .calculation import METHODS, RULES, calculate_reviewed_structure
from .event_identity import link_exact_events

def _hash(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),default=str,allow_nan=False).encode()).hexdigest()

def _prefix(frame,cutoff):
    if not isinstance(frame,pd.DataFrame) or not isinstance(frame.index,pd.DatetimeIndex) or frame.index.tz is None or not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("timezone-aware chronological index required")
    f=frame.loc[frame.index.tz_convert("UTC")<=cutoff]
    if not {"open","high","low","close","is_closed"}.issubset(f.columns):
        raise ValueError("explicit closed OHLC required")
    if not f.is_closed.isin([1,True]).all():raise ValueError("unclosed data")
    for row in f.itertuples():
        o,h,l,c=map(float,(row.open,row.high,row.low,row.close))
        if not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or h<max(o,c,l) or l>min(o,c,h):
            raise ValueError("OHLC envelope invalid")
    return f

def _role_from_close(z,price):
    return "support" if price>z.zone_upper else "resistance" if price<z.zone_lower else "unknown"

def _gap_review(reviews,tf,z):
    # Reviews keyed by actual gap candle timestamp, not by current level.
    key=(tf,str(_utc(z.confirmed_at).isoformat()))
    review=reviews.get(key,{})
    return (review.get("nonmechanical_verified") is True and bool(review.get("reference"))
            and review.get("known_at") is not None and _utc(review["known_at"])<=_utc(z.confirmed_at))

def _density_original_recognition(frame,ind,z):
    """Earliest exact rolling-bin recognition of this unchanged anchor set."""
    import numpy as np
    anchors=tuple(int(frame.index.get_loc(d)) for d in z.anchor_dates)
    for end in range(max(19,anchors[-1]),len(frame)):
        if anchors[0]<end-19:break
        atr=float(ind.atr20.iloc[end]);w=.25*atr
        if not _finite(w) or w<=0:continue
        start=end-19
        bins=np.floor(frame.close.iloc[start:end+1].to_numpy(float)/w).astype(int)
        for lowbin in sorted(set(bins)):
            hits=np.flatnonzero((bins>=lowbin)&(bins<=lowbin+3))
            if tuple(start+int(j) for j in hits)!=anchors:continue
            occupied=sorted(set(bins[hits]))
            if len(hits)>=6 and occupied==list(range(occupied[0],occupied[-1]+1)):
                return frame.index[end]
    raise ValueError("DENSITY_BASIS_RECOGNITION_UNPROVED")


def _automatic_candidates(frame,tf,ind,pivots,gaps,raw_sink=None,*,full_reaction_sink=None):
    primary=_horizontal(frame,tf,ind,pivots,full_reaction_sink=full_reaction_sink)
    aux=_auxiliary(frame,tf,ind,pivots,primary)
    now=frame.index[-1];n=len(frame);atr=float(ind.atr20.iloc[-1]);price=float(frame.close.iloc[-1])
    all_candidates={m:[] for m in METHODS};usable=[];unknown={m:[] for m in METHODS}
    for z in primary:
        all_candidates["horizontal"].append(z)
        if not z.active or z.role_status!="VALID":
            if z.role_status in ("TESTING","CONVERSION_PENDING"):unknown["horizontal"].append(z.role_status)
            continue
        if "role_conversion" in z.evidence_types:
            unknown["horizontal"].append("ROLE_CONVERSION_REACTION_IDENTITY_UNVERIFIED")
            continue
        usable.append(z)
    pivot_map={(p.anchor_date,p.kind):p for p in pivots}
    for z in aux:
        method=z.evidence_types[0];all_candidates[method].append(z)
        original_basis_clock=z.confirmed_at
        if method=="density":original_basis_clock=_density_original_recognition(frame,ind,z)
        # Dynamic projection uses current geometry; cannot backdate this
        # particular version to the earlier line/anchor confirmation.
        if method in ("trendline","channel"):
            z=replace(z,created_at=now,confirmed_at=now,created_idx=n-1,confirmed_idx=n-1)
        if method=="impulse_origin":
            # §12.4 A is approved and frozen. Threshold geometry is not
            # completion/position qualification. The independent reviewer
            # evaluates the exact source/calendar completion receipt; until
            # separately proved effective role/reaction/version, preserve raw
            # geometry as unresolved influence, never auto-promote to fusion.
            unknown[method].append("IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED");continue
        if method=="gap":
            if not _gap_review(gaps,tf,z):
                unknown[method].append("MECHANICAL_GAP_REVIEW_MISSING");continue
            later=frame.iloc[z.confirmed_idx+1:]
            if (z.kind=="support" and bool((later.low<=z.zone_lower).any())) or (z.kind=="resistance" and bool((later.high>=z.zone_upper).any())):
                continue
            # Any partly traversed gap is not an independently verified
            # reaction; preserve candidate only, do not imply valid role.
        role=z.kind if z.kind in ("support","resistance") else _role_from_close(z,price)
        if method=="fibonacci":
            choices=[q for q in primary if q.active and q.role_status=="VALID" and "role_conversion" not in q.evidence_types and
                     max(0.,q.zone_lower-z.zone_upper,z.zone_lower-q.zone_upper)<=.25*atr]
            if not choices:continue
            nearest=min(choices,key=lambda q:(max(0.,q.zone_lower-z.zone_upper,z.zone_lower-q.zone_upper),q.zone_id))
            role=nearest.kind
        if role not in ("support","resistance"):
            unknown[method].append("ROLE_UNRESOLVED");continue
        if (role=="support" and price<z.zone_lower) or (role=="resistance" and price>z.zone_upper):
            unknown[method].append("OUTSIDE_ROLE_REVIEW_REQUIRED");continue
        # A valid confirmed reaction has to be a real pivot, not a nearby
        # close or the method geometry itself. Dynamic line/channel anchors
        # use their actual anchor pivots rather than today's projection.
        candidates=[]
        if method in ("trendline","channel"):
            candidates=[pivot_map[d,role] for d in z.anchor_dates if (d,role) in pivot_map]
        elif method!="fibonacci":
            candidates=[p for p in pivots if p.kind==role and p.anchor_idx>=z.created_idx and z.zone_lower<=p.price<=z.zone_upper]
        reactions=[]
        for p in sorted(candidates,key=lambda p:p.anchor_idx):
            rr=_reaction(frame,ind,p)
            if rr.state=="CONFIRMED" and (not reactions or rr.anchor_idx-reactions[-1].anchor_idx>=5):
                reactions.append(rr)
        # Aux evidence can supplement a region, not invent a test or star.
        usable.append(replace(z,kind=role,active=True,role_status="VALID",zone_stars=2.,
                      test_count=len(reactions),reaction_atr=max((r.reaction_atr for r in reactions),default=None),
                      reactions=tuple(reactions[-5:]),last_test_at=reactions[-1].anchor_at if reactions else None,
                      first_recognized_at=original_basis_clock,unresolved=("AUTOMATIC_CANDIDATE_NOT_INDEPENDENTLY_REVIEWED",)))
        if full_reaction_sink is not None:full_reaction_sink[z.zone_id]=tuple(reactions)
    reviews={}
    for m in METHODS:
        reviews[m]={"status":"UNKNOWN" if unknown[m] else "CANDIDATE" if all_candidates[m] else "NO_CANDIDATE",
                    "candidate_count":len(all_candidates[m]),"reasons":tuple(sorted(set(unknown[m]))),
                    "independently_verified":False,"candidate_digest":_hash([asdict(z) for z in all_candidates[m]])}
    if raw_sink is not None:raw_sink.update({m:tuple(zs) for m,zs in all_candidates.items()})
    return usable,reviews

def _fuse_automatic(frame,tf,atr,candidates,*,full_reaction_ledgers=None,fused_reaction_sink=None):
    if full_reaction_ledgers is not None:
        from .reaction_ledger_transport import validate_member_full_ledger
        if set(full_reaction_ledgers)!={z.zone_id for z in candidates}:raise ValueError("FULL_MEMBER_LEDGER_SCOPE_MISMATCH")
        for z in candidates:validate_member_full_ledger(frame,z,full_reaction_ledgers[z.zone_id])
    c=cluster_price_candidates(candidates,atr)
    result=[];mapping={};retained=[]
    for group in c["clusters"]:
        nonfib=[z for z in group if "fibonacci" not in z.evidence_types]
        if not nonfib:continue
        # Fibonacci only adjunct within accepted structure tolerance.
        main=tuple(z for z in group if "fibonacci" not in z.evidence_types or any(max(0.,q.zone_lower-z.zone_upper,z.zone_lower-q.zone_upper)<=.25*atr for q in nonfib))
        recent=sorted(main,key=basis_recency_key,reverse=True)[:5]
        byidx={}
        for z in recent:
            for r in z.reactions if full_reaction_ledgers is None else full_reaction_ledgers[z.zone_id]:
                old=byidx.get(r.anchor_idx)
                if old is None or r.reaction_atr>old.reaction_atr:byidx[r.anchor_idx]=r
        rr=[]
        for i,r in sorted(byidx.items()):
            if not rr or i-rr[-1].anchor_idx>=5:rr.append(r)
        count=len(rr);methods=tuple(sorted({m for z in recent for m in z.evidence_types}))
        ids=tuple(sorted(z.zone_id for z in main));zid=_id(tf,group[0].kind,ids,"automatic-fused")
        z=ProductionZone(zid,tf,group[0].kind,min(z.zone_lower for z in main),max(z.zone_upper for z in main),
                         tuple(r.anchor_at for r in rr),frame.index[-1],frame.index[-1],len(frame)-1,len(frame)-1,count,
                         max((r.reaction_atr for r in rr),default=None),_local_stars(tf,count) if count else 2.,
                         evidence_types=methods,last_test_at=rr[-1].anchor_at if rr else None,reactions=tuple(rr[-5:]),
                         first_recognized_at=frame.index[-1],unresolved=("AUTOMATIC_FUSION_NOT_INDEPENDENTLY_REVIEWED",))
        result.append(z);mapping[zid]=ids;retained.append(main)
        if fused_reaction_sink is not None:fused_reaction_sink[zid]=tuple(rr)
    return result,mapping,{**c,"clusters":tuple(retained)}

def calculate_automatic_structure(frames,as_of,*,execution_tf="D1",data_attestations=None,mechanical_gap_reviews=None,
                                  registry=None,registry_scope=None,known_at=None,registry_snapshot_id=None,reviewed_inputs=None,event_frame=None,include_raw_evidence=False,reaction_ledger_version=None):
    """Causal automatic candidate pipeline; never equivalent to approval.

    Optional registry records candidate versions at actual known_at only.
    Independently verified reviewed-period closure remains
    calculate_reviewed_structure (same chapter-15 formula), never forged here.
    """
    from .reaction_ledger_transport import VERSION
    if reaction_ledger_version not in (None,VERSION):raise ValueError("UNKNOWN_REACTION_LEDGER_VERSION")
    full_mode=reaction_ledger_version==VERSION
    if full_mode and (event_frame is None or registry is not None or reviewed_inputs is not None):
        # Explicit experimental candidate version only until independent
        # registry migration and production integration are separately verified.
        raise ValueError("FULL_LEDGER_V2_REQUIRES_FINEST_SOURCE_NO_REGISTRY_OR_FORMAL_PROMOTION")
    cutoff=_utc(as_of);gaps=mechanical_gap_reviews or {};att=data_attestations or {}
    used={};periods={};zones={};reviews={};members={};registry_clusters=[];reasons=[];raw={};fused_full={}
    for tf in WEIGHTS:
        f=frames.get(tf)
        if f is None:
            used[tf]=pd.DataFrame(columns=["open","high","low","close","is_closed"],index=pd.DatetimeIndex([],tz="UTC"))
        else:used[tf]=_prefix(f,cutoff)
        f=used[tf];zones[tf]=();members[tf]={};reviews[tf]={};raw[tf]={}
        if len(f)<20:
            reviews[tf]={m:{"status":"UNKNOWN","reasons":("INSUFFICIENT_HISTORY",),"independently_verified":False} for m in METHODS}
            periods[tf]={"current_price":None if f.empty else float(f.close.iloc[-1]),"atr20":None,"R":None,"direction":"UNKNOWN"}
            reasons.append(tf+"_HISTORY_MISSING");continue
        ind=compute_indicators(f);pivots=production_pivots(f,tf);atr=ind.atr20.iloc[-1]
        periods[tf]={**direction_and_R(f,pivots,ind),"current_price":float(f.close.iloc[-1]),"atr20":float(atr) if _finite(atr) else None}
        if not _finite(atr) or atr<=0:
            reviews[tf]={m:{"status":"UNKNOWN","reasons":("ATR_UNAVAILABLE",),"independently_verified":False} for m in METHODS};continue
        member_full={} if full_mode else None
        candidates,reviews[tf]=_automatic_candidates(f,tf,ind,pivots,gaps,raw[tf] if include_raw_evidence else None,
                                                     full_reaction_sink=member_full)
        fused,members[tf],clustering=_fuse_automatic(f,tf,float(atr),candidates,full_reaction_ledgers=member_full,
                                                    fused_reaction_sink=fused_full if full_mode else None)
        zones[tf]=tuple(fused);registry_clusters.extend(clustering["clusters"])
        if clustering["rejected"]:reasons.append(tf+"_OVERWIDTH_CANDIDATES_EXCLUDED")
        if att.get(tf,{}).get("chronology_verified") is not True:reasons.append(tf+"_CHRONOLOGY_UNVERIFIED")
    identity={"state":"UNKNOWN","reason":"SAME_SOURCE_FINEST_FRAME_NOT_SUPPLIED"}
    if event_frame is not None:
        event_prefix=_prefix(event_frame,cutoff)
        zones,identity=link_exact_events(zones,used,event_prefix,periods["W1"]["atr20"],cutoff,full_reaction_ledgers=fused_full if full_mode else None)
        identity["finest_prefix_digest"]=_hash([(str(i),float(r.open),float(r.high),float(r.low),float(r.close)) for i,r in event_prefix.iterrows()])
    else:
        zones=_crossperiod(zones,periods["W1"]["atr20"],cutoff)
    attention=attention_score(periods,zones,used)
    scores=attention["period_scores"]
    p=periods["H4"];price=p["current_price"]
    nearest=min(zones["H4"],key=lambda z:(max(0.,z.zone_lower-price,price-z.zone_upper),-z.zone_stars,z.zone_id)) if zones["H4"] and _finite(price) else None
    C=position_C(nearest,price,p["atr20"])["C"] if p["atr20"] is not None else None
    T=position_T(nearest,used["H4"]) if nearest else None
    R=p["R"];scores["H4"]={"C":C,"T":T,"R":R,"S":None if None in (C,T,R) else .4*C+.3*T+.3*R}
    for tf in WEIGHTS:
        if periods[tf]["atr20"] is None:scores[tf]["C"]=None;scores[tf]["S"]=None
    registry_batch=None
    if registry is not None:
        if not registry_scope or known_at is None or _utc(known_at)<cutoff:raise ValueError("actual registry known_at required")
        # Registry does not promote candidates. Remove clusters that contain
        # only Fibonacci, and retain actual observation chronology.
        selected=[g for g in registry_clusters if any("fibonacci" not in z.evidence_types for z in g)]
        if selected:
            clustering={"status":"CANDIDATE_GEOMETRY_ONLY","clusters":tuple(selected),"rejected":()}
            versions=record_cluster_versions(clustering,cutoff)
            by_members={(v.timeframe,v.constituent_ids):key for key,v in versions.items()}
            mapped={z.zone_id:by_members[(tf,members[tf][z.zone_id])] for tf,zs in zones.items() for z in zs}
            links={mapped[z.zone_id]:mapped[z.parent_zone_id] for zs in zones.values() for z in zs if z.parent_zone_id}
            from .registry import candidate_prefix_commitment
            binding=candidate_prefix_commitment(used,cutoff,known_at,execution_tf,
                snapshot_id=registry_snapshot_id,event_frame=event_frame)
            registry_batch=registry.append(registry_scope,clustering,known_at,parent_links=links,prefix_commitment=binding)
    reviewed_result=None
    if reviewed_inputs is not None:
        # Independent review must explicitly bind this exact detector output
        # and all four historical prefixes, not merely assert data readiness.
        if reviewed_inputs.get("method_review_digest")!=_hash(reviews):
            raise ValueError("review does not bind exact automatic candidate/method results")
        rp=reviewed_inputs["periods"];re=reviewed_inputs["evidence"]
        if set(rp)!=set(WEIGHTS) or any(not rp[t].frame.equals(used[t]) for t in WEIGHTS):
            raise ValueError("reviewed OHLC prefix mismatch")
        reviewed_result=calculate_reviewed_structure(rp,re,cutoff,execution_tf=execution_tf)
    view={"status":"CANDIDATE_ONLY","as_of":cutoff,"zones":zones,"periods":periods,
          "scores":scores,"attention":attention["score"],"formal_eligible":False,
          "obstacles_verified":False,"method_complete":False,
          "parent_ids":tuple(sorted(z.zone_id for z in zones[execution_tf] if z.associated_mn_w1)),
          "prefix_digest":_hash({tf:[(str(i),float(r.open),float(r.high),float(r.low),float(r.close)) for i,r in f.iterrows()] for tf,f in used.items()})}
    if event_frame is not None:
        proven={tf:tuple(z for z in zs if z.reactions and
            len(identity["full_event_ids" if full_mode else "event_ids"].get(z.zone_id,()))==
                (z.test_count if full_mode else len(z.reactions))) for tf,zs in zones.items()}
        proven_attention=attention_score(periods,proven,used)
        view.update(reaction_proven_zones=proven,
            reaction_proven_attention=proven_attention["score"],
            reaction_proven_scores=proven_attention["period_scores"],
            reaction_proven_parent_ids=tuple(sorted(z.zone_id for z in proven[execution_tf] if z.associated_mn_w1)))
    snapshot_payload={"prefix":view["prefix_digest"],"methods":_hash(reviews),"identity":identity,"zones":{tf:[asdict(z) for z in zs] for tf,zs in zones.items()}}
    if full_mode:
        view["reaction_ledger_version"]=VERSION
        snapshot_payload["reaction_ledger_version"]=VERSION
    view["snapshot_digest"]=_hash(snapshot_payload)
    return {"raw_method_evidence":raw if include_raw_evidence else None,"reaction_identity":identity,"strategy_candidate_view":view,"status":"AUTOMATIC_CANDIDATE_CALCULATION_ONLY","formal_eligible":False,"screen_eligible":False,
            "method_reviews":reviews,"periods":periods,"zones":zones,"scores":scores,"attention":attention["score"],
            "calculation_complete":attention["score"] is not None,"method_review_digest":_hash(reviews),"reviewed_calculation":reviewed_result,"registry_batch_id":registry_batch["batch_id"] if registry_batch else None,
            "registry_snapshot_id":registry_snapshot_id if registry_batch else None,
            "rule_ids":RULES,"reasons":tuple(reasons)+("INDEPENDENT_METHOD_AND_OBSTACLE_REVIEW_REQUIRED","CROSS_PERIOD_REACTION_IDS_UNVERIFIED","FORMAL_GATES_UNCHANGED")}
