"""Conservative source-bound decision impact scope; never a source signer.

Base fixed raw geometry components are retained verbatim as necessary
influence. Expand them with possible-centre envelope links so a narrower
possible geometry, not yet independently ruled out, cannot disappear.
This is a SUPERGRAPH of the preexisting fixed-centre/overwidth graph.

For a distance scalar, a component envelope is a lower distance bound:
any possible resulting zone contained by that envelope cannot be closer
than that bound. Equality remains in scope (ties). Local membership,
reactions/ratings and role eligibility remain separately mandatory.
Cross-period rating/parent paths are explicit and first obstacle scopes
must traverse them. No distance-only removal of a connected candidate.
"""
from collections import defaultdict,deque
import math
from .fusion_audit import _hash
from .full_fusion_audit import build_full_influence_graph,_impulse_independent_role_or_exclusion_verified

QUALIFIED={"VERIFIED_HORIZONTAL","VERIFIED_CONVERTED","VERIFIED_AUXILIARY"}

def _gap(a,b):
    return max(0.,a[0]-b[1],b[0]-a[1])

def _distance(bounds,price):
    return max(0.,bounds[0]-price,price-bounds[1])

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

def _local_exact(row):
    return all(row.get(k) is True for k in ("all_actual_members_verified","local_ledger_verified","local_rating_exact"))

def _unresolved_reason(key,receipts,rows,graph):
    r=receipts[key];p=graph["member_proofs"].get(key)
    if key in graph["exclusions"]:return None
    if key in graph["overwidth_keys"]:return "OVERWIDTH_GEOMETRY_UNKNOWN"
    if r["method"]=="impulse_origin" and not _impulse_independent_role_or_exclusion_verified(r):
        return "IMPULSE_INDEPENDENT_ROLE_OR_EXCLUSION_UNPROVED"
    if r["method"]=="density":return "DENSITY_INDEPENDENT_FORMAL_ROLE_UNPROVED"
    if r["disposition"] not in QUALIFIED or p is None:return "RAW_ROLE_OR_ACTUAL_MEMBERSHIP_UNPROVED"
    zid,proof=p
    if proof["status"]!="VERIFIED" or proof["role"]!=rows[zid]["kind"]:return "RAW_MEMBER_ROLE_OR_LEDGER_UNPROVED"
    if not _local_exact(rows[zid]):return "ACTUAL_FUSION_LEDGER_OR_LOCAL_RATING_UNPROVED"
    return None

def _reachable(graph,seeds,parent=False):
    nodes=graph["nodes"];adj={k:set(v) for k,v in graph["adjacency"].items()}
    if parent:
        # Alternative same-role parent associations may affect selected
        # geometry/rating and ties. Child and possible parent whole
        # envelopes overlap inclusive; rating edges already above.
        for a,x in nodes.items():
            if x["timeframe"] not in ("MN","W1"):continue
            for b,y in nodes.items():
                if y["timeframe"] in ("D1","H4") and x["role"]==y["role"] and _gap(x["bounds"],y["bounds"])==0.:
                    adj[a].add(b);adj[b].add(a)
    paths={k:(k,) for k in sorted(seeds)};q=deque(paths)
    while q:
        k=q.popleft()
        for v in sorted(adj[k]):
            if v not in paths:paths[v]=paths[k]+(v,);q.append(v)
    return paths

def audit_nearest_distance_impact(receipts,rows,atrs,graph,*,timeframe,price,selected_zone_id,raw_geometry_complete,method_result_count,instrument_id=None):
    """Prove only the canonical full-scope C scalar, not T/parent/rank."""
    return _audit_distance_impact(receipts,rows,atrs,graph,timeframe=timeframe,price=price,
        selected_zone_id=selected_zone_id,raw_geometry_complete=raw_geometry_complete,
        method_result_count=method_result_count,instrument_id=instrument_id)


