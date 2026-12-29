"""Independent §12.3/12.7 typed geometry/relationship diagnostics.

Called only inside the same-prefix full member audit after every raw method
geometry and identity has been independently matched. A known relationship
is not a directional role, a fused member qualification or a formal proof.
"""
from .fusion_audit import _hash,_stamp
import math

def audit_auxiliary_relations(*,frames,raw,receipts,rows,points,atrs,cutoff,review_sha256,prefix_sha256,instrument_id):
    cut=_stamp(cutoff);relations=[];neutral=[]
    for key,z in sorted(raw.items()):
        tf,zid=key;r=receipts[key];method=r["method"]
        if method not in ("density","fibonacci"):continue
        f=frames[tf];a=atrs[tf]
        if not (math.isfinite(a) and a>0):raise ValueError("invalid ATR")
        if _stamp(z.confirmed_at)>cut or _stamp(z.confirmed_at)!=_stamp(r["raw_confirmed_at"]):raise ValueError("future or mismatched raw auxiliary")
        common={"instrument_id":instrument_id,"timeframe":tf,"raw_zone_id":zid,
                "as_of":str(cut),"prefix_sha256":prefix_sha256,"review_sha256":review_sha256,
                "raw_receipt_sha256":_hash(r),"raw_geometry":r["geometry"],"raw_confirmed_at":r["raw_confirmed_at"],
                "directional_member_verified":False,"formal_eligible":False}
        if method=="density":
            dates=tuple(z.anchor_dates);indices=tuple(f.index.get_loc(t) for t in dates)
            eligible=(r["disposition"]=="VERIFIED_AUXILIARY" and r["current_role"]=="both"
                      and r["basis"]=="AUDITED_HISTORICAL_DENSITY_BOTH_ROLES"
                      and len(set(indices))>=6 and all(len(f)-20<=i<len(f) for i in indices)
                      and z.zone_upper-z.zone_lower<=a+1e-12
                      and all(z.zone_lower<=float(f.close.iloc[i])<z.zone_upper for i in indices))
            if not eligible:continue
            payload={**common,"kind":"NEUTRAL_HISTORICAL_DENSITY_BARRIER","verified_geometry":True,
                     "observed_close_count":len(indices),"anchor_dates":tuple(str(x) for x in dates),
                     "anchor_sha256":_hash([str(x) for x in dates]),
                     "directional_role":None,"eligible_obstacle_roles":("support","resistance"),
                     "creates_independent_tests":False,"full_influence_closed":False}
            neutral.append({**payload,"proof_sha256":_hash(payload)})
            continue
        # Fib geometry was matched globally; reconstruct the specific
        # two opposite confirmed pivots and allowed ratio independently.
        p=points[tf]
        if len(p)<2:continue
        x,y=p[-2:]
        if x[1]==y[1] or tuple(f.index[i] for i in (x[0],y[0]))!=tuple(z.anchor_dates) or z.zone_lower!=z.zone_upper:continue
        ratio=[v for v in (.382,.5,.618,.786) if math.isclose(y[2]+(x[2]-y[2])*v,z.zone_lower,rel_tol=1e-12,abs_tol=1e-12)]
        if len(ratio)!=1:continue
        near=[];witnesses=[]
        for qid,q in sorted(rows.items()):
            if q["timeframe"]!=tf:continue
            lo,hi=q["bounds"];distance=max(0.,lo-z.zone_upper,z.zone_lower-hi)
            if distance>.25*a:continue
            exact=bool(all(q.get(k) is True for k in ("all_actual_members_verified","local_ledger_verified","local_rating_exact"))
                       and q.get("full_test_count",0)>0 and q["kind"] in ("support","resistance")
                       and zid not in q["constituents"])
            # Cross-cluster proof is noncircular; same-cluster local proof
            # requires a separately reconstructed pre-supplement region.
            exact=exact and any(m["method"]!="fibonacci" and m["status"]=="VERIFIED" for m in q["member_proofs"])
            item={"zone_id":qid,"role":q["kind"],"distance_atr":distance/a,
                  "local_exact_confirmed_region":exact,"actual_member":zid in q["constituents"],
                  "whole_union_width_atr":(max(hi,z.zone_upper)-min(lo,z.zone_lower))/a,
                  "would_extend_existing_geometry":z.zone_lower<lo or z.zone_upper>hi,
                  "zone_local_evidence_sha256":_hash([q["bounds"],q["kind"],q["constituents"],q.get("full_event_ledger")])}
            near.append(item)
            if exact:witnesses.append(item)
        if not witnesses:continue
        payload={**common,"kind":"VERIFIED_FIBONACCI_SUPPLEMENT_RELATION","verified_geometry":True,
                 "ratio":ratio[0],"anchor_dates":tuple(str(v) for v in z.anchor_dates),
                 "confirmed_anchor_indices":(x[0],y[0]),"nearby_observed_regions":tuple(near),
                 "confirmed_region_witnesses":tuple(witnesses),
                 "standalone_high_grade_eligible":False,"creates_independent_tests":False,
                 "changes_actual_membership":False,"full_influence_closed":False}
        relations.append({**payload,"proof_sha256":_hash(payload)})
    result={"status":"INDEPENDENT_TYPED_AUXILIARY_RELATIONS_ONLY","instrument_id":instrument_id,
            "as_of":str(cut),"review_sha256":review_sha256,"prefix_sha256":prefix_sha256,
            "fib_supplement_relations":tuple(relations),"neutral_density_barriers":tuple(neutral),
            "full_influence_closed":False,"formal_eligible":False}
    return {**result,"proof_sha256":_hash(result)}
