"""Independent evidence review on actual full candidate clusters, no subset substitution.

This audits actual detector memberships only. Unknown omitted raw roles may
still affect a complete formal universe. Density neutral obstacle evidence
is not directional support/resistance evidence. No market authorization.
"""
from dataclasses import asdict,replace
from collections import Counter,defaultdict
import math
import pandas as pd
from . import Reaction,production_pivots
from .automatic import _automatic_candidates,_fuse_automatic
from .fusion_audit import (_stamp,_hash,_overlap,_local_stars,
    independently_fuse_candidate_period,audit_candidate_fusion,_event_identity,_candidate_influence_components,independent_represented_span_within)
from .reviewer import review_automatic_structure,oracle,_tr_atr,_verify_reaction,digest
from .role_audit import audit_auxiliary_post_cross_evidence
from src.indicators import compute_indicators

def _same_float(a,b):
    return a is b if a is None or b is None else math.isclose(float(a),float(b),rel_tol=1e-12,abs_tol=1e-12)

def _impulse_completion_admitted_for_influence(receipt):
    """Internal consistency of recomputed reviewer receipt, not a role grant."""
    try:
        from .section_12_4_completion import completion_receipt_hash_bound
        proof=receipt["impulse_completion"]
        return (completion_receipt_hash_bound(proof)
                and proof["status"]=="COMPLETION_PROVED_RESEARCH_ONLY"
                and proof["completion_admits_independent_position_audit"] is True
                and proof["raw_zone_id"]==receipt["zone_id"]
                and proof["timeframe"]==receipt["timeframe"]
                and tuple(proof["geometry"])==tuple(receipt["geometry"])
                and _stamp(proof["threshold_market_at"])==_stamp(receipt["raw_confirmed_at"])
                and (receipt.get("clock_scope") is None
                     or (proof["lane"]=="SYNTHETIC_ONLY" and str(proof["instrument_id"]).startswith("SYNTHETIC_"))
                     or proof["completion_actual_known_at"] is not None))
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ImportError):
        return False


def _impulse_independent_role_or_exclusion_verified(receipt):
    """Only the exact source-bound current-cutoff negative can pass here.

    Completed or research-role PASS does not verify a formal current role.
    A right-censored status alone also proves nothing; the independent
    reviewer must bind the complete known synthetic prefix and raw identity.
    Never grant a global or future exclusion, direction, or market authority.
    """
    try:
        from .section_12_4_completion import current_cutoff_noncompletion_proved
        p=receipt["impulse_completion"];w=receipt["impulse_cutoff_noncompletion_witness"]
        return (current_cutoff_noncompletion_proved(p)
            and receipt["method"]=="impulse_origin" and receipt["raw_active"] is False
            and receipt["disposition"]=="EXCLUDED_THIS_CUTOFF"
            and receipt["basis"]=="RIGHT_CENSORED_UNKNOWN"
            and w["witness_sha256"]==digest({k:v for k,v in w.items() if k!="witness_sha256"})
            and w["scope"]=="SYNTHETIC_CURRENT_CUTOFF_ONLY"
            and w["reason"]=="SECTION_12_4_COMPLETE_PUSH_NOT_YET_KNOWN"
            and w["future_completion"]=="RIGHT_CENSORED_UNKNOWN"
            and w["formal_role_eligible"] is False and w["global_exclusion_verified"] is False
            and receipt["raw_digest"]==w["raw_digest"]
            and receipt["zone_id"]==w["raw_zone_id"]==p["raw_zone_id"]
            and receipt["timeframe"]==w["timeframe"]==p["timeframe"]
            and tuple(receipt["geometry"])==tuple(w["geometry"])==tuple(p["geometry"])
            and _stamp(receipt["raw_confirmed_at"])==_stamp(w["threshold_market_at"])==_stamp(p["threshold_market_at"])
            and _stamp(receipt["known_at"])==_stamp(w["review_decision_at"])==_stamp(p["decision_at"])
            and _stamp(p["market_as_of"])<=_stamp(w["review_market_at"])<=_stamp(w["review_decision_at"])
            and w["instrument_id"]==p["instrument_id"] and w["source_id"]==p["source_id"]
            and w["completion_proof_sha256"]==p["proof_sha256"]
            and w["expected_complete_period_calendar_sha256"]==p["calendar_input_sha256"]
            and _stamp(w["expected_last_period_market_at"])==_stamp(p["market_as_of"])
            and isinstance(w["review_prefix_sha256"],str) and len(w["review_prefix_sha256"])==64
            and all(c in "0123456789abcdef" for c in w["review_prefix_sha256"]))
    except (ValueError,TypeError,KeyError,AttributeError,ImportError):return False


def _impulse_reaction_known_time(receipt,frame,raw,*,actual=False):
    """A completed impulse only admits independently later reaction evidence.

    The raw identity remains threshold-time. A completion receipt must originate
    in the freshly recomputed independent reviewer, not a caller's display
    score. The helper itself cannot grant a valid role or formal permission.
    """
    try:
        if not _impulse_completion_admitted_for_influence(receipt):return None
        proof=receipt["impulse_completion"]
        i,k=proof["origin_index"],proof["completion_index"]
        if (type(i) is not int or type(k) is not int or not i<raw.created_idx<k<len(frame)
                or proof["threshold_index"]!=raw.created_idx or proof["raw_zone_id"]!=raw.zone_id
                or _stamp(proof["origin_market_at"])!=_stamp(raw.anchor_dates[0])
                or _stamp(proof["origin_market_at"])!=_stamp(frame.index[i])
                or tuple(proof["geometry"])!=(raw.zone_lower,raw.zone_upper)
                or not frame.instrument_id.eq(proof["instrument_id"]).all()
                or not frame.source_id.eq(proof["source_id"]).all()):
            return None
        market=_stamp(proof["completion_market_at"])
        if market!=_stamp(frame.index[k]):return None
        known=proof["completion_actual_known_at"] if actual else proof["completion_research_known_at"]
        if known is None:return None
        known=_stamp(known)
        available=proof["completion_source_available_at"]
        if known<market or known>_stamp(frame.index[-1]):return None
        if available is not None and not market<=_stamp(available)<=known:return None
        if available is None and (actual or proof["lane"]!="AUTHORIZED_DEVELOPMENT_RECONSTRUCTION"):return None
        return (k,known)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError):
        return None


