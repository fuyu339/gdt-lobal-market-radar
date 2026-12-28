"""Approved §12.3 one-retest auxiliary density role, research only.

Independent prior neutral formation and post-knowledge first departure;
immutable reaction observations and current pivot ledger are separate.
No formal directional role, validity, stars, registry or score is granted.
"""
from pathlib import Path
from hashlib import sha256
from dataclasses import replace
from collections import Counter
import math
from . import Reaction
from .reviewer import prefix,stamp,digest,oracle,_tr_atr,_verify_reaction
from .role_audit import _pivots
from .impulse_position_evidence import _source_material

VERSION="V1.2-SECTION-12.3-DENSITY-AUXILIARY-ROLE-FROZEN-20261224.1"
DEFINITION_SHA256="aee060bf9eed2f8727b3a4dcf609c9e6914276efbe4307bc68f6c21a7c6b4d91"
DEFINITION=Path(__file__).resolve().parents[3]/"docs/research-v1.2/section-12-3-density-auxiliary-role-frozen-2026-12-24.json"
ROLE_STATUS="CONDITIONAL_RESEARCH_DENSITY_AUXILIARY_ROLE_ONLY"

def _availability(f,fin,lane):
    times=[]
    for x in (f,fin):
        if {"published_at","revision","retrieved_at"}<=set(x.columns):
            for _,r in x.iterrows():
                times.extend(stamp(r[k]) for k in ("published_at","retrieved_at"))
                if "revision_published_at" in x:times.append(stamp(r.revision_published_at))
        elif lane=="SYNTHETIC_ONLY" and "published_at" in x:
            times.extend(stamp(t) for t in x.published_at)
        else:return None
    return max(times) if times else None

def _formation(f,z,k,a):
    # Independently reconstruct the exact prior neutral raw grid. Existing
    # formation bin arithmetic/tolerance only; strict later prices use the
    # actual canonical stored original geometry without epsilon.
    if k<20 or not a[k] or a[k]<=0:return None
    atr=a[k];width=.25*atr
    bins=[math.floor(v/width) for v in map(float,f.close.iloc[k-19:k+1])]
    matches=[]
    for b in sorted(set(bins)):
        which=tuple(k-19+j for j,v in enumerate(bins) if b<=v<=b+3)
        occupied=sorted(set(bins[j-(k-19)] for j in which))
        if len(which)<6 or occupied!=list(range(occupied[0],occupied[-1]+1)):continue
        lo,hi=occupied[0]*width,(occupied[-1]+1)*width
        if hi-lo>atr+1e-12:continue
        dates=tuple(f.index[j] for j in which)
        zid=sha256((z.timeframe+"|unknown|density|"+repr(tuple(map(str,dates)))).encode()).hexdigest()[:20]
        if (zid==z.zone_id and dates==tuple(z.anchor_dates) and
            math.isclose(lo,z.zone_lower,rel_tol=1e-12,abs_tol=1e-12) and
            math.isclose(hi,z.zone_upper,rel_tol=1e-12,abs_tol=1e-12)):
            matches.append((lo,hi,dates))
    if (len(matches)!=1 or z.timeframe not in ("MN","W1","D1","H4") or z.evidence_types!=("density",)
        or z.kind!="unknown" or z.active is not False or z.role_status!="AUXILIARY_CANDIDATE"
        or stamp(z.created_at)!=f.index[k] or stamp(z.confirmed_at)!=f.index[k] or z.created_idx!=k or z.confirmed_idx!=k
        or z.zone_version!=1 or z.zone_stars!=2. or z.test_count!=0 or z.reactions
        or z.reaction_atr is not None or z.last_test_at is not None or z.first_recognized_at is not None
        or z.parent_zone_id is not None or z.parent_stars is not None):return None
    return matches[0]

