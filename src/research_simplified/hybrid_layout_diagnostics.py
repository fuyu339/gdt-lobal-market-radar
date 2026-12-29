"""Price-free diagnostics from already computed private candidate details.

Counts are stage evidence, not qualifications. A G12 watch boundary is not
a frozen protection. Known raw geometry never certifies the global obstacle.
No source reads, score changes or retrospective recomputation.
"""
from collections import Counter
from math import isfinite
from .hybrid_math import digest

PLAN_REASONS=frozenset((
 'SAME_EVENT_OWNERSHIP_OR_LAYOUT_UNPROVED',
 'PA_PATTERN_PROVED_PROTECTION_UNPROVED',
 'PA_FROZEN_LIMIT_REFERENCE_PATHS_ONLY_GLOBAL_TARGET_COST_AND_FILL_UNPROVED',
 'G12_WATCH_ZONE_ONLY_NO_FUTURE_TRIGGER_OR_FROZEN_STOP',
 'G_EARLY_ZONE_SCENARIO_ONLY_NO_RETEST_OR_FILL',
 'G_CONFIRMED_MODEL_PROTECTION_ONLY_NEXT_QUOTE_AND_GLOBAL_TARGET_UNKNOWN',
))
STRATEGIES=('PA','G1','G2','G3','G4','G5','G6')
CORRIDOR_REASONS=frozenset((
    'LOCAL_RAW_GEOMETRY_UNPROVED',
    'SELECTED_LOCAL_RAW_GEOMETRY_BINDING_UNKNOWN',
    'SELECTED_LOCAL_RAW_ROLE_BINDING_UNKNOWN',
    'INCOMPLETE_SEVEN_METHOD_GEOMETRY_OUTSIDE_DIRECT_COORDINATES_ONLY_NO_FUSION_EXCLUSION',
    'LOCAL_D02_GRAPH_SOURCE_OR_CONTENT_MISMATCH',
    'LOCAL_D02_GRAPH_INDEX_OR_COMPONENT_BINDING_UNKNOWN',
    'SELECTED_LOCAL_RAW_COMPONENT_UNKNOWN',
    'LOCAL_D02_COMPONENT_MEMBER_IDENTITY_MISMATCH',
    'POSSIBLE_NEARER_TIE_OR_FUSION_COMPONENT_INFLUENCE_RETAINS_UNKNOWN',
    'LOCAL_RAW_CORRIDOR_CLOSED_IF_SELECTED_RAW_RETAINED_GLOBAL_FUSION_ROLE_AND_TARGET_UNKNOWN',
))
FUSION_COUNTS=(
    'selected_component_other_member_count',
    'other_intersecting_component_count',
    'other_component_entry_overlap_count',
    'selected_component_overwidth_member_count',
    'impacted_unproved_role_member_count',
    'impacted_direct_ineligible_member_count',
)

def _pos(x):return type(x) in (int,float) and isfinite(x) and x>0
def _range(x):return isinstance(x,(list,tuple))and len(x)==2 and all(_pos(v)for v in x) and x[0]<=x[1]
def _bound(obj,d):
    return isinstance(obj,dict)and obj.get('candidate_id')==d.get('candidate_id')and obj.get('snapshot_id')==d.get('snapshot_id')and obj.get('M5')=='LOCKED'and obj.get('score_authority')is False
def _plan_valid(p,d):
    if d.get('publication')!='BLOCKED_PRIVATE_ONLY' or d.get('M5')!='LOCKED' or d.get('actual_order')is not False:return False
    if not _bound(p,d)or p.get('schema')!='GDT_PRIVATE_CONDITIONAL_PLAN_V1' or p.get('publication')!='BLOCKED_PRIVATE_ONLY':return False
    if any(p.get(k)is not None for k in ('actual_entry','actual_stop','effective_target','reference_RR','net_RR','formal_trade_eligible'))or p.get('actual_order')is not False:return False
    try:return p.get('plan_sha256')==digest({k:v for k,v in p.items()if k!='plan_sha256'})
    except (TypeError,ValueError):return False

