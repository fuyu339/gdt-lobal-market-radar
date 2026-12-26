"""Owner-local D02 necessary geometry corridor, never an effective target.

An outside individual raw interval can be excluded as a direct raw coordinate,
but not from fusion if its conservative component reaches the corridor.
Missing geometry, ambiguous identities, role hypotheses and global scope all
remain explicit. No actual target, RR or score.
"""
from math import isfinite
from collections import Counter,defaultdict
from .hybrid_math import digest
from src.production.structure.calculation import METHODS
from .hybrid_corridor_graph_projection import build_decision_influence_graph
from src.production.structure.fusion_audit import _hash

def _pos(v):return type(v)in(int,float) and isfinite(v) and v>0

def complete_geometry(coverage,*,eligible_context=False):
    if set(coverage)!=set(METHODS):return False
    for m,q in coverage.items():
        if q.get('independent_geometry_anchor_count')!=q.get('raw_geometry_count'):return False
        if q.get('raw_geometry_universe_complete')is True:continue
        fc=q.get('fibonacci_context')or{}
        if not(eligible_context and m=='fibonacci' and fc.get('status')=='PROVED_ABSENT_FIB_CONTEXT_INELIGIBLE_ONLY'
            and fc.get('eligible_context_geometry_complete')is True and fc.get('candidate_only')is True and fc.get('formal')is None
            and fc.get('legacy_geometry_complete')is False and fc.get('proved_context_ineligible_absent_count',0)>0
            and fc.get('proved_context_ineligible_absent_count')==fc.get('missing_expected_count')):return False
    return True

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

def _graph_indexes_bound(graph,period,rows):
    """Check consumed lookup/width metadata agrees with the hashed nodes.

    The graph hash covers nodes+adjacency, not its inverse lookup or flattened
    overwidth index. Check both without rebuilding per candidate. This is a
    consistency check, not an independent formal graph/role certificate.
    """
    try:
        by={};wide=set()
        for nid,node in graph['nodes'].items():
            if node['timeframe']!=period or node['role'] not in ('support','resistance'):return False
            members=node['members']
            if not members or len(members)!=len(set(members)):return False
            if any(k[0]!=period or k[1] not in rows for k in members):return False
            bounds=(min(rows[k[1]]['bounds'][0] for k in members),max(rows[k[1]]['bounds'][1] for k in members))
            if tuple(node['bounds'])!=bounds:return False
            w=set(node['overwidth_members'])
            if not w<=set(members):return False
            wide.update(w)
            for k in members:
                key=(k,node['role'])
                if key in by:return False
                by[key]=nid
        expected={((period,k),role)for k in rows for role in ('support','resistance')}
        return set(by)==expected and by==graph['component_by_member_role'] and wide==set(graph['overwidth_keys'])
    except (KeyError,TypeError,ValueError,IndexError):
        return False


