"""Independent scalar check of Ch12.8 and 13 candidate fusion.

The detector's candidate list is an input, not an authority for eligibility.
This checks geometry, reaction dedup, local stars and parent selection on an
exact causal prefix. Neither it nor a digest can certify source permission,
raw-method role completeness, or a formal obstacle set.
"""
from dataclasses import dataclass
from collections import defaultdict
from hashlib import sha256
import math,json
import pandas as pd

def _stamp(x):
    t=pd.Timestamp(x)
    if t.tzinfo is None:raise ValueError("aware timestamp required")
    return t.tz_convert("UTC")

def _hash(x):
    return sha256(json.dumps(x,sort_keys=True,default=str,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def _key(z):
    return ((z.zone_lower+z.zone_upper)/2,z.zone_lower,z.zone_upper,z.zone_id)

def _range(group):
    return min(z.zone_lower for z in group),max(z.zone_upper for z in group)

def _overlap(a,b):
    width=min(a[1]-a[0],b[1]-b[0])
    return max(0.,min(a[1],b[1])-max(a[0],b[0]))/width if width>0 else 0.

def independent_represented_span_within(lower,upper,atr):
    """Independent exact cap oracle, no tolerance or shared producer code.
    Resolve a rounded equality by cross-multiplying integer ratios.
    """
    try:lo,hi,a=map(float,(lower,upper,atr))
    except (TypeError,ValueError,OverflowError):return False
    if not all(math.isfinite(v) for v in (lo,hi,a)) or hi<lo or a<=0:return False
    d=hi-lo
    if d!=a:return d<a
    hn,hd=hi.as_integer_ratio();ln,ld=lo.as_integer_ratio();an,ad=a.as_integer_ratio()
    return (hn*ld-ln*hd)*ad<=an*hd*ld


def independent_clusters(candidates,atr,cutoff):
    """Iterative scalar partition, independent of production cluster function.

    Reject duplicate input identities and future evidence. Explicit overwidth
    exclusions are returned separately, never silently omitted.
    """
    if not math.isfinite(float(atr)) or atr<=0:raise ValueError("positive finite ATR required")
    cutoff=_stamp(cutoff);candidates=tuple(candidates)
    if len({z.zone_id for z in candidates})!=len(candidates):raise ValueError("duplicate candidate")
    grouped=defaultdict(list);rejected=[]
    for z in candidates:
        if _stamp(z.created_at)>cutoff or _stamp(z.confirmed_at)>cutoff:raise ValueError("future candidate")
        if not independent_represented_span_within(z.zone_lower,z.zone_upper,atr):
            rejected.append(z.zone_id);continue
        grouped[(z.timeframe,z.kind)].append(z)
    clusters=[]
    for group_key in sorted(grouped):
        arr=sorted(grouped[group_key],key=_key)
        cuts=[0]+[i for i in range(1,len(arr)) if _key(arr[i])[0]-_key(arr[i-1])[0]>.5*atr]+[len(arr)]
        todo=[arr[a:b] for a,b in zip(cuts,cuts[1:])];complete=[]
        while todo:
            g=todo.pop(0);lo,hi=_range(g)
            if independent_represented_span_within(lo,hi,atr):complete.append(g);continue
            boundaries=[(_key(g[i+1])[0]-_key(g[i])[0],-i) for i in range(len(g)-1)]
            j=1-max(boundaries)[1]
            todo[0:0]=[g[:j],g[j:]]
        clusters.extend(complete)
    while True:
        pair=None
        for i,a in enumerate(clusters):
            for j,b in enumerate(clusters[i+1:],i+1):
                if (a[0].timeframe,a[0].kind)!=(b[0].timeframe,b[0].kind):continue
                x,y=_range(a),_range(b)
                if _overlap(x,y)>=.5 and independent_represented_span_within(min(x[0],y[0]),max(x[1],y[1]),atr):
                    pair=(i,j);break
            if pair:break
        if not pair:break
        i,j=pair;clusters[i]=sorted(clusters[i]+clusters[j],key=_key);del clusters[j]
    return tuple(tuple(g) for g in clusters),tuple(rejected)

@dataclass(frozen=True)
class FusionAudit:
    state:str
    cluster_count:int
    rejected_count:int
    reasons:tuple
    expected_sha256:str
    actual_sha256:str
    formal_eligible:bool=False

def _groups(groups):
    return tuple(tuple(z.zone_id for z in g) for g in groups)

def audit_clusters(candidates,atr,cutoff,claimed):
    candidates=tuple(candidates)
    groups,rejected=independent_clusters(candidates,atr,cutoff)
    expected=(_groups(groups),rejected)
    actual=(_groups(claimed["clusters"]),tuple(z.zone_id for z in claimed["rejected"]))
    exact=expected==actual
    return FusionAudit("MATCH" if exact else "MISMATCH",len(groups),len(rejected),() if exact else ("CLUSTER_PARTITION_OR_EXCLUSION_MISMATCH",),_hash(expected),_hash(actual))

def _local_stars(tf,count):
    if not count:return 2.
    if tf=="MN":return 4. if count>=3 else 3.5
    if tf=="W1":return 4. if count>=3 else 3.5 if count>=2 else 3.
    return 3. if count>=2 else 1.

def independent_basis_recency_key(zone,frame,*,raw=None,arrays=None):
    """Independent original-clock check, anchored to separately reviewed raw
    candidates when supplied. This never verifies a current role or permits
    the use of a nominal market clock as actual historical knowledge.
    """
    stamp=_stamp(zone.confirmed_at)
    method=zone.evidence_types[0]
    if method in ("trendline","channel","density") and "role_conversion" not in zone.evidence_types:
        first=zone.first_recognized_at
        if first is not None:
            stamp=_stamp(first)
            if stamp>_stamp(zone.created_at) or stamp>_stamp(zone.confirmed_at) or stamp not in frame.index:
                raise ValueError("INDEPENDENT_BASIS_CLOCK_INVALID")
        if raw is not None:
            if (zone.zone_id,zone.timeframe,tuple(zone.anchor_dates))!=(raw.zone_id,raw.timeframe,tuple(raw.anchor_dates)):
                raise ValueError("INDEPENDENT_BASIS_IDENTITY_MISMATCH")
            if method=="density":
                if arrays is None:
                    from .reviewer import _tr_atr
                    arrays=_tr_atr(frame)
                closes,atrs=arrays[2],arrays[3]
                anchors=tuple(frame.index.get_loc(t) for t in raw.anchor_dates)
                expected=None
                for end in range(max(19,anchors[-1]),len(frame)):
                    if anchors[0]<end-19:break
                    width=.25*atrs[end] if atrs[end] is not None else 0.
                    if width<=0:continue
                    start=end-19
                    bins=[math.floor(float(closes[j])/width) for j in range(start,end+1)]
                    for b in sorted(set(bins)):
                        selected=tuple(j+start for j,v in enumerate(bins) if b<=v<=b+3)
                        if selected!=anchors:continue
                        occupied=sorted({bins[j-start] for j in selected})
                        if len(selected)>=6 and occupied==list(range(occupied[0],occupied[-1]+1)):
                            expected=_stamp(frame.index[end]);break
                    if expected is not None:break
            else:
                expected=_stamp(raw.confirmed_at)
            if first is None or stamp!=expected:
                raise ValueError("INDEPENDENT_ORIGINAL_BASIS_CLOCK_MISMATCH")
    return stamp,zone.zone_id


def independently_fuse_candidate_period(candidates,frame,tf,atr,cutoff,*,full_member_ledgers=None,raw_bases=None):
    """Independent candidate geometry and recent-five evidence calculation."""
    candidates=tuple(candidates)
    groups,rejected=independent_clusters(candidates,atr,cutoff)
    result={}
    arrays=None
    if raw_bases is not None and any(z.evidence_types[0]=="density" for z in candidates):
        from .reviewer import _tr_atr
        arrays=_tr_atr(frame)
    keys={z.zone_id:independent_basis_recency_key(z,frame,raw=None if raw_bases is None else raw_bases[z.zone_id],arrays=arrays)
          for z in candidates}
    for group in groups:
        main=[z for z in group if "fibonacci" not in z.evidence_types]
        if not main:continue
        members=[z for z in group if z in main or any(max(0.,q.zone_lower-z.zone_upper,z.zone_lower-q.zone_upper)<=.25*atr for q in main)]
        selected=sorted(members,key=lambda z:keys[z.zone_id],reverse=True)[:5]
        reactions={}
        for z in selected:
            for r in z.reactions if full_member_ledgers is None else full_member_ledgers[z.zone_id]:
                if (r.state!="CONFIRMED" or r.available_idx is None or r.available_idx>=len(frame) or
                    r.anchor_idx<0 or r.confirmed_idx<r.anchor_idx or r.available_idx<r.confirmed_idx or
                    _stamp(r.last_observed_at)>_stamp(cutoff) or _stamp(frame.index[r.anchor_idx])!=_stamp(r.anchor_at)):
                    raise ValueError("invalid/future candidate reaction")
                if r.anchor_idx not in reactions or r.reaction_atr>reactions[r.anchor_idx].reaction_atr:
                    reactions[r.anchor_idx]=r
        keep=[]
        for idx in sorted(reactions):
            if not keep or idx-keep[-1].anchor_idx>=5:keep.append(reactions[idx])
        ids=tuple(sorted(z.zone_id for z in members))
        kind=group[0].kind
        # Same stable identity formula independently reconstructed.
        zid=sha256((tf+"|"+kind+"|automatic-fused|"+repr(tuple(map(str,ids)))).encode()).hexdigest()[:20]
        result[zid]={"zone_id":zid,"timeframe":tf,"kind":kind,"bounds":_range(members),"constituents":ids,
            "methods":tuple(sorted({m for z in selected for m in z.evidence_types})),
            "anchor_dates":tuple(_stamp(r.anchor_at) for r in keep),
            "stored_reactions":tuple(keep[-5:]),"test_count":len(keep),
            "reaction_atr":max((r.reaction_atr for r in keep),default=None),"local_stars":_local_stars(tf,len(keep))}
        if full_member_ledgers is not None:result[zid]["full_reactions"]=tuple(keep)
    return result,rejected

def _event_identity(frame,finest,kind,r):
    # Independent reviewer, not the production identity mapper.
    from .reviewer import _independent_nested_event_id
    return _independent_nested_event_id(frame,finest,kind,r.anchor_idx,r.available_idx)

def independent_parent_ratings(periods,frames,finest,w_atr,cutoff,*,full_ids_sink=None):
    """Calculate cross-period upgrades and overlap links without detector helper."""
    bytf={tf:list(v.values()) for tf,v in periods.items()}
    events={};display_events={}
    for tf,records in bytf.items():
        for r in records:
            mapped={};display={}
            for x in r.get("full_reactions",r["stored_reactions"]):
                eid=_event_identity(frames[tf],finest,r["kind"],x)
                if eid is not None:
                    mapped[eid]=x
                    if x in r["stored_reactions"]:display[eid]=x
            events[r["zone_id"]]=mapped;display_events[r["zone_id"]]=display
    ratings={r["zone_id"]:r["local_stars"] for records in bytf.values() for r in records}
    def complete(r):
        count=len(r.get("full_reactions",r["stored_reactions"]))
        return bool(count) and len(events[r["zone_id"]])==count
    upgrades=0
    for a in bytf["MN"]:
        for b in bytf["W1"]:
            if a["kind"]!=b["kind"] or not complete(a) or not complete(b):continue
            u=dict(events[a["zone_id"]])
            for k,x in events[b["zone_id"]].items():
                if k not in u or x.reaction_atr>u[k].reaction_atr:u[k]=x
            ratio=_overlap(a["bounds"],b["bounds"]);gap=max(0.,a["bounds"][0]-b["bounds"][1],b["bounds"][0]-a["bounds"][1])
            strong=any(_stamp(x.anchor_at)>=_stamp(cutoff)-pd.DateOffset(months=12) and x.reaction_atr>=1.5 for x in u.values())
            score=5. if ratio>=.5 and len(u)>=3 and strong else 4.5 if ratio>=.5 and len(u)>=2 else 4. if math.isfinite(w_atr) and gap<=w_atr else 0.
            for r in (a,b):ratings[r["zone_id"]]=max(ratings[r["zone_id"]],score)
    parents=[r for tf in ("MN","W1") for r in bytf[tf] if complete(r) and ratings[r["zone_id"]]>=3.5]
    links={}
    for tf in ("D1","H4"):
        for r in bytf.get(tf,()):
            if not complete(r):continue
            choices=[p for p in parents if p["kind"]==r["kind"] and _overlap(p["bounds"],r["bounds"])>0]
            if choices:
                p=max(choices,key=lambda x:(ratings[x["zone_id"]],_overlap(x["bounds"],r["bounds"]),x["test_count"],x["zone_id"]))
                links[r["zone_id"]]=p["zone_id"]
    if full_ids_sink is not None:full_ids_sink.update({k:tuple(sorted(v)) for k,v in events.items()})
    return ratings,links,{k:tuple(sorted(v)) for k,v in display_events.items()}

def audit_candidate_fusion(candidates,frames,finest,atrs,cutoff,detected,pre_parent,*,full_member_ledgers=None):
    """Compare all independently recalculated candidate geometry and parents.

    Inputs must be same-prefix usable candidates, not proof of role or market
    eligibility. Returned mismatch rejects promotion; successful match still
    does not certify complete obstacle universe.
    """
    from .reaction_ledger_transport import VERSION,verify_independent_member_ledgers,versioned_ledger_digest
    version=detected["strategy_candidate_view"].get("reaction_ledger_version")
    if version not in (None,VERSION) or (version==VERSION)!=(full_member_ledgers is not None):
        raise ValueError("INDEPENDENT_REACTION_LEDGER_VERSION_MISMATCH")
    if full_member_ledgers is not None:
        for tf in frames:
            raw={z.zone_id:z for zs in detected["raw_method_evidence"][tf].values() for z in zs}
            verify_independent_member_ledgers(frames[tf],finest,tf,candidates[tf],raw,full_member_ledgers[tf])
    own={tf:independently_fuse_candidate_period(candidates[tf],frames[tf],tf,atrs[tf],cutoff,
                          full_member_ledgers=None if full_member_ledgers is None else full_member_ledgers[tf],
                          raw_bases=None if detected.get("raw_method_evidence") is None else
                          {z.zone_id:z for zs in detected["raw_method_evidence"][tf].values() for z in zs})[0] for tf in frames}
    full_ids={} if full_member_ledgers is not None else None
    stars,links,ids=independent_parent_ratings(own,frames,finest,atrs["W1"],cutoff,full_ids_sink=full_ids)
    expected={};actual={};reasons=[]
    if full_ids is not None:
        expected_full={zid:v["full_reactions"] for records in own.values() for zid,v in records.items()}
        if (detected["reaction_identity"].get("reaction_ledger_version")!=VERSION or
            detected["reaction_identity"].get("full_event_ids")!=full_ids or
            detected["reaction_identity"].get("full_reaction_ledger_sha256")!=versioned_ledger_digest(expected_full)):
            reasons.append("FULL_FUSED_LEDGER_OR_EVENT_IDENTITY_MISMATCH")
    for tf,records in own.items():
        pre_zones,member_ids=pre_parent[tf]
        pre_by_id={z.zone_id:z for z in pre_zones}
        if len(pre_by_id)!=len(pre_zones) or set(pre_by_id)!=set(member_ids):reasons.append("INVALID_PRE_PARENT_FUSION_SET:"+tf)
        for zid,v in records.items():
            expected[zid]={**{k:x for k,x in v.items() if k!="full_reactions"},"stored_reactions":tuple((r.anchor_idx,r.reaction_atr,_stamp(r.last_observed_at)) for r in v["stored_reactions"]),
                "stars":stars[zid],"parent":links.get(zid),"parent_stars":stars.get(links.get(zid)),"event_ids":ids[zid]}
        for z in detected["zones"][tf]:
            if z.zone_id in actual:reasons.append("DUPLICATE_FUSED_ZONE")
            actual[z.zone_id]={"zone_id":z.zone_id,"timeframe":tf,"kind":z.kind,"bounds":(z.zone_lower,z.zone_upper),
                "constituents":tuple(member_ids.get(z.zone_id,())) ,
                "methods":z.evidence_types,"anchor_dates":tuple(_stamp(t) for t in z.anchor_dates),
                "stored_reactions":tuple((r.anchor_idx,r.reaction_atr,_stamp(r.last_observed_at)) for r in z.reactions),
                "test_count":z.test_count,"reaction_atr":z.reaction_atr,"local_stars":pre_by_id[z.zone_id].zone_stars if z.zone_id in pre_by_id else None,
                "stars":z.zone_stars,"parent":z.parent_zone_id,"parent_stars":z.parent_stars,
                "event_ids":tuple(detected["reaction_identity"]["event_ids"].get(z.zone_id,()))}
    for zid in expected.keys()|actual.keys():
        if expected.get(zid)!=actual.get(zid):reasons.append("FUSED_PAYLOAD_MISMATCH:"+zid)
    return {"status":"MATCH" if not reasons else "MISMATCH","formal_eligible":False,"obstacle_set_verified":False,
        "candidate_counts":{tf:len(candidates[tf]) for tf in candidates},"fused_counts":{tf:len(own[tf]) for tf in own},
        "parent_links":len(links),"unique_event_ids":len(set(e for v in ids.values() for e in v)),
        "expected_sha256":_hash(expected),"actual_sha256":_hash(actual),"reasons":reasons}

def recompute_candidate_fusion_audit(frames,finest,cutoff,detected,*,mechanical_gap_reviews=None,synthetic_gap_scope=None):
    """Repeat actual detector usable input derivation then independently audit
    all fusion fields. Digest binds source prefix and detector snapshot; this
    does NOT bind unresolved raw role exclusions or authorize formal trading.
    """
    from .automatic import _automatic_candidates,_fuse_automatic
    from . import production_pivots
    from src.indicators import compute_indicators
    from .reviewer import review_prefix_digest
    cut=_stamp(cutoff)
    frames={tf:x.loc[:cut] for tf,x in frames.items()};finest=finest.loc[:cut]
    cand={};atrs={};pre={};method_receipts={}
    for tf,f in frames.items():
        i=compute_indicators(f);atrs[tf]=float(i.atr20.iloc[-1])
        cand[tf],method_receipts[tf]=_automatic_candidates(f,tf,i,production_pivots(f,tf),mechanical_gap_reviews or {})
        zones,mapping,_=_fuse_automatic(f,tf,atrs[tf],cand[tf]);pre[tf]=(zones,mapping)
    result=audit_candidate_fusion(cand,frames,finest,atrs,cut,detected,pre)
    from .period_scope import detector_scope_matches
    if not detector_scope_matches(detected,tuple(frames),method_receipts):
        result["reasons"].append("DETECTOR_METHOD_RECEIPT_MISMATCH");result["status"]="MISMATCH"
    # The independent reviewer helper binds per-record source/publication too.
    # If source identity is absent this function cannot produce the scope hash.
    if not all("instrument_id" in f and f.instrument_id.nunique()==1 for f in [*frames.values(),finest]):
        result["scope_status"]="INSTRUMENT_SCOPE_NOT_VERIFIED";result["prefix_sha256"]=None
    else:
        ident=str(finest.instrument_id.iloc[0])
        try:
            result["prefix_sha256"]=review_prefix_digest(frames,cut,instrument_id=ident,event_frame=finest,synthetic_gap_scope=synthetic_gap_scope)
            result["scope_status"]="SAME_INSTRUMENT_PREFIX_BOUND"
        except (TypeError,ValueError,KeyError):
            result["scope_status"]="INSTRUMENT_SCOPE_MISMATCH";result["prefix_sha256"]=None;result["status"]="MISMATCH"
    result["as_of"]=cut.isoformat()
    result["detector_snapshot_digest"]=detected.get("strategy_candidate_view",{}).get("snapshot_digest")
    result["proof_sha256"]=_hash(result)
    return result

def independently_fuse_verified_horizontal_subset(frames,finest,cutoff,detected,*,instrument_id,synthetic_gap_scope=None,include_payload=False):
    """Score *only* independently reacquired unconverted horizontal regions.

    Full retained causal reaction ledger (not just five stored display rows)
    is used for independent event counts. Recent-five limit applies to
    structure constituents, not historical response count. Converted roles
    remain separately verified geometry but are not silently re-rated with
    original-role tests. Missing other methods block complete proof.
    """
    from dataclasses import asdict
    from .reviewer import review_automatic_structure,digest,_tr_atr
    cut=_stamp(cutoff);frames={tf:x.loc[:cut] for tf,x in frames.items()}
    rev=review_automatic_structure(frames,cut,instrument_id=instrument_id,event_frame=finest,detected=detected,synthetic_gap_scope=synthetic_gap_scope)
    if not rev.proof_bound() or not rev.raw_geometry_complete:
        raise ValueError("independent raw geometry or scope incomplete")
    raw={(tf,m,z.zone_id):z for tf,methods in detected["raw_method_evidence"].items() for m,zs in methods.items() for z in zs}
    receipts={(x["timeframe"],x["method"],x["zone_id"]):x for x in rev.candidate_receipts}
    if len(receipts)!=len(rev.candidate_receipts) or set(receipts)!=set(raw):
        raise ValueError("independent receipt membership mismatch")
    selected=defaultdict(list);ledger={};converted=0
    for k,r in receipts.items():
        z=raw[k]
        if r["raw_digest"]!=digest(asdict(z)):raise ValueError("candidate receipt mismatch")
        if r["disposition"]=="VERIFIED_CONVERTED":
            converted+=1;continue
        if r["disposition"]!="VERIFIED_HORIZONTAL":continue
        if r["method"]!="horizontal" or r["role_status"]!="VALID" or not z.active or r["current_role"]!=z.kind:
            raise ValueError("verified horizontal role mismatch")
        ids=r["reaction_event_ids"];events=r["reaction_ledger"]
        if len(ids)!=len(events) or len(ids)!=z.test_count or len(set(ids))!=len(ids) or not all(ids):raise ValueError("full ledger mismatch")
        selected[k[0]].append(z);ledger[z.zone_id]=dict(zip(ids,events))
    fused={};all_events={};bounds={};tf_by={};side={};stars={};width_rejected=0
    for tf,f in frames.items():
        atr=_tr_atr(f)[3][-1];groups,rejected=independent_clusters(selected[tf],atr,cut);width_rejected+=len(rejected)
        for group in groups:
            members=tuple(sorted(z.zone_id for z in group))
            sid=sha256((tf+"|"+group[0].kind+"|verified-horizontal-subset|"+repr(members)).encode()).hexdigest()[:20]
            recent=sorted(group,key=lambda z:(_stamp(z.confirmed_at),z.zone_id),reverse=True)[:5]
            events={}
            for z in recent:
                for eid,x in ledger[z.zone_id].items():
                    if eid in events and events[eid][0]!=x[0]:raise ValueError("same-period duplicate event identity conflict")
                    if eid not in events or x[3]>events[eid][3]:events[eid]=x
            filtered={}
            for eid,x in sorted(events.items(),key=lambda item:(item[1][0],item[0])):
                if not filtered or x[0]-max(y[0] for y in filtered.values())>=5:filtered[eid]=x
            fused[sid]={"timeframe":tf,"kind":group[0].kind,"bounds":_range(group),"constituents":members,
                "recent_evidence_ids":tuple(z.zone_id for z in recent),"independent_events":len(filtered)}
            # Use event anchor date (not period index) to compute recent
            # strength across distinct source frames.
            all_events[sid]={eid:(f.index[x[0]],x[3]) for eid,x in filtered.items()}
            bounds[sid]=_range(group);tf_by[sid]=tf;side[sid]=group[0].kind;stars[sid]=_local_stars(tf,len(filtered))
    for a in [s for s in fused if tf_by[s]=="MN"]:
        for b in [s for s in fused if tf_by[s]=="W1"]:
            if side[a]!=side[b] or not all_events[a] or not all_events[b]:continue
            union=dict(all_events[a])
            for eid,x in all_events[b].items():
                if eid not in union or x[1]>union[eid][1]:union[eid]=x
            overlap=_overlap(bounds[a],bounds[b]);gap=max(0.,bounds[a][0]-bounds[b][1],bounds[b][0]-bounds[a][1])
            strong=any(_stamp(x[0])>=cut-pd.DateOffset(months=12) and x[1]>=1.5 for x in union.values())
            rating=5. if overlap>=.5 and len(union)>=3 and strong else 4.5 if overlap>=.5 and len(union)>=2 else 4. if gap<=_tr_atr(frames["W1"])[3][-1] else 0.
            stars[a]=max(stars[a],rating);stars[b]=max(stars[b],rating)
    parents=[s for s in fused if tf_by[s] in ("MN","W1") and stars[s]>=3.5]
    links={}
    for s in fused:
        if tf_by[s] not in ("D1","H4"):continue
        candidates=[p for p in parents if side[p]==side[s] and _overlap(bounds[s],bounds[p])>0]
        if candidates:links[s]=max(candidates,key=lambda p:(stars[p],_overlap(bounds[s],bounds[p]),len(all_events[p]),p))
    payload={s:{**v,"stars":stars[s],"parent":links.get(s),"event_ids":tuple(sorted(all_events[s]))} for s,v in fused.items()}
    result={"status":"INDEPENDENT_VERIFIED_HORIZONTAL_SUBSET_ONLY","formal_eligible":False,"obstacle_set_verified":False,
        "review_sha256":rev.proof_digest,"prefix_sha256":rev.prefix_digest,"geometry_complete":rev.raw_geometry_complete,
        "raw_candidate_count":len(raw),"verified_unconverted_count":sum(len(z) for z in selected.values()),
        "verified_converted_retained_separately":converted,"overwidth_excluded":width_rejected,
        "fused_counts":{tf:sum(v["timeframe"]==tf for v in payload.values()) for tf in frames},
        "parent_links":len(links),"full_ledger_event_count":len({eid for events in all_events.values() for eid in events}),
        "fused_event_max":max((v["independent_events"] for v in payload.values()),default=0),
        "fused_sha256":_hash(payload),"unresolved_candidates":len(rev.unresolved_obstacle_candidates),
        "scope":"Subset only: roles and full event identities independently verified; auxiliary, converted re-rating, complete obstacle universe and durable versions not promoted."}
    if include_payload:
        # Internal causal evidence, not a public report or full-zone approval.
        # Each independent event still carries exact source anchor timestamp
        # and magnitude; no inherited opposite-role events.
        detail={sid:{**v,"event_ledger":tuple((eid,str(ts),mag) for eid,(ts,mag) in sorted(all_events[sid].items())),
                      "parent_stars":stars.get(links.get(sid)),"as_of":str(cut)} for sid,v in payload.items()}
        result.update(subset_payload=detail,subset_payload_sha256=_hash(detail))
    return result

def _candidate_influence_components(records,atr):
    """Conservative exact necessary geometry graph, NOT a local ATR margin.

    Initial candidate chains have center gaps <=.5ATR. Any group that
    can be co-member after splitting or overlap-merge has union width
    <=1ATR, therefore its constituent centers differ by <=1ATR. Edges
    at <=1ATR are a proved necessary upper bound; paths cover *all*
    possible eligibility subsets and split/merge cascades. A disconnected
    component cannot alter another's grouping. No claim that every edge
    actually merges or all graph members can coexist.
    """
    if not math.isfinite(float(atr)) or atr<=0:raise ValueError("positive finite ATR required")
    byrole=defaultdict(list)
    for key,lo,hi,roles in records:
        if not all(math.isfinite(float(v)) for v in (lo,hi)) or hi<lo:raise ValueError("invalid candidate geometry")
        if not independent_represented_span_within(lo,hi,atr):continue
        for role in roles:byrole[role].append((key,lo,hi))
    result={}
    for role,rows in byrole.items():
        rows.sort(key=lambda r:((r[1]+r[2])/2,r[1],r[2],r[0]))
        groups=[]
        for row in rows:
            if not groups or (row[1]+row[2])/2-(groups[-1][-1][1]+groups[-1][-1][2])/2>atr:groups.append([row])
            else:groups[-1].append(row)
        for g in groups:
            members=tuple(sorted(x[0] for x in g));bounds=(min(x[1] for x in g),max(x[2] for x in g))
            for key,_,_ in g:result[(key,role)]=(members,bounds)
    return result

def audit_adjunct_influence(frames,finest,cutoff,detected,review=None,*,instrument_id,synthetic_gap_scope=None,mechanical_gap_reviews=None,availability_cutoff=None):
    """Exact raw adjunct membership and conservative possible influence proof.

    Re-run the independent review, bind every raw geometry/role receipt to
    exact prefix and detector membership. Actual detector membership is NOT
    independent eligibility. Unknown-role candidates occupy both role
    graphs; the component envelope covers all possible same-role clusters
    and partition effects. Only an all-Fibonacci component with no possible non-Fibonacci
    constituent is explicitly nonstandalone; overwidth cannot merge unchanged but remains
    potential unresolved raw influence. No other unknown is silently excluded.
    """
    from dataclasses import asdict
    from .reviewer import review_automatic_structure,digest,_tr_atr
    from .automatic import _automatic_candidates,_fuse_automatic
    from . import production_pivots
    from src.indicators import compute_indicators
    cut=_stamp(cutoff);frames={tf:x.loc[:cut] for tf,x in frames.items()};finest=finest.loc[:cut]
    independent=review_automatic_structure(frames,cut,instrument_id=instrument_id,event_frame=finest,detected=detected,synthetic_gap_scope=synthetic_gap_scope,availability_cutoff=availability_cutoff)
    if not independent.proof_bound() or not independent.raw_geometry_complete:raise ValueError("independent raw geometry incomplete")
    if review is not None and (not review.proof_bound() or review.proof_digest!=independent.proof_digest):raise ValueError("independent reviewer receipt mismatch")
    raw={(tf,m,z.zone_id):z for tf,methods in detected["raw_method_evidence"].items() for m,zs in methods.items() for z in zs}
    records={(r["timeframe"],r["method"],r["zone_id"]):r for r in independent.candidate_receipts}
    if len(records)!=len(independent.candidate_receipts) or set(raw)!=set(records):raise ValueError("raw receipt membership mismatch")
    for k,r in records.items():
        if r["raw_digest"]!=digest(asdict(raw[k])):raise ValueError("raw receipt digest mismatch")
    # Independently reproduce exact actual usable partition and membership,
    # with candidate role/truncation limitations explicitly retained.
    cand={};pre={};atrs={};method_receipts={};actual={};actual_groups={}
    for tf,f in frames.items():
        ind=compute_indicators(f);atrs[tf]=float(ind.atr20.iloc[-1])
        cand[tf],method_receipts[tf]=_automatic_candidates(f,tf,ind,production_pivots(f,tf),mechanical_gap_reviews or {})
        zones,mapping,_=_fuse_automatic(f,tf,atrs[tf],cand[tf]);pre[tf]=(zones,mapping)
        expected,rejected=independently_fuse_candidate_period(cand[tf],f,tf,atrs[tf],cut)
        for zid,v in expected.items():
            actual_groups[(tf,zid)]=tuple(v["constituents"])
            for member in v["constituents"]:
                if (tf,member) in actual:raise ValueError("duplicate actual constituent")
                actual[(tf,member)]=(zid,v["kind"],v["bounds"])
    fusion=audit_candidate_fusion(cand,frames,finest,atrs,cut,detected,pre)
    from .period_scope import detector_scope_matches
    if fusion["status"]!="MATCH" or not detector_scope_matches(detected,tuple(frames),method_receipts):raise ValueError("actual candidate fusion mismatch")
    from .full_fusion_audit import _impulse_independent_role_or_exclusion_verified
    result=[]
    for tf in frames:
        graph=[]
        for key,r in records.items():
            impulse_unproved=key[1]=="impulse_origin" and not _impulse_independent_role_or_exclusion_verified(r)
            if key[0]!=tf or (r["disposition"]=="EXCLUDED_THIS_CUTOFF" and not impulse_unproved):continue
            lo,hi=r["geometry"]
            # Unknown conversion/role can affect either barrier side.
            role=r["current_role"]
            roles=(role,) if not impulse_unproved and r["disposition"] in ("VERIFIED_HORIZONTAL","VERIFIED_CONVERTED","VERIFIED_AUXILIARY") and role in ("support","resistance") else ("support","resistance")
            graph.append((key,float(lo),float(hi),roles))
        components=_candidate_influence_components(graph,atrs[tf])
        for key,r in records.items():
            if key[0]!=tf or key[1] not in ("impulse_origin","fibonacci"):continue
            impulse_unproved=key[1]=="impulse_origin" and not _impulse_independent_role_or_exclusion_verified(r)
            lo,hi=r["geometry"];components_for=[]
            for role in ("support","resistance"):
                g=components.get((key,role))
                if g:
                    members,bounds=g
                    potential=tuple(m for m in members if m[1]!="fibonacci")
                    components_for.append({"role":role,"members":members,"influence_bounds":bounds,"potential_primary_members":potential})
            actual_member=actual.get((tf,key[2]))
            # A verified constituent role is not a verified whole cluster.
            # Prove exact actual same-role membership of at least one
            # independently valid horizontal anchor. Fib additionally
            # requires <=.25ATR proximity and no unresolved competing
            # nearby horizontal role; never gains independent reaction count.
            related=[];competing=[]
            if actual_member is not None:
                group_ids=set(actual_groups[(tf,actual_member[0])]);actual_role=actual_member[1]
                for k,q in records.items():
                    if k[0]!=tf or k[1]!="horizontal" or q["disposition"]=="EXCLUDED_THIS_CUTOFF":continue
                    distance=max(0.,q["geometry"][0]-hi,lo-q["geometry"][1])
                    if key[1]=="fibonacci" and distance<=.25*atrs[tf] and (q["disposition"] not in ("VERIFIED_HORIZONTAL","VERIFIED_CONVERTED") or q["current_role"]!=actual_role):
                        competing.append(k)
                    if k[2] in group_ids and q["disposition"]=="VERIFIED_HORIZONTAL" and q["current_role"]==actual_role and (key[1]!="fibonacci" or distance<=.25*atrs[tf]):
                        related.append(k)
            adjunct_compatible=(bool(related) and actual_member is not None and
                ((key[1]=="impulse_origin" and not impulse_unproved and r["disposition"]=="VERIFIED_AUXILIARY" and r["current_role"]==actual_member[1])
                 or (key[1]=="fibonacci" and not competing and r["disposition"]=="UNKNOWN")))
            if impulse_unproved:
                state="POTENTIAL_FUSION_INFLUENCE";reason="IMPULSE_INDEPENDENT_ROLE_OR_EXCLUSION_UNPROVED"
            elif r["disposition"]=="EXCLUDED_THIS_CUTOFF":
                state="EXCLUDED_AT_CUTOFF";reason="INDEPENDENT_RAW_EXCLUSION"
            elif not independent_represented_span_within(lo,hi,atrs[tf]):
                state="POTENTIAL_FUSION_INFLUENCE";reason="OVERWIDTH_RAW_GEOMETRY_NO_FORMAL_EXCLUSION"
            elif key[1]=="fibonacci" and components_for and not any(g["potential_primary_members"] for g in components_for):
                # An all-Fibonacci component cannot supply independently
                # qualifying S/R (Ch12.7); impulse-only remains UNKNOWN
                # because independently tested fused geometry could qualify.
                state="NONSTANDALONE_ISOLATED";reason="NO_POSSIBLE_NONADJUNCT_IN_ROLE_COMPONENT"
            else:
                state="POTENTIAL_FUSION_INFLUENCE";reason="ROLE_OR_FULL_FUSION_QUALIFICATION_INCOMPLETE"
            # An actual candidate-only membership cannot override raw
            # eligibility. It is recorded to identify detector influence.
            result.append({"candidate_key":key,"raw_digest":r["raw_digest"],"geometry":(lo,hi),
                "disposition":r["disposition"],"state":state,"reason":reason,"actual_candidate_membership":actual_member,
                "actual_membership_role_compatible":None if impulse_unproved or actual_member is None or r["disposition"]!="VERIFIED_AUXILIARY" or r["current_role"] not in ("support","resistance") else actual_member[1]==r["current_role"],
                "possible_role_components":tuple(components_for),
                "verified_actual_horizontal_anchor_members":tuple(sorted(related)),
                "unresolved_or_opposite_near_fibonacci_anchors":tuple(sorted(competing)),
                "adjunct_role_compatibility_verified":adjunct_compatible,
                "adjunct_independent_tests_promoted":False})
    out={"status":"INDEPENDENT_ADJUNCT_INFLUENCE_ONLY","formal_eligible":False,"obstacle_set_verified":False,
         "instrument_id":instrument_id,"as_of":str(cut),"prefix_sha256":independent.prefix_digest,"review_sha256":independent.proof_digest,
         "detector_snapshot_digest":detected.get("strategy_candidate_view",{}).get("snapshot_digest"),
         "actual_fusion_expected_sha256":fusion["expected_sha256"],"actual_fusion_actual_sha256":fusion["actual_sha256"],
         "raw_candidate_count":len(raw),"rows":tuple(result)}
    out["proof_sha256"]=_hash(out)
    return out