def classify(d):
    """Return fixed reason enums only, independent from valuation or ranking."""
    p=d.get('conditional_plan');stage=d.get('strategy')
    result={'layout':'PLAN_ABSENT_OR_UNBOUND','protection':'UNKNOWN','global_target':'UNKNOWN',
            'local_obstacle':'UNKNOWN','higher_obstacle':'UNKNOWN','reason':'PLAN_ABSENT_OR_UNBOUND'}
    if _plan_valid(p,d):
        result['reason']=p['reason'] if p.get('reason')in PLAN_REASONS else 'UNRECOGNIZED_PLAN_REASON'
        result['layout']='OBSERVATION_ZONE' if _range(p.get('observation_zone')) else 'SEALED_LAYOUT_UNKNOWN'
        if stage in ('G1','G2') and result['reason']=='G12_WATCH_ZONE_ONLY_NO_FUTURE_TRIGGER_OR_FROZEN_STOP':
            result['protection']='FUTURE_TRIGGER_REQUIRED'
            if _pos(p.get('provisional_watch_boundary'))and _range(p.get('provisional_watch_distance_range')):
                result['protection']='PROVISIONAL_WATCH_BOUNDARY_ONLY'
        elif stage not in ('G1','G2') and _pos(p.get('conditional_model_protection'))and p['conditional_model_protection']==d.get('conditional_model_protection'):
            result['protection']='CONDITIONAL_MODEL_PROTECTION'
    q=d.get('seven_obstacle_diagnostic')
    if _bound(q,d) and q.get('scope')=='CURRENT_SEVEN_METHOD_KNOWN_LOCAL_GEOMETRY_ONLY' and q.get('global_first_obstacle')is None and q.get('unknown_nearer_possible')is True:
        if q.get('reason')=='KNOWN_LOCAL_GEOMETRY_OVERLAPPING_OR_TIED':result['local_obstacle']='OVERLAP_OR_TIE'
        elif q.get('reason')=='NO_KNOWN_LOCAL_OPPOSING_GEOMETRY_WITHIN_4ATR':result['local_obstacle']='NO_KNOWN_EDGE_NOT_NO_OBSTACLE'
        elif _pos(q.get('known_local_nearest_edge')):
            result['local_obstacle']='KNOWN_RAW_EDGE_GLOBAL_UNKNOWN'
            corridor=q.get('local_corridor')
            if isinstance(corridor,dict) and corridor.get('reason')=='POSSIBLE_NEARER_TIE_OR_FUSION_COMPONENT_INFLUENCE_RETAINS_UNKNOWN':
                result['local_obstacle']='KNOWN_RAW_EDGE_FUSION_UNRESOLVED'
    h=d.get('higher_obstacle_diagnostic')
    if _bound(h,d) and h.get('schema')=='GDT_PRIVATE_CROSS_PERIOD_OBSTACLE_DIAGNOSTIC_V1' and h.get('global_first_obstacle')is None and h.get('unknown_nearer_possible')is True:
        status=h.get('combined_known_status')
        if status in ('OVERLAPPING_OR_TIED_LOCAL_OR_HIGHER','TIED_LOCAL_AND_HIGHER_GEOMETRY_UNKNOWN'):
            result['higher_obstacle']='OVERLAP_OR_TIE'
        elif _pos(h.get('nearest_known_higher_edge')):result['higher_obstacle']='KNOWN_HIGHER_RAW_EDGE_GLOBAL_UNKNOWN'
        else:result['higher_obstacle']='NO_KNOWN_HIGHER_EDGE_NOT_NO_OBSTACLE'
    return result

def _corridor_detail(d):
    # Safe summaries preserve missing vs malformed evidence; a local raw
    # geometry closure is not an independently replayed fusion or target.
    q=d.get('seven_obstacle_diagnostic')
    if not (_bound(q,d) and q.get('scope')=='CURRENT_SEVEN_METHOD_KNOWN_LOCAL_GEOMETRY_ONLY'
            and q.get('global_first_obstacle') is None and q.get('unknown_nearer_possible') is True
            and all(q.get(x) is None for x in ('effective_target','reference_RR','net_RR'))):
        return 'NO_BOUND_LOCAL_DIAGNOSTIC',None
    c=q.get('local_corridor')
    if not isinstance(c,dict):return 'CORRIDOR_NOT_REQUESTED_OR_UNAVAILABLE',None
    if (c.get('scope')!='CURRENT_LOCAL_D02_CORRIDOR_NECESSARY_GEOMETRY_ONLY'
        or c.get('M5')!='LOCKED' or c.get('score_authority') is not False
        or type(c.get('formal_exclusions_added')) is not int or c['formal_exclusions_added']!=0
        or any(c.get(x) is not None for x in ('global_first_obstacle','effective_target','reference_RR','net_RR'))
        or not _pos(q.get('known_local_nearest_edge'))):
        return 'CORRIDOR_SCOPE_OR_AUTHORITY_UNBOUND',None
    reason=c.get('reason')
    if reason not in CORRIDOR_REASONS:return 'CORRIDOR_REASON_UNKNOWN',None
    b=c.get('corridor_fusion_blockers')
    if b is None:return reason,None
    closed='LOCAL_RAW_CORRIDOR_CLOSED_IF_SELECTED_RAW_RETAINED_GLOBAL_FUSION_ROLE_AND_TARGET_UNKNOWN'
    unresolved='POSSIBLE_NEARER_TIE_OR_FUSION_COMPONENT_INFLUENCE_RETAINS_UNKNOWN'
    if (reason not in (closed,unresolved) or not isinstance(b,dict)
        or set(b)!=set(FUSION_COUNTS)|{'selected_raw_overwidth','actual_fusion_replayed','global_scope_verified'}
        or any(type(b[k]) is not int or b[k]<0 for k in FUSION_COUNTS)
        or type(b['selected_raw_overwidth']) is not bool
        or b['actual_fusion_replayed'] is not False or b['global_scope_verified'] is not False
        or b['other_component_entry_overlap_count']>b['other_intersecting_component_count']
        or c.get('selected_component_members')!=b['selected_component_other_member_count']+1
        or b['selected_component_overwidth_member_count']>b['selected_component_other_member_count']+1
        or (b['selected_raw_overwidth'] and b['selected_component_overwidth_member_count']==0)):
        return 'CORRIDOR_FUSION_BLOCKER_METADATA_UNBOUND',None
    local_closed=(b['selected_component_other_member_count']==0
                  and b['other_intersecting_component_count']==0 and not b['selected_raw_overwidth'])
    if c.get('local_corridor_closed') is not local_closed or (reason==closed)!=local_closed:
        return 'CORRIDOR_FUSION_BLOCKER_METADATA_UNBOUND',None
    return reason,b

