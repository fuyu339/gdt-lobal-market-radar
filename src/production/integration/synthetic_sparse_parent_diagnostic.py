"""Bounded W1/MN raw parent evidence audit on the unchanged sparse fixture.

No waveform retuning or candidate promotion. Distinguish role/availability
failure from ambiguous finest-source extremum identity.
"""
import argparse,hashlib,json
from pathlib import Path
from dataclasses import asdict
from collections import Counter
from src.production.__main__ import clean
from src.production.integration.synthetic_pipeline import LANE
from src.production.integration.synthetic_sparse_scenario import sparse_raw,_event_source
from src.production.integration.synthetic_scenarios import _frames_from_raw
from src.production.structure import production_pivots,_reaction
from src.production.structure.automatic import _automatic_candidates,_fuse_automatic
from src.production.structure.role_audit import audit_horizontal_role
from src.production.structure.event_identity import identify_event
from src.production.structure.reviewer import _tr_atr,_verify_reaction
from src.indicators import compute_indicators


def run():
    raw=sparse_raw();source_meta=_event_source(raw);frames=_frames_from_raw(raw);cut=raw.index[-1];periods={}
    for tf in ("MN","W1"):
        f=frames[tf];ind=compute_indicators(f);pivots=production_pivots(f,tf)
        source={};usable,reviews=_automatic_candidates(f,tf,ind,pivots,{},raw_sink=source)
        fused,members,_=_fuse_automatic(f,tf,float(ind.atr20.iloc[-1]),usable)
        raw_by_id={z.zone_id:z for zs in source.values() for z in zs}
        arrays=_tr_atr(f);h,l,c,a=arrays
        candidates=[]
        for z in fused:
            if z.kind!="support":continue
            entries=[]
            for mid in members[z.zone_id]:
                x=raw_by_id[mid]
                if x.evidence_types[0]!="horizontal":
                    entries.append({"id":mid,"method":x.evidence_types[0],"geometry":[x.zone_lower,x.zone_upper],
                        "status":x.role_status,"anchor_dates":list(map(str,x.anchor_dates)),"reaction_count":x.test_count,
                        "classification":"AUXILIARY_NOT_HORIZONTAL_REACTION_PROOF"})
                    continue
                audit=audit_horizontal_role(f,x)
                events=[]
                for rr in x.reactions:
                    i=rr.anchor_idx
                    if i<1:continue
                    part=raw.loc[(raw.index>f.index[i-1])&(raw.index<=f.index[i])]
                    extrema=part.low if x.kind=="support" else part.high
                    edge=float(extrema.min() if x.kind=="support" else extrema.max())
                    tied=extrema[extrema==edge]
                    aggregate=(float(part.open.iloc[0]),float(part.high.max()),float(part.low.min()),float(part.close.iloc[-1]))
                    expected=tuple(float(f.iloc[i][k]) for k in ("open","high","low","close"))
                    prior_atr=a[i-1]
                    last=min(len(f)-1,i+5)
                    scores=[(h[j]-l[i] if x.kind=="support" else h[i]-l[j])/prior_atr
                         for j in range(i+1,last+1)] if prior_atr else []
                    first=next((j for j,v in enumerate(scores,i+1) if v>=.5),None)
                    actual_id=identify_event(f,source_meta,x,rr)
                    independent_id=_verify_reaction(f,source_meta,x,rr,arrays)
                    contiguous=(len(tied)>1 and all((b-a0).total_seconds()==4*3600 for a0,b in zip(tied.index,tied.index[1:])))
                    events.append({"anchor_idx":i,"anchor_at":str(rr.anchor_at),"confirmed_at":str(rr.confirmed_at),
                        "available_at":str(f.index[rr.available_idx]) if rr.available_idx is not None else None,
                        "independent_first_reaction_threshold_idx":first,"independent_prior_atr":prior_atr,
                        "independent_reaction_max":max(scores,default=None),"stored_reaction_atr":rr.reaction_atr,
                        "aggregate_exact":aggregate==expected,"finest_count":len(part),"extremum":edge,
                        "extremum_count":len(tied),"extremum_timestamps":list(map(str,tied.index)),
                        "ties_contiguous_4h":contiguous,"actual_event_id":actual_id,"independent_event_id":independent_id,
                        "classification":"TIED_FINEST_EXTREMUM_NO_UNIQUE_EVENT_ID" if aggregate==expected and len(tied)>1 and actual_id is None and independent_id is None else
                        "IDENTITY_VERIFIED" if actual_id is not None and actual_id==independent_id else "OTHER_IDENTITY_OR_AVAILABILITY_UNRESOLVED"})
                entries.append({"id":mid,"method":"horizontal","geometry":[x.zone_lower,x.zone_upper],"role":x.kind,
                    "status":x.role_status,"stars":x.zone_stars,"count":x.test_count,
                    "role_audit":clean(audit),"reaction_records":events,
                    "unique_finest_id_count":sum(y["independent_event_id"] is not None for y in events)})
            candidates.append({"fused_id":z.zone_id,"bounds":[z.zone_lower,z.zone_upper],"members":entries})
        periods[tf]={"rows":len(f),"pivots":[{"kind":q.kind,"date":str(q.anchor_date),"price":q.price,"confirmed_at":str(q.confirmed_at)} for q in pivots],
            "support_clusters":candidates}
    entries=[x for r in periods.values() for c in r["support_clusters"] for x in c["members"] if x["method"]=="horizontal"]
    events=[e for x in entries for e in x["reaction_records"]]
    unique={ (str(x["anchor_at"]),x["extremum"],tuple(x["extremum_timestamps"])):x for x in events}
    # Group only identical raw source intervals and prices; widely separated
    # equal-priced extrema must remain distinct events. Verify D1 overlap
    # from actual raw pivots, not an assumed calendar or parent ID.
    plateaus={}
    for tf,pr in periods.items():
        for cluster in pr["support_clusters"]:
            for member in cluster["members"]:
                for ev in member.get("reaction_records",[]):
                    key=(ev["extremum"],tuple(ev["extremum_timestamps"]))
                    rec=plateaus.setdefault(key,{"price":ev["extremum"],"finest_times":ev["extremum_timestamps"],
                        "contiguous":ev["ties_contiguous_4h"],"periods":{}})
                    rec["periods"][tf]={"anchor_at":ev["anchor_at"],"available_at":ev["available_at"],
                        "aggregate_exact":ev["aggregate_exact"],"stored_reaction_atr":ev["stored_reaction_atr"],
                        "actual_event_id":ev["actual_event_id"],"independent_event_id":ev["independent_event_id"]}
    f=frames["D1"];ind=compute_indicators(f);dp=production_pivots(f,"D1")
    raw_d={};_automatic_candidates(f,"D1",ind,dp,{},raw_sink=raw_d)
    d_arrays=_tr_atr(f)
    for p in dp:
        if p.kind!="support" or p.anchor_idx<1:continue
        i=p.anchor_idx;part=raw.loc[(raw.index>f.index[i-1])&(raw.index<=f.index[i])]
        edge=float(part.low.min());times=tuple(map(str,part.index[part.low==edge]));key=(edge,times)
        if key not in plateaus:continue
        rr=_reaction(f,ind,p)
        actual_id=identify_event(f,source_meta,p,rr)
        matches=[(z,r) for z in raw_d.get("horizontal",[]) if z.kind==p.kind for r in z.reactions if r.anchor_idx==i]
        independent_ids={_verify_reaction(f,source_meta,z,r,d_arrays) for z,r in matches}
        independent_ids.discard(None)
        plateaus[key]["periods"]["D1"]={"anchor_at":str(p.anchor_date),"confirmed_at":str(p.confirmed_at),
            "available_at":str(f.index[rr.available_idx]) if rr.available_idx is not None else None,
            "reaction_state":rr.state,"reaction_atr":rr.reaction_atr,
            "actual_event_id":actual_id,"independent_event_id":next(iter(independent_ids)) if len(independent_ids)==1 else None,
            "aggregate_exact":tuple(float(x) for x in (part.open.iloc[0],part.high.max(),part.low.min(),part.close.iloc[-1]))==
                tuple(float(f.iloc[i][k]) for k in ("open","high","low","close"))}
    cross_period=list(plateaus.values())
    return clean({"lane":LANE,"formal_eligible":False,"production_entitlement":False,"as_of":str(cut),
        "raw_generator":"sparse_raw unchanged CP15","raw_rows":len(raw),"periods":periods,
        "horizontal_members":len(entries),"role_states":dict(Counter(x["role_audit"]["state"] for x in entries)),
        "reaction_records":len(events),"reaction_classification_counts":dict(Counter(e["classification"] for e in events)),
        "unique_period_anchor_evidence_count":len(unique),
        "unique_period_anchor_classification_counts":dict(Counter(e["classification"] for e in unique.values())),
        "distinct_raw_plateau_count":len(cross_period),"cross_period_plateau_evidence":cross_period,
        "limitations":["Current detector and independent reviewer require unique finest-bar extremum to establish event identity.",
            "A contiguous equal-extremum run may be one actual reaction, but no proved independent canonical plateau policy is implemented here; never allocate IDs by guess.",
            "Auxiliary member geometry and local stars do not independently certify a parent. No scope/strategy promotion."]})

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",required=True);args=p.parse_args()
    r=run();out=Path(args.output)/"SYNTHETIC_ONLY";out.mkdir(parents=True,exist_ok=True)
    data=json.dumps(r,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)
    f=out/("sparse-parent-diagnostic-"+hashlib.sha256(data.encode()).hexdigest()[:16]+".json")
    with f.open("x",encoding="utf-8") as h:h.write(data+"\n")
    print(json.dumps({"report":str(f),"members":r["horizontal_members"],"role_states":r["role_states"],
        "reaction_classes":r["reaction_classification_counts"],"unique_classes":r["unique_period_anchor_classification_counts"]}))
