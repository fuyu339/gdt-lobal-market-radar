"""Public code-only projection of exact necessary influence arithmetic.

No formal producer replacement, data enrollment or source signing. Extracted
functions are used solely by the conservative owner-local obstacle diagnostic.
"""
from collections import defaultdict
import math
from src.production.structure.fusion_audit import _hash,_stamp
from src.production.structure.reviewer import digest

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

def _impulse_independent_role_or_exclusion_verified(receipt):
    """Only the exact source-bound current-cutoff negative can pass here.

    Completed or research-role PASS does not verify a formal current role.
    A right-censored status alone also proves nothing; the independent
    reviewer must bind the complete known synthetic prefix and raw identity.
    Never grant a global or future exclusion, direction, or market authority.
    """
    try:
        from src.production.structure.section_12_4_completion import current_cutoff_noncompletion_proved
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

def _gap(a,b):
    return max(0.,a[0]-b[1],b[0]-a[1])

def build_decision_influence_graph(receipts,rows,atrs):
    """Retain base graph and conservatively expand possible envelope influence.

    Any subinterval or point inside independently enumerated raw geometry has
    representative price inside its source envelope. Initial clustering may
    connect if possible centre gap <= .5ATR; even overlap merge cannot cross
    genuinely separated whole component envelopes. The old 1ATR-centre
    and overwidth links are retained, not replaced by a tighter assumption.
    No extra formal exclusion; role hypotheses and explicit exclusions come
    from the existing independently recomputed raw/member graph.
    """
    base=build_full_influence_graph(receipts,rows,atrs);old=base["nodes"]
    for tf,a in atrs.items():
        if not math.isfinite(float(a)) or a<=0:raise ValueError("DECISION_GRAPH_ATR_INVALID")
    for v in old.values():
        lo,hi=v["bounds"]
        # The generic geometry graph does not impose a positive-price
        # rule on yields or other signed research quantities. Only finite,
        # ordered, representable envelope geometry is required here.
        if not all(math.isfinite(float(x)) and math.isfinite(2.*float(x)) for x in (lo,hi)) or lo>hi:
            raise ValueError("DECISION_GRAPH_ENVELOPE_INVALID")
    # Expand within each period and role to a fixed point. A newly merged
    # component envelope can span an intervening gap and connect another
    # possible component, so a one-pass pairwise edge test is insufficient.
    partitions=defaultdict(list)
    for k,n in old.items():partitions[(n["timeframe"],n["role"])].append(k)
    groups={}
    for (tf,role),ids in sorted(partitions.items()):
        ordered=sorted(ids,key=lambda k:(old[k]["bounds"],k));batch=[];hi=None
        for k in ordered:
            lo,end=old[k]["bounds"]
            if batch and lo-hi>.5*atrs[tf]:
                groups[batch[0]]=set(batch);batch=[];hi=None
            batch.append(k);hi=end if hi is None else max(hi,end)
        if batch:groups[batch[0]]=set(batch)
    nodes={};by={};old_to_new={}
    for _,members in groups.items():
        xs=[old[k] for k in members];tf=xs[0]["timeframe"];role=xs[0]["role"]
        raw_keys=tuple(sorted({k for x in xs for k in x["members"]}))
        wide=tuple(sorted({k for x in xs for k in x.get("overwidth_members",())}))
        bounds=(min(x["bounds"][0] for x in xs),max(x["bounds"][1] for x in xs))
        mid=_hash([tf,role,raw_keys])
        if mid in nodes:raise ValueError("DECISION_GRAPH_DUPLICATE_COMPONENT")
        nodes[mid]={"timeframe":tf,"role":role,"members":raw_keys,"bounds":bounds,"overwidth_members":wide}
        for k in raw_keys:
            if (k,role) in by:raise ValueError("DECISION_GRAPH_DUPLICATE_RAW_ROLE")
            by[(k,role)]=mid
        for k in members:old_to_new[k]=mid
    # Every old relation remains, even if the later envelope graph might
    # otherwise claim separation. Re-evaluate higher-period rating overlap
    # on expanded component envelopes to capture indirect rating paths.
    adj={k:set() for k in nodes}
    for k,neighbors in base["adjacency"].items():
        for b in neighbors:
            a,z=old_to_new[k],old_to_new[b]
            if a!=z:adj[a].add(z);adj[z].add(a)
    for a,x in nodes.items():
        if x["timeframe"]!="MN":continue
        for b,y in nodes.items():
            if y["timeframe"]=="W1" and x["role"]==y["role"] and _gap(x["bounds"],y["bounds"])<=atrs["W1"]:
                adj[a].add(b);adj[b].add(a)
    if set(by)!=set(base["component_by_member_role"]) or set(old_to_new)!=set(old):
        raise ValueError("DECISION_GRAPH_BASE_ROLE_OR_COMPONENT_MISSING")
    # Check the actual observed group is represented in its own role
    # and every raw member's geometry lies inside its possible component.
    for zid,row in rows.items():
        tf,role=row["timeframe"],row["kind"];members=tuple(row["constituents"])
        if not members or len(members)!=len(set(members)):raise ValueError("DECISION_GRAPH_ACTUAL_MEMBER_SET_INVALID")
        ids={by.get(((tf,k),role)) for k in members}
        if len(ids)!=1 or None in ids:raise ValueError("DECISION_GRAPH_ACTUAL_CLUSTER_COMPONENT_SPLIT")
        lo,hi=nodes[next(iter(ids))]["bounds"];a,b=row["bounds"]
        if not lo<=a<=b<=hi:raise ValueError("DECISION_GRAPH_ACTUAL_BOUNDS_ESCAPE")
    # Export same graph contract used by first-obstacle and parent gates.
    adj={k:tuple(sorted(v)) for k,v in adj.items()}
    output={**base,"nodes":nodes,"component_by_member_role":by,"adjacency":adj,
            "base_component_count":len(old),"expanded_component_count":len(nodes),
            "base_graph_sha256":_hash({"nodes":old,"adjacency":base["adjacency"]}),
            "decision_graph_sha256":_hash({"nodes":nodes,"adjacency":adj}),
            "base_preserved":True}
    return output