def _impulse_anchor_after_known(frame,i,bound):
    # OHLC touch within a candle may precede its close: only accept the
    # whole reaction anchor candle starting after source/knowledge availability.
    k,known=bound
    if i<=k or i<1:return False
    start=frame.iloc[i].get("bar_start",frame.index[i-1])
    return _stamp(start)>=known


def _aux_ledger(frame,finest,member,raw,points,arrays,*,impulse_bound=None):
    """Rebuild all actual auxiliary reaction tests from independent raw pivots."""
    h,l,c,a=arrays;n=len(frame);role=member.kind;m=raw.evidence_types[0]
    if m=="fibonacci":return (),()
    if m=="impulse_origin" and impulse_bound is None:return (),()
    anchors={frame.index.get_loc(d) for d in raw.anchor_dates}
    if m in ("trendline","channel"):
        eligible=[p for p in points if p[0] in anchors and p[1]==role]
    else:
        eligible=[p for p in points if p[1]==role and p[0]>=raw.created_idx and raw.zone_lower<=p[2]<=raw.zone_upper]
    if m=="impulse_origin":
        eligible=[p for p in eligible if _impulse_anchor_after_known(frame,p[0],impulse_bound)]
    rr=[];ids=[]
    for i,k,v,q in sorted(eligible):
        if i<1 or not a[i-1]:continue
        end=min(n-1,i+5);moves=[(h[j]-v if role=="support" else v-l[j])/a[i-1] for j in range(i+1,end+1)]
        if not moves:continue
        hit=next((j for j,val in enumerate(moves,i+1) if val>=.5),None)
        if hit is None or (rr and i-rr[-1].anchor_idx<5):continue
        r=Reaction(frame.index[i],frame.index[q],frame.index[end],i,q,max(q,hit),max([0.]+moves),"CONFIRMED")
        rr.append(r);ids.append(_verify_reaction(frame,finest,replace(raw,kind=role),r,arrays))
    # Never silently omit an ambiguous or unmapped market event.
    return tuple(rr),tuple(ids)

def _member_ledger(frame,finest,member,raw,receipt,points,arrays,*,actual=False):
    m=raw.evidence_types[0]
    if m=="horizontal":
        if receipt["disposition"]!="VERIFIED_HORIZONTAL" or receipt["role_status"]!="VALID" or receipt["current_role"]!=member.kind:
            return None,("HORIZONTAL_CURRENT_ROLE_UNVERIFIED",)
        ledger=receipt["reaction_ledger"];ids=receipt["reaction_event_ids"]
        rr=tuple(Reaction(frame.index[i],frame.index[q],_stamp(end),i,q,j,v,"CONFIRMED") for i,q,j,v,end in ledger)
    else:
        impulse_bound=None
        if m=="impulse_origin":
            impulse_bound=_impulse_reaction_known_time(receipt,frame,raw,actual=actual)
            if impulse_bound is None:return None,("IMPULSE_COMPLETION_KNOWLEDGE_UNVERIFIED",)
        rr,ids=_aux_ledger(frame,finest,member,raw,points,arrays,impulse_bound=impulse_bound)
    if len(ids)!=len(rr) or len(set(ids))!=len(ids) or not all(ids):return None,("REACTION_IDENTITY_UNVERIFIED",)
    if len(rr)!=member.test_count or len(member.reactions)!=len(rr[-5:]):
        return None,("FULL_MEMBER_REACTION_COUNT_MISMATCH",)
    for expected,actual in zip(rr[-5:],member.reactions):
        if (expected.anchor_idx,expected.confirmed_idx,expected.available_idx,_stamp(expected.last_observed_at))!=(actual.anchor_idx,actual.confirmed_idx,actual.available_idx,_stamp(actual.last_observed_at)) or not _same_float(expected.reaction_atr,actual.reaction_atr):
            return None,("MEMBER_STORED_REACTION_MISMATCH",)
    if not _same_float(member.reaction_atr,max((r.reaction_atr for r in rr),default=None)):
        return None,("MEMBER_REACTION_MAGNITUDE_MISMATCH",)
    return tuple(zip(ids,rr)),()

def _conditional_max_rating_pair(a,b,rows,ledgers,cut):
    """A §13.1 maximum grade witness for fixed, independently exact zones.

    This is a scalar saturation proof only, conditional on both observed
    geometries/members/roles remaining unchanged. Other raw candidates can
    alter fusion, parent choice or version; this never certifies closure.
    """
    x,y=rows[a],rows[b]
    if (x["timeframe"]!="MN" or y["timeframe"]!="W1" or x["kind"]!=y["kind"]
            or not all(rows[k].get(f) is True for k in (a,b)
                       for f in ("all_actual_members_verified","local_ledger_verified","local_rating_exact"))
            or not ledgers.get(a) or not ledgers.get(b)):
        return None
    overlap=_overlap(x["bounds"],y["bounds"])
    if overlap<.5:return None
    union=dict(ledgers[a])
    for eid,rr in ledgers[b].items():
        if eid not in union or rr.reaction_atr>union[eid].reaction_atr:union[eid]=rr
    if len(union)<3:return None
    # Both ledgers have already passed independent causal identity and
    # availability checks. A maximum witness uses actual observed events.
    strong=sorted(eid for eid,rr in union.items()
                  if cut-pd.DateOffset(months=12)<=_stamp(rr.anchor_at)<=cut and rr.reaction_atr>=1.5)
    if not strong:return None
    result={"condition":"FIXED_EXACT_LOCAL_MEMBERS_GEOMETRY_AND_ROLE",
            "mn_zone_id":a,"w1_zone_id":b,"as_of":str(cut),"overlap":overlap,
            "mn_local_ledger_sha256":_hash(x["full_event_ledger"]),
            "w1_local_ledger_sha256":_hash(y["full_event_ledger"]),
            "deduplicated_event_ids":tuple(sorted(union)),
            "deduplicated_event_count":len(union),"recent_strong_event_ids":tuple(strong),
            "rating_floor":5.,"rating_ceiling":5.,
            "complete_fusion_impact_closure_verified":False,"parent_choice_verified":False}
    return {**result,"proof_sha256":_hash(result)}

