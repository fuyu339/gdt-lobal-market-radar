"""Independent post-A impulse-origin POSITION observations; research only.

§46 defines generic pivot/reaction/spacing arithmetic. It does not grant an
impulse-origin candidate's formal directional role, validity period, reversal
threshold, star rating or registry version. Those remain UNKNOWN. This module
recomputes A and independently witnesses post-knowledge same-side source
events, preserving immutable at-availability and current-cutoff ledgers.
"""
from dataclasses import replace
from collections import Counter
from . import Reaction
from .reviewer import prefix,stamp,digest,oracle,_tr_atr,_verify_reaction,_nominal_h4_fast_rows
from .role_audit import _pivots
from .section_12_4_completion import audit_section_12_4_completion,completion_receipt_hash_bound

def _source_material(f):
    clocks=[k for k in ("bar_start","bar_end","published_at","revision","revision_published_at","retrieved_at") if k in f]
    bars=([(str(t),*map(float,row[:4]),tuple(map(str,row[4:]))) for t,row in
           zip(f.index,f[["open","high","low","close",*clocks]].itertuples(index=False,name=None))]
          if _nominal_h4_fast_rows(f) else
          [(str(t),*(float(r[k]) for k in ("open","high","low","close")),
            tuple(str(r[k]) for k in clocks)) for t,r in f.iterrows()])
    return {"instrument":str(f.instrument_id.iloc[0]),"source":str(f.source_id.iloc[0]),
            "bars":bars,
            "clock_fields":tuple(clocks)}