def _conditional_edge_detail(d):
    """Count only exact same-detail recomputations of present diagnostics.

    Historical plans may not have this field: absence is not a negative
    observation. Rebuilding from retained evidence uses no market reads.
    """
    from .hybrid_conditional_plan import build
    p=d.get('conditional_plan')
    if not _plan_valid(p,d):return 'PLAN_ABSENT_OR_UNBOUND',None
    if 'conditional_entry_edge_relation' not in p:return 'NOT_COMPUTED_OR_NO_BOUND_RELATION',None
    try:
        rebuilt=build(d)
    except (TypeError,ValueError,KeyError,AttributeError,IndexError):
        return 'RELATION_UNBOUND',None
    q=p['conditional_entry_edge_relation']
    if rebuilt!=p or not isinstance(q,dict):return 'RELATION_UNBOUND',None
    return 'BOUND_CURRENT_RAW_EDGE_ONLY',q['relations']

def summarize(details):
    by={}
    for d in details:
        k=d.get('strategy')
        if k not in STRATEGIES:raise ValueError('LAYOUT_DIAGNOSTIC_STRATEGY')
        row=by.setdefault(k,{'candidate_count':0,'layout':Counter(),'protection':Counter(),'global_target':Counter(),
                             'local_obstacle':Counter(),'higher_obstacle':Counter(),'reason':Counter(),'higher_scope':Counter(),'corridor_reason':Counter(),'corridor_blocker_coverage':Counter(),
                             'corridor_blocker_candidate_counts':Counter(),'corridor_blocker_member_occurrences':Counter(),
                             'conditional_edge_coverage':Counter(),'conditional_edge_candidate_counts':Counter(),
                             'conditional_edge_path_occurrences':Counter()})
        row['candidate_count']+=1
        for name,reason in classify(d).items():row[name][reason]+=1
        edge_status,relations=_conditional_edge_detail(d)
        row['conditional_edge_coverage'][edge_status]+=1
        if relations is not None:
            for relation in set(relations.values()):
                row['conditional_edge_candidate_counts'][relation]+=1
            for path,relation in relations.items():
                row['conditional_edge_path_occurrences'][path+'|'+relation]+=1
        reason,blockers=_corridor_detail(d)
        row['corridor_reason'][reason]+=1
        if blockers is None:
            row['corridor_blocker_coverage']['NOT_BOUND_OR_NOT_COMPUTED']+=1
        else:
            row['corridor_blocker_coverage']['BOUND_LOCAL_GEOMETRY_DIAGNOSTIC_ONLY']+=1
            for field in FUSION_COUNTS+('selected_raw_overwidth',):
                row['corridor_blocker_candidate_counts'][field]+=int(blockers[field]>0)
            # Nonexclusive observations, not independent component counts;
            # repeated candidates may share one obstacle component.
            for field in FUSION_COUNTS:
                row['corridor_blocker_member_occurrences'][field]+=blockers[field]
        h=d.get('higher_obstacle_diagnostic')
        expected=('W1','MN') if d.get('execution_period')=='D1' else ('D1','W1','MN') if d.get('execution_period')=='H4' else ()
        for p in expected:
            status='NOT_REQUESTED_OR_UNBOUND'
            if _bound(h,d) and h.get('schema')=='GDT_PRIVATE_CROSS_PERIOD_OBSTACLE_DIAGNOSTIC_V1' and h.get('global_first_obstacle')is None and h.get('unknown_nearer_possible')is True:
                v=(h.get('per_period') or {}).get(p,{})
                q=v.get('status') if isinstance(v,dict) else None
                if q in ('CURRENT_CONDITIONAL_HORIZONTAL_ROLE_AUDITED_NOT_FULL_FUSION','INSUFFICIENT_WARMUP_OR_EXPECTED_GROUP_UNPROVED'):status=q
                else:status='UNKNOWN_SCOPE_STATUS'
            row['higher_scope'][p+'|'+status]+=1
    return {'schema':'GDT_PRIVATE_LAYOUT_DIAGNOSTIC_COUNTS_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
            'score_authority':False,'formal_RR_authority':False,'price_values_exported':False,
            'by_strategy':{k:{n:dict(v)if isinstance(v,Counter)else v for n,v in r.items()}for k,r in by.items()}}