def _conditional_fixed_parent_rank(child_id,parent_id,rows,cut):
    """Prove ranking only over observed fixed actual geometries/roles.

    Every observed same-role overlapping MN/W1 alternative is enumerated,
    including locally unresolved ones. A grade-5 known parent with strictly
    larger overlap beats even their universal upper bound of five stars.
    No tie-break assumption, omitted-raw-role or impact-closure guarantee.
    """
    if parent_id not in rows or child_id not in rows:return None
    child,parent=rows[child_id],rows[parent_id]
    if (child["timeframe"] not in ("D1","H4") or child.get("actual_parent_id")!=parent_id
            or parent["timeframe"] not in ("MN","W1") or child["kind"]!=parent["kind"]
            or child.get("local_ledger_verified") is not True or child.get("local_rating_exact") is not True
            or parent.get("conditional_rating_max_verified") is not True
            or not parent.get("conditional_rating_max_witnesses")):return None
    overlap=_overlap(child["bounds"],parent["bounds"])
    if overlap<=0:return None
    candidates=[]
    for k,v in sorted(rows.items()):
        if v["timeframe"] not in ("MN","W1") or v["kind"]!=child["kind"]:continue
        ov=_overlap(child["bounds"],v["bounds"])
        if ov<=0:continue
        if k!=parent_id and ov>=overlap:return None
        candidates.append({"zone_id":k,"overlap":ov,"rating_ceiling":5.,
                           "local_geometry_member_digest":_hash([v["bounds"],v["kind"],v["constituents"]])})
    if not any(r["zone_id"]==parent_id for r in candidates):return None
    result={"condition":"OBSERVED_ACTUAL_FIXED_GEOMETRIES_AND_ROLES_ONLY",
            "as_of":str(cut),"child_zone_id":child_id,"parent_zone_id":parent_id,
            "child_geometry_member_digest":_hash([child["bounds"],child["kind"],child["constituents"]]),
            "parent_overlap":overlap,"parent_rating":5.,
            "parent_max_witness_digests":tuple(w["proof_sha256"] for w in parent["conditional_rating_max_witnesses"]),
            "observed_overlapping_candidates":tuple(candidates),
            "complete_fusion_impact_closure_verified":False,"unconditioned_parent_choice_verified":False}
    return {**result,"proof_sha256":_hash(result)}