def audit(*,period,entry,direction,atr,raw,coverage,selected,graph=None,stop=None):
    out={'scope':'CURRENT_LOCAL_D02_CORRIDOR_NECESSARY_GEOMETRY_ONLY','M5':'LOCKED',
         'raw_geometry_complete':False,'eligible_context_geometry_complete':False,'outside_direct_raw_count':0,'within_or_touching_corridor_raw_count':0,
         'geometry_unknown_count':0,'outside_conservative_component_raw_count':None,'potential_corridor_component_raw_count':None,
         'selected_component_members':None,'corridor_fusion_blockers':None,'direct_corridor_role_closed':False,'direct_corridor_role_counts_by_method':{},'possible_component_member_reasons_by_method':{},'direct_ineligible_still_possible_fusion_count':None,'outside_direct_still_possible_fusion_count':None,'local_corridor_closed':False,'conditional_local_raw_space_upper_distance':None,
         'conditional_local_raw_space_to_model_risk_upper':None,'necessary_possible_distance_lower_bound':None,
         'global_first_obstacle':None,'effective_target':None,'reference_RR':None,'net_RR':None,'score_authority':False,
         'formal_exclusions_added':0,'reason':'LOCAL_RAW_GEOMETRY_UNPROVED'}
    if direction not in ('long','short')or not _pos(entry)or not _pos(atr)or not isinstance(selected,dict):return out
    lo,hi=selected['bounds'];edge=lo if direction=='long'else hi
    if not _pos(edge)or not (edge>entry if direction=='long'else edge<entry)or abs(edge-entry)>4*atr:return out
    lower,upper=min(entry,edge),max(entry,edge)
    def overlap(a,b):return a<=upper and b>=lower
    legacy_complete=complete_geometry(coverage);complete=complete_geometry(coverage,eligible_context=True)
    if len(raw)!=sum(q.get('raw_geometry_count',-1)for q in coverage.values()):complete=False
    seen=set();rows_by_key={};direct=defaultdict(Counter);direct_by_key={};status_by_key={};selected_digest=digest(selected['identity'])
    expected='resistance'if direction=='long'else'support'
    for r in raw:
        k=digest(r['identity']);bounds=r.get('bounds',[]);m=r.get('method','UNKNOWN')
        if k in seen or r.get('geometry')is not True or len(bounds)!=2 or not all(_pos(x)for x in bounds)or bounds[0]>bounds[1]:
            out['geometry_unknown_count']+=1;complete=False;direct[m]['UNKNOWN_GEOMETRY_OR_IDENTITY']+=1
            continue
        seen.add(k);rows_by_key[k]=r
        state=r.get('role_state','UNKNOWN_RAW_ROLE')
        if k==selected_digest:reason='SELECTED_PROVED_LOCAL_RAW'
        elif state.startswith('EXACT_CURRENT_TERMINAL_'):reason='DIRECT_INELIGIBLE_TERMINAL'
        elif state=='EXACT_CURRENT_VALID_ROLE_BELOW_STAR_GATE':reason='DIRECT_INELIGIBLE_BELOW_STAR'
        elif state=='EXACT_CURRENT_VALID_RAW_ROLE'and r.get('proved_role') in ('support','resistance'):
            reason='DIRECT_OTHER_PROVED_OPPOSING'if r['proved_role']==expected else'DIRECT_INELIGIBLE_OPPOSITE_ROLE'
        else:reason=state if state in ('RAW_ROLE_UNKNOWN_AUXILIARY_NOT_INDEPENDENT_OBSTACLE','UNKNOWN_CURRENT_DYNAMIC_ROLE_OR_PROJECTION','NO_INDEPENDENT_CURRENT_ROLE_PROOF')else'UNKNOWN_RAW_ROLE'
        status_by_key[k]=reason
        if overlap(*bounds):out['within_or_touching_corridor_raw_count']+=1;direct_by_key[k]=True;direct[m][reason]+=1
        else:out['outside_direct_raw_count']+=1;direct_by_key[k]=False;direct[m]['OUTSIDE_DIRECT_INTERVAL']+=1
    # Selected known geometry is provided by the independent role handoff.
    # A matching identity alone does not transport its edge to this inventory.
    selected_raw=rows_by_key.get(selected_digest)
    if selected_raw is None or selected_raw['method']!=selected.get('method') or tuple(selected_raw['bounds'])!=tuple(selected['bounds']):
        return {**out,'reason':'SELECTED_LOCAL_RAW_GEOMETRY_BINDING_UNKNOWN'}
    if 'role' in selected and (selected['role']!=expected or selected_raw.get('proved_role')!=expected or selected_raw.get('role_state')!='EXACT_CURRENT_VALID_RAW_ROLE'):
        return {**out,'reason':'SELECTED_LOCAL_RAW_ROLE_BINDING_UNKNOWN'}
    out['direct_corridor_role_counts_by_method']={m:dict(direct[m])for m in METHODS}
    out['direct_corridor_role_closed']=complete and selected_digest in seen and direct_by_key.get(selected_digest)is True and all(status_by_key[k]=='SELECTED_PROVED_LOCAL_RAW'or status_by_key[k].startswith('DIRECT_INELIGIBLE_') for k in rows_by_key if direct_by_key.get(k))
    out['raw_geometry_complete']=complete and legacy_complete
    out['eligible_context_geometry_complete']=complete
    if not complete:return {**out,'reason':'INCOMPLETE_SEVEN_METHOD_GEOMETRY_OUTSIDE_DIRECT_COORDINATES_ONLY_NO_FUSION_EXCLUSION'}
    if graph is None:graph=make_graph(period,atr,raw,complete)
    if graph is None:return out
    if graph.get('owner_raw_geometry_sha256')!=digest([period,atr,raw])or graph.get('decision_graph_sha256')!=_hash({'nodes':graph['nodes'],'adjacency':graph['adjacency']}):
        return {**out,'reason':'LOCAL_D02_GRAPH_SOURCE_OR_CONTENT_MISMATCH'}
    if not _graph_indexes_bound(graph,period,rows_by_key):
        return {**out,'reason':'LOCAL_D02_GRAPH_INDEX_OR_COMPONENT_BINDING_UNKNOWN'}
    role='resistance'if direction=='long'else'support'
    key=(period,digest(selected['identity']));nid=graph['component_by_member_role'].get((key,role))
    if nid is None:return {**out,'reason':'SELECTED_LOCAL_RAW_COMPONENT_UNKNOWN'}
    nodes={k:v for k,v in graph['nodes'].items()if v['timeframe']==period and v['role']==role}
    near={k:v for k,v in nodes.items()if overlap(*v['bounds'])}
    out['outside_conservative_component_raw_count']=len({k for i,v in nodes.items()if i not in near for k in v['members']})
    out['potential_corridor_component_raw_count']=len({k for v in near.values()for k in v['members']})
    component=nodes[nid];out['selected_component_members']=len(component['members'])
    impacted={k[1]for v in near.values()for k in v['members']}
    if not impacted<=set(rows_by_key):return {**out,'reason':'LOCAL_D02_COMPONENT_MEMBER_IDENTITY_MISMATCH'}
    by_method=defaultdict(Counter)
    for k in impacted:
        r=rows_by_key[k];by_method[r['method']][status_by_key[k]]+=1
        if not direct_by_key[k]:by_method[r['method']]['OUTSIDE_DIRECT_BUT_POSSIBLE_FUSION']+=1
    out['possible_component_member_reasons_by_method']={m:dict(by_method[m])for m in METHODS}
    out['direct_ineligible_still_possible_fusion_count']=sum(status_by_key[k].startswith('DIRECT_INELIGIBLE_')for k in impacted)
    out['outside_direct_still_possible_fusion_count']=sum(not direct_by_key[k]for k in impacted)

    distances=[max(0.,v['bounds'][0]-entry)if direction=='long'else max(0.,entry-v['bounds'][1])for v in near.values()]
    out['necessary_possible_distance_lower_bound']=min(distances,default=None)
    # Nonexclusive reasons: one component may contain a known wrong-role,
    # terminal or unproved member and also already overlap the entry. Do
    # not treat raw direct ineligibility as a formal fusion exclusion.
    selected_members={k[1] for k in component['members']}
    other_ids=set(near)-{nid}
    out['corridor_fusion_blockers']={
        'selected_component_other_member_count':len(selected_members-{selected_digest}),
        'other_intersecting_component_count':len(other_ids),
        'other_component_entry_overlap_count':sum(v['bounds'][0]<=entry<=v['bounds'][1] for k,v in near.items() if k in other_ids),
        'selected_component_overwidth_member_count':len(component['overwidth_members']),
        'selected_raw_overwidth':key in graph['overwidth_keys'],
        'impacted_unproved_role_member_count':sum(status_by_key[k] not in ('SELECTED_PROVED_LOCAL_RAW','DIRECT_OTHER_PROVED_OPPOSING') and not status_by_key[k].startswith('DIRECT_INELIGIBLE_') for k in impacted),
        'impacted_direct_ineligible_member_count':out['direct_ineligible_still_possible_fusion_count'],
        'actual_fusion_replayed':False,'global_scope_verified':False,
    }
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