def audit_impulse_position_evidence(frame,finest,raw,*,expected_bar_ends,market_as_of,decision_at,
                                    instrument_id,source_id,lane,completion_receipt=None,expected_finest_bar_ends=None):
    """Bind source/calendar + recompute A; no caller-supplied reaction/role flags.

    The optional completion receipt must equal the independently recomputed
    receipt at this exact cutoff; an altered and rehashed receipt is rejected.
    Exact calendar/source authority remains the upstream producer's duty.
    """
    out={"lane":lane,"instrument_id":instrument_id,"source_id":source_id,
         "raw_zone_id":getattr(raw,"zone_id",None),"status":"UNKNOWN","reason":None,
         "completion_proof_sha256":None,"immutable_reaction_observations":(),
         "current_reaction_ledger":(),"current_reaction_event_ids":(),
         "current_independent_test_observation_count":None,"current_role":"UNKNOWN",
         "current_validity":"UNKNOWN","role_lifecycle_verified":False,
         "stars":None,"formal_role_eligible":False,"formal_eligible":False,
         "fusion_verified":False,"registry_prior_version_verified":False,
         "actual_source_authority_verified":False,"actual_history_known_time_verified":False}
    def finish(status,reason=None):
        out.update(status=status,reason=reason)
        return {**out,"proof_sha256":digest(out)}
    try:
        cut,deadline=stamp(market_as_of),stamp(decision_at)
        out.update(market_as_of=cut.isoformat(),decision_at=deadline.isoformat(),timeframe=raw.timeframe)
        proof=audit_section_12_4_completion(frame,raw,expected_bar_ends=expected_bar_ends,
            market_as_of=cut,decision_at=deadline,instrument_id=instrument_id,source_id=source_id,lane=lane)
        if not completion_receipt_hash_bound(proof):return finish("UNKNOWN","COMPLETION_PROOF_INTEGRITY")
        out["completion_proof_sha256"]=proof["proof_sha256"]
        if completion_receipt is not None and completion_receipt!=proof:
            return finish("UNKNOWN","SUPPLIED_COMPLETION_RECOMPUTATION_MISMATCH")
        if not (proof["status"]=="COMPLETION_PROVED_RESEARCH_ONLY" and proof["completion_admits_independent_position_audit"] is True):
            return finish("UNKNOWN","COMPLETION_OR_KNOWLEDGE_NOT_ADMITTED")
        # A validates the selected frame. Independently validate finest
        # exact same-source nested identity and its availability metadata.
        explicit={"bar_start","bar_end","published_at","revision","retrieved_at"}
        def used(v):
            names=set(v.columns);clock={"published_at","revision_published_at","retrieved_at","revision"}
            strict=explicit<=names
            p=prefix(v,cut,instrument_id,availability_cutoff=deadline if strict else None)
            toy=(lane=="SYNTHETIC_ONLY" and clock&names=={"published_at"}
                 and all(stamp(x)==stamp(t) for t,x in zip(p.index,p.published_at)))
            if not strict and not toy and clock&names:raise ValueError("PARTIAL_SOURCE_VINTAGE")
            if not strict and not toy and lane!="AUTHORIZED_DEVELOPMENT_RECONSTRUCTION":
                raise ValueError("FINEST_SOURCE_CLOCK_REQUIRED")
            if "source_id" not in p or not p.source_id.eq(source_id).all():
                raise ValueError("CROSS_SOURCE_NESTED_REACTION")
            return p
        f=used(frame);fin=used(finest)
        if not len(f) or f.index[-1]!=cut:return finish("UNKNOWN","POSITION_PREFIX_CUTOFF_MISMATCH")
        # Matching extrema alone cannot prove an undeclared finer calendar.
        # Same exact D1/source grid inherits the already checked frame
        # calendar; a genuinely finer grid requires its own externally
        # authoritative expected calendar input, with exact membership.
        if expected_finest_bar_ends is None:
            same_grid=(finest is frame or ("timeframe" in fin and fin.timeframe.eq(raw.timeframe).all()))
            if not same_grid or not fin.index.equals(f.index):
                return finish("UNKNOWN","INDEPENDENT_FINEST_CALENDAR_REQUIRED")
            fine_expected=tuple(stamp(t) for t in f.index)
        else:
            fine_expected=tuple(stamp(t) for t in expected_finest_bar_ends if stamp(t)<=cut)
            if any(a>=b for a,b in zip(fine_expected,fine_expected[1:])):
                return finish("UNKNOWN","INVALID_FINEST_CALENDAR")
        if tuple(stamp(t) for t in fin.index)!=fine_expected:
            return finish("UNKNOWN","EXPECTED_FINEST_BAR_MISSING_OR_EXTRA")
        out["finest_calendar_input_sha256"]=digest(tuple(t.isoformat() for t in fine_expected))
        out["finest_calendar_membership_exact"]=True
        def source_known(p,fine):
            # Selected-vintage availability, not actual historical independent
            # registry knowledge. Bare simulated development has no source
            # release timestamp; do not infer it from bar_end.
            clocks=[]
            for v in (p,fine):
                if {"published_at","retrieved_at","revision"}<=set(v.columns):
                    for _,r in v.iterrows():
                        clocks.extend(stamp(r[k]) for k in ("published_at","retrieved_at"))
                        if "revision_published_at" in v:clocks.append(stamp(r.revision_published_at))
                elif lane=="SYNTHETIC_ONLY" and "published_at" in v:
                    clocks.extend(stamp(x) for x in v.published_at)
                else:return None
            return max(clocks) if clocks else None
        # Reuse downstream timing contract from exact recomputed proof only.
        # Local import avoids circular module import when called by reviewer.
        from .impulse_reaction_helpers import _impulse_reaction_known_time,_impulse_anchor_after_known
        wrapper={"impulse_completion":proof,"zone_id":raw.zone_id,"timeframe":raw.timeframe,
                 "geometry":(raw.zone_lower,raw.zone_upper),"raw_confirmed_at":str(raw.confirmed_at)}
        bound=_impulse_reaction_known_time(wrapper,f,raw,actual=False)
        if bound is None:return finish("UNKNOWN","COMPLETION_KNOWLEDGE_BOUND_UNVERIFIED")
        k,known=bound;lo,hi=raw.zone_lower,raw.zone_upper;side=raw.kind
        out.update(completion_index=k,completion_research_known_at=known.isoformat(),
                   completion_actual_known_at=None,frozen_geometry=(lo,hi),
                   source_prefix_sha256=digest(_source_material(f)),finest_prefix_sha256=digest(_source_material(fin)))
        h,l,c,a=_tr_atr(f);n=len(c);right=1 if raw.timeframe=="MN" else 2
        seq=l if side=="support" else h
        _,points=oracle(f,raw.timeframe,include_points=True)
        current={i:(v,q) for i,kind,v,q in points if kind==side and lo<=v<=hi}
        counts=Counter();observed=[];all_events={}
        # Current pivot universe is separately counted. Post-completion
        # observations can later be superseded by same-kind consolidation;
        # never reuse removed pivots as currently credited tests.
        for j in current:
            if j<=k:counts["pre_or_same_completion_current_pivots_excluded"]+=1
            elif not _impulse_anchor_after_known(f,j,bound):counts["anchor_candle_before_knowledge_excluded"]+=1
            else:counts["post_known_current_pivot_candidates"]+=1
        for i in range(k+1,n-right):
            if not lo<=seq[i]<=hi or not _impulse_anchor_after_known(f,i,bound) or not a[i-1]:continue
            q=i+right
            if i not in _pivots(seq[:q+1],side,right):continue
            end=min(n-1,i+5)
            moves=[(h[j]-seq[i] if side=="support" else seq[i]-l[j])/a[i-1] for j in range(i+1,end+1)]
            hit=next((j for j,v in enumerate(moves,i+1) if v>=.5),None)
            if hit is None:
                counts["post_known_pivot_reaction_failed" if end==i+5 else "post_known_pivot_reaction_right_censored"]+=1
                continue
            available=max(q,hit)
            if available>=n or i not in _pivots(seq[:available+1],side,right):
                counts["pivot_consolidated_before_reaction_availability"]+=1;continue
            p=f.iloc[:available+1];fine=fin.loc[:p.index[-1]]
            # Reaction maximum measured only through earliest available
            # prefix, not later 5-bar maximum. Exact source event independent.
            mag=max([0.]+moves[:available-i])
            rr=Reaction(f.index[i],f.index[q],f.index[available],i,q,available,mag,"CONFIRMED")
            eid=_verify_reaction(p,fine,raw,rr,_tr_atr(p))
            if not eid:
                counts["reaction_identity_unknown"]+=1;continue
            # Historical observation is retained even if subsequently removed
            # from the current pivot universe; no role or independent star credit.
            observable=source_known(p,fine)
            simulated_known=max(stamp(f.index[available]),observable) if observable is not None else stamp(f.index[available])
            payload={"raw_zone_id":raw.zone_id,"observed_side":side,"anchor_index":i,
                "anchor_at":stamp(f.index[i]).isoformat(),"anchor_price":float(seq[i]),
                "anchor_candle_start":stamp(f.iloc[i].get("bar_start",f.index[i-1])).isoformat(),
                "pivot_confirmed_at":stamp(f.index[q]).isoformat(),"reaction_hit_at":stamp(f.index[hit]).isoformat(),
                "available_market_at":stamp(f.index[available]).isoformat(),"available_index":available,
                "selected_source_vintage_available_at":observable.isoformat() if observable is not None else None,
                "research_known_at":simulated_known.isoformat(),"actual_registry_known_at":None,
                "reaction_atr_at_own_availability":mag,"same_source_event_id":eid,
                "completion_market_at":proof["completion_market_at"],
                "completion_research_known_at":known.isoformat(),
                "source_prefix_at_availability_sha256":digest(_source_material(p)),
                "finest_prefix_at_availability_sha256":digest(_source_material(fine)),
                "formal_role_eligible":False,"independent_star_credit":False}
            observed.append({**payload,"observation_sha256":digest(payload)})
            all_events[i]=eid
        ledger=[];ids=[];adverse=lambda j:c[j]<lo if side=="support" else c[j]>hi
        adverse_times=tuple(stamp(f.index[j]).isoformat() for j in range(k,len(f)) if adverse(j))
        for i,(v,q) in sorted(current.items()):
            if i not in all_events:continue
            if ledger and i-ledger[-1]["anchor_index"]<5:
                counts["independent_spacing_excluded"]+=1;continue
            if all_events[i] in ids:
                counts["duplicate_same_source_event_excluded"]+=1;continue
            end=min(n-1,i+5)
            moves=[(h[j]-v if side=="support" else v-l[j])/a[i-1] for j in range(i+1,end+1)]
            hit=next(j for j,m in enumerate(moves,i+1) if m>=.5)
            r=Reaction(f.index[i],f.index[q],f.index[end],i,q,max(q,hit),max([0.]+moves),"CONFIRMED")
            eid=_verify_reaction(f,fin,raw,r,(h,l,c,a))
            if eid!=all_events[i]:
                counts["current_reaction_identity_unknown"]+=1;continue
            payload={"anchor_index":i,"anchor_at":stamp(f.index[i]).isoformat(),"confirmed_idx":q,
                     "available_idx":r.available_idx,"last_observed_at":stamp(f.index[end]).isoformat(),
                     "current_reaction_atr":r.reaction_atr,"same_source_event_id":eid,
                     "adverse_strict_close_observed_before_anchor":any(adverse(j) for j in range(k,i+1)),
                     "formal_role_eligible":False,"star_credit_verified":False}
            ledger.append({**payload,"current_reaction_sha256":digest(payload)});ids.append(eid)
        counts["immutable_reaction_observations"]=len(observed)
        counts["superseded_observations_not_in_current_pivots"]=sum(v["anchor_index"] not in current for v in observed)
        counts["current_independent_reaction_observations"]=len(ledger)
        out.update(immutable_reaction_observations=tuple(observed),current_reaction_ledger=tuple(ledger),
           current_reaction_event_ids=tuple(ids),current_independent_test_observation_count=len(ledger),
           observation_counts=dict(counts),observed_adverse_strict_close_times=adverse_times,
           original_side_observation="ADVERSE_BOUNDARY_CLOSE_OBSERVED_ROLE_UNKNOWN" if adverse_times else "NO_ADVERSE_BOUNDARY_CLOSE_OBSERVED_ROLE_UNKNOWN",
           unresolved_formal_position_semantics=("IMPULSE_EFFECTIVE_ROLE_MINIMUM_UNDEFINED",
               "IMPULSE_ROLE_CONVERSION_AND_EXPIRY_UNDEFINED","ACTUAL_PRIOR_REGISTRY_VERSION_UNPROVED"))
        return finish("POST_COMPLETION_POSITION_EVIDENCE_ONLY" if observed else "NO_PROVED_POST_COMPLETION_REACTION",
                      "POSITION_OBSERVATIONS_DO_NOT_GRANT_ROLE_STARS_OR_VALIDITY")
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError) as exc:
        return finish("UNKNOWN","INVALID_POSITION_EVIDENCE_OR_PROVENANCE:"+str(exc))

def position_receipt_hash_bound(receipt):
    """Consistency only; actual producer/source proof requires recomputation."""
    try:return (receipt["proof_sha256"]==digest({k:v for k,v in receipt.items() if k!="proof_sha256"})
            and receipt["formal_role_eligible"] is False and receipt["formal_eligible"] is False
            and receipt["current_role"]=="UNKNOWN" and receipt["stars"] is None)
    except (ValueError,TypeError,KeyError):return False