def audit_full_fused_candidate_roles(frames,finest,cutoff,detected,*,instrument_id,
                                     synthetic_gap_scope=None,mechanical_gap_reviews=None,scope_zone_id=None,availability_cutoff=None):
    """Audit actual full fused membership, roles and full independent ledgers.

    Complete rows require every constituent independently qualified and
    every same-role event mapped. Ratings/link exactness are separately
    contingent on all relevant current actual parent competitors. This
    does not certify unknown raw candidates omitted by the detector.
    """
    cut=_stamp(cutoff);used={t:f.loc[:cut] for t,f in frames.items()};fin=finest.loc[:cut]
    review=review_automatic_structure(used,cut,instrument_id=instrument_id,event_frame=fin,detected=detected,synthetic_gap_scope=synthetic_gap_scope,availability_cutoff=availability_cutoff)
    if not review.proof_bound() or not review.raw_geometry_complete:raise ValueError("raw independent review incomplete")
    raw={(t,z.zone_id):z for t,methods in detected["raw_method_evidence"].items() for m,zs in methods.items() for z in zs}
    receipts={(r["timeframe"],r["zone_id"]):r for r in review.candidate_receipts}
    if len(receipts)!=len(review.candidate_receipts) or set(receipts)!=set(raw):raise ValueError("raw receipt identity mismatch")
    if any(receipts[k]["raw_digest"]!=digest(asdict(z)) for k,z in raw.items()):raise ValueError("raw receipt digest mismatch")
    from .reaction_ledger_transport import VERSION
    version=detected["strategy_candidate_view"].get("reaction_ledger_version")
    if version not in (None,VERSION):raise ValueError("UNKNOWN_FUSED_REACTION_LEDGER_VERSION")
    full_mode=version==VERSION;full_members={} if full_mode else None
    candidates={};pre={};atrs={};expected={};member_map={};method_receipts={};arrays={};points={}
    for t,f in used.items():
        ind=compute_indicators(f);atrs[t]=float(ind.atr20.iloc[-1]);arrays[t]=_tr_atr(f);_,points[t]=oracle(f,t,include_points=True)
        current={} if full_mode else None
        candidates[t],method_receipts[t]=_automatic_candidates(f,t,ind,production_pivots(f,t),mechanical_gap_reviews or {},full_reaction_sink=current)
        if full_mode:full_members[t]=current
        zz,mm,_=_fuse_automatic(f,t,atrs[t],candidates[t],full_reaction_ledgers=current);pre[t]=(zz,mm)
        expected.update(independently_fuse_candidate_period(candidates[t],f,t,atrs[t],cut,full_member_ledgers=current,
                         raw_bases={k:z for (tf,k),z in raw.items() if tf==t})[0])
        member_map.update({(t,z.zone_id):z for z in candidates[t]})
    fa=audit_candidate_fusion(candidates,used,fin,atrs,cut,detected,pre,full_member_ledgers=full_members)
    from .period_scope import detector_scope_matches
    if fa["status"]!="MATCH" or not detector_scope_matches(detected,tuple(used),method_receipts):raise ValueError("actual fusion mismatch")
    actual={z.zone_id:z for zs in detected["zones"].values() for z in zs}
    output={};ledgers={};local_ratings={}
    # Targeted only: new evidence observations are relevant to the chosen
    # actual child and actual parent; they never alter detector membership,
    # current role or rating. Avoid bulk auxiliary historical scans.
    post_cross_zones=set()
    if scope_zone_id is not None and scope_zone_id in actual:
        post_cross_zones.add(scope_zone_id)
        if actual[scope_zone_id].parent_zone_id:post_cross_zones.add(actual[scope_zone_id].parent_zone_id)
    for zid,cluster in expected.items():
        z=actual[zid];t=z.timeframe;members=[member_map[(t,k)] for k in cluster["constituents"]]
        from .fusion_audit import independent_basis_recency_key
        basis_keys={q.zone_id:independent_basis_recency_key(q,used[t],raw=raw[(t,q.zone_id)],arrays=arrays[t]) for q in members}
        recent=sorted(members,key=lambda q:basis_keys[q.zone_id],reverse=True)[:5]
        member_proofs=[];eligible_events={};member_ledgers={}
        for member in members:
            r=receipts[(t,member.zone_id)];source=raw[(t,member.zone_id)];m=r["method"]
            role_ok=False;reason=None
            if m=="horizontal":
                role_ok=r["disposition"]=="VERIFIED_HORIZONTAL" and r["role_status"]=="VALID" and r["current_role"]==member.kind
            elif m=="fibonacci":
                # Exact nearby same-role independently valid horizontal member
                # and no unresolved/opposite nearby horizontal candidate.
                def dist(q):return max(0.,q["geometry"][0]-source.zone_upper,source.zone_lower-q["geometry"][1])
                nearby=[q for (tf,_),q in receipts.items() if tf==t and q["method"]=="horizontal" and q["disposition"]!="EXCLUDED_THIS_CUTOFF" and dist(q)<=.25*atrs[t]]
                role_ok=bool(nearby) and all(q["disposition"]=="VERIFIED_HORIZONTAL" and q["current_role"]==member.kind for q in nearby) and any(q["zone_id"] in cluster["constituents"] for q in nearby)
                if not role_ok:reason="FIBONACCI_DIRECTIONAL_ADJUNCT_UNVERIFIED"
            else:
                role_ok=r["disposition"]=="VERIFIED_AUXILIARY" and r["current_role"]==member.kind
                if m=="impulse_origin" and not _impulse_independent_role_or_exclusion_verified(r):
                    role_ok=False;reason="IMPULSE_INDEPENDENT_ROLE_OR_EXCLUSION_UNPROVED"
                if m=="density":
                    # Neutral density may be an independently evidenced Ch29 barrier,
                    # but the newly approved auxiliary role is research only.
                    # No authenticated formal directional conversion producer exists.
                    role_ok=False;reason="DENSITY_NEUTRAL_NOT_DIRECTIONAL_SR"
            if not role_ok:
                member_proof={"zone_id":member.zone_id,"method":m,"role":member.kind,"status":"UNKNOWN",
                    "reason":reason or "MEMBER_ROLE_UNVERIFIED","raw_receipt_sha256":_hash(r)}
                if zid in post_cross_zones and m in ("impulse_origin","trendline","channel"):
                    if m=="impulse_origin":
                        # Legacy post-cross helper starts from threshold
                        # recognition, not approved completion/known clock.
                        # Preserve historical diagnostics, but do not emit new
                        # versions from the obsolete chronology.
                        member_proof["post_cross_evidence_status"]="IMPULSE_POST_COMPLETION_RETEST_REPLAY_NOT_WIRED"
                    elif availability_cutoff is None:
                        post=audit_auxiliary_post_cross_evidence(used[t],fin,source,m,as_of=cut,instrument_id=instrument_id)
                        member_proof["post_cross_evidence"]=asdict(post)
                        member_proof["post_cross_evidence_sha256"]=_hash(asdict(post))
                    else:
                        # Existing historical post-cross helper dates the
                        # evidence by nominal closes, not actual observed
                        # source revisions. Do not retroactively claim known time.
                        member_proof["post_cross_evidence_status"]="ACTUAL_HISTORICAL_KNOWN_TIME_UNPROVED"
                member_proofs.append(member_proof)
                continue
            ledger,why=_member_ledger(used[t],fin,member,source,r,points[t],arrays[t],actual=availability_cutoff is not None and not str(instrument_id).startswith("SYNTHETIC_"))
            if ledger is None:
                member_proofs.append({"zone_id":member.zone_id,"method":m,"role":member.kind,"status":"UNKNOWN","reason":why[0],"raw_receipt_sha256":_hash(r)})
                continue
            member_ledgers[member.zone_id]=ledger
            member_proofs.append({"zone_id":member.zone_id,"method":m,"role":member.kind,"status":"VERIFIED",
                "raw_receipt_sha256":_hash(r),"full_event_ids":tuple(eid for eid,_ in ledger),"full_test_count":len(ledger)})
        complete=len(member_ledgers)==len(members)
        row={"zone_id":zid,"timeframe":t,"kind":z.kind,"bounds":cluster["bounds"],"constituents":cluster["constituents"],
             "member_proofs":tuple(member_proofs),"actual_parent_id":z.parent_zone_id,"all_actual_members_verified":complete,"local_ledger_verified":False,
             "local_stars":None,"local_rating_exact":False,"parent_rating_exact":False,"parent_link_exact":False,
             "basis_clock_definition":"SECTION-12.8-RECENCY-A-FROZEN-20261224.1",
             "candidate_recency_clock_only":tuple((q.zone_id,str(basis_keys[q.zone_id][0])) for q in recent),
             "actual_historical_basis_first_known_verified":False}
        # Candidate clocks remain diagnostic if any member's current role or
        # independence is not proven. Historical actual first availability
        # is not inferred from a raw bar date or nominal reconstruction.
        if complete:
            for member in recent:
                for eid,rr in member_ledgers[member.zone_id]:
                    old=eligible_events.get(eid)
                    if old and old.anchor_idx!=rr.anchor_idx:raise ValueError("same-period event identity conflict")
                    if old is None or rr.reaction_atr>old.reaction_atr:eligible_events[eid]=rr
            keep={}
            for eid,rr in sorted(eligible_events.items(),key=lambda item:(item[1].anchor_idx,item[0])):
                if not keep or rr.anchor_idx-max(v.anchor_idx for v in keep.values())>=5:keep[eid]=rr
            independent_count=len(keep);rating=_local_stars(t,independent_count)
            actual_ids=set(detected["reaction_identity"]["event_ids"].get(zid,()))
            expected_ids={eid for eid,rr in sorted(keep.items(),key=lambda x:(x[1].anchor_idx,x[0]))[-5:]}
            ledger_exact=(independent_count==z.test_count and actual_ids==expected_ids and _same_float(z.reaction_atr,max((rr.reaction_atr for rr in keep.values()),default=None)))
            if full_mode:
                ledger_exact=ledger_exact and set(detected["reaction_identity"]["full_event_ids"].get(zid,()))==set(keep)
            if ledger_exact:
                for rr in z.reactions:
                    eid=_event_identity(used[t],fin,z.kind,rr)
                    if eid not in expected_ids or _stamp(keep[eid].anchor_at)!=_stamp(rr.anchor_at) or not _same_float(keep[eid].reaction_atr,rr.reaction_atr):
                        ledger_exact=False;break
            row.update(local_ledger_verified=ledger_exact,full_test_count=independent_count,
                       full_event_ledger=tuple((eid,str(rr.anchor_at),rr.reaction_atr) for eid,rr in keep.items()),
                       recent_evidence_ids=tuple(q.zone_id for q in recent),local_stars=rating,
                       local_rating_exact=ledger_exact and rating==cluster["local_stars"])
            if ledger_exact:ledgers[zid]=keep;local_ratings[zid]=rating
        output[zid]=row
    # Cross-period exactness requires every relevant actual counterpart with
    # possible overlap/near upgrade to have complete verified local ledger.
    ratings=dict(local_ratings);rating_complete={k:True for k in ratings};max_witnesses=defaultdict(list)
    mn=[k for k,v in output.items() if v["timeframe"]=="MN"]
    w1=[k for k,v in output.items() if v["timeframe"]=="W1"]
    for a in mn:
        for b in w1:
            x,y=output[a],output[b]
            if x["kind"]!=y["kind"]:continue
            overlap=_overlap(x["bounds"],y["bounds"]);gap=max(0.,x["bounds"][0]-y["bounds"][1],y["bounds"][0]-x["bounds"][1])
            if overlap<.5 and gap>atrs["W1"]:continue
            if a not in ledgers or b not in ledgers:
                for k in (a,b):
                    if k in rating_complete:rating_complete[k]=False
                continue
            union=dict(ledgers[a])
            for eid,rr in ledgers[b].items():
                if eid not in union or rr.reaction_atr>union[eid].reaction_atr:union[eid]=rr
            if not ledgers[a] or not ledgers[b]:continue
            strong=any(_stamp(rr.anchor_at)>=cut-pd.DateOffset(months=12) and rr.reaction_atr>=1.5 for rr in union.values())
            grade=5. if overlap>=.5 and len(union)>=3 and strong else 4.5 if overlap>=.5 and len(union)>=2 else 4. if gap<=atrs["W1"] else 0.
            ratings[a]=max(ratings[a],grade);ratings[b]=max(ratings[b],grade)
            if grade==5.:
                witness=_conditional_max_rating_pair(a,b,output,ledgers,cut)
                if witness is not None:
                    max_witnesses[a].append(witness);max_witnesses[b].append(witness)
    for zid,row in output.items():
        z=actual[zid]
        row["parent_rating_exact"]=bool(zid in ratings and rating_complete[zid] and ratings[zid]==z.zone_stars)
        row["independently_calculated_rating"]=ratings.get(zid) if rating_complete.get(zid) else None
        # Explicit conditional scalar diagnostic; never changes the
        # unconditioned rating, parent or formal scope gate.
        row["conditional_rating_max_verified"]=bool(max_witnesses.get(zid))
        row["conditional_rating_max_witnesses"]=tuple(max_witnesses.get(zid,()))
    for zid,row in output.items():
        z=actual[zid]
        row["conditional_fixed_parent_rank_verified"]=False
        row["conditional_fixed_parent_rank_witness"]=None
        if row["timeframe"] not in ("D1","H4") or not row["local_ledger_verified"]:continue
        rank_witness=_conditional_fixed_parent_rank(zid,z.parent_zone_id,output,cut)
        row["conditional_fixed_parent_rank_verified"]=rank_witness is not None
        row["conditional_fixed_parent_rank_witness"]=rank_witness
        alternatives=[k for k in mn+w1 if output[k]["kind"]==row["kind"] and _overlap(output[k]["bounds"],row["bounds"])>0]
        if any(not output[k]["parent_rating_exact"] for k in alternatives):continue
        qualifying=[k for k in alternatives if ratings[k]>=3.5 and ledgers[k]]
        chosen=max(qualifying,key=lambda k:(ratings[k],_overlap(output[k]["bounds"],row["bounds"]),len(ledgers[k]),k)) if qualifying else None
        row["parent_link_exact"]=chosen==z.parent_zone_id and (chosen is None or ratings[chosen]==z.parent_stars)
        row["independent_parent_id"]=chosen
    from .auxiliary_relation_audit import audit_auxiliary_relations
    auxiliary_relations=audit_auxiliary_relations(frames=used,raw=raw,receipts=receipts,rows=output,
        points=points,atrs=atrs,cutoff=cut,review_sha256=review.proof_digest,
        prefix_sha256=review.prefix_digest,instrument_id=instrument_id)
    result={"status":"INDEPENDENT_ACTUAL_FULL_MEMBER_AUDIT_ONLY","formal_eligible":False,"obstacle_set_verified":False,
            "instrument_id":instrument_id,"as_of":str(cut),"prefix_sha256":review.prefix_digest,"review_sha256":review.proof_digest,
            "detector_snapshot_digest":detected["strategy_candidate_view"]["snapshot_digest"],
            "actual_fusion_sha256":fa["actual_sha256"],"rows":output,"auxiliary_relation_audit":auxiliary_relations,
            "raw_geometry_complete":review.raw_geometry_complete,"method_result_count":len(review.method_results),
            "raw_unresolved_candidate_roles":len(review.unresolved_obstacle_candidates),
            "raw_omitted_candidate_roles_unresolved":sum(r["disposition"]=="UNKNOWN" and k not in member_map for k,r in receipts.items()),
            "scope":"Current actual detector membership only; omitted raw-method roles and complete obstacle qualification remain unresolved."}
    if scope_zone_id is not None:
        post=[m["post_cross_evidence"] for row in output.values() for m in row["member_proofs"] if "post_cross_evidence" in m]
        result["post_cross_evidence_summary"]={"audited_unknown_auxiliary_members":len(post),
            "immutable_evidence_versions":sum(len(x["versions"]) for x in post),
            "current_retest_evidence_only_versions":sum(s["state"]=="RETEST_EVIDENCE_ONLY" for x in post for s in x["current_version_states"]),
            "new_auxiliary_role_versions_promoted":0,"scope":"chosen actual child and actual parent only"}
        result["scope_audit"]=audit_full_fusion_impact_scope(receipts,output,atrs,scope_zone_id,
          raw_geometry_complete=review.raw_geometry_complete,method_result_count=len(review.method_results),instrument_id=instrument_id)
    if availability_cutoff is not None:result["availability_cutoff"]=review.availability_cutoff
    if full_mode:result["reaction_ledger_version"]=VERSION
    result["proof_sha256"]=_hash(result)
    return result