def audit_density_auxiliary_role(frame,finest,raw,*,expected_bar_ends,frozen_at,market_as_of,decision_at,
                                instrument_id,source_id,lane,expected_finest_bar_ends=None):
    """Exact source/calendar-bound independent research computation.

    Authority of expected calendars/source is external. The supplied raw
    density must independently match original prior grid and cannot be
    replaced by a current rolling density. Unknown remains both formal sides.
    """
    return _audit(frame,finest,raw,expected_bar_ends=expected_bar_ends,frozen_at=frozen_at,
                  market_as_of=market_as_of,decision_at=decision_at,instrument_id=instrument_id,
                  source_id=source_id,lane=lane,expected_finest_bar_ends=expected_finest_bar_ends,replay=True)

def _audit(frame,finest,raw,*,expected_bar_ends,frozen_at,market_as_of,decision_at,
           instrument_id,source_id,lane,expected_finest_bar_ends,replay):
    out={"definition_version":VERSION,"definition_sha256":DEFINITION_SHA256,"lane":lane,
        "instrument_id":instrument_id,"source_id":source_id,"raw_zone_id":getattr(raw,"zone_id",None),
        "status":"UNKNOWN","reason":None,"research_auxiliary_direction":None,"research_auxiliary_role_known_at":None,
        "actual_role_known_at":None,"role_early_prefix_verified":False,"role_earlier_proof_sha256":None,
        "current_role":"UNKNOWN","current_validity":"UNKNOWN","stars":None,"formal_role_eligible":False,
        "formal_eligible":False,"formal_rank_eligible":False,"formal_influence_directions":("support","resistance"),
        "fusion_verified":False,"parent_verified":False,"Attention":None,"formal_role_conversion_verified":False,
        "independent_star_credit":False,"actual_source_authority_verified":False,
        "immutable_retest_observations":(),"current_reaction_ledger":(),"current_reaction_event_ids":()}
    def finish(reason,status="UNKNOWN"):
        out.update(reason=reason,status=status)
        return {**out,"proof_sha256":digest(out)}
    try:
        if sha256(DEFINITION.read_bytes()).hexdigest()!=DEFINITION_SHA256:return finish("FROZEN_DENSITY_DEFINITION_HASH_MISMATCH")
        if lane not in ("SYNTHETIC_ONLY","AUTHORIZED_DEVELOPMENT_RECONSTRUCTION"):return finish("DENSITY_RESEARCH_LANE_ONLY")
        freeze,cut,decision=map(stamp,(frozen_at,market_as_of,decision_at))
        out.update(timeframe=raw.timeframe,frozen_at=freeze.isoformat(),market_as_of=cut.isoformat(),decision_at=decision.isoformat())
        if freeze>cut or decision<cut:return finish("INVALID_DENSITY_CLOCK")
        expected=tuple(stamp(v) for v in expected_bar_ends)
        if any(a>=b for a,b in zip(expected,expected[1:])) or any(cut<t<=decision for t in expected):
            return finish("EXPECTED_NATIVE_CALENDAR_OR_DECISION_INCOMPLETE")
        native=tuple(t for t in expected if t<=cut)
        # Explicit source-vintage path independent of nominal market time.
        ex={"bar_start","bar_end","published_at","revision","retrieved_at"};clock={"published_at","revision","retrieved_at","revision_published_at"}
        def use(v):
            names=set(v.columns);strict=ex<=names
            p=prefix(v,cut,instrument_id,availability_cutoff=decision if strict else None)
            toy=lane=="SYNTHETIC_ONLY" and clock&names=={"published_at"} and all(stamp(t)==stamp(v) for t,v in zip(p.index,p.published_at))
            if not strict and not toy and clock&names:raise ValueError("PARTIAL_SOURCE_VINTAGE")
            if not strict and not toy and lane!="AUTHORIZED_DEVELOPMENT_RECONSTRUCTION":raise ValueError("SOURCE_KNOWLEDGE_REQUIRED")
            if "source_id" not in p or not source_id or not p.source_id.eq(source_id).all():raise ValueError("DENSITY_CROSS_SOURCE")
            if lane=="SYNTHETIC_ONLY" and (not instrument_id.startswith("SYNTHETIC_") or not source_id.startswith("SYNTHETIC_")):raise ValueError("SYNTHETIC_ISOLATION")
            from .section_12_4_completion import _numeric
            for field in ("open","high","low","close"):
                for value in p[field]:_numeric(value)
            return p,strict
        f,explicit=use(frame);fin,fine_explicit=use(finest)
        if explicit!=fine_explicit:return finish("MIXED_NATIVE_FINEST_SOURCE_VINTAGE_UNPROVED")
        if "timeframe" in f:
            if not f.timeframe.eq(raw.timeframe).all():return finish("NATIVE_TIMEFRAME_MISMATCH")
        elif lane!="SYNTHETIC_ONLY":return finish("NATIVE_TIMEFRAME_REQUIRED")
        if lane=="AUTHORIZED_DEVELOPMENT_RECONSTRUCTION" and raw.timeframe in ("MN","W1") and not explicit:
            return finish("DEVELOPMENT_AGGREGATE_COMPLETION_CLOCK_NOT_PROVED")
        if tuple(map(stamp,f.index))!=native or not len(f) or stamp(f.index[-1])!=cut or freeze not in f.index:
            return finish("EXPECTED_NATIVE_BAR_MISSING_OR_EXTRA")
        finer_input=None if expected_finest_bar_ends is None else tuple(map(stamp,expected_finest_bar_ends))
        if finer_input is None:
            if finest is not frame and ("timeframe" not in fin or not fin.timeframe.eq(raw.timeframe).all()):return finish("INDEPENDENT_FINEST_CALENDAR_REQUIRED")
            fine_expected=native
        else:
            seq=finer_input
            if any(a>=b for a,b in zip(seq,seq[1:])):return finish("INVALID_FINEST_CALENDAR")
            fine_expected=tuple(t for t in seq if t<=cut)
        if tuple(map(stamp,fin.index))!=fine_expected:return finish("EXPECTED_FINEST_BAR_MISSING_OR_EXTRA")
        out.update(native_calendar_sha256=digest(tuple(t.isoformat() for t in native)),
            finest_calendar_sha256=digest(tuple(t.isoformat() for t in fine_expected)),
            native_source_prefix_sha256=digest(_source_material(f)),finest_source_prefix_sha256=digest(_source_material(fin)))
        h,l,c,a=_tr_atr(f);k=int(f.index.get_loc(freeze));g=_formation(f,raw,k,a)
        if g is None:return finish("FROZEN_DENSITY_ORIGIN_GEOMETRY_OR_WARMUP_UNPROVED")
        lo,hi=raw.zone_lower,raw.zone_upper
        past=f.iloc[:k+1];finepast=fin.loc[:freeze];vintage=_availability(past,finepast,lane)
        form_known=max(freeze,vintage) if vintage is not None else freeze
        out.update(frozen_geometry=(lo,hi),formation_index=k,formation_market_at=freeze.isoformat(),
            formation_source_available_at=vintage.isoformat() if vintage is not None else None,
            formation_research_known_at=form_known.isoformat(),formation_actual_known_at=None,
            formation_ATR20=a[k],formation_anchor_dates=tuple(str(v) for v in g[2]),
            formation_source_prefix_sha256=digest(_source_material(past)),
            formation_finest_prefix_sha256=digest(_source_material(finepast)))
        if not lo<=c[k]<=hi:return finish("INITIAL_PRICE_OUTSIDE_FROZEN_DENSITY")
        starts=lambda i:stamp(f.iloc[i].get("bar_start",f.index[i-1]))
        departures=[i for i in range(k+1,len(f)) if c[i]>hi or c[i]<lo]
        out["preknowledge_outside_close_count"]=sum(starts(i)<form_known for i in departures)
        if not departures:return finish("NO_POST_KNOWLEDGE_STRICT_OUTSIDE_CLOSE")
        cross=departures[0]
        out["first_observed_strict_outside_close_at"]=stamp(f.index[cross]).isoformat()
        # Do not relabel a continuation outside the frozen neutral geometry
        # as its first known departure when the actual first outside candle
        # began too early. This original origin cannot be resurrected.
        if starts(cross)<form_known:
            return finish("FIRST_STRICT_DEPARTURE_BEFORE_FORMATION_KNOWLEDGE")
        side="support" if c[cross]>hi else "resistance";seq=l if side=="support" else h
        dep=f.iloc[:cross+1];dep_fin=fin.loc[:dep.index[-1]]
        dep_vintage=_availability(dep,dep_fin,lane);dep_market=stamp(dep.index[-1])
        dep_known=max(dep_market,dep_vintage) if dep_vintage is not None else dep_market
        out.update(departure_index=cross,departure_market_at=dep_market.isoformat(),departure_side=side,
            departure_source_available_at=dep_vintage.isoformat() if dep_vintage is not None else None,
            departure_research_known_at=dep_known.isoformat(),departure_actual_known_at=None,
            departure_source_prefix_sha256=digest(_source_material(dep)))
        right=1 if raw.timeframe=="MN" else 2;n=len(f);counts=Counter();observed=[];seen=set()
        _,points=oracle(f,raw.timeframe,include_points=True)
        current={i for i,s,v,q in points if s==side and lo<=v<=hi}
        for i in range(cross+1,n-right):
            if starts(i)<dep_known:
                counts["anchor_candle_before_departure_knowledge_excluded"]+=1;continue
            if not lo<=seq[i]<=hi or (c[i]<=hi if side=="support" else c[i]>=lo):continue
            if i<20 or not a[i-1] or a[i-1]<=0:
                counts["prior_ATR20_unknown"]+=1;continue
            q=i+right
            if i not in _pivots(seq[:q+1],side,right):continue
            end=min(n-1,i+5)
            moves=[(h[j]-seq[i] if side=="support" else seq[i]-l[j])/a[i-1] for j in range(i+1,end+1)]
            hit=next((j for j,v in enumerate(moves,i+1) if v>=.5),None)
            if hit is None:
                counts["reaction_failed" if end==i+5 else "reaction_right_censored"]+=1;continue
            available=max(q,hit)
            if i not in _pivots(seq[:available+1],side,right):
                counts["superseded_before_reaction_availability"]+=1;continue
            pre=f.iloc[:available+1];fine=fin.loc[:pre.index[-1]]
            mag=max([0.]+moves[:available-i]);rr=Reaction(f.index[i],f.index[q],f.index[available],i,q,available,mag,"CONFIRMED")
            eid=_verify_reaction(pre,fine,replace(raw,kind=side),rr,_tr_atr(pre))
            if eid is None:
                counts["current_reaction_identity_unknown" if i in current else "historical_reaction_identity_unknown"]+=1;continue
            known_vintage=_availability(pre,fine,lane);market=stamp(f.index[available])
            known=max(market,known_vintage) if known_vintage is not None else market
            item={"raw_zone_id":raw.zone_id,"side":side,"anchor_index":i,"anchor_at":stamp(f.index[i]).isoformat(),
                "anchor_candle_start":starts(i).isoformat(),"anchor_price":seq[i],"anchor_close":c[i],
                "pivot_confirmed_at":stamp(f.index[q]).isoformat(),"reaction_hit_at":stamp(f.index[hit]).isoformat(),
                "available_market_at":market.isoformat(),"available_index":available,
                "selected_source_vintage_available_at":known_vintage.isoformat() if known_vintage is not None else None,
                "research_known_at":known.isoformat(),"actual_registry_known_at":None,
                "reaction_atr_at_own_availability":mag,"prior_ATR20":a[i-1],"same_source_event_id":eid,
                "source_prefix_at_availability_sha256":digest(_source_material(pre)),
                "finest_prefix_at_availability_sha256":digest(_source_material(fine)),
                "formal_role_eligible":False,"independent_star_credit":False}
            observed.append({**item,"observation_sha256":digest(item)})
        # Current independently confirmed pivots only, original chronology,
        # including first test and subsequent independently spaced events.
        ledger=[]
        for v in observed:
            i=v["anchor_index"];eid=v["same_source_event_id"]
            if i not in current:counts["superseded_not_current"]+=1;continue
            if eid in seen:counts["duplicate_source_event_excluded"]+=1;continue
            if ledger and i-ledger[-1]["anchor_index"]<5:counts["independent_spacing_excluded"]+=1;continue
            ledger.append(v);seen.add(eid)
        adverse=tuple(stamp(f.index[j]).isoformat() for j in range(cross+1,n) if (c[j]<lo if side=="support" else c[j]>hi))
        out.update(immutable_retest_observations=tuple(observed),current_reaction_ledger=tuple(ledger),
            current_reaction_event_ids=tuple(v["same_source_event_id"] for v in ledger),observation_counts=dict(counts),
            adverse_boundary_times=adverse)
        if adverse:return finish("ADVERSE_STRICT_CLOSE_ROLE_UNKNOWN_NO_CONVERSION")
        if counts["current_reaction_identity_unknown"] or counts["prior_ATR20_unknown"]:
            return finish("CURRENT_DENSITY_REACTION_OR_SOURCE_UNPROVED")
        if not ledger:return finish("NO_CURRENT_INDEPENDENT_DENSITY_RETEST")
        first=ledger[0];candidate_known=stamp(first["research_known_at"])
        out["earliest_retest_knowledge_at"]=candidate_known.isoformat()
        exact=False
        if replay:
            earlier_cut=max(t for t in native if t<=min(candidate_known,cut))
            earlier=_audit(frame,finest,raw,expected_bar_ends=expected,frozen_at=freeze,
                market_as_of=earlier_cut,decision_at=candidate_known,instrument_id=instrument_id,source_id=source_id,lane=lane,
                expected_finest_bar_ends=finer_input,replay=False)
            exact=earlier["status"]==ROLE_STATUS and bool(earlier["current_reaction_ledger"]) and earlier["current_reaction_ledger"][0]==first
            out["role_earlier_proof_sha256"]=earlier["proof_sha256"]
        out.update(role_early_prefix_verified=exact,research_auxiliary_direction=side,
            research_auxiliary_role_known_at=(candidate_known if exact else decision).isoformat())
        return finish("CURRENT_EXACT_ONE_RETEST_DENSITY_RESEARCH_ONLY" if exact else
            "CURRENT_EXACT_ONE_RETEST_DENSITY_RESEARCH_ONLY_NO_EARLIER_PROOF",ROLE_STATUS)
    except (ValueError,TypeError,AttributeError,IndexError,KeyError,OverflowError,OSError) as exc:
        return finish("INVALID_DENSITY_EVIDENCE_OR_CLOCK:"+str(exc))

def density_auxiliary_role_receipt_hash_bound(receipt):
    """Integrity only: consumer must recompute exact raw/source/clock scope."""
    try:
        return (receipt["definition_sha256"]==DEFINITION_SHA256 and
                receipt["proof_sha256"]==digest({k:v for k,v in receipt.items() if k!="proof_sha256"}) and
                receipt["formal_eligible"] is receipt["formal_role_eligible"] is receipt["formal_rank_eligible"] is False and
                receipt["formal_influence_directions"]==("support","resistance") and
                receipt["current_role"]==receipt["current_validity"]=="UNKNOWN" and
                receipt["stars"] is receipt["Attention"] is receipt["actual_role_known_at"] is None)
    except (ValueError,TypeError,KeyError):return False
