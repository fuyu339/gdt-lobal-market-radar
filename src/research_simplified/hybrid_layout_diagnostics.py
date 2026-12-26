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

def summarize(details):
    by={}
    for d in details:
        k=d.get('strategy')
        if k not in STRATEGIES:raise ValueError('LAYOUT_DIAGNOSTIC_STRATEGY')
        row=by.setdefault(k,{'candidate_count':0,'layout':Counter(),'protection':Counter(),'global_target':Counter(),
                             'local_obstacle':Counter(),'higher_obstacle':Counter(),'reason':Counter(),'higher_scope':Counter()})
        row['candidate_count']+=1
        for name,reason in classify(d).items():row[name][reason]+=1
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