def build_full_influence_graph(receipts,rows,atrs):
    """Necessary conservative influence components of all seven raw methods.

    Receipts and full rows must originate from the independently recomputed
    same-prefix reviewer/full member audit. This pure graph is not a signer.
    Unknown roles occupy both sides. Intra-period edges are a provable
    superset of possible split/merge chains (component center gap <= ATR).
    Entire overwidth raw envelopes remain unresolved; their possible
    narrower influence conservatively joins nearby components without
    slicing or claiming exclusion. MN/W1 same-role rating edges use
    envelope gap <= W1 ATR. No D1/H4
    child-selection edges here: the specific scope adds them as needed.
    """
    member_proofs={}
    for zid,row in rows.items():
        for member in row["member_proofs"]:
            key=(row["timeframe"],member["zone_id"])
            if key in member_proofs or key not in receipts:raise ValueError("DUPLICATE_OR_MISSING_ACTUAL_MEMBER_RECEIPT")
            if member["raw_receipt_sha256"]!=_hash(receipts[key]):raise ValueError("ACTUAL_MEMBER_RECEIPT_HASH_MISMATCH")
            member_proofs[key]=(zid,member)
    graph_inputs=defaultdict(list);exclusions={};overwidth_keys=set()
    for key,r in receipts.items():
        tf,zid=key
        if r["timeframe"]!=tf or r["zone_id"]!=zid or tf not in atrs:raise ValueError("RAW_SCOPE_IDENTITY_MISMATCH")
        lo,hi=map(float,r["geometry"])
        if not all(math.isfinite(v) for v in (lo,hi)) or hi<lo:raise ValueError("RAW_SCOPE_GEOMETRY_INVALID")
        mp=member_proofs.get(key);m=None if mp is None else mp[1]
        impulse_unproved=r.get("method")=="impulse_origin" and not _impulse_independent_role_or_exclusion_verified(r)
        density_unproved=r.get("method")=="density"
        if not (impulse_unproved or density_unproved) and r["disposition"]=="EXCLUDED_THIS_CUTOFF" and mp is None:
            exclusions[key]=("SECTION_12_4_COMPLETE_PUSH_NOT_YET_KNOWN" if r["method"]=="impulse_origin"
                else "INDEPENDENT_CUTOFF_EXCLUSION");continue
        if r["method"]=="impulse_origin" and not impulse_unproved and mp is not None:
            raise ValueError("UNFINISHED_IMPULSE_USED_IN_ACTUAL_FUSION")
        if not independent_represented_span_within(lo,hi,atrs[tf]):
            if mp is not None:raise ValueError("OVERWIDTH_RAW_MEMBER_IN_ACTUAL_CLUSTER")
            # §12.8 caps the merged width, not raw obstacle existence.
            # A single raw geometry wider than ATR cannot be merged
            # unchanged, but no rule licenses slicing or declaring it no
            # influence. Retain the whole envelope as unresolved.
            overwidth_keys.add(key)
        # A verified actual supplemental role may resolve an originally
        # unknown raw Fibonacci role. Otherwise never invent direction.
        if impulse_unproved or density_unproved:
            # Completion/retest research role or stale directional/exclusion
            # label cannot narrow either formal fusion influence hypothesis.
            roles=("support","resistance")
        elif m is not None and m["status"]=="VERIFIED" and m["role"] in ("support","resistance") and r["disposition"]!="EXCLUDED_THIS_CUTOFF":
            roles=(m["role"],)
        elif r["disposition"] in ("VERIFIED_HORIZONTAL","VERIFIED_CONVERTED","VERIFIED_AUXILIARY") and r["current_role"] in ("support","resistance"):
            roles=(r["current_role"],)
            # Contradictory actual use cannot disappear from the graph.
            if m is not None and m["role"] not in roles:roles=("support","resistance")
        else:roles=("support","resistance")
        if key in overwidth_keys:roles=("support","resistance")
        graph_inputs[tf].append((key,lo,hi,roles))
    initial={}
    for tf in atrs:
        for (key,role),(members,bounds) in _candidate_influence_components(graph_inputs[tf],atrs[tf]).items():
            nid=_hash([tf,role,members])
            initial[nid]={"timeframe":tf,"role":role,"members":members,"bounds":bounds,"overwidth_members":()}
        for key,lo,hi,roles in graph_inputs[tf]:
            if key not in overwidth_keys:continue
            for role in roles:
                nid=_hash([tf,role,(key,),"overwidth"])
                initial[nid]={"timeframe":tf,"role":role,"members":(key,),"bounds":(lo,hi),"overwidth_members":(key,)}
    # An overwidth raw range cannot merge unchanged. Until an independently
    # narrower qualification/exclusion exists, any possible narrower piece
    # inside its range could affect a same-role nearby admissible component.
    # Envelope gap <= ATR is a conservative necessary upper bound. Connect
    # whole unresolved range; never truncate or actually split raw geometry.
    wide_edges={nid:set() for nid in initial}
    for a,x in initial.items():
        if not x["overwidth_members"]:continue
        for b,y in initial.items():
            if a==b or x["timeframe"]!=y["timeframe"] or x["role"]!=y["role"]:continue
            gap=max(0.,x["bounds"][0]-y["bounds"][1],y["bounds"][0]-x["bounds"][1])
            if gap<=atrs[x["timeframe"]]:wide_edges[a].add(b);wide_edges[b].add(a)
    nodes={};by_key={};visited=set()
    for nid in sorted(initial):
        if nid in visited:continue
        group={nid};todo=[nid];visited.add(nid)
        while todo:
            for nxt in wide_edges[todo.pop()]:
                if nxt not in visited:visited.add(nxt);group.add(nxt);todo.append(nxt)
        xs=[initial[k] for k in group];tf=xs[0]["timeframe"];role=xs[0]["role"]
        members=tuple(sorted({k for x in xs for k in x["members"]}))
        wide=tuple(sorted({k for x in xs for k in x["overwidth_members"]}))
        bounds=(min(x["bounds"][0] for x in xs),max(x["bounds"][1] for x in xs))
        mid=_hash([tf,role,members])
        nodes[mid]={"timeframe":tf,"role":role,"members":members,"bounds":bounds,"overwidth_members":wide}
        for key in members:by_key[(key,role)]=mid
    adj={k:set() for k in nodes}
    mn=[k for k,v in nodes.items() if v["timeframe"]=="MN"];w1=[k for k,v in nodes.items() if v["timeframe"]=="W1"]
    for a in mn:
        for b in w1:
            x,y=nodes[a],nodes[b]
            if x["role"]!=y["role"]:continue
            gap=max(0.,x["bounds"][0]-y["bounds"][1],y["bounds"][0]-x["bounds"][1])
            if gap<=atrs["W1"]:adj[a].add(b);adj[b].add(a)
    return {"nodes":nodes,"component_by_member_role":by_key,"adjacency":{k:tuple(sorted(v)) for k,v in adj.items()},
            "exclusions":exclusions,"member_proofs":member_proofs,"overwidth_keys":tuple(sorted(overwidth_keys))}

