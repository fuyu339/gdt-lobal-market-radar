"""Owner-local D02 necessary geometry corridor, never an effective target.

An outside individual raw interval can be excluded as a direct raw coordinate,
but not from fusion if its conservative component reaches the corridor.
Missing geometry, ambiguous identities, role hypotheses and global scope all
remain explicit. No actual target, RR or score.
"""
from math import isfinite
from .hybrid_math import digest
from src.production.structure.calculation import METHODS
from .hybrid_corridor_graph_projection import build_decision_influence_graph
from src.production.structure.fusion_audit import _hash

def _pos(v):return type(v)in(int,float) and isfinite(v) and v>0

def make_graph(period,atr,raw,complete):
    """Pure conservative frozen D02 graph; no formal role exclusion."""
    if complete is not True or not _pos(atr):return None
    receipts={}
    for q in raw:
        if q['geometry']is not True:return None
        lo,hi=q['bounds'];k=(period,digest(q['identity']))
        if q['method']not in METHODS or not _pos(lo)or not _pos(hi)or lo>hi or k in receipts:return None
        receipts[k]=dict(timeframe=period,zone_id=k[1],method=q['method'],geometry=(lo,hi),disposition='UNKNOWN',current_role=None)
    g=build_decision_influence_graph(receipts,{}, {period:atr})
    if g['base_preserved']is not True or len(g['component_by_member_role'])!=2*len(receipts):return None
    g['owner_raw_geometry_sha256']=digest([period,atr,raw])
    return g

def audit(*,period,entry,direction,atr,raw,coverage,selected,graph=None,stop=None):
    out={'scope':'CURRENT_LOCAL_D02_CORRIDOR_NECESSARY_GEOMETRY_ONLY','M5':'LOCKED',
         'raw_geometry_complete':False,'outside_direct_raw_count':0,'within_or_touching_corridor_raw_count':0,
         'geometry_unknown_count':0,'outside_conservative_component_raw_count':None,'potential_corridor_component_raw_count':None,
         'selected_component_members':None,'local_corridor_closed':False,'conditional_local_raw_space_upper_distance':None,
         'conditional_local_raw_space_to_model_risk_upper':None,'necessary_possible_distance_lower_bound':None,
         'global_first_obstacle':None,'effective_target':None,'reference_RR':None,'net_RR':None,'score_authority':False,
         'formal_exclusions_added':0,'reason':'LOCAL_RAW_GEOMETRY_UNPROVED'}
    if direction not in ('long','short')or not _pos(entry)or not _pos(atr)or not isinstance(selected,dict):return out
    lo,hi=selected['bounds'];edge=lo if direction=='long'else hi
    if not _pos(edge)or not (edge>entry if direction=='long'else edge<entry)or abs(edge-entry)>4*atr:return out
    lower,upper=min(entry,edge),max(entry,edge)
    def overlap(a,b):return a<=upper and b>=lower
    complete=set(coverage)==set(METHODS) and all(q.get('raw_geometry_universe_complete')is True and q.get('independent_geometry_anchor_count')==q.get('raw_geometry_count')for q in coverage.values())
    if len(raw)!=sum(q.get('raw_geometry_count',-1)for q in coverage.values()):complete=False
    seen=set()
    for r in raw:
        k=digest(r['identity']);bounds=r.get('bounds',[])
        if k in seen or r.get('geometry')is not True or len(bounds)!=2 or not all(_pos(x)for x in bounds)or bounds[0]>bounds[1]:
            out['geometry_unknown_count']+=1;complete=False
        elif overlap(*bounds):out['within_or_touching_corridor_raw_count']+=1
        else:out['outside_direct_raw_count']+=1
        seen.add(k)
    out['raw_geometry_complete']=complete
    if not complete:return {**out,'reason':'INCOMPLETE_SEVEN_METHOD_GEOMETRY_OUTSIDE_DIRECT_COORDINATES_ONLY_NO_FUSION_EXCLUSION'}
    if graph is None:graph=make_graph(period,atr,raw,complete)
    if graph is None:return out
    if graph.get('owner_raw_geometry_sha256')!=digest([period,atr,raw])or graph.get('decision_graph_sha256')!=_hash({'nodes':graph['nodes'],'adjacency':graph['adjacency']}):
        return {**out,'reason':'LOCAL_D02_GRAPH_SOURCE_OR_CONTENT_MISMATCH'}
    role='resistance'if direction=='long'else'support'
    key=(period,digest(selected['identity']));nid=graph['component_by_member_role'].get((key,role))
    if nid is None:return {**out,'reason':'SELECTED_LOCAL_RAW_COMPONENT_UNKNOWN'}
    nodes={k:v for k,v in graph['nodes'].items()if v['timeframe']==period and v['role']==role}
    near={k:v for k,v in nodes.items()if overlap(*v['bounds'])}
    out['outside_conservative_component_raw_count']=len({k for i,v in nodes.items()if i not in near for k in v['members']})
    out['potential_corridor_component_raw_count']=len({k for v in near.values()for k in v['members']})
    component=nodes[nid];out['selected_component_members']=len(component['members'])
    distances=[max(0.,v['bounds'][0]-entry)if direction=='long'else max(0.,entry-v['bounds'][1])for v in near.values()]
    out['necessary_possible_distance_lower_bound']=min(distances,default=None)
    # The selected raw is proved current local geometry/role upstream. Only
    # a singleton conservative component and NO other intersecting component
    # can close this *local raw* directional corridor. No actual fusion or
    # higher scope grant, not a global first target certification.
    if set(near)!={nid}or len(component['members'])!=1 or key in graph['overwidth_keys']:
        return {**out,'reason':'POSSIBLE_NEARER_TIE_OR_FUSION_COMPONENT_INFLUENCE_RETAINS_UNKNOWN'}
    distance=abs(edge-entry)
    out.update(local_corridor_closed=True,conditional_local_raw_space_upper_distance=distance,
               reason='LOCAL_RAW_CORRIDOR_CLOSED_IF_SELECTED_RAW_RETAINED_GLOBAL_FUSION_ROLE_AND_TARGET_UNKNOWN')
    if _pos(stop)and(stop<entry if direction=='long'else stop>entry):
        out['conditional_local_raw_space_to_model_risk_upper']=distance/abs(entry-stop)
    return out
