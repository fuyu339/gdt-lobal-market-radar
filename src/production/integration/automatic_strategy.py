"""Causal candidate bridge from independently reviewed snapshots and raw two-sided quotes.

This is not an exhaustive inventory attestation or a source entitlement. Every
candidate uses the exact prior/signal snapshot, never a current retrospective
zone. Synthetic input requires an explicit isolated lane.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
from math import isfinite, isclose
from numbers import Real
import json
import pandas as pd
from src.patterns import pinbar, engulfing
from src.production.costs import CostBasis,review_cost_basis
from src.production.pa import PAContext,QuoteEvidence as PAQuote,EntryEvidence,PALiveQuotePath,pa_live_quote_path_digest
from src.production.g import replay_g,QuoteEvidence as GQuote,CommonEvidence
from src.production.structure.formal_replay import (FormalSnapshot,build_historical_pa_evidence,
    build_g_zone_archive,build_g_obstacle_archive)
from src.production.integration.pa_adapter import evaluate_pa_adapter,historical_prefix_digests
from src.production.integration.g_adapter import (ApprovedGFrame,GQuoteArchive,GAdapterInput,
    run_g_adapter,decision_plan_from_g_event)

@dataclass(frozen=True)
class QuoteArchiveInput:
    quotes: pd.DataFrame
    instrument_id:str
    timeframe:str
    source:str
    evidence_kind:str
    complete_from:object
    known_through:object
    verified_at:object
    complete_verified:bool|None
    freshness_verified:bool|None
    source_reference:str|None=None
    source_authorization_verified:bool|None=None
    prefix_sha256:str|None=None

@dataclass(frozen=True)
class TimedCostInput:
    basis:CostBasis
    effective_from:object
    valid_through:object
    verified_at:object
    source_reference:str|None=None
    source_verified:bool|None=None

def _utc(x):
    t=pd.Timestamp(x)
    if pd.isna(t) or t.tz is None:raise ValueError("TIMEZONE_REQUIRED")
    return t.tz_convert("UTC")

def _hash(x):
    return sha256(json.dumps(x,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()

def _quote_prefix(archive,asset,tf,cutoff,synthetic):
    if not isinstance(archive,QuoteArchiveInput) or (archive.instrument_id,archive.timeframe)!=(asset["instrument_id"],tf):
        raise ValueError("QUOTE_ARCHIVE_SCOPE_MISMATCH")
    if archive.evidence_kind!=("SYNTHETIC" if synthetic else "ACTUAL") or not archive.source:
        raise ValueError("QUOTE_ARCHIVE_LANE_OR_SOURCE_MISMATCH")
    if archive.complete_verified is not True or archive.freshness_verified is not True:
        raise ValueError("QUOTE_COVERAGE_OR_FRESHNESS_UNVERIFIED")
    # This archive ABI claims complete coverage through the decision cutoff.
    # A real older last quote is allowed, but completeness cannot be verified
    # before the interval has elapsed or retrospectively after the cutoff.
    known_through=_utc(archive.known_through)
    if known_through!=cutoff or _utc(archive.verified_at)!=known_through:
        raise ValueError("QUOTE_CUTOFF_NOT_EXACT_OR_RETROSPECTIVE")
    if not isinstance(archive.quotes,pd.DataFrame):raise ValueError("QUOTE_ARCHIVE_FRAME_INVALID")
    q=archive.quotes.copy()
    if q.columns.has_duplicates or not isinstance(q.index,pd.DatetimeIndex) or q.index.tz is None or not q.index.is_unique or not q.index.is_monotonic_increasing or not {"bid","ask"}<=set(q):
        raise ValueError("QUOTE_CHRONOLOGY_INVALID")
    q.index=q.index.tz_convert("UTC")
    q=q.loc[q.index<=cutoff,["bid","ask"]]
    if q.empty or q.index[0]<_utc(archive.complete_from) or _utc(archive.verified_at)<q.index[-1]:raise ValueError("QUOTE_COVERAGE_INVALID")
    for row in q.itertuples():
        # Bool and coercible nonnumeric values are not observed prices.
        if not (all(isinstance(v,Real) and not isinstance(v,bool) and isfinite(v) for v in (row.bid,row.ask))
                and 0<row.bid<=row.ask):
            raise ValueError("QUOTE_TWO_SIDED_PRICE_INVALID")
    if not synthetic:
        digest=_hash([(str(t),float(r.bid),float(r.ask)) for t,r in q.iterrows()])
        if (archive.source_authorization_verified is not True or not archive.source_reference
                or archive.prefix_sha256!=digest):
            raise ValueError("ACTUAL_QUOTE_SOURCE_AUTHORITY_OR_PREFIX_PROOF_MISSING")
    return q

def _cost(c,archive,q,reference_at,cutoff,iid,direction,synthetic):
    if not isinstance(c,TimedCostInput) or not (_utc(c.effective_from)<=reference_at<=q.index[-1]<=_utc(c.valid_through) and _utc(c.verified_at)<=cutoff):
        raise ValueError("COST_TIME_SCOPE_UNVERIFIED")
    if not synthetic and (c.source_verified is not True or not c.source_reference):
        raise ValueError("ACTUAL_COST_SOURCE_RECEIPT_MISSING")
    review=review_cost_basis(c.basis,instrument_id=iid,direction=direction)
    if review.status!=("SYNTHETIC_VERIFIED" if synthetic else "VERIFIED"):
        raise ValueError("COST_BREAKDOWN_OR_LANE_UNVERIFIED:"+",".join(review.reasons))
    # One fixed basis is permitted only when the measured two-sided spread is
    # actually applicable at both reference and current quote. Varying spread
    # requires separate price-appropriate bases, not arithmetic guesswork.
    for at in (reference_at,q.index[-1]):
        spread=float(q.loc[at,"ask"]-q.loc[at,"bid"])
        if not isclose(spread,c.basis.observed_spread,rel_tol=1e-9,abs_tol=1e-10):
            raise ValueError("COST_SPREAD_NOT_BOUND_TO_EXECUTABLE_QUOTE")
    return review.win,review.loss

def _bar_known_at(frame,index,*,explicit_clock,decision_clock=None):
    """Latest evidenced availability; no implicit publication proxy in actual mode."""
    close=_utc(frame.index[index])
    if not explicit_clock:
        return close
    row=frame.iloc[index]
    stamp=close
    for key in ("published_at","revision_published_at","retrieved_at"):
        if key not in row:
            if key=="published_at" or key=="revision_published_at" and row.get("revision") not in (None,0):
                raise ValueError("ACTUAL_BAR_AVAILABILITY_EVIDENCE_MISSING")
            continue
        known=_utc(row[key])
        if known<stamp:
            raise ValueError("ACTUAL_BAR_AVAILABILITY_CHRONOLOGY_INVALID")
        stamp=known
    return max(stamp,_utc(decision_clock.decision_at)) if decision_clock is not None else stamp


def _first_after(q,archive,cutoff):
    if _utc(archive.complete_from)>cutoff:
        raise ValueError("FIRST_QUOTE_COVERAGE_MISSING")
    r=q.loc[q.index>cutoff]
    if r.empty:raise ValueError("FIRST_AVAILABLE_QUOTE_MISSING")
    return r.index[0]

def _pa_live_quote_suffix(q,archive,first_known,last_complete,cutoff):
    """Only the source-authenticated, complete post-completed-bar suffix."""
    start=max(first_known,last_complete)
    if _utc(archive.complete_from)>start:return None
    suffix=q.loc[(q.index>start)&(q.index<=cutoff)]
    if suffix.empty:return None
    rows=tuple((str(t),float(bid),float(ask)) for t,bid,ask in suffix[["bid","ask"]].itertuples(index=True,name=None))
    return PALiveQuotePath(archive.source,start,cutoff,rows,pa_live_quote_path_digest(archive.source,start,cutoff,rows))



def evaluate_automatic_candidates(frames,asset,snapshot_id,cutoff,tf,snapshots,quotes,costs,common,*,
                                  tick_size,synthetic_fixture=False,tick_verified=None):
    """Enumerate observed PA core patterns and relevant G paths from exact snapshots.

    Returns candidate outcomes and plans, not a verified full-market inventory.
    Caller must separately prove all cutoff/method coverage and lifecycle replay.
    """
    result={"status":"PARTIAL","pa_results":[],"g_results":[],"plans":[],"reasons":[],
            "inventory_verified":False,"synthetic_fixture":synthetic_fixture is True,"structure_review_audits":[]}
    try:
        cutoff=_utc(cutoff);b=frames[tf];idx=pd.DatetimeIndex(b.index).tz_convert("UTC")
        q=_quote_prefix(quotes,asset,tf,cutoff,synthetic_fixture)
        if idx[-1]>cutoff or q.index[-1]<idx[-1]:raise ValueError("QUOTE_STALE_VS_COMPLETE_BAR")
        if not isinstance(common,CommonEvidence):raise ValueError("VERIFIED_COMMON_RISK_INPUT_MISSING")
        if asset.get("common_data_pass") is not True or asset.get("checks_passed")!=5:
            raise ValueError("DATA_QUALITY_GATE_UNVERIFIED")
        if not (common.quality==asset.get("quality_grade") and common.necessary_checks==(True,)*5 and
                common.direction_allowed is True and common.protection_reasonable is True and
                common.liquidity_valuation_ok is True and common.path_conflict_free is True):
            raise ValueError("COMMON_RISK_INPUT_UNVERIFIED")
        if not isinstance(tick_size,(float,int)) or not isfinite(tick_size) or tick_size<=0:
            raise ValueError("ACTUAL_TICK_MISSING")
        if synthetic_fixture is not True and tick_verified is not True:
            raise ValueError("ACTUAL_TICK_SOURCE_VERIFICATION_MISSING")
        # Validate quoted exchange/broker price increments rather than using
        # tick_size as an unverified rounding assumption.
        if any(not isclose(float(v)/tick_size,round(float(v)/tick_size),rel_tol=0.,abs_tol=1e-7)
               for v in q[["bid","ask"]].to_numpy().ravel()):
            raise ValueError("QUOTE_OFF_VERIFIED_TICK_GRID")
        if not idx.is_unique or not idx.is_monotonic_increasing:raise ValueError("FRAME_CHRONOLOGY_INVALID")
        reviewed={}
        for at,s in snapshots.items():
            t=_utc(at)
            # Independent geometry audit is an evidence intake step, not a
            # signer of valid zones, obstacle completeness or formal plans.
            from src.production.structure.reviewer import IndependentStructureReview
            if isinstance(s,IndependentStructureReview):
                bound=s.proof_bound() and s.instrument_id==asset["instrument_id"] and _utc(s.as_of)==t
                result["structure_review_audits"].append({
                    "as_of":str(t),"proof_bound":bound,"proof_digest":s.proof_digest if bound else None,
                    "status":"GEOMETRY_ONLY_NOT_FORMAL" if bound else "REVIEW_PROOF_SCOPE_MISMATCH",
                    "method_result_count":len(s.method_results) if bound else 0,
                    "unresolved":list(s.unresolved) if bound else []})
                result["reasons"].append("INDEPENDENT_ALL_METHOD_FORMAL_REVIEW_REQUIRED:"+str(t))
                continue
            # Verified all-method review is a future signer contract. Exact
            # approved prefixes, complete role/fusion/lifecycle and reviewed
            # obstacle exclusions must be supplied by that signer; an unsigned
            # geometry review or a truthy status cannot mint FormalSnapshot.
            if (not isinstance(s,FormalSnapshot) or not s.proof_bound() or s.as_of is None or _utc(s.as_of)!=t
                or s.snapshot_id!=snapshot_id or s.instrument_id!=asset["instrument_id"] or s.execution_timeframe!=tf
                or not s.structure_verified or not s.obstacle_set_verified or
                dict(s.prefix_digests)!=historical_prefix_digests(frames,t)):
                result["reasons"].append("STRUCTURE_REVIEW_OR_PREFIX_MISSING:"+str(t));continue
            reviewed[t]=s
    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as e:
        result["reasons"].append(str(e));return result
    side_by={"long":"ask","short":"bid"}
    def use_cost(d,at):
        return _cost(costs.get(d),quotes,q,at,cutoff,asset["instrument_id"],d,synthetic_fixture)
    if not reviewed:
        result["reasons"].append("NO_PROOF_BOUND_REVIEWED_HISTORICAL_SNAPSHOT")
        return result
    # PA patterns detected from raw OHLC, current age <=6 complete candles.
    for i in range(max(1,len(b)-7),len(b)):
        for d in ("long","short"):
            patterns=[]
            if pinbar(b.iloc[i],d):patterns.append(("PINBAR",i))
            if engulfing(b.iloc[i-1],b.iloc[i],d):patterns.append(("ENGULFING",i-1))
            for pattern,start in patterns:
                if start<1 or idx[start-1] not in reviewed or idx[i] not in reviewed:
                    result["reasons"].append(f"PA_PRIOR_SIGNAL_REVIEW_MISSING:{i}:{pattern}:{d}");continue
                prior,sig=reviewed[idx[start-1]],reviewed[idx[i]]
                role="support" if d=="long" else "resistance"
                zones=[z for z in prior.zones if z.kind==role and z.active and z.associated_mn_w1]
                for z in zones:
                    try:
                        h=build_historical_pa_evidence(prior,sig,z.zone_id,pattern)
                        at=_first_after(q,quotes,idx[i]);w,l=use_cost(d,at); side=side_by[d]
                        refs={"E1":EntryEvidence(float(q.loc[at,side]),at,quotes.source,True,True)}
                        ctx=PAContext(asset["symbol"],tf,tick=tick_size,tick_verified=True,
                            quote=PAQuote(float(q.ask.iloc[-1]),float(q.bid.iloc[-1]),q.index[-1],quotes.source,True),
                            quote_current=True,cost_win=w,cost_loss=l,costs_verified=True,cost_source=costs[d].basis.source,
                            cost_basis=costs[d].basis,path_references=refs,data_quality=common.quality,
                            data_checks=common.necessary_checks,market_directions=h.signal_market_directions,
                            higher_retracement=h.higher_retracement,higher_structure_verified=h.higher_structure_verified,
                            zone_set_verified=h.zone_set_verified,obstacles_verified=h.obstacle_set_verified,
                            direction_allowed=common.direction_allowed,liquidity_valuation_clear=common.liquidity_valuation_ok,
                            path_conflict_clear=common.path_conflict_free,confirmation_boundary_clear=common.path_conflict_free,analysis_cutoff=cutoff)
                        r=evaluate_pa_adapter(frames,asset,snapshot_id,i,d,ctx,h,as_of=cutoff,pattern_name=pattern,
                            synthetic_fixture=synthetic_fixture,quote_archive=quotes,timed_cost=costs[d])
                        paths=(r.get("result") or {}).get("paths",[]);after=q.loc[q.index>idx[i],side]
                        for p in paths:
                            if p.get("entry_type") not in {"breakout","limit"} or p.get("intended_entry") is None:continue
                            price=p["intended_entry"];mode=p["entry_type"]
                            hit=after[(after>=price) if (d=="long")==(mode=="breakout") else (after<=price)]
                            if hit.empty:continue
                            when=hit.index[0]
                            use_cost(d,when)
                            refs[p["path_id"]]=EntryEvidence(float(hit.iloc[0]),when,quotes.source,True,True)
                        if len(refs)>1:
                            r=evaluate_pa_adapter(frames,asset,snapshot_id,i,d,replace(ctx,path_references=refs),h,
                                as_of=cutoff,pattern_name=pattern,synthetic_fixture=synthetic_fixture,quote_archive=quotes,timed_cost=costs[d])
                        result["pa_results"].append(r);result["plans"].extend(r.get("plans",[]))
                    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as e:
                        result["reasons"].append(f"PA_CANDIDATE_BLOCKED:{i}:{z.zone_id}:{e}")
    # Each supplied reviewed freeze cut is considered; reject anything without
    # a signal-time reviewed obstacle set. First pass finds trigger only,
    # second confirms under frozen obstacle boundaries, third is formal adapter.
    seen_frozen_versions={}
    for freeze,snap in sorted(reviewed.items()):
        j=int(idx.get_indexer([freeze])[0])
        if j<0 or j>=len(b)-1:continue
        for z in snap.zones:
            if not z.active or not z.associated_mn_w1:continue
            version=(z.zone_id,z.zone_version)
            geometry=(z.kind,float(z.zone_lower),float(z.zone_upper),z.parent_zone_id,z.parent_stars)
            if version in seen_frozen_versions:
                if seen_frozen_versions[version]!=geometry:
                    result["reasons"].append("G_FROZEN_VERSION_GEOMETRY_CHANGED:"+z.zone_id)
                # A daily replay must not start a fresh twelve-bar touch
                # deadline for the same frozen version. This partial inventory
                # still needs historical event receipts to prove older state.
                continue
            seen_frozen_versions[version]=geometry
            if j<max(0,len(b)-31):
                result["reasons"].append("G_OLDER_FROZEN_VERSION_NEEDS_PERSISTED_EVENT_HISTORY:"+z.zone_id)
                continue
            try:
                za=build_g_zone_archive(snap,b,z.zone_id)
                paths=("G1","G4") if z.kind=="support" else ("G2","G3")
                pre=replay_g(b,za.zone,(),instrument=asset["symbol"],timeframe=tf,tick_size=tick_size,
                    history_complete=True)
                for path in paths:
                    ev=pre[path];i=ev.signal_idx
                    if i is None:continue
                    sig=reviewed.get(idx[i])
                    if sig is None:
                        result["reasons"].append(f"G_SIGNAL_REVIEW_MISSING:{path}:{i}");continue
                    oa=build_g_obstacle_archive(sig,b)
                    ev=replay_g(b,za.zone,oa.obstacles,instrument=asset["symbol"],timeframe=tf,tick_size=tick_size,
                        obstacles_complete=True,history_complete=True)[path]
                    if ev.confirmation_idx is None:
                        result["g_results"].append({"path":path,"status":ev.status,"adapter_status":"NOT_RUN","eligible":False})
                        continue
                    d=ev.direction;at=_first_after(q,quotes,idx[ev.confirmation_idx]);w,l=use_cost(d,at);side=side_by[d]
                    ref_idx=int(idx.searchsorted(at,side="left"));cur_idx=int(idx.searchsorted(q.index[-1],side="left"))
                    c=costs[d]
                    gq=GQuote(float(q.loc[at,side]),ref_idx,float(q.iloc[-1][side]),cur_idx,w,l,True,True,True,
                        False,quotes.source,c.basis.source,None,cost_basis=c.basis)
                    qa=GQuoteArchive(gq,_hash([quotes.source,str(at),str(q.index[-1]),q.loc[at].to_dict(),q.iloc[-1].to_dict()]),
                        asset["instrument_id"],tf,side,at,q.index[-1],quotes.verified_at,
                        c.verified_at,c.effective_from,c.valid_through,True,True,
                        current_bid=float(q.bid.iloc[-1]),current_ask=float(q.ask.iloc[-1]),
                        reference_bid=float(q.loc[at,"bid"]),reference_ask=float(q.loc[at,"ask"]),
                        quote_archive=quotes,timed_cost=c,confirmation_clock=None)
                    src=asset["periods"][tf]["source_id"]
                    gf=ApprovedGFrame(b,snapshot_id,asset["instrument_id"],asset["symbol"],tf,src,cutoff,
                        True,True,True,True,True)
                    r=run_g_adapter(GAdapterInput(gf,za,oa,qa,common,sig.direction_by_tf,tick_size,path,cutoff,True,
                        synthetic_fixture=synthetic_fixture))
                    result["g_results"].append(r)
                    for event in r.events.values():result["plans"].append(decision_plan_from_g_event(event,evidence=r.evidence))
            except (ValueError,TypeError,KeyError,AttributeError,IndexError) as e:
                result["reasons"].append(f"G_CANDIDATE_BLOCKED:{z.zone_id}:{e}")
    return result


def evaluate_synthetic_candidate_core(frames, tf, views, cutoff, *, instrument, tick_size,
                                      synthetic_fixture=False):
    """Isolated diagnostic from *unreviewed* automatically generated structures.

    Does not construct HistoricalPAEvidence or an approved G request. K1–K3
    geometry, arrival, and actual G technical replay may be observed, but no
    first-obstacle verification, score, eligible plan, OR lane, or live signal
    is emitted. Each view must bind its exact raw OHLC prefix.
    """
    from src.indicators import compute_indicators
    from src.production.pa import _combined,_pattern_metrics,_distance
    from src.production.g import FrozenZone
    from src.production.structure.automatic import _hash as structure_hash, _prefix
    out={"status":"SYNTHETIC_CORE_DIAGNOSTIC_ONLY","formal_eligible":False,
         "plans":[],"pa_components":[],"g_components":[],"reasons":[]}
    if synthetic_fixture is not True:
        out["status"]="NOT_RUN";out["reasons"]=["EXPLICIT_SYNTHETIC_LANE_REQUIRED"];return out
    b=frames[tf];idx=pd.DatetimeIndex(b.index).tz_convert("UTC");cutoff=_utc(cutoff)
    if idx[-1]>cutoff:
        raise ValueError("FRAME_AFTER_DIAGNOSTIC_CUTOFF")
    ind=compute_indicators(b);accepted={}
    for k,v in views.items():
        t=_utc(k)
        v=v.get("strategy_candidate_view",v)
        expected=structure_hash({key:[(str(i),float(r.open),float(r.high),float(r.low),float(r.close))
            for i,r in _prefix(f,t).iterrows()] for key,f in frames.items()})
        if (v.get("status")!="CANDIDATE_ONLY" or _utc(v.get("as_of"))!=t or
                v.get("prefix_digest")!=expected or v.get("formal_eligible") is not False):
            out["reasons"].append("CANDIDATE_VIEW_PREFIX_NOT_BOUND:"+str(t));continue
        accepted[t]=v
    def zones(v):
        grouped=v.get("reaction_proven_zones") or {}
        # Do not promote fallback geometry to reaction-proven.
        return tuple(z for zs in grouped.values() for z in zs if z.active and z.associated_mn_w1)
    for i in range(max(21,len(b)-7),len(b)):
        for d in ("long","short"):
            patterns=[]
            if pinbar(b.iloc[i],d):patterns.append(("PINBAR",i))
            if engulfing(b.iloc[i-1],b.iloc[i],d):patterns.append(("ENGULFING",i-1))
            for p,start in patterns:
                prior=accepted.get(idx[start-1])
                if not prior:continue
                sig=_combined(b,start,i);F,_,_,_=_pattern_metrics(sig)
                atr=ind.iloc[start].atr20_prev
                if not isfinite(atr) or atr<=0 or F<=0:continue
                prev=b.iloc[start-3:start]
                descending=all(x>y for x,y in zip(prev.close,prev.close.iloc[1:]))
                ascending=all(x<y for x,y in zip(prev.close,prev.close.iloc[1:]))
                B=bool(descending and sig["low"]<=prev.low.min()) if d=="long" else bool(ascending and sig["high"]>=prev.high.max())
                for z in zones(prior):
                    if z.kind!=("support" if d=="long" else "resistance"):continue
                    geom=bool(_distance(sig["low"],sig["high"],z.zone_lower,z.zone_upper)<=.25*atr and
                              _distance(sig["close"],sig["close"],z.zone_lower,z.zone_upper)<=5*atr)
                    if not geom:continue
                    pre=b.iloc[start-20:start];left=b.iloc[start-1]
                    k1=bool(F>=atr and F>=1.5*float((pre.high-pre.low).median()))
                    k2=bool(sig["low"]<=z.zone_lower-.3*atr and sig["close"]>z.zone_upper) if d=="long" else bool(sig["high"]>=z.zone_upper+.3*atr and sig["close"]<z.zone_lower)
                    k3=bool(left.low<=min(sig["open"],sig["close"]) and max(sig["open"],sig["close"])<=left.high and F>left.high-left.low)
                    out["pa_components"].append({"pattern":p,"direction":d,"signal_idx":i,"zone_id":z.zone_id,
                        "prior_as_of":str(idx[start-1]),"local_A_geometry":geom,"B_strict":B,"K1":k1,"K2":k2,"K3":k3,
                        "K4":None,"K5":None,"observed_2plus2_components":bool(geom and B and sum((k1,k2,k3))>=2),
                        "formal_A":None,"PA_Signal":None,"PA_Pass":None,"formal_eligible":False})
    for freeze,v in sorted(accepted.items()):
        j=int(idx.get_indexer([freeze])[0])
        if not max(0,len(b)-31)<=j<len(b)-1:continue
        for z in zones(v):
            frozen=FrozenZone.from_structure(z,b,frozen_idx=j,valid=None)
            paths=("G1","G4") if z.kind=="support" else ("G2","G3")
            events=replay_g(b,frozen,(),instrument=instrument,timeframe=tf,tick_size=tick_size,
                            obstacles_complete=False,history_complete=False)
            for path in paths:
                ev=events[path]
                if ev.signal_idx is None:continue
                sigview=accepted.get(idx[ev.signal_idx])
                if sigview is not None:
                    env={k:v.get("direction","UNKNOWN") for k,v in sigview.get("periods",{}).items()}
                    ev=replay_g(b,frozen,(),instrument=instrument,timeframe=tf,tick_size=tick_size,
                                obstacles_complete=False,history_complete=False,environment=env)[path]
                # Computed component points are useful for diagnostics but
                # absent validated zone/target/RR cannot form a total score.
                out["g_components"].append({"path":path,"direction":ev.direction,"zone_id":z.zone_id,
                    "freeze_idx":j,"signal_idx":ev.signal_idx,"confirm_idx":ev.confirmation_idx,
                    "trigger":ev.gates.get("trigger"),"confirm":ev.gates.get("confirm"),
                    "adx_pass":ev.adx_pass,"technical_status":ev.status,"first_obstacle_verified":False,
                    "score_components_diagnostic":{k:ev.score_breakdown.get(k) for k in ("environment","g_quality","execution")},
                    "formal_zone_points":None,"formal_rr_points":None,"formal_score":None,"score_complete":False,
                    "G_Pass":None,"formal_eligible":False})
    if not accepted:out["reasons"].append("NO_PREFIX_BOUND_CANDIDATE_VIEW")
    return out


def _standalone_reviewed_barriers(review):
    """Ch29 raw standalone classifications; adjuncts require fused proof."""
    receipts={(r["timeframe"],r["method"],r["zone_id"]):r for r in review.candidate_receipts}
    known=[];unknown=list(review.unresolved_obstacle_candidates);adjunct=[]
    for row in (*review.verified_horizontal_obstacles,*review.verified_auxiliary_obstacles,*review.verified_converted_obstacles):
        tf,method,zid,role=row[:4]
        receipt=receipts.get((tf,method,zid))
        if method in ("impulse_origin","fibonacci"):
            adjunct.append(tuple(row[:7]))
            unknown.append(tuple(row[:7])) # potential fused influence, not target
            continue
        if receipt is None:
            unknown.append(tuple(row[:7]));continue
        disposition=receipt["disposition"]
        if method=="horizontal" and disposition=="VERIFIED_HORIZONTAL":
            # Independently proved local stars from the complete, uncapped
            # reaction identity ledger, never candidate display stars.
            ids=receipt["reaction_event_ids"];ledger=receipt["reaction_ledger"]
            minimum=1 if tf in ("MN","W1") else 2
            valid=(receipt["role_status"]=="VALID" and receipt["current_role"]==receipt["original_role"]==role
                and role in ("support","resistance") and bool(receipt["role_audit_digest"])
                and len(ids)==len(ledger) and len(ids)>=minimum and len(set(ids))==len(ids) and all(ids))
        elif disposition=="VERIFIED_CONVERTED":
            valid=(role in ("support","resistance") and receipt["role_status"]=="VALID"
                   and receipt["current_role"]==role and receipt["original_role"]!=role
                   and bool(receipt["role_audit_digest"]))
        else:
            valid=(disposition=="VERIFIED_AUXILIARY" and method in ("density","gap","trendline","channel")
                   and role in ("support","resistance","both") and receipt["current_role"]==role)
        (known if valid else unknown).append(tuple(row[:7]))
    return known,unknown,adjunct


def diagnose_reviewed_rr(frames,event_frame,review,quotes,costs,asset,tf,cutoff,*,
                          direction,signal_at,entry_after,stop,tick_size,synthetic_fixture=False,synthetic_gap_scope=None):
    """Candidate-only RR of the nearest individually audited RAW barrier.

    Never infer a complete universe from individual records. Even a numerical
    RR >=1.5 here has no qualification significance. The real formal adapter
    still requires the independently reviewed complete frozen obstacle set.
    """
    from src.production.structure.reviewer import IndependentStructureReview,review_prefix_digest
    from src.indicators import compute_indicators
    from src.production.g import buffers
    from src.production.costs import rr_metrics
    out={"status":"UNKNOWN","formal_eligible":False,"formal_rr":None,"formal_score":None,
         "first_obstacle_verified":False,"provisional_rr":None,"reasons":[]}
    try:
        if synthetic_fixture is not True:raise ValueError("EXPLICIT_SYNTHETIC_LANE_REQUIRED")
        cut=_utc(cutoff);signal=_utc(signal_at);entry_after=_utc(entry_after);iid=asset["instrument_id"]
        if not isinstance(review,IndependentStructureReview) or not review.proof_bound() or review.instrument_id!=iid or _utc(review.as_of)!=signal:
            raise ValueError("SIGNAL_TIME_INDEPENDENT_REVIEW_MISSING")
        if not signal<=entry_after<=cut or direction not in ("long","short"):raise ValueError("EVENT_TIME_OR_DIRECTION_INVALID")
        expected=review_prefix_digest(frames,signal,instrument_id=iid,event_frame=event_frame,
                                      synthetic_gap_scope=synthetic_gap_scope)
        if expected!=review.prefix_digest:raise ValueError("INDEPENDENT_REVIEW_PREFIX_MISMATCH")
        b=frames[tf];idx=pd.DatetimeIndex(b.index).tz_convert("UTC")
        if signal not in idx or entry_after not in idx or idx[-1]>cut:raise ValueError("EVENT_NOT_ON_EXACT_COMPLETED_BAR")
        q=_quote_prefix(quotes,asset,tf,cut,True)
        if q.index[-1]<idx[-1]:raise ValueError("QUOTE_STALE_VS_COMPLETE_BAR")
        if not isfinite(tick_size) or tick_size<=0 or any(not isclose(float(v)/tick_size,round(float(v)/tick_size),rel_tol=0.,abs_tol=1e-7) for v in q[["bid","ask"]].to_numpy().ravel()):
            raise ValueError("QUOTE_OFF_VERIFIED_TICK_GRID")
        at=_first_after(q,quotes,entry_after);w,l=_cost(costs.get(direction),quotes,q,at,cut,iid,direction,True)
        side="ask" if direction=="long" else "bid";ref=float(q.loc[at,side]);current=float(q.iloc[-1][side])
        i=idx.get_loc(signal);atr=float(compute_indicators(b.iloc[:i+1]).iloc[-1].atr20_prev)
        buf=buffers(asset["symbol"],tf,tick_size,atr)
        if buf is None:raise ValueError("SIGNAL_PRIOR_ATR_UNAVAILABLE")
        # Use the signal close as the frozen target-search origin; a later
        # entry that already crossed this raw barrier cannot skip to farther.
        origin=float(b.iloc[i].close);long=direction=="long";needed="resistance" if long else "support"
        def locate(rows):
            found=[]
            for row in rows:
                if len(row)<7 or row[3] not in (needed,"both","unknown"):continue
                lo,hi=float(row[4]),float(row[5])
                if not 0<lo<=hi or _utc(row[6])>signal:continue
                if (long and hi<origin) or (not long and lo>origin):continue
                dist=max(0.,lo-origin if long else origin-hi)
                if dist<=4*atr:found.append((dist,row))
            return sorted(found,key=lambda x:(x[0],str(x[1][2])))
        known_rows,unknown_rows,adjuncts=_standalone_reviewed_barriers(review)
        verified=locate(known_rows);unknown=locate(unknown_rows)
        out.update(review_proof_digest=review.proof_digest,signal_at=str(signal),reference_at=str(at),
            current_at=str(q.index[-1]),reference_quote=ref,current_quote=current,cost_win=w,cost_loss=l,
            unresolved_candidate_count=len(unknown),raw_geometry_complete=review.raw_geometry_complete,
            excluded_nonstandalone_adjuncts=adjuncts,quote_basis="SYNTHETIC_TWO_SIDED",target_search_origin=origin)
        if not verified:raise ValueError("NO_INDIVIDUALLY_AUDITED_RAW_BARRIER_WITHIN_4ATR")
        dist,row=verified[0]
        target=float(row[4])-buf[2] if long else float(row[5])+buf[2]
        out.update(nearest_individually_audited_raw_barrier=tuple(row[:7]),provisional_target=target,
            stop=stop,unresolved_nearer_or_equal=any(d<=dist for d,_ in unknown),
            scoped_review=review.obstacle_interval(origin,target))
        if not (stop<ref<target and stop<current<target if long else target<ref<stop and target<current<stop):
            raise ValueError("RAW_BARRIER_PRICE_ORDER_OR_CURRENT_BOUNDARY_FAILED")
        # Do not calculate a more flattering RR when a known unresolved
        # candidate is closer than this individually reviewed raw barrier.
        if out["unresolved_nearer_or_equal"]:raise ValueError("NEARER_UNRESOLVED_RAW_BARRIER")
        out["provisional_rr"]=rr_metrics(direction=direction,plan_entry=ref,reference_price=ref,current_price=current,
                stop=stop,target=target,cost_basis=costs[direction].basis)
        out["status"]="INDIVIDUAL_RAW_BARRIER_RR_DIAGNOSTIC_ONLY"
        out["reasons"].append("COMPLETE_FROZEN_OBSTACLE_UNIVERSE_UNVERIFIED")
    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as ex:
        out["reasons"].append(str(ex))
    return out


def _independent_fused_sr(needed,tf,constituents,proofs):
    """Conservative local star lower bound from full, role-proved raw ledgers.

    Same-side independently verified auxiliary geometry may participate in
    the already independently audited partition, but cannot produce S/R test
    stars. Use the same latest-five constituent limit and five-bar test
    spacing; deduplicate by exact finest event identity.
    """
    if not constituents or len(constituents)!=len(proofs):return None
    for z,r in zip(constituents,proofs):
        if (r is None or r["current_role"]!=needed or z.kind!=needed or
                tuple(map(float,r["geometry"]))!=(float(z.zone_lower),float(z.zone_upper))):
            return None
        m=z.evidence_types[0]
        if m=="horizontal":
            if (r["disposition"]!="VERIFIED_HORIZONTAL" or r["original_role"]!=needed
                    or r["role_status"]!="VALID" or not r["role_audit_digest"]):return None
            ids=r["reaction_event_ids"];ledger=r["reaction_ledger"]
            if (len(ids)!=len(ledger) or len(ids)!=z.test_count or len(set(ids))!=len(ids)
                    or not ids or not all(ids)):return None
        elif (m not in ("impulse_origin","density","gap","trendline","channel") or
              r["disposition"]!="VERIFIED_AUXILIARY" or not r.get("basis")):
            return None
    chosen=sorted(zip(constituents,proofs),key=lambda p:(_utc(p[0].confirmed_at),p[0].zone_id),reverse=True)[:5]
    byid={}
    for z,r in chosen:
        if z.evidence_types[0]!="horizontal":continue
        for eid,ledger in zip(r["reaction_event_ids"],r["reaction_ledger"]):
            anchor=int(ledger[0]);reaction=float(ledger[3])
            if not isfinite(reaction) or reaction<.5:return None
            old=byid.get(eid)
            if old is not None and old[0]!=anchor:return None
            if old is None or reaction>old[1]:byid[eid]=(anchor,reaction)
    selected=[]
    for anchor,reaction in sorted(byid.values()):
        if not selected or anchor-selected[-1][0]>=5:selected.append((anchor,reaction))
    n=len(selected)
    local=(4. if n>=3 else 3.5 if n>=1 else 1.) if tf=="MN" else (4. if n>=3 else 3.5 if n>=2 else 3. if n else 1.) if tf=="W1" else (3. if n>=2 else 1.)
    return {"local_stars_lower_bound":local,"distinct_horizontal_tests":n,"selected_horizontal_anchor_indices":tuple(i for i,_ in selected)}


def _nearest_scoped_barrier(known):
    """Same nearest-distance/obstacle-ID tie ordering as canonical G.

    Method labels are evidence provenance, not an extra author rule.
    Duplicate IDs would make canonical G reject the obstacle inventory.
    """
    known=tuple(known)
    if len({str(r[2]) for r in known})!=len(known):
        raise ValueError("DUPLICATE_SCOPED_OBSTACLE_ID")
    return min(known,key=lambda r:(r[0],str(r[2])),default=None)


def _finalize_scope_disposition(out,nearest):
    """Only an otherwise clean independently audited scope can be empty."""
    out["first_barrier"]=nearest
    out["scope_disposition"]="UNRESOLVED_SCOPE"
    out["scoped_synthetic_barrier_verified"]=False
    if out["reasons"]:
        if nearest is None:out["reasons"].append("NO_VERIFIED_SCOPED_BARRIER_WITHIN_4ATR")
    elif nearest is None:
        out["status"]="SYNTHETIC_SCOPED_EMPTY_MATCH"
        out["scope_disposition"]="AUDITED_EMPTY_4ATR"
        out["reasons"].append("AUDITED_EMPTY_SCOPE_NO_TARGET")
    else:
        out["status"]="SYNTHETIC_SCOPED_BARRIER_MATCH"
        out["scope_disposition"]="AUDITED_NEAREST"
        out["scoped_synthetic_barrier_verified"]=True


def _barrier_dependency_paths(graph,needed,scope_lo,scope_hi):
    """Necessary same-role component/rating/parent paths to scoped price interval.

    Component geometry comes from the independently reconstructed all-raw
    influence graph. A distance by itself is not a no-influence proof:
    transitive same-role rating and parent links are traversed explicitly.
    """
    from collections import deque
    nodes={k:v for k,v in graph["nodes"].items() if v["role"]==needed}
    edges={k:{} for k in nodes}
    for k,neighbors in graph["adjacency"].items():
        if k not in nodes:continue
        for other in neighbors:
            if other in nodes:
                reason="POSSIBLE_OVERWIDTH_FUSION_INFLUENCE" if nodes[k]["timeframe"]==nodes[other]["timeframe"] else "POSSIBLE_MN_W1_RATING"
                edges[k][other]=reason;edges[other][k]=reason
    higher=[k for k,v in nodes.items() if v["timeframe"] in ("MN","W1")]
    lower=[k for k,v in nodes.items() if v["timeframe"] in ("D1","H4")]
    for h in higher:
        a,b=nodes[h]["bounds"]
        for l in lower:
            c,d=nodes[l]["bounds"]
            if max(a,c)<=min(b,d):
                edges[h][l]=edges[l][h]="POSSIBLE_PARENT_OVERLAP"
    paths={}
    for k,v in sorted(nodes.items(),key=lambda p:str(p[0])):
        a,b=v["bounds"]
        if max(a,scope_lo)<=min(b,scope_hi):
            paths[k]=((k,"POSSIBLE_COMPONENT_INTERSECTS_PRICE_SCOPE"),)
    q=deque(paths)
    while q:
        k=q.popleft()
        for other,reason in sorted(edges[k].items(),key=lambda p:str(p[0])):
            if other not in paths:
                paths[other]=paths[k]+((other,reason),);q.append(other)
    return paths,tuple((k,v,reason) for k,neighbors in edges.items() for v,reason in neighbors.items() if str(k)<str(v))


def _minimum_barrier_ledger(rows,full_rows,graph,*,needed,scope_lo,scope_hi,qualified_raw,qualified_fused,graph_complete):
    """A/B/C/D proof ledger over every raw candidate and actual fused region.

    A independently qualified; B explicit invalid/incompatible at cutoff;
    C exact disconnected/no-influence proof; D unresolved possible influence.
    No unresolved object becomes C solely because of price distance.
    """
    paths,edges=_barrier_dependency_paths(graph,needed,scope_lo,scope_hi) if graph_complete else ({},())
    nodes=graph.get("nodes",{});by_role=graph.get("component_by_member_role",{})
    exclusions=graph.get("exclusions",{});member_proofs=graph.get("member_proofs",{})
    valid={"VERIFIED_HORIZONTAL","VERIFIED_CONVERTED","VERIFIED_AUXILIARY"}
    raw_ledger={};fused_ledger=[]
    def intersects(bounds):return max(float(bounds[0]),scope_lo)<=min(float(bounds[1]),scope_hi)
    def make(state,reason,path=(),**extra):return {"state":state,"reason":reason,"influence_path":path,**extra}
    for key,r in sorted(rows.items()):
        tf,m,zid=key;shortkey=(tf,zid);bounds=tuple(map(float,r["geometry"]));disp=r["disposition"];role=r["current_role"]
        node=by_role.get((shortkey,needed));path=paths.get(node,())
        if key in qualified_raw:
            x=make("A","INDEPENDENT_RAW_OR_ACTUAL_FUSED_MEMBER_QUALIFIED",target=qualified_raw[key])
        elif disp=="EXCLUDED_THIS_CUTOFF" and (not graph_complete or shortkey in exclusions):
            x=make("B","INDEPENDENT_EXPLICIT_CUTOFF_EXCLUSION")
        elif graph_complete and disp in valid and role in ("support","resistance") and role!=needed and node is None:
            x=make("B","INDEPENDENT_FIXED_OPPOSING_ROLE_AT_CUTOFF")
        elif not graph_complete:
            x=make("D","COMPLETE_INDEPENDENT_INFLUENCE_GRAPH_UNAVAILABLE")
        elif m=="fibonacci" and node is not None and all(rows.get((k[0],"fibonacci",k[1])) is not None for k in nodes[node]["members"]) and shortkey not in member_proofs:
            x=make("C","FIBONACCI_ONLY_COMPONENT_NO_POSSIBLE_PRIMARY_MEMBER")
        elif path:
            x=make("D","POSSIBLE_DIRECT_FUSION_RATING_OR_PARENT_PATH",path)
        elif intersects(bounds):
            # Could be an overwidth standalone obstacle; geometry-only
            # exclusion from fusion does not eliminate direct influence.
            x=make("D","POSSIBLE_DIRECT_RAW_BARRIER_IN_SCOPE")
        elif node is not None:
            x=make("C","INDEPENDENT_COMPONENT_DISCONNECTED_FROM_ALL_SCOPE_PATHS",component=node)
        elif shortkey in exclusions and "OVERWIDTH" in str(exclusions[shortkey]):
            # Ch12.8 caps merged width; width alone proves neither standalone
            # invalidity nor absence of influence via alternative geometry.
            x=make("D","OVERWIDTH_RAW_INFLUENCE_NOT_INDEPENDENTLY_CLOSED",exclusion=exclusions[shortkey])
        elif shortkey in exclusions:
            x=make("C","INDEPENDENT_NO_FUSION_INFLUENCE_AND_DIRECT_SCOPE_DISJOINT",exclusion=exclusions[shortkey])
        else:
            x=make("D","RAW_CANDIDATE_INFLUENCE_PATH_MISSING")
        raw_ledger[shortkey]={"key":key,"geometry":bounds,"disposition":disp,**x}
    for zid,r in sorted(full_rows.items()):
        tf=r["timeframe"];bounds=tuple(map(float,r["bounds"]));keys=[(tf,x) for x in r["constituents"]]
        member_states=[raw_ledger.get(k) for k in keys]
        if zid in qualified_fused:
            x=make("A","EXACT_ACTUAL_FULL_FUSED_ROLE_LEDGER_RATING_QUALIFIED",target=qualified_fused[zid])
        elif r["kind"]!=needed and r.get("all_actual_members_verified") is True:
            x=make("B","INDEPENDENT_FIXED_OPPOSING_ACTUAL_FUSED_ROLE")
        elif not graph_complete:
            x=make("D","COMPLETE_INDEPENDENT_INFLUENCE_GRAPH_UNAVAILABLE")
        elif any(v is None for v in member_states):
            x=make("D","ACTUAL_FUSED_MEMBER_PROOF_MISSING")
        elif r.get("local_rating_exact") is True and r.get("parent_rating_exact") is True and r.get("independently_calculated_rating") is not None and r["independently_calculated_rating"]<3 and all(v["state"]=="B" for v in member_states):
            x=make("B","EXACT_RATING_BELOW_THRESHOLD_AND_ALL_MEMBERS_INVALID_FOR_SCOPE")
        elif intersects(bounds) or any(v["state"]=="D" for v in member_states):
            path=next((v["influence_path"] for v in member_states if v["state"]=="D" and v["influence_path"]),())
            x=make("D","ACTUAL_FUSED_SCOPE_OR_MEMBER_INFLUENCE_UNRESOLVED",path)
        elif all(v["state"] in ("B","C") for v in member_states):
            x=make("C","ALL_ACTUAL_MEMBERS_PROVED_SCOPE_DISCONNECTED_OR_INVALID")
        else:
            # A known valid raw member does not prove the fused row; require
            # exact disconnected component(s) before declaring no influence.
            possible=[paths.get(by_role.get((k,needed))) for k in keys]
            if any(possible):x=make("D","ACTUAL_FUSED_MEMBER_COMPONENT_REACHES_SCOPE",next(p for p in possible if p))
            elif all(by_role.get((k,needed)) is not None or k in exclusions for k in keys):
                x=make("C","ALL_ACTUAL_MEMBER_COMPONENTS_SCOPE_DISCONNECTED")
            else:x=make("D","ACTUAL_FUSED_INFLUENCE_PATH_INCOMPLETE")
        fused_ledger.append({"key":(tf,"fused",zid),"geometry":bounds,**x})
    ledger=list(raw_ledger.values())+fused_ledger
    return ledger,edges


def _validate_local_counterfactual_diagnostic(receipt,*,instrument_id,cutoff,target_zone_id,
                                               prefix_sha256,review_sha256,detector_snapshot_digest,
                                               timeframe,role):
    """Validate local diagnostic integrity, NEVER authorize a C disposition.

    A finite local counterfactual cannot decide the transitive parent/rating/
    nearest obstacle/tie/empty scope. Even a local semantic invariant remains
    D until independently recomputed complete global decision projection and
    exact observed frozen-version binding exist.
    """
    from src.production.structure.fusion_audit import _hash as fusion_hash
    out={"status":"COUNTERFACTUAL_DIAGNOSTIC_REJECTED","receipt_integrity":False,
         "disposition":"D","C_qualified":False,"formal_eligible":False,"reasons":[]}
    try:
        if not isinstance(receipt,dict) or receipt.get("proof_sha256")!=fusion_hash({k:v for k,v in receipt.items() if k!="proof_sha256"}):
            raise ValueError("COUNTERFACTUAL_RECEIPT_DIGEST_MISMATCH")
        if (receipt.get("instrument_id")!=instrument_id or _utc(receipt.get("as_of"))!=_utc(cutoff)
            or receipt.get("target_zone_id")!=target_zone_id or receipt.get("timeframe")!=timeframe
            or receipt.get("role")!=role or receipt.get("prefix_sha256")!=prefix_sha256
            or receipt.get("review_sha256")!=review_sha256 or receipt.get("detector_snapshot_digest")!=detector_snapshot_digest):
            raise ValueError("COUNTERFACTUAL_RECEIPT_SCOPE_MISMATCH")
        if (receipt.get("full_scope_transitive_complete") is not False or receipt.get("formal_C_qualified") is not False
            or receipt.get("formal_eligible") is not False or receipt.get("disposition")!="D"):
            raise ValueError("LOCAL_COUNTERFACTUAL_CANNOT_ASSERT_FULL_SCOPE_OR_C")
        if (type(receipt.get("counterfactual_domain_complete")) is not bool
            or type(receipt.get("budget_exhausted")) is not bool or not isinstance(receipt.get("branches"),(tuple,list))
            or type(receipt.get("branch_count")) is not int or receipt["branch_count"]!=len(receipt["branches"])):
            raise ValueError("COUNTERFACTUAL_DOMAIN_OR_BRANCH_COUNT_INVALID")
        if receipt.get("local_semantic_invariant") is True and (receipt["counterfactual_domain_complete"] is not True
                or receipt["budget_exhausted"] is True or not receipt["branches"]):
            raise ValueError("COUNTERFACTUAL_INVARIANCE_WITH_INCOMPLETE_DOMAIN")
        out.update(status="LOCAL_COUNTERFACTUAL_DIAGNOSTIC_ONLY",receipt_integrity=True,
                   local_domain_complete=receipt["counterfactual_domain_complete"],budget_exhausted=receipt["budget_exhausted"],
                   branch_count=receipt["branch_count"],local_semantic_invariant=receipt.get("local_semantic_invariant"),
                   semantic_signature_count=receipt.get("semantic_signature_count"),artifact_signature_count=receipt.get("artifact_signature_count"),
                   proof_sha256=receipt["proof_sha256"])
        out["reasons"].append("FULL_TRANSITIVE_DECISION_AND_FROZEN_ARTIFACT_INVARIANCE_NOT_PROVED")
    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as ex:
        out["reasons"].append(str(ex))
    return out


def validate_scoped_first_barrier(frames,event_frame,review,*,instrument_id,cutoff,execution_tf,
                                  direction,origin,synthetic_gap_scope=None,synthetic_fixture=False,calendar_retain_from=None,counterfactual_diagnostic_zone_id=None):
    """Independently recomputed, synthetic-only scoped first-barrier proof.

    A MATCH certifies this narrow synthetic barrier interval only. It does not
    create a FormalSnapshot, Common Pass, event entitlement, formal strategy
    pass or report plan. Reviewed raw roles, source, exact fusion and the
    complete 28-method inventory are mandatory, including explicit exclusions.
    """
    from collections import Counter
    from dataclasses import asdict
    from src.production.structure.reviewer import IndependentStructureReview,review_automatic_structure,review_prefix_digest,digest,prefix
    from src.production.structure.automatic import calculate_automatic_structure,_automatic_candidates,_fuse_automatic
    from src.production.structure.fusion_audit import audit_candidate_fusion
    from src.production.structure import production_pivots
    from src.production.structure.calculation import METHODS
    from src.indicators import compute_indicators
    out={"status":"BLOCKED","formal_eligible":False,"first_obstacle_verified":False,
         "scoped_synthetic_barrier_verified":False,"scope_disposition":"UNRESOLVED_SCOPE",
         "first_barrier":None,"unknown_near":[],"unknown_distant":[],"reasons":[]}
    try:
        cut=_utc(cutoff)
        if synthetic_fixture is not True or not isinstance(instrument_id,str) or not instrument_id.startswith("SYNTHETIC_"):
            raise ValueError("ISOLATED_SYNTHETIC_SCOPE_REQUIRED")
        if not isinstance(review,IndependentStructureReview) or review.instrument_id!=instrument_id or not review.proof_bound() or _utc(review.as_of)!=cut:
            raise ValueError("INDEPENDENT_REVIEW_SCOPE_OR_DIGEST_MISMATCH")
        if direction not in ("long","short") or not isfinite(origin) or origin<=0:raise ValueError("INVALID_SCOPE_DIRECTION_OR_ORIGIN")
        out["scope_identity"]={"instrument_id":instrument_id,"cutoff":str(cut),"execution_tf":execution_tf,
                               "direction":direction,"origin":float(origin)}
        if review_prefix_digest(frames,cut,instrument_id=instrument_id,event_frame=event_frame,synthetic_gap_scope=synthetic_gap_scope)!=review.prefix_digest:
            raise ValueError("INDEPENDENT_REVIEW_PREFIX_MISMATCH")
        f={t:prefix(frames[t],cut,instrument_id) for t in ("MN","W1","D1","H4")}
        fin=prefix(event_frame,cut,instrument_id)
        scope=synthetic_gap_scope
        source=scope.get("source_id") if isinstance(scope,dict) else None
        if not (isinstance(scope,dict) and scope.get("lane")=="SYNTHETIC_ONLY" and scope.get("instrument_id")==instrument_id
                and isinstance(source,str) and source.startswith("SYNTHETIC_") and scope.get("no_corporate_actions") is True
                and bool(scope.get("reference")) and all("source_id" in b and b.source_id.eq(source).all() for b in [*f.values(),fin])):
            raise ValueError("EXPLICIT_SYNTHETIC_SOURCE_CONTRACT_REQUIRED")
        if f[execution_tf].index[-1]!=cut:raise ValueError("NOT_EXACT_EXECUTION_CUTOFF")
        from src.production.integration.synthetic_calendar_audit import audit_continuous_calendar
        calendar=audit_continuous_calendar(event_frame,frames,cut,instrument_id,source,retain_from=calendar_retain_from)
        out["calendar_receipt"]=calendar
        # Still report independently computed diagnostic geometry on failure,
        # but never produce an audited nearest/empty disposition.
        if calendar["verified"] is not True:out["reasons"].append("INDEPENDENT_SYNTHETIC_CALENDAR_UNVERIFIED")
        det=calculate_automatic_structure(f,cut,execution_tf=execution_tf,event_frame=fin,include_raw_evidence=True)
        actual=review_automatic_structure(f,cut,instrument_id=instrument_id,event_frame=fin,detected=det,synthetic_gap_scope=synthetic_gap_scope)
        if actual.proof_digest!=review.proof_digest or not actual.proof_bound():raise ValueError("INDEPENDENT_REVIEW_RECOMPUTATION_MISMATCH")
        wanted={(t,m) for t in f for m in METHODS}
        groups={(r[0],r[1]):r for r in actual.method_results}
        if len(actual.method_results)!=28 or set(groups)!=wanted:raise ValueError("METHOD_LEDGER_MISSING_DUPLICATE_OR_EXTRA")
        rows={}
        for r in actual.candidate_receipts:
            key=(r["timeframe"],r["method"],r["zone_id"])
            if key in rows or key[:2] not in wanted:raise ValueError("CANDIDATE_RECEIPT_DUPLICATE_OR_EXTRA")
            lo,hi=map(float,r["geometry"])
            if not (isfinite(lo) and isfinite(hi) and 0<lo<=hi and _utc(r["known_at"])==cut and _utc(r["raw_confirmed_at"])<=cut):
                raise ValueError("RAW_CANDIDATE_CHRONOLOGY_OR_GEOMETRY_INVALID")
            rows[key]=r
        raw=det["raw_method_evidence"];rawkeys=set()
        for t,m in wanted:
            for z in raw[t][m]:
                k=(t,m,z.zone_id)
                if k in rawkeys or k not in rows or rows[k]["raw_digest"]!=digest(asdict(z)):
                    raise ValueError("RAW_CANDIDATE_RECEIPT_HASH_OR_COUNT_MISMATCH")
                rawkeys.add(k)
            gr=groups[(t,m)]
            if gr[3]!=gr[4] or gr[4]!=len(raw[t][m]) or gr[-1] is not True:out["reasons"].append("RAW_METHOD_GEOMETRY_INCOMPLETE:"+t+":"+m)
        if rawkeys!=set(rows):raise ValueError("RAW_CANDIDATE_RECEIPT_EXTRA")
        if not actual.raw_geometry_complete:out["reasons"].append("RAW_GEOMETRY_UNIVERSE_INCOMPLETE")
        out["method_count"]=28;out["candidate_receipt_count"]=len(rows);out["review_proof_digest"]=review.proof_digest
        # Recalculate exact detector inputs, then compare independent fusion,
        # not a caller-provided PASS or an unbound digest.
        usable={};atrs={};pre={}
        for tf,b in f.items():
            ind=compute_indicators(b);atrs[tf]=float(ind.atr20.iloc[-1])
            usable[tf]=_automatic_candidates(b,tf,ind,production_pivots(b,tf),{})[0]
            z,members,_=_fuse_automatic(b,tf,atrs[tf],usable[tf]);pre[tf]=(z,members)
        fusion=audit_candidate_fusion(usable,f,fin,atrs,cut,det,pre)
        out["fusion_receipt"]={k:fusion[k] for k in ("status","expected_sha256","actual_sha256","reasons")}
        if fusion["status"]!="MATCH" or fusion["expected_sha256"]!=fusion["actual_sha256"]:out["reasons"].append("INDEPENDENT_FUSION_MISMATCH")
        influence={}
        if actual.raw_geometry_complete and fusion["status"]=="MATCH":
            from src.production.structure.fusion_audit import audit_adjunct_influence,_hash as fusion_hash
            try:
                receipt=audit_adjunct_influence(f,fin,cut,det,actual,instrument_id=instrument_id,
                    synthetic_gap_scope=synthetic_gap_scope)
                wanted_adjuncts={k for k in rows if k[1] in ("impulse_origin","fibonacci")}
                got={tuple(r["candidate_key"]):r for r in receipt["rows"]}
                if (receipt["proof_sha256"]!=fusion_hash({k:v for k,v in receipt.items() if k!="proof_sha256"})
                    or receipt["instrument_id"]!=instrument_id or _utc(receipt["as_of"])!=cut
                    or receipt["prefix_sha256"]!=actual.prefix_digest or receipt["review_sha256"]!=actual.proof_digest
                    or receipt["actual_fusion_expected_sha256"]!=fusion["expected_sha256"]
                    or receipt["actual_fusion_actual_sha256"]!=fusion["actual_sha256"]
                    or receipt["raw_candidate_count"]!=len(rows) or set(got)!=wanted_adjuncts
                    or len(got)!=len(receipt["rows"]) or any(r["raw_digest"]!=rows[k]["raw_digest"] for k,r in got.items())):
                    raise ValueError("ADJUNCT_INFLUENCE_RECEIPT_SCOPE_MISMATCH")
                influence=got;out["adjunct_influence_receipt"]=receipt
                out["adjunct_influence_diagnostic_status"]="SUPERSEDED_BY_COMPLETE_ALL_METHOD_GRAPH_IF_VERIFIED"
            except (ValueError,TypeError,KeyError,AttributeError,IndexError) as ex:
                # Legacy adjunct-only receipt is retained as diagnostic;
                # complete all-method geometry, exact actual full fusion
                # and all-raw impact graph below are the stricter authority.
                # If that proof fails, the primary gate still blocks.
                out["adjunct_influence_diagnostic_status"]="LEGACY_DIAGNOSTIC_UNVERIFIED"
                out["adjunct_influence_diagnostic_error"]=str(ex)
        # Rebuild independent proof over actual complete fused membership,
        # not a conveniently matching horizontal subset.
        full_rows={};graph={};graph_complete=False
        if actual.raw_geometry_complete and fusion["status"]=="MATCH":
            try:
                from src.production.structure.full_fusion_audit import audit_full_fused_candidate_roles,build_full_influence_graph
                from src.production.structure.fusion_audit import _hash as fusion_hash
                full=audit_full_fused_candidate_roles(f,fin,cut,det,instrument_id=instrument_id,synthetic_gap_scope=synthetic_gap_scope)
                full_rows=full["rows"]
                actual_zone_ids={z.zone_id for zs in det["zones"].values() for z in zs}
                if (full["proof_sha256"]!=fusion_hash({k:v for k,v in full.items() if k!="proof_sha256"})
                    or full["instrument_id"]!=instrument_id or _utc(full["as_of"])!=cut
                    or full["prefix_sha256"]!=actual.prefix_digest or full["review_sha256"]!=actual.proof_digest
                    or full["detector_snapshot_digest"]!=det["strategy_candidate_view"]["snapshot_digest"]
                    or full["actual_fusion_sha256"]!=fusion["actual_sha256"] or set(full_rows)!=actual_zone_ids):
                    raise ValueError("FULL_FUSED_ROLE_RECEIPT_SCOPE_OR_DIGEST_MISMATCH")
                raw_receipts={(tf,zid):r for (tf,m,zid),r in rows.items()}
                if len(raw_receipts)!=len(rows):raise ValueError("RAW_ROLE_IDENTITY_COLLISION")
                graph=build_full_influence_graph(raw_receipts,full_rows,atrs)
                graph_complete=True;out["full_fused_role_receipt"]=full
            except (ValueError,TypeError,KeyError,AttributeError,IndexError,ImportError) as ex:
                out["reasons"].append("INDEPENDENT_FULL_FUSION_INFLUENCE_UNVERIFIED:"+str(ex))
        atr=float(compute_indicators(f[execution_tf]).atr20_prev.iloc[-1])
        if not isfinite(atr) or atr<=0:raise ValueError("SIGNAL_PRIOR_ATR_UNAVAILABLE")
        long=direction=="long";needed="resistance" if long else "support";known=[]
        def distance(lo,hi):
            if (long and hi<origin) or (not long and lo>origin):return None
            return max(0.,lo-origin if long else origin-hi)
        qualified_raw={};qualified_fused={};by_short={(tf,zid):(tf,m,zid) for tf,m,zid in rows}
        if graph_complete:
            for zid,r in full_rows.items():
                # A locally >=3 verified actual fused barrier remains
                # qualified regardless of a possible higher rating; any
                # other raw influence is independently checked below.
                rating=r.get("independently_calculated_rating") if r.get("parent_rating_exact") is True else r.get("local_stars")
                if (r["kind"]==needed and r.get("all_actual_members_verified") is True
                    and r.get("local_ledger_verified") is True and r.get("local_rating_exact") is True
                    and rating is not None and rating>=3):
                    lo,hi=map(float,r["bounds"]);dist=distance(lo,hi)
                    qualified_fused[zid]={"bounds":(lo,hi),"verified_rating":rating}
                    for mid in r["constituents"]:
                        key=by_short.get((r["timeframe"],mid))
                        if key is not None:qualified_raw[key]={"represented_in_actual_fused":zid}
                    if dist is not None and dist<=4*atr:known.append((dist,"fused_sr",zid,lo,hi))
        raw_known,_,_=_standalone_reviewed_barriers(actual)
        for row in raw_known:
            tf,m,zid,role=row[:4];key=(tf,m,zid)
            if role not in (needed,"both") or key not in rows:continue
            # Horizontal S/R must retain independently verified full actual
            # fusion geometry. Confirmed conversions are standalone Ch29.
            if m=="horizontal" and rows[key]["disposition"]!="VERIFIED_CONVERTED":continue
            lo,hi=map(float,row[4:6]);dist=distance(lo,hi)
            qualified_raw[key]={"standalone_method":m,"bounds":(lo,hi)}
            if dist is not None and dist<=4*atr:known.append((dist,m,zid,lo,hi))
        nearest=_nearest_scoped_barrier(known)
        boundary=(nearest[3] if long else nearest[4]) if nearest else (origin+4*atr if long else origin-4*atr)
        lo,hi=sorted((origin,boundary))
        if not graph_complete and not any("INDEPENDENT_FULL_FUSION_INFLUENCE_UNVERIFIED" in x for x in out["reasons"]):
            out["reasons"].append("INDEPENDENT_FULL_FUSION_INFLUENCE_UNVERIFIED")
        ledger,edges=_minimum_barrier_ledger(rows,full_rows,graph,needed=needed,scope_lo=lo,scope_hi=hi,
            qualified_raw=qualified_raw,qualified_fused=qualified_fused,graph_complete=graph_complete)
        out["candidate_dispositions"]=ledger
        out["disposition_counts"]={k:sum(r["state"]==k for r in ledger) for k in ("A","B","C","D")}
        out["scope_dependency_edges"]=edges
        out["unknown_near"]=[(*r["key"],*r["geometry"]) for r in ledger if r["state"]=="D"]
        out["unknown_distant"]=[(*r["key"],*r["geometry"]) for r in ledger if r["state"]=="C"]
        out["cross_period_adjunct_unresolved"]=[(*r["key"],*r["geometry"]) for r in ledger if r["state"]=="D"
            and any(reason in ("POSSIBLE_MN_W1_RATING","POSSIBLE_PARENT_OVERLAP") for _,reason in r["influence_path"])]
        out["adjunct_explicit_exclusions"]=[r for r in ledger if r["key"][1] in ("impulse_origin","fibonacci") and r["state"] in ("B","C")]
        out["adjunct_influence_paths"]=[r for r in ledger if r["key"][1] in ("impulse_origin","fibonacci") and r["state"]=="D"]
        if out["unknown_near"]:out["reasons"].append("RELEVANT_CANDIDATE_INFLUENCE_UNRESOLVED")
        if counterfactual_diagnostic_zone_id is not None:
            # Opt-in one exact D actual fused row. No redundant per-candidate
            # raw reruns and no caller-supplied proof/signatures accepted.
            zid=counterfactual_diagnostic_zone_id
            drow=next((x for x in ledger if x["key"][1]=="fused" and x["key"][2]==zid and x["state"]=="D"),None)
            diagnostic={"status":"NOT_RUN","disposition":"D","C_qualified":False,"formal_eligible":False,"reasons":[]}
            if not graph_complete or drow is None or zid not in full_rows:
                diagnostic["reasons"].append("EXACT_UNRESOLVED_ACTUAL_FUSED_SCOPE_NOT_AVAILABLE")
            else:
                try:
                    from src.production.structure.counterfactual_audit import audit_local_counterfactual
                    raw_cf=audit_local_counterfactual(f,fin,cut,det,instrument_id=instrument_id,target_zone_id=zid,
                        synthetic_gap_scope=synthetic_gap_scope,max_unknown=3,max_branches=64)
                    diagnostic=_validate_local_counterfactual_diagnostic(raw_cf,instrument_id=instrument_id,cutoff=cut,
                        target_zone_id=zid,prefix_sha256=actual.prefix_digest,review_sha256=actual.proof_digest,
                        detector_snapshot_digest=det["strategy_candidate_view"]["snapshot_digest"],
                        timeframe=full_rows[zid]["timeframe"],role=full_rows[zid]["kind"])
                    if diagnostic["receipt_integrity"]:out["local_counterfactual_receipt"]=raw_cf
                except (ValueError,TypeError,KeyError,AttributeError,IndexError,ImportError) as ex:
                    diagnostic["reasons"].append("LOCAL_COUNTERFACTUAL_NOT_RUN:"+str(ex))
            out["counterfactual_diagnostic"]=diagnostic
        _finalize_scope_disposition(out,nearest)
        out["proof_digest"]=_hash({"scope_identity":out["scope_identity"],
            "review":review.proof_digest,"calendar":calendar,"fusion":out["fusion_receipt"],"barrier":nearest,
            "unknown_near":out["unknown_near"],"unknown_distant":out["unknown_distant"],"status":out["status"],
            "scope_disposition":out["scope_disposition"],"reasons":out["reasons"],"scope_end":boundary,
            "adjunct_influence_sha":out.get("adjunct_influence_receipt",{}).get("proof_sha256"),
            "adjunct_paths":out["adjunct_influence_paths"],"adjunct_exclusions":out["adjunct_explicit_exclusions"],
            "cross_period_adjunct_unresolved":out["cross_period_adjunct_unresolved"],
            "full_fused_role_sha":out.get("full_fused_role_receipt",{}).get("proof_sha256"),
            "candidate_dispositions":out["candidate_dispositions"],"scope_dependency_edges":out["scope_dependency_edges"],
            "counterfactual_diagnostic":out.get("counterfactual_diagnostic")})
    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as ex:
        out["reasons"].append(str(ex))
    return out


def _frozen_parent_receipt_matches(receipt,zone,parent,*,instrument_id,execution_tf,freeze,signal,
                                  prefix_sha256,detector_snapshot_digest,registry_scope,expected_registry_version):
    """Exact receipt binding, not a caller authorization or formal signer."""
    from dataclasses import asdict
    from src.production.structure.fusion_audit import _hash as fusion_hash
    try:
        checks=("all_candidate_match_checks","exact_actual_candidate_match","exact_complete_fusion_zone_match",
                "exact_complete_fusion_parent_match","complete_method_qualifications_verified",
                "complete_fusion_impact_closure_verified","exact_parent_rating_match","exact_full_reaction_ledger_match",
                "exact_frozen_version_match","signal_chronology_verified")
        return bool(isinstance(receipt,dict) and zone is not None and parent is not None
            and receipt.get("proof_sha256")==fusion_hash({k:v for k,v in receipt.items() if k!="proof_sha256"})
            and receipt.get("instrument_id")==instrument_id and receipt.get("execution_tf")==execution_tf
            and _utc(receipt.get("freeze"))==_utc(freeze) and _utc(receipt.get("signal_start"))==_utc(signal)
            and _utc(freeze)<_utc(signal) and receipt.get("prefix_sha256")==prefix_sha256
            and receipt.get("detector_snapshot_digest")==detector_snapshot_digest
            and receipt.get("zone_id")==zone.zone_id and receipt.get("candidate_version")==zone.zone_version
            and tuple(receipt.get("candidate_geometry",()))==(zone.zone_lower,zone.zone_upper)
            and receipt.get("candidate_role")==zone.kind and receipt.get("candidate_stars")==zone.zone_stars
            and receipt.get("candidate_zone_sha256")==fusion_hash(asdict(zone))
            and receipt.get("parent_candidate_id")==zone.parent_zone_id==parent.zone_id
            and parent.kind==zone.kind and parent.zone_stars>=3.5
            and receipt.get("parent_candidate_version")==parent.zone_version
            and tuple(receipt.get("parent_geometry",()))==(parent.zone_lower,parent.zone_upper)
            and receipt.get("parent_stars")==parent.zone_stars==zone.parent_stars
            and receipt.get("parent_zone_sha256")==fusion_hash(asdict(parent))
            and receipt.get("actual_fusion_expected_sha256")==receipt.get("actual_fusion_actual_sha256")
            and bool(receipt.get("actual_fusion_expected_sha256")) and bool(receipt.get("review_sha256"))
            and bool(receipt.get("full_fusion_proof_sha256"))
            and receipt.get("full_fusion_scope",{}).get("scope_zone_id")==zone.zone_id
            and receipt.get("full_fusion_scope",{}).get("complete_method_qualifications_verified") is True
            and receipt.get("full_fusion_scope",{}).get("complete_fusion_impact_closure_verified") is True
            and bool(receipt.get("registry_batch_id")) and bool(registry_scope) and receipt.get("registry_scope")==registry_scope
            and type(expected_registry_version) is int and expected_registry_version>=1
            and receipt.get("expected_registry_version")==expected_registry_version==receipt.get("registry_zone_version")
            and bool(receipt.get("registry_zone_id")) and bool(receipt.get("registry_parent_id"))
            and type(receipt.get("registry_parent_version")) is int and receipt["registry_parent_version"]>=1
            and all(receipt.get(k) is True for k in checks)
            and receipt.get("formal_eligible") is False and receipt.get("obstacle_set_verified") is False)
    except (TypeError,ValueError,KeyError,AttributeError):
        return False


# Process-local synthetic issuance marker. The reproducible proof digest is
# archived; a deserialized/handmade proof cannot authorize an adapter replay.
# This is not market authority, a persisted credential, or a trust boundary
# against arbitrary code running inside the same Python process.
from dataclasses import field as _dc_field
import hmac as _hmac
import secrets as _secrets
_SCOPED_SYNTHETIC_ISSUER=_secrets.token_bytes(32)

@dataclass(frozen=True)
class SyntheticScopedGReceipt:
    manifest_json:str
    proof_sha256:str
    issuer_tag:str=_dc_field(repr=False)


def _synthetic_g_request_digest(request):
    from dataclasses import asdict,is_dataclass
    from src.production.integration.g_adapter import prefix_digest
    data={}
    for name,value in vars(request).items():
        if name=="synthetic_scoped_receipt":continue
        if name=="frame":
            data[name]={k:v for k,v in vars(value).items() if k!="bars"}
            data[name]["execution_prefix_sha256"]=prefix_digest(value.bars,len(value.bars)-1)
        elif name=="approved_structure_frames" and isinstance(value,dict):
            data[name]=historical_prefix_digests(value,request.cutoff)
        else:
            data[name]=asdict(value) if is_dataclass(value) else value
    return _hash(data)


def _issue_synthetic_scoped_g_receipt(request,manifest):
    # Only the raw recomputing bridge below issues this marker. The adapter
    # rejects arbitrary serialized proof flags and verifies exact request hash.
    payload={**manifest,"request_sha256":_synthetic_g_request_digest(request)}
    content=json.dumps(payload,sort_keys=True,separators=(",",":"),default=str,allow_nan=False)
    digest=sha256(content.encode()).hexdigest()
    return SyntheticScopedGReceipt(content,digest,_hmac.new(_SCOPED_SYNTHETIC_ISSUER,digest.encode(),"sha256").hexdigest())


def _validate_synthetic_scoped_g_input(request):
    """Verify exact in-process receipt and adapter envelope; synthetic only."""
    try:
        r=request.synthetic_scoped_receipt
        if not isinstance(r,SyntheticScopedGReceipt) or request.synthetic_fixture is not True:return False
        digest=sha256(r.manifest_json.encode()).hexdigest()
        if digest!=r.proof_sha256 or not _hmac.compare_digest(r.issuer_tag,_hmac.new(_SCOPED_SYNTHETIC_ISSUER,digest.encode(),"sha256").hexdigest()):return False
        m=json.loads(r.manifest_json);f=request.frame;o=request.obstacles;z=request.zone
        q=request.quote;c=request.common
        return bool(m["lane"]=="SYNTHETIC_SCOPED_G_RULE_AUDIT_ONLY" and m["production_entitlement"] is False
            and f.instrument_id.startswith("SYNTHETIC_") and f.source_id.startswith("SYNTHETIC_")
            and m["instrument_id"]==f.instrument_id and m["snapshot_id"]==f.snapshot_id and m["path"]==request.path
            and _utc(m["cutoff"])==_utc(request.cutoff)
            and m["request_sha256"]==_synthetic_g_request_digest(request)
            and m["freeze_parent_proof_sha256"]==z.proof_id and m["scope_proof_sha256"]==o.proof_id
            and m["quote_tariff_binding_sha256"]==q.proof_id
            and o.complete is False and len(o.obstacles)==1 and m["scope_disposition"]=="AUDITED_NEAREST"
            and m["relevant_d_count"]==0 and m["freeze_parent_verified"] is True
            and m["calendar_verified"] is True and m["quote_verified"] is True and m["tariff_verified"] is True
            and request.history_complete is True and c.necessary_checks==(True,)*5
            and m["first_obstacle"]==[o.obstacles[0].obstacle_id,o.obstacles[0].lower,o.obstacles[0].upper]
            and q.quote.cost_basis.evidence_kind=="SYNTHETIC")
    except (ValueError,TypeError,KeyError,AttributeError,IndexError):
        return False


def _prior_scoped_g_candidate(prior, execution_tf, zone_id):
    """Select the actual execution-zone candidate; independent freeze audit
    subsequently proves full local ledger, role/rating and parent relation.

    Chapter 13.1 permits overlap or role-conversion association, not only
    credited local tests. A display-only reaction-proven subset is therefore
    not the candidate universe. This selector confers no eligibility.
    """
    if execution_tf not in ("D1", "H4"):
        return None
    matches = [z for z in prior.get("zones", {}).get(execution_tf, ())
               if z.zone_id == zone_id and z.timeframe == execution_tf]
    if len(matches) != 1:
        return None
    zone = matches[0]
    return zone if zone.active and zone.associated_mn_w1 else None


def evaluate_scoped_synthetic_g(frames,event_frame,quotes,costs,asset,*,freeze,zone_id,path,cutoff,
                                tick_size,synthetic_gap_scope,synthetic_fixture=False,retained_bars=None,half_spread=None,calendar_retain_from=None,
                                observed_detector=None,registry=None,registry_scope=None,expected_registry_version=None):
    """One automatically replayed synthetic G event and scoped barrier RR.

    No caller stop/target/confirmation/score input. Independently recompute
    automatic prior candidate and signal-time scope proof, then use raw
    executable quote chronology and typed synthetic costs. This can prove
    technical geometry and a scoped numerical RR, never formal G_Pass,
    full inventory, rank, or a production plan.
    """
    from src.production.structure.automatic import calculate_automatic_structure
    from src.production.structure.reviewer import review_automatic_structure
    from src.production.g import FrozenZone,buffers
    from src.production.costs import rr_metrics
    from src.indicators import compute_indicators
    out={"status":"BLOCKED","formal_eligible":False,"G_Pass":None,"formal_score":None,
         "formal_rr":None,"scoped_rr":None,"freeze_parent_verified":False,"plans":[],"reasons":[],
         "canonical_synthetic_status":"NOT_RUN","synthetic_rule_eligible":False,"synthetic_canonical_plan":None}
    try:
        if synthetic_fixture is not True:raise ValueError("EXPLICIT_SYNTHETIC_LANE_REQUIRED")
        cut=_utc(cutoff);freeze=_utc(freeze);iid=asset["instrument_id"]
        tf=quotes.timeframe
        b=frames[tf];idx=pd.DatetimeIndex(b.index).tz_convert("UTC")
        if idx[-1]>cut or freeze not in idx:raise ValueError("EXACT_FROZEN_EXECUTION_CUTOFF_MISSING")
        if path not in ("G1","G2","G3","G4"):raise ValueError("G_PATH_INVALID")
        # Raw prior candidate geometry is generated, never passed as a
        # trusted zone object or a caller asserted star/score.
        prior=calculate_automatic_structure(frames,freeze,execution_tf=tf,event_frame=event_frame)
        zone=_prior_scoped_g_candidate(prior,tf,zone_id)
        if zone is None:
            raise ValueError("PRIOR_REACTION_PARENT_CANDIDATE_NOT_FOUND")
        frozen=FrozenZone.from_structure(zone,b,frozen_idx=int(idx.get_loc(freeze)),valid=None)
        ev=replay_g(b,frozen,(),instrument=asset["symbol"],timeframe=tf,tick_size=tick_size,
            obstacles_complete=False,history_complete=False)[path]
        out.update(zone_id=zone_id,path=path,signal_idx=ev.signal_idx,confirm_idx=ev.confirmation_idx,
                   technical_trigger=ev.gates.get("trigger"),technical_confirm=ev.gates.get("confirm"),
                   adx_pass=ev.adx_pass,diagnostic_score_components={k:ev.score_breakdown.get(k) for k in ("environment","g_quality","execution")})
        if ev.signal_idx is None or ev.confirmation_idx is None or ev.gates.get("trigger") is not True or ev.gates.get("confirm") is not True or ev.adx_pass is not True or ev.stop is None:
            raise ValueError("ACTUAL_G_TECHNICAL_REPLAY_NOT_CONFIRMED")
        signal=idx[ev.signal_idx];confirm=idx[ev.confirmation_idx];direction=ev.direction
        # Independently match the exact declared continuous toy tape from
        # finest raw bars. Caller completeness flags alone cannot authorize
        # technical RR, nor infer a generator contract from quote row count.
        from src.production.integration.synthetic_calendar_audit import audit_continuous_quotes
        audit=audit_continuous_quotes(event_frame,quotes.quotes,cut,retained_bars=retained_bars,
                                     tick_size=tick_size,half_spread=half_spread)
        out["quote_tape_audit"]=audit
        if audit["verified"] is not True:raise ValueError("INDEPENDENT_TOY_QUOTE_PATH_UNVERIFIED")
        from src.production.integration.synthetic_calendar_audit import audit_continuous_calendar
        source=synthetic_gap_scope.get("source_id") if isinstance(synthetic_gap_scope,dict) else None
        calendar=audit_continuous_calendar(event_frame,frames,cut,iid,source,retain_from=calendar_retain_from)
        out["calendar_receipt"]=calendar
        if calendar["verified"] is not True:raise ValueError("INDEPENDENT_SYNTHETIC_CALENDAR_UNVERIFIED")
        q=_quote_prefix(quotes,asset,tf,cut,True)
        if q.index[-1]<idx[-1]:raise ValueError("QUOTE_STALE_VS_COMPLETE_BAR")
        if not isfinite(tick_size) or tick_size<=0 or any(not isclose(float(v)/tick_size,round(float(v)/tick_size),rel_tol=0.,abs_tol=1e-7) for v in q[["bid","ask"]].to_numpy().ravel()):
            raise ValueError("QUOTE_OFF_VERIFIED_TICK_GRID")
        at=_first_after(q,quotes,confirm);w,l=_cost(costs.get(direction),quotes,q,at,cut,iid,direction,True)
        from src.production.integration.synthetic_tariff_audit import audit_toy_tariff
        tariff=audit_toy_tariff(costs[direction].basis,quotes.quotes,iid,direction,at,q.index[-1])
        out["tariff_receipt"]=tariff
        if tariff["verified"] is not True or not isclose(w,tariff["win"],abs_tol=1e-12) or not isclose(l,tariff["loss"],abs_tol=1e-12):
            raise ValueError("INDEPENDENT_SYNTHETIC_TARIFF_UNVERIFIED")
        out.update(reference_at=str(at),current_at=str(q.index[-1]),cost_win=w,cost_loss=l)
        # Independent freeze-parent receipt is computed at the actual prior
        # cutoff, never current geometry or a caller's subset ID. A supplied
        # observed detector only points to a real persisted batch; the audit
        # re-derives and compares it. No writes/backdating here.
        from src.production.structure.frozen_audit import audit_frozen_zone_parent
        from src.production.structure.reviewer import review_prefix_digest
        parent=next((x for zs in prior["zones"].values() for x in zs if x.zone_id==zone.parent_zone_id),None)
        freeze_calendar=audit_continuous_calendar(event_frame,frames,freeze,iid,source,retain_from=calendar_retain_from)
        out["freeze_calendar_receipt"]=freeze_calendar
        try:
            frozen_receipt=audit_frozen_zone_parent(frames,event_frame,freeze,zone.zone_id,instrument_id=iid,
                execution_tf=tf,signal_start=signal,detected=observed_detector if observed_detector is not None else prior,
                registry=registry,registry_scope=registry_scope,expected_registry_version=expected_registry_version,
                synthetic_gap_scope=synthetic_gap_scope)
            out["freeze_parent_receipt"]=frozen_receipt
            fprefix=review_prefix_digest(frames,freeze,instrument_id=iid,event_frame=event_frame,synthetic_gap_scope=synthetic_gap_scope)
            out["freeze_parent_verified"]=(freeze_calendar["verified"] is True and _frozen_parent_receipt_matches(
                frozen_receipt,zone,parent,instrument_id=iid,execution_tf=tf,freeze=freeze,signal=signal,
                prefix_sha256=fprefix,detector_snapshot_digest=prior["strategy_candidate_view"]["snapshot_digest"],
                registry_scope=registry_scope,expected_registry_version=expected_registry_version))
        except (ValueError,TypeError,KeyError,AttributeError,IndexError) as ex:
            out["freeze_parent_receipt_error"]=str(ex)
        review=review_automatic_structure(frames,signal,instrument_id=iid,event_frame=event_frame,
                                         synthetic_gap_scope=synthetic_gap_scope)
        scope=validate_scoped_first_barrier(frames,event_frame,review,instrument_id=iid,cutoff=signal,
            execution_tf=tf,direction=direction,origin=float(b.iloc[ev.signal_idx].close),
            synthetic_gap_scope=synthetic_gap_scope,synthetic_fixture=True,calendar_retain_from=calendar_retain_from)
        out["scope_proof"]=scope
        expected_scope={"instrument_id":iid,"cutoff":str(signal),"execution_tf":tf,
                        "direction":direction,"origin":float(b.iloc[ev.signal_idx].close)}
        scope_bound=(scope.get("scope_identity")==expected_scope and bool(scope.get("proof_digest"))
            and scope.get("scope_disposition")=="AUDITED_NEAREST"
            and scope.get("scoped_synthetic_barrier_verified") is True
            and scope.get("formal_eligible") is False and scope.get("first_obstacle_verified") is False)
        out["synthetic_event_binding_sha256"]=_hash({"instrument":iid,"freeze":str(freeze),"signal":str(signal),
            "confirm":str(confirm),"path":path,"zone":zone.zone_id,"freeze_parent":out.get("freeze_parent_receipt",{}).get("proof_sha256"),
            "freeze_calendar":freeze_calendar,"scope":scope.get("proof_digest"),"calendar":calendar,
            "quote_tape":audit.get("sha256"),"tariff":tariff.get("sha256"),
            "freeze_parent_verified":out["freeze_parent_verified"],"scope_bound":scope_bound})
        if not out["freeze_parent_verified"]:out["reasons"].append("EXACT_INDEPENDENT_FROZEN_PARENT_VERSION_NOT_VERIFIED")
        if not scope_bound:out["reasons"].append("SCOPED_FIRST_BARRIER_NOT_VERIFIED")
        if out["reasons"]:return out
        atr=float(compute_indicators(b.iloc[:ev.signal_idx+1]).atr20_prev.iloc[-1])
        buf=buffers(asset["symbol"],tf,tick_size,atr)
        if buf is None:raise ValueError("SIGNAL_PRIOR_ATR_MISSING")
        target=float(scope["first_barrier"][3])-buf[2] if direction=="long" else float(scope["first_barrier"][4])+buf[2]
        stop=float(ev.stop)
        out.update(target=target,stop=stop,signal_at=str(signal),confirmation_at=str(confirm))
        # Conservative completed-bar lifecycle checking. No assumed order
        # inside a candle or re-use of a confirmation quote after boundary loss.
        long=direction=="long"
        for j in range(ev.signal_idx,len(b)):
            row=b.iloc[j]
            target_hit=row.high>=target if long else row.low<=target
            # Signal low/high generates the original protection outside it.
            stop_hit=row.low<=stop if long else row.high>=stop
            if target_hit and stop_hit:raise ValueError("SCOPED_SAME_BAR_ORDER_UNRESOLVED")
            if target_hit:raise ValueError("SCOPED_TARGET_ALREADY_TOUCHED")
            if stop_hit:raise ValueError("SCOPED_STOP_ALREADY_TOUCHED")
        if len(b)-1-ev.confirmation_idx>6:raise ValueError("G_CONFIRMED_OPPORTUNITY_EXPIRED")
        side="ask" if long else "bid";ref=float(q.loc[at,side]);current=float(q.iloc[-1][side])
        if not (stop<ref<target and stop<current<target if long else target<ref<stop and target<current<stop):
            raise ValueError("SCOPED_CURRENT_OR_REFERENCE_PRICE_ORDER_INVALID")
        if ev.confirmation_boundary is None or not (current>ev.confirmation_boundary if long else current<ev.confirmation_boundary):
            raise ValueError("G_CURRENT_CONFIRMATION_BOUNDARY_LOST")
        # Check the complete simulated execution-side tape. Do not claim
        # stop/target untouched when a between-bar executable quote crossed.
        after=q.loc[q.index>=at,"bid" if long else "ask"]
        if (bool(((after<=stop)|(after>=target)).any()) if long else bool(((after>=stop)|(after<=target)).any())):
            raise ValueError("SCOPED_EXECUTABLE_EXIT_QUOTE_BOUNDARY_TOUCHED")
        rr=rr_metrics(direction=direction,plan_entry=ref,reference_price=ref,current_price=current,
             stop=stop,target=target,cost_basis=costs[direction].basis)
        out.update(status="SCOPED_SYNTHETIC_G_RR_DIAGNOSTIC_ONLY",scoped_rr=rr,
                   reference_at=str(at),current_at=str(q.index[-1]),cost_win=w,cost_loss=l,
                   numerical_rr_threshold_met=rr.get("RR_net") is not None and rr["RR_net"]>=1.5,
                   reasons=["PRODUCTION_SOURCE_AND_FULL_INVENTORY_NOT_APPROVED"])
        # Independently qualified scoped synthetic input may now exercise the
        # original formal-rule G adapter. No synthetic plan enters real boards.
        # All booleans below are derived from the already executed raw audits,
        # not caller-supplied CommonEvidence, RR, score or zone flags.
        from src.production.data.quality import CHECKS,MINIMUM,gate
        from src.production.g import Obstacle
        from src.production.integration.g_adapter import GZoneArchive,GObstacleArchive,prefix_digest
        from src.production.decisions import combine_asset,rank_boards
        if asset.get("asset_class")!="TOY_FX" or asset.get("source_id")!=source or not iid.startswith("SYNTHETIC_"):
            out["canonical_synthetic_status"]="BLOCKED";out["reasons"].append("EXACT_TOY_FX_CONTRACT_REQUIRED");return out
        if scope.get("disposition_counts",{}).get("D")!=0:
            out["canonical_synthetic_status"]="BLOCKED";out["reasons"].append("RELEVANT_D_NOT_ZERO");return out
        period_counts={k:len(v.loc[v.index<=cut]) for k,v in frames.items()}
        freeze_counts={k:len(v.loc[v.index<=freeze]) for k,v in frames.items()}
        period_ok=all(period_counts.get(k,0)>=n and freeze_counts.get(k,0)>=n for k,n in MINIMUM.items())
        history=(period_ok and 0<len(b)-1-int(idx.get_loc(freeze))<=30
                 and calendar["verified"] is True and freeze_calendar["verified"] is True)
        identity=all(v.instrument_id.eq(iid).all() and v.source_id.eq(source).all() for v in frames.values())
        checks={"identity":identity,"freshness":q.index[-1]==cut and calendar["verified"] is True,
                "periods":period_ok,"continuity":calendar["verified"] is True,
                "special_fields":audit["verified"] is True and tariff["verified"] is True}
        dq=gate(checks,base_verified=identity and calendar["verified"] is True)
        out["canonical_toy_data_receipt"]={**dq,"period_counts":period_counts,"freeze_period_counts":freeze_counts,
                                           "single_event_history_verified":history,"production_entitlement":False}
        if not dq["common_data_pass"] or not history:
            out["canonical_synthetic_status"]="BLOCKED";out["reasons"].append("EXACT_TOY_DATA_OR_EVENT_HISTORY_UNVERIFIED");return out
        _,method,oid,olo,ohi=scope["first_barrier"]
        if method=="fused_sr":
            orow=scope["full_fused_role_receipt"]["rows"][oid]
            rating=orow["independently_calculated_rating"] if orow.get("parent_rating_exact") is True else orow["local_stars"]
            if rating is None or rating<3:raise ValueError("SCOPED_FUSED_OBSTACLE_RATING_UNVERIFIED")
            kind="horizontal";role="resistance" if long else "support";stars=rating
        else:
            matches=[r for r in review.candidate_receipts if r["zone_id"]==oid and r["method"]==method
                     and tuple(map(float,r["geometry"]))==(float(olo),float(ohi))]
            if len(matches)!=1:raise ValueError("SCOPED_RAW_OBSTACLE_RECEIPT_MISSING_OR_DUPLICATE")
            ob=matches[0];role=ob["current_role"];stars=None
            kind="role_conversion" if ob["disposition"]=="VERIFIED_CONVERTED" else method
            if kind not in ("role_conversion","density","gap","trendline","channel"):raise ValueError("SCOPED_OBSTACLE_NOT_STANDALONE")
        obstacle=Obstacle(oid,float(olo),float(ohi),role,stars,kind,True,int(ev.signal_idx),True)
        # Derive the chapter31 environment from the same actual signal prefix;
        # unknown/transition remains unknown rather than automatic range credit.
        sd=calculate_automatic_structure(frames,signal,execution_tf=tf,event_frame=event_frame)
        if sd["strategy_candidate_view"]["snapshot_digest"]!=scope["full_fused_role_receipt"]["detector_snapshot_digest"]:
            raise ValueError("SIGNAL_ENVIRONMENT_PREFIX_MISMATCH")
        env={k:str(v.get("direction","UNKNOWN")).lower() for k,v in sd["periods"].items()}
        snapshot="SYNTHETIC_SCOPED_"+_hash([iid,str(cut),calendar["raw_sha256"],historical_prefix_digests(frames,cut)])
        fw=replace(FrozenZone.from_structure(zone,b,frozen_idx=int(idx.get_loc(freeze)),valid=True),
                   version=int(out["freeze_parent_receipt"]["registry_zone_version"]))
        gw=GZoneArchive(fw,out["freeze_parent_receipt"]["proof_sha256"],iid,tf,freeze,freeze,
            prefix_digest(b,int(idx.get_loc(freeze))),"causal_replay",True)
        ow=GObstacleArchive((obstacle,),scope["proof_digest"],iid,tf,int(ev.signal_idx),signal,signal,
            prefix_digest(b,int(ev.signal_idx)),"causal_replay",True,False)
        # The false global completeness flag is retained. The adapter validates
        # a separate exact scoped receipt instead of implying a whole universe.
        ri=int(idx.searchsorted(at,side="left"));ci=int(idx.searchsorted(q.index[-1],side="left"))
        quote_binding=_hash([audit["sha256"],tariff["sha256"],str(at),str(q.index[-1]),out["synthetic_event_binding_sha256"]])
        eq=GQuote(ref,ri,current,ci,w,l,True,True,True,False,quotes.source,costs[direction].basis.source,None,cost_basis=costs[direction].basis)
        qa=GQuoteArchive(eq,quote_binding,iid,tf,side,at,q.index[-1],quotes.verified_at,
            costs[direction].verified_at,costs[direction].effective_from,costs[direction].valid_through,True,checks["special_fields"],
            current_bid=float(q.bid.iloc[-1]),current_ask=float(q.ask.iloc[-1]),
            reference_bid=float(q.loc[at,"bid"]),reference_ask=float(q.loc[at,"ask"]))
        approved=ApprovedGFrame(b,snapshot,iid,asset["symbol"],tf,source,cut,dq["common_data_pass"],
            checks["identity"],checks["continuity"],calendar["verified"],checks["freshness"])
        common=CommonEvidence(dq["quality_grade"],tuple(checks[k] for k in CHECKS),
            direction in ("long","short"),bool(stop<ref<target if long else target<ref<stop),
            audit["verified"] is True and tariff["verified"] is True,"PATH_UNKNOWN" not in ev.flags)
        req=GAdapterInput(approved,gw,ow,qa,common,env,tick_size,path,cut,history,synthetic_fixture=True)
        manifest={"lane":"SYNTHETIC_SCOPED_G_RULE_AUDIT_ONLY","production_entitlement":False,
            "instrument_id":iid,"snapshot_id":snapshot,"path":path,"cutoff":str(cut),
            "freeze_parent_proof_sha256":gw.proof_id,"scope_proof_sha256":ow.proof_id,
            "quote_tariff_binding_sha256":qa.proof_id,"scope_disposition":scope["scope_disposition"],
            "relevant_d_count":scope["disposition_counts"]["D"],"freeze_parent_verified":out["freeze_parent_verified"],
            "calendar_verified":calendar["verified"],"quote_verified":audit["verified"],"tariff_verified":tariff["verified"],
            "first_obstacle":[obstacle.obstacle_id,obstacle.lower,obstacle.upper],
            "event_binding_sha256":out["synthetic_event_binding_sha256"]}
        receipt=_issue_synthetic_scoped_g_receipt(req,manifest)
        req=replace(req,synthetic_scoped_receipt=receipt)
        canonical=run_g_adapter(req)
        out["canonical_synthetic_status"]=canonical.status
        out["canonical_synthetic_receipt"]={"manifest":json.loads(receipt.manifest_json),"proof_sha256":receipt.proof_sha256}
        out["canonical_synthetic_adapter_reasons"]=canonical.reject_reasons
        actual_event=canonical.events.get(path)
        if actual_event is None or canonical.eligible is not True:
            out["reasons"].append("INDEPENDENT_SYNTHETIC_FORMAL_RULE_GATE_NOT_PASSED");return out
        # No manually supplied score/RR; require independent scoped arithmetic
        # and actual adapter replay to agree on the same price path and target.
        if any(not isclose(float(a),float(v),rel_tol=1e-9,abs_tol=1e-10) for a,v in
               ((actual_event.stop,stop),(actual_event.target,target),(actual_event.rr_net,rr["RR_net"]))) or actual_event.target_obstacle!=oid:
            raise ValueError("CANONICAL_SCOPED_REPLAY_RR_OR_PRICE_PATH_MISMATCH")
        plan=decision_plan_from_g_event(actual_event,evidence=canonical.evidence)
        plan.update(synthetic_scope_only=True,production_entitlement=False)
        decision_asset={**asset,**dq,"snapshot_id":snapshot,"pool":"global","pa_status":"NOT_RUN","g_status":"RUN",
                        "synthetic_fixture":True,"production_entitlement":False}
        decision=combine_asset(decision_asset,[plan],allow_synthetic=True)
        if decision["eligible"] is not True or combine_asset(decision_asset,[plan])["eligible"] is True:
            raise ValueError("SYNTHETIC_CANONICAL_OR_OR_REAL_EXCLUSION_GATE_MISMATCH")
        out.update(canonical_synthetic_status="SYNTHETIC_FORMAL_RULE_QUALIFIED",
                   synthetic_rule_eligible=True,synthetic_canonical_plan=plan,
                   synthetic_decision=decision,synthetic_rankings=rank_boards([decision]),
                   production_entitlement=False)
        # top-level plans remains empty to prevent synthetic plan leakage.
    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as ex:
        out["reasons"].append(str(ex))
    return out