def _audit_distance_impact(receipts,rows,atrs,graph,*,timeframe,price,selected_zone_id,raw_geometry_complete,method_result_count,instrument_id=None,local_d1_diagnostic=False):
    """Internal common graph arithmetic; the public canonical gate above or
    the distinctly labeled local-only source wrapper owns scope validation."""

    out={"status":"BLOCKED","nearest_C_scalar_proved":False,"nearest_identity_scope_proved":False,
         "selected_zone_id":selected_zone_id,"timeframe":timeframe,"distance":None,
         "formal_eligible":False,"ranking_eligible":False,"reason":None}
    def finish(reason=None):
        if reason:out["reason"]=reason
        return {**out,"proof_sha256":_hash(out)}
    try:
        from .period_scope import review_periods
        from .calculation import METHODS
        if local_d1_diagnostic:
            if set(atrs)!={"D1"} or timeframe!="D1" or any(k[0]!="D1" for k in receipts):
                return finish("LOCAL_D1_ONLY_SCOPE_REQUIRED")
            periods=("D1",)
        else:
            periods=review_periods(instrument_id,atrs)
        if (raw_geometry_complete is not True or method_result_count!=len(periods)*len(METHODS) or graph.get("base_preserved") is not True
            or timeframe not in atrs or not math.isfinite(float(price)) or price<=0):
            return finish("COMPLETE_INDEPENDENT_RAW_AND_GRAPH_SCOPE_REQUIRED")
        same=[r for r in rows.values() if r["timeframe"]==timeframe]
        if not same:return finish("NO_OBSERVED_CANDIDATE_FOR_DISTANCE_WITNESS")
        row=rows.get(selected_zone_id)
        # A proven distance scalar does not need a tie winner: a stable
        # geometric witness may be selected solely for the distance proof.
        # Its ID must never be substituted for the selected T/parent identity.
        if selected_zone_id is None:
            row=min(same,key=lambda r:(_distance(r["bounds"],price),r["zone_id"]))
        if row is None or row["timeframe"]!=timeframe:return finish("SELECTED_OBSERVED_NEAREST_UNPROVED")
        d=_distance(row["bounds"],price);best=min(_distance(r["bounds"],price) for r in same)
        if d!=best:return finish("SELECTED_NOT_NEAREST_OBSERVED")
        nodes=graph["nodes"];seeds={k for k,v in nodes.items() if v["timeframe"]==timeframe and _distance(v["bounds"],price)<=d}
        keys={k for nid in seeds for k in nodes[nid]["members"]}
        target={(timeframe,x) for x in row["constituents"]}
        if not target<=keys:return finish("SELECTED_MEMBER_COMPONENT_SCOPE_UNPROVED")
        outside={k for k,r in receipts.items() if k[0]==timeframe and k not in keys and k not in graph["exclusions"]}
        # Every possible role component of an outside raw key must be
        # represented, and its whole envelope's lower distance bound must
        # strictly exceed the attainable observed nearest.
        witnesses=[];unproved=[];base=graph["component_by_member_role"]
        for k in sorted(outside):
            nids=tuple(sorted({base[(k,role)] for role in ("support","resistance") if (k,role) in base}))
            if not nids or any(n in seeds or _distance(nodes[n]["bounds"],price)<=d for n in nids):
                unproved.append(k);continue
            witnesses.append((k,tuple((n,_distance(nodes[n]["bounds"],price)) for n in nids)))
        unresolved=tuple((k,why) for k in sorted(keys) if (why:=_unresolved_reason(k,receipts,rows,graph)))
        outside_unknown=tuple((k,why) for k,_ in witnesses if (why:=_unresolved_reason(k,receipts,rows,graph)))
        rating_paths=_reachable(graph,seeds,parent=True)
        rating_keys={k for n in rating_paths for k in nodes[n]["members"]}
        rating_unresolved=tuple((k,why) for k in sorted(rating_keys) if (why:=_unresolved_reason(k,receipts,rows,graph)))
        unique=bool(sum(_distance(r["bounds"],price)==d for r in same)==1)
        # C scalar is independent of a tie's star order, but an ambiguous
        # selected identity never promotes T/confluence or ranking.
        proved=not unresolved and not unproved and _local_exact(row)
        out.update(status="INDEPENDENT_NEAREST_DISTANCE_IMPACT_SCOPE",distance=d,observed_unique_nearest=unique,
                   distance_witness_zone_id=row["zone_id"],
                   graph_sha256=graph["decision_graph_sha256"],base_graph_sha256=graph["base_graph_sha256"],
                   base_component_count=graph["base_component_count"],expanded_component_count=graph["expanded_component_count"],
                   geometric_scope_component_count=len(seeds),geometric_scope_raw_count=len(keys),
                   unresolved_relevant_count=len(unresolved),unresolved_relevant=unresolved,
                   disconnected_raw_count=len(witnesses),disconnected_unresolved_raw_count=len(outside_unknown),
                   disconnected_unresolved_raw=outside_unknown,disconnected_proof_sha256=_hash(witnesses),
                   unproved_outside=tuple(unproved),selected_rating_parent_scope_raw_count=len(rating_keys),
                   selected_rating_parent_unresolved_count=len(rating_unresolved),
                   selected_rating_parent_dependency_sha256=_hash(tuple(sorted(rating_paths.items()))),
                   nearest_C_scalar_proved=proved,
                   # Full nearest identity/parent/rating is a different
                   # qualification; this scalar proof cannot grant it.
                   nearest_identity_scope_proved=False)
        return finish(None if proved else "RELEVANT_ROLE_FUSION_OR_NEAREST_IDENTITY_UNRESOLVED")
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError):
        return finish("DECISION_NEAREST_IMPACT_RECONSTRUCTION_UNPROVED")

