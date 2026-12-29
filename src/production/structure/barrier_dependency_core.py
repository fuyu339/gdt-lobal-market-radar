"""Generic structural dependency and A/B/C/D proof classification.

Consumes a previously independently reconstructed graph and separately
qualified role evidence; this module is not the source or eligibility
authority. It never fetches data or proves a strategy, price, target,
formal entitlement or trade by itself. Missing scope proofs remain D.
"""
def _impulse_independent_role_or_exclusion_verified(receipt):
    """Completion is NOT independent current role/lifecycle/exclusion proof.

    There is no authenticated independent position-role producer consuming A
    completion, post-known reactions and causal version registration yet.
    No caller-supplied label or completion hash can substitute for that
    missing producer. Keep both possible directions until it exists. The
    independent reaction-clock diagnostic below remains available.
    """
    return False

def _density_neutral_barrier_receipt(receipt,role):
    """Only independently audited neutral density is a Ch29 standalone."""
    return (receipt is not None and role=="both" and receipt.get("current_role")=="both"
            and receipt.get("original_role")=="unknown" and receipt.get("disposition")=="VERIFIED_AUXILIARY"
            and receipt.get("basis")=="AUDITED_HISTORICAL_DENSITY_BOTH_ROLES")

def _barrier_dependency_paths(graph,needed,scope_lo,scope_hi):
    """Backwards dependency traversal to an actual possible target region.

    Component geometry comes from the independently reconstructed all-raw
    influence graph. Same-period geometry and MN/W1 mutual upgrades remain
    bidirectional. Parent selection is NOT bidirectional: original §§12.8,
    13.1 keep cross-period identities independent and only D1/H4 select a
    higher MN/W1 parent. Both production link_exact_events and the independent
    parent-rating oracle compute higher stars from MN/W1 ledgers alone, and
    then link each lower zone. Changing an out-of-scope lower candidate
    cannot modify higher-parent geometry/stars or another lower candidate's
    parent selection. The raw finest price prefix stays fixed.

    Starting from a potentially affected in-scope region, follow each edge
    from that dependent region to its possible influencer. Thus a lower
    target may depend on an overlapping higher parent; a higher target
    does not depend on a lower child. No new role, distance-only exclusion,
    geometry narrowing, target or score proof is granted.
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
                # Backwards dependency: a lower target can consult its
                # higher parent, never the reverse. MN/W1 mutual rating
                # edges above remain symmetric; lower siblings cannot feed
                # an already-selected higher component through a parent.
                edges[l][h]="POSSIBLE_PARENT_OVERLAP"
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
    # Explicit directed edge inventory (dependent -> influencer). Symmetric
    # base relations intentionally appear in both directions.
    return paths,tuple((k,v,reason) for k in sorted(edges) for v,reason in sorted(edges[k].items()))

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
    unproved_impulse_keys=set();unproved_density_member_keys=set()
    def intersects(bounds):return max(float(bounds[0]),scope_lo)<=min(float(bounds[1]),scope_hi)
    def make(state,reason,path=(),**extra):return {"state":state,"reason":reason,"influence_path":path,**extra}
    for key,r in sorted(rows.items()):
        tf,m,zid=key;shortkey=(tf,zid);bounds=tuple(map(float,r["geometry"]));disp=r["disposition"];role=r["current_role"]
        impulse_unproved=m=="impulse_origin" and not _impulse_independent_role_or_exclusion_verified(r)
        if impulse_unproved:
            disp="UNKNOWN";unproved_impulse_keys.add(shortkey)
        density_member_unproved=m=="density"
        neutral_density_qualified=(density_member_unproved and _density_neutral_barrier_receipt(r,role)
            and isinstance(qualified_raw.get(key),dict) and qualified_raw[key].get("standalone_method")=="density")
        if density_member_unproved:
            # An independently proved neutral standalone barrier can be A,
            # never a directional member of a qualified fused region.
            unproved_density_member_keys.add(shortkey)
            if not neutral_density_qualified:disp="UNKNOWN";role="both"
        node=by_role.get((shortkey,needed));path=paths.get(node,())
        if key in qualified_raw and not impulse_unproved and (not density_member_unproved or neutral_density_qualified):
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
        if zid in qualified_fused and any(k in unproved_impulse_keys for k in keys):
            x=make("D","FUSED_IMPULSE_INDEPENDENT_ROLE_OR_EXCLUSION_UNPROVED")
        elif zid in qualified_fused and any(k in unproved_density_member_keys for k in keys):
            x=make("D","FUSED_DENSITY_INDEPENDENT_FORMAL_ROLE_OR_EXCLUSION_UNPROVED")
        elif zid in qualified_fused:
            x=make("A","EXACT_ACTUAL_FULL_FUSED_ROLE_LEDGER_RATING_QUALIFIED",target=qualified_fused[zid])
        elif r["kind"]!=needed and r.get("all_actual_members_verified") is True and not any(
                k in unproved_impulse_keys or k in unproved_density_member_keys for k in keys):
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

def _direct_pairwise_rating_dependency(nodes,adjacency,seeds):
    """Selected/competing higher nodes require direct LOCAL rating peers.

    Each node already contains the possible same-period influence closure.
    Pairwise cross-period upgrades consume the counterpart's LOCAL geometry
    and reaction ledger, not a recursively upgraded star. A lower seed is
    not a source of a higher rating. No formal qualification is granted.
    """
    rating_seeds={n for n in seeds if nodes[n]["timeframe"] in ("MN","W1")}
    reached=set(seeds)|{other for nid in rating_seeds for other in adjacency[nid]}
    return rating_seeds,reached