def audit_full_fusion_impact_scope(receipts,rows,atrs,scope_zone_id,*,raw_geometry_complete,method_result_count,instrument_id=None):
    """Close relevant raw/fused influence transitively, not global irrelevance.

    All raw method geometries must be independently accounted for, all
    reachable role hypotheses resolved, and every relevant *actual* cluster
    member/ledger/rating independently verified. A verified omitted raw
    candidate is NOT an exclusion. Only disconnected possible components
    may remain unknown outside this selected candidate's scope.
    """
    out={"scope_zone_id":scope_zone_id,"complete_method_qualifications_verified":False,
         "complete_fusion_impact_closure_verified":False,"reasons":[],
         "relevant_raw_keys":(),"unresolved_relevant":(),"unresolved_outside_scope":(),
         "relevant_actual_cluster_ids":(),"incomplete_relevant_actual_clusters":()}
    from .period_scope import configured_etf_scope,ETF,FOUR
    from .calculation import METHODS
    expected_periods=ETF if configured_etf_scope(instrument_id) is not None else FOUR
    expected_methods=len(expected_periods)*len(METHODS)
    if not raw_geometry_complete or method_result_count!=expected_methods or set(atrs)!=set(expected_periods) or scope_zone_id not in rows:
        out["reasons"].append(f"EXACT_{expected_methods}_METHOD_GEOMETRY_OR_SCOPE_MISSING");return out
    # Keep conservative alternate-envelope influence in both instrument scopes.
    from .decision_impact import build_decision_influence_graph
    g=build_decision_influence_graph(receipts,rows,atrs)
    nodes=g["nodes"];by=g["component_by_member_role"];mp=g["member_proofs"]
    target=rows[scope_zone_id]
    if target["timeframe"] not in ("D1","H4"):
        out["reasons"].append("EXECUTION_SCOPE_REQUIRED");return out
    # Independent actual parent proof explicitly identifies selection.
    parent_id=target.get("actual_parent_id")
    if parent_id is None or parent_id not in rows:
        out["reasons"].append("ACTUAL_PARENT_SCOPE_MISSING");return out
    parent=rows[parent_id]
    if parent["timeframe"] not in ("MN","W1") or parent["kind"]!=target["kind"]:
        out["reasons"].append("ACTUAL_PARENT_SCOPE_ROLE_MISMATCH");return out
    seeds=set();child_nodes=set()
    for row in (target,parent):
        for zid in row["constituents"]:
            key=(row["timeframe"],zid);nid=by.get((key,row["kind"]))
            if nid is None:out["reasons"].append("SCOPE_CONSTITUENT_COMPONENT_MISSING");return out
            seeds.add(nid)
            if row is target:child_nodes.add(nid)
    if len(child_nodes)!=1:
        out["reasons"].append("ACTUAL_CHILD_SPLIT_ACROSS_POSSIBLE_COMPONENTS");return out
    # Any higher candidate component potentially overlapping the whole child
    # component can change selected parent; include all such alternatives.
    child=nodes[next(iter(child_nodes))]
    for nid,node in nodes.items():
        if node["timeframe"] in ("MN","W1") and node["role"]==child["role"] and max(node["bounds"][0],child["bounds"][0])<=min(node["bounds"][1],child["bounds"][1]):
            seeds.add(nid)
    # §13.1 uses pairwise MN/W1 *local* reactions and geometry. The
    # counterpart's cross-period upgraded star is not an input to a seed's
    # grade (independent_parent_ratings and the full local ledger review
    # both take max of direct pair grades). Cross-period adjacency must
    # therefore not be transitively traversed. Each node already contains
    # the full same-period possible split/merge and overwidth influence
    # component. Every possible parent competitor is a seed; require its
    # direct rating counterparts' complete LOCAL geometry/role/ledger.
    rating_seeds={n for n in seeds if nodes[n]["timeframe"] in ("MN","W1")}
    reached=set(seeds)|{other for nid in rating_seeds for other in g["adjacency"][nid]}
    relevant={k for nid in reached for k in nodes[nid]["members"]}
    def reason(key):
        r=receipts[key];proof=mp.get(key)
        if key in g["exclusions"]:return None
        if key in g["overwidth_keys"]:
            from .density_width_evidence import density_grid_representation_discrepancy,REASON
            if density_grid_representation_discrepancy(r,atrs[key[0]]):return REASON
            return "OVERWIDTH_RAW_CANDIDATE_INFLUENCE_UNRESOLVED"
        # The graph deliberately retains impulse geometry in both possible
        # directions. Its closure status must apply the SAME formal gate:
        # a stale descriptive VERIFIED member (or a research-only role)
        # cannot resolve the missing independent formal role/registry proof.
        if r.get("method")=="impulse_origin" and not _impulse_independent_role_or_exclusion_verified(r):
            return "IMPULSE_INDEPENDENT_ROLE_OR_EXCLUSION_UNPROVED"
        if r.get("method")=="density":
            return "DENSITY_INDEPENDENT_FORMAL_ROLE_OR_EXCLUSION_UNPROVED"
        if proof is None:return "UNRESOLVED_OR_OMITTED_RELEVANT_RAW_CANDIDATE"
        if r["disposition"]=="EXCLUDED_THIS_CUTOFF":return "EXCLUDED_RAW_CANDIDATE_USED_IN_ACTUAL_FUSION"
        if proof[1]["status"]!="VERIFIED":return proof[1].get("reason") or "MEMBER_ROLE_OR_LEDGER_UNVERIFIED"
        return None
    unresolved=tuple((k,reason(k)) for k in sorted(relevant) if reason(k))
    outside=tuple((k,reason(k)) for k in sorted(set(receipts)-relevant) if reason(k))
    actual_ids={mp[k][0] for k in relevant if k in mp}
    incomplete=[]
    for zid in sorted(actual_ids):
        row=rows[zid]
        if not all(row.get(f) is True for f in ("all_actual_members_verified","local_ledger_verified","local_rating_exact")):
            incomplete.append(zid);continue
        if row["timeframe"] in ("MN","W1"):
            # A possible selected/competing parent needs its cross-period
            # rating; a direct non-seed counterpart supplies local ledger
            # only. Do not require that counterpart's unrelated upgraded
            # rating (which would reintroduce non-existent feedback).
            own_nodes={by.get(((row["timeframe"],k),row["kind"])) for k in row["constituents"]}
            if None in own_nodes:
                incomplete.append(zid);continue
            if own_nodes&rating_seeds and row.get("parent_rating_exact") is not True:incomplete.append(zid)
    out.update(relevant_raw_keys=tuple(sorted(relevant)),unresolved_relevant=unresolved,
               unresolved_outside_scope=outside,relevant_actual_cluster_ids=tuple(sorted(actual_ids)),
               incomplete_relevant_actual_clusters=tuple(incomplete),component_ids=tuple(sorted(reached)),
               exact_raw_exclusion_count=len(g["exclusions"]),
               overwidth_relevant_keys=tuple(sorted(set(g["overwidth_keys"])&relevant)),
               overwidth_outside_scope=tuple(sorted(set(g["overwidth_keys"])-relevant)),
               component_graph_sha256=_hash({"nodes":nodes,"adjacency":g["adjacency"]}),
               complete_method_qualifications_verified=not unresolved,
               complete_fusion_impact_closure_verified=not unresolved and not incomplete)
    if unresolved:out["reasons"].append("RELEVANT_RAW_METHOD_ROLE_OR_OMITTED_CANDIDATE_UNRESOLVED")
    if incomplete:out["reasons"].append("RELEVANT_ACTUAL_FUSION_LEDGER_OR_RATING_UNVERIFIED")
    return out