def audit_local_D1_distance_diagnostic(receipts,rows,atr,graph,*,price,selected_zone_id,seven_geometry):
    """Local seven-method synthetic diagnostic; no canonical 21/28 grant.

    This is separate from audit_nearest_distance_impact: even a positive
    local C distance is not a complete selected identity/full current score.
    """
    from .calculation import METHODS
    out={"status":"LOCAL_D1_DISTANCE_SCOPE_DIAGNOSTIC_ONLY","local_C_scalar_proved":False,
         "local_distance":None,"local_nearest_identity_proved":False,"full_C":None,
         "full_nearest_identity_proved":False,"formal_eligible":False,"ranking_eligible":False}
    try:
        complete=(set(seven_geometry)==set(METHODS) and all(
            item.get("exact") is True for item in seven_geometry.values()))
        core=_audit_distance_impact(receipts,rows,{"D1":atr},graph,timeframe="D1",price=price,
            selected_zone_id=selected_zone_id,raw_geometry_complete=complete,method_result_count=len(seven_geometry),
            local_d1_diagnostic=True)
        out.update(local_C_scalar_proved=core["nearest_C_scalar_proved"],
                   local_distance=core["distance"] if core["nearest_C_scalar_proved"] else None,
                   local_nearest_identity_proved=(core["nearest_C_scalar_proved"] is True and
                       core.get("observed_unique_nearest") is True and
                       core.get("distance_witness_zone_id")==selected_zone_id),
                   local_unresolved_relevant_count=core.get("unresolved_relevant_count"),
                   local_unresolved_relevant=core.get("unresolved_relevant",()),
                   local_disconnected_unresolved_count=core.get("disconnected_unresolved_raw_count"),
                   local_graph_scope_receipt_sha256=core["proof_sha256"],reason=core.get("reason"))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
        out["reason"]="LOCAL_D1_NEAREST_SOURCE_SCOPE_UNPROVED"
    return {**out,"proof_sha256":_hash(out)}
