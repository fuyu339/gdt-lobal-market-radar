"""Same-scan diagnostics over already scored private evidence; no scoring or data reads."""
from collections import Counter,defaultdict
from statistics import mean,median
import math,re

METHODS=('PA','G1','G2','G3','G4','G5','G6')
COMPONENTS=('position','signal','confluence','space','attention','freshness')
BINS=('95–100','90–<95','85–<90','80–<85','70–<80','60–<70','50–<60','<50')
POSITIONS=('horizontal','density','impulse_origin','trendline','channel','gap','fibonacci')
SAFE_KEY=re.compile(r'[A-Za-z0-9_|.:-]{1,140}\Z')


def _counter(value):
    # Missing/invalid counters remain unknown. No raw material accepted.
    if not isinstance(value,dict) or not all(type(k) is str and SAFE_KEY.fullmatch(k) and type(v) is int and v>=0 for k,v in value.items()):
        return None
    return dict(value)


def conditional_role_inventory(value):
    """Whitelisted non-price role diagnostics; never consume private proofs."""
    if value is None:
        return None
    if not isinstance(value,dict):
        return {'status':'UNKNOWN_ROLE_DIAGNOSTIC_SHAPE'}
    status=value.get('status')
    if status=='FAILED_OR_UNKNOWN_ROLE_DIAGNOSTICS':
        error=value.get('error_type')
        return {'status':status,'error_type':error if type(error)is str and SAFE_KEY.fullmatch(error) else None,
                'scored_role_scope':'HORIZONTAL_ONLY','candidate_eligibility_changed':False,
                'strategy_score_changed':False}
    counts=value.get('role_counts_by_method');roles=value.get('seven_method_role_status')
    allowed_status={'INDEPENDENT_CURRENT_MODEL_CHECKED','CURRENT_CONDITIONAL_ROLE_CHECKED',
                    'STRICT_NOMINAL_ROLE_CHECKED','BOUNDED_31ROOT_STRICT_NOMINAL_ROLE_CHECKED','UNKNOWN_FINER_GRID','UNKNOWN_ROLE',
                    'UNKNOWN_ROLE_NO_INDEPENDENT_A'}
    if (status!='COMPUTED_CURRENT_ROLE_DIAGNOSTICS_ONLY' or value.get('M5')!='LOCKED'
        or value.get('candidate_eligibility_changed') is not False or value.get('strategy_score_changed') is not False
        or value.get('raw_prices_returned') is not False or value.get('formal') is not None
        or value.get('score') is not None or value.get('Attention') is not None
        or not isinstance(counts,dict) or set(counts)!=set(POSITIONS)
        or not all(v is None or type(v)is int and v>=0 for v in counts.values())
        or not isinstance(roles,dict) or set(roles)!=set(POSITIONS) or not all(type(v) is str and v in allowed_status for v in roles.values())
        or any(counts[m] is not None for m in ('fibonacci','gap'))):
        return {'status':'UNKNOWN_ROLE_DIAGNOSTIC_SHAPE','scored_role_scope':'HORIZONTAL_ONLY'}
    if counts['density'] is not None and (roles['density']!='BOUNDED_31ROOT_STRICT_NOMINAL_ROLE_CHECKED' or _counter(value.get('density_original_31root_counts')) is None):
        return {'status':'UNKNOWN_ROLE_DIAGNOSTIC_SHAPE','scored_role_scope':'HORIZONTAL_ONLY'}
    for k in POSITIONS:
        if roles[k].startswith('UNKNOWN') and counts[k] is not None:
            return {'status':'UNKNOWN_ROLE_DIAGNOSTIC_SHAPE','scored_role_scope':'HORIZONTAL_ONLY'}
    cache=value.get('cache_unique_start_label_roots')
    return {'status':status,'per_method':{m:{'conditional_current_role_count':counts[m],'role_scope':roles[m]}for m in POSITIONS},
            'dynamic_observation_counts':_counter(value.get('dynamic_counts')),
            'impulse_observation_counts':_counter(value.get('impulse_counts')),
            'density_original_31root_counts':_counter(value.get('density_original_31root_counts')),
            'impulse_reason_counts':_counter(value.get('impulse_reasons')),
            'shared_geometry_roots':cache if type(cache)is int and cache>=0 else None,
            'scored_role_scope':'HORIZONTAL_ONLY','candidate_eligibility_changed':False,'strategy_score_changed':False,
            'historical_actual_known_at':None}


def candidate_role_scope(inventory,*,period,method_scope=None):
    """Separate actually observed candidate paths from current role inventory.

    Existing saved reports have explicit dynamic A counters even if the old
    position_inventory label was wrong. Positive original-role observations
    prove a conditional input path, never a unique candidate or B/C success.
    """
    inv=inventory if isinstance(inventory,dict) else {}
    pos=inv.get('position_inventory') if isinstance(inv.get('position_inventory'),dict) else {}
    strategies=inv.get('by_strategy') if isinstance(inv.get('by_strategy'),dict) else {}
    dynamic_a={}
    for m in METHODS[3:]:
        v=strategies.get(m)
        obs=_counter(v.get('observation_counters')) if isinstance(v,dict) else None
        dynamic_a[m]=None if obs is None else obs.get('A_LOCAL_ORIGINAL_DYNAMIC_ROLE_PROVED',0)
    explicit=pos.get('g3456_dynamic_role_scope')=='H4_CONDITIONAL_TREND_CHANNEL'
    role_path_observed=any(type(x)is int and x>0 for x in dynamic_a.values())
    if period=='H4' and (explicit or role_path_observed):
        g='H4_HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456'
        effective='HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456' if role_path_observed else 'HORIZONTAL_PLUS_DYNAMIC_ROLE_PATH_CHECKED'
    elif period=='H4':
        g='G3456_DYNAMIC_ROLE_PATH_NOT_RUN_OR_UNPROVED'
        effective='HORIZONTAL_ONLY' if pos.get('current_root_counts') is not None else 'UNKNOWN'
    else:
        g='G3456_NONHORIZONTAL_FINER_ROLE_UNPROVED'
        effective='HORIZONTAL_ONLY' if pos.get('current_root_counts') is not None else 'UNKNOWN'
    pa=next((v for v in method_scope.split(';') if v in ('H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA','D1_HORIZONTAL_ONLY','H4_HORIZONTAL_ONLY','HORIZONTAL_ONLY_CURRENT_MODEL')),None) if type(method_scope)is str else None
    return {'effective_candidate_role_scope':effective,
            'pa_g12_method_scope':pa,'g3456_method_scope':g,
            'dynamic_a_prefix_observations_by_strategy':dynamic_a,
            'dynamic_role_path_observed':role_path_observed,
            'dynamic_a_not_unique_candidates':True,
            'current_role_inventory_is_not_candidate_eligibility':True,
            'impulse_g3456':'NOT_RUN_REQUIRES_PER_PREFIX_STRICT_ROLE_PROOF'}

def describe_method_scope(inventory,*,period,method_scope=None):
    scope=candidate_role_scope(inventory,period=period,method_scope=method_scope)
    parts=[]
    if scope['pa_g12_method_scope']:parts.append(scope['pa_g12_method_scope'])
    if period=='D1' and isinstance(method_scope,str) and 'W1_MN_HORIZONTAL_A_TO_D1_APPROACH' in method_scope.split(';'):
        parts.append('W1_MN_HORIZONTAL_A_TO_D1_APPROACH')
    if period=='D1' and isinstance(method_scope,str) and 'W1_NESTED_DYNAMIC_A_TO_D1_APPROACH_SYNTHETIC_ONLY' in method_scope.split(';'):
        parts.append('W1_NESTED_DYNAMIC_A_TO_D1_APPROACH_SYNTHETIC_ONLY')
    if scope['g3456_method_scope']=='H4_HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456':parts.append(scope['g3456_method_scope'])
    return ';'.join(parts) or (method_scope if type(method_scope)is str else 'NOT_RUN')

def observation_inventory(branches,role_inventory=None):
    """Existing branch observations, never aggregate contradictory units."""
    pa=branches.get('PA_G12') if isinstance(branches,dict) else None
    g=branches.get('G3456') if isinstance(branches,dict) else None
    pa=pa if isinstance(pa,dict) else {}
    g=g if isinstance(g,dict) else {}
    approach=_counter(pa.get('approach_counts'))
    gcounts=g.get('strategy_counts')
    by_strategy={}
    for m in METHODS:
        if m=='PA':
            observed=None if approach is None else {k:v for k,v in approach.items() if k.startswith('PA|')}
            by_strategy[m]={'observation_counters':observed,
                            'original_observation_count':None if observed is None else observed.get('PA|MODELED_A_B_NEAR',0),
                            'observation_basis':'HORIZONTAL_MODELED_A_B_NEAR_ASSOCIATIONS_NOT_UNIQUE_TRADES',
                            'nonhorizontal_observation_counters':None if approach is None else {k:v for k,v in approach.items() if k.startswith('NONHORIZONTAL_PA_') or '|NONHORIZONTAL_PA_' in k},
                            'nonhorizontal_observation_basis':'SEPARATE_CONDITIONAL_ROLE_AND_SHAPE_CHECKS_NOT_ADDED_TO_HORIZONTAL_COUNT'}
        elif m in ('G1','G2'):
            observed=None if approach is None else {k:v for k,v in approach.items() if k.startswith(m+'|')}
            by_strategy[m]={'observation_counters':observed,
                            'original_observation_count':None if observed is None else sum(observed.get(m+'|'+k,0) for k in ('OBSERVED_PROXIMITY','INVALID_ADVERSE_CLOSE','OUTSIDE_OR_UNPROVED_PROXIMITY')),
                            'observed_proximity_count':None if observed is None else observed.get(m+'|OBSERVED_PROXIMITY',0),
                            'observation_basis':'ROLE_PROVED_PROXIMITY_CHECK_ASSOCIATIONS_NOT_UNIQUE_TRADES'}
        else:
            observed=_counter(gcounts.get(m)) if isinstance(gcounts,dict) else None
            by_strategy[m]={'observation_counters':observed,
                            'original_observation_count':None if observed is None else observed.get('PHASE_ROWS',0),
                            'observation_basis':'MODELED_PHASE_ROWS_INCLUDING_TERMINAL_NOT_UNIQUE_TRADES',
                            'horizontal_original_A_prefix_observations':None if observed is None else observed.get('A_LOCAL_ORIGINAL_ROLE_PROVED',0),
                            'dynamic_original_A_prefix_observations':None if observed is None else observed.get('A_LOCAL_ORIGINAL_DYNAMIC_ROLE_PROVED',0),
                            'A_prefix_observations_not_unique_candidates':True}
    root_counts=_counter(pa.get('position_geometry_role_counts'))
    per_position={}
    for m in POSITIONS:
        per_position[m]={'detected':None if root_counts is None else root_counts.get(m+'|DETECTED',0),
                         'independent_geometry':None if root_counts is None else root_counts.get(m+'|INDEPENDENT_GEOMETRY',0),
                         'effective_candidate_roles':None if root_counts is None or m!='horizontal' else root_counts.get(m+'|CURRENT_RECONSTRUCTED_ROLE',0),
                         'role_scope':'HORIZONTAL_MODEL' if m=='horizontal' else 'UNKNOWN_NOT_INDEPENDENTLY_PROVED'}
    inventory={'current_root_counts':root_counts,'current_root_by_position':per_position,
               'g3456_prefix_role_observation_counts':_counter(g.get('methods')),
               'g3456_prefix_state_observation_counts':_counter(g.get('counts')),
               'root_scope':'CURRENT_ROOT_ONCE','phase_scope':'MULTIPLE_PREFIX_OBSERVATIONS_NOT_UNIQUE_POSITIONS',
               'effective_candidate_role_scope':'HORIZONTAL_ONLY',
               'g3456_dynamic_role_scope':g.get('dynamic_role_scope') if g.get('dynamic_role_scope') in ('H4_CONDITIONAL_TREND_CHANNEL','NOT_RUN_OR_UNPROVED') else None,
               'g3456_dynamic_role_diagnostics':_counter(g.get('dynamic_role_diagnostics')),
               'nonhorizontal_geometry_is_not_effective_role':True,
               'conditional_current_role_diagnostics':conditional_role_inventory(role_inventory)}
    quality=g.get('original_H4_dynamic_A_member_quality')
    if (g.get('lane')=='SYNTHETIC_ONLY' and g.get('period')=='H4' and isinstance(quality,dict)
            and quality.get('scope')=='SYNTHETIC_NEW_VERSION_ORIGINAL_A_ONLY_NOT_C_ROLE_NOT_FUSED_T'
            and quality.get('score_authority') is False and quality.get('Attention') is None):
        inventory['g3456_original_H4_A_member_quality']={'scope':quality['scope'],
            'counts':_counter(quality.get('counts')),'score_authority':False,'Attention':None}
    result={'by_strategy':by_strategy,'position_inventory':inventory}
    scope=candidate_role_scope(result,period=g.get('period') or pa.get('period'),method_scope=pa.get('source_scope'))
    inventory.update(scope)
    # Position inventory remains independent observed-current roles.
    # This path declaration describes the score-producing branch separately.
    if scope['effective_candidate_role_scope'] in ('HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456','HORIZONTAL_PLUS_DYNAMIC_ROLE_PATH_CHECKED'):
        for m in ('trendline','channel'):
            inventory['current_root_by_position'][m]['role_scope']='INDEPENDENT_DYNAMIC_G3456_PREFIX_PATH_CONDITIONAL_NOT_CURRENT_CANDIDATES'
        diag=inventory.get('conditional_current_role_diagnostics')
        if isinstance(diag,dict):diag['scored_role_scope']='DIAGNOSTIC_ONLY_NOT_SCORE_AUTHORITY'
    return result


def _bin(score):
    for boundary,label in zip((95,90,85,80,70,60,50),BINS):
        if score>=boundary:return label
    return BINS[-1]


def _bounds(component):
    if not isinstance(component,dict):return None
    lo=component.get('lower');hi=component.get('upper')
    if type(lo) not in (int,float) or type(hi) not in (int,float) or not math.isfinite(lo) or not math.isfinite(hi) or not 0<=lo<=hi<=100:return None
    ev=component.get('evidence')
    if not isinstance(ev,list) or not all(x in ('UNKNOWN','KNOWN','KNOWN_TRUE','KNOWN_FALSE','CONDITIONAL_INTERVAL') for x in ev):ev=None
    return {'lower':lo,'upper':hi,'evidence':ev}


def _reasons(v):
    # Only known safe diagnostic reason codes, no free text or data values.
    return [x for x in v if type(x) is str and SAFE_KEY.fullmatch(x)] if isinstance(v,(list,tuple)) else []


def _near70(rows):
    near=[x for x in rows if 60<=x['score_lower']<70]
    components={k:Counter() for k in COMPONENTS};risk=Counter();blocked=Counter()
    for r in near:
        c=r.get('components')
        for k in COMPONENTS:
            b=_bounds(c.get(k)) if isinstance(c,dict) else None
            if b is None or b['evidence'] is None:components[k]['EVIDENCE_UNAVAILABLE']+=1
            else:
                if 'UNKNOWN' in b['evidence']:components[k]['EXPLICIT_UNKNOWN_ATOM']+=1
                if 'KNOWN_FALSE' in b['evidence']:components[k]['EXPLICIT_KNOWN_FALSE_ATOM']+=1
                if 'CONDITIONAL_INTERVAL' in b['evidence']:components[k]['CONDITIONAL_INTERVAL']+=1
        risk.update(set(_reasons(r.get('risk_notes'))));blocked.update(set(_reasons(r.get('blocked_reasons'))))
    return {'detail_count':len(near),'unblocked_count':sum(not r['blocked_reasons'] for r in near),
            'hard_blocked_count':sum(bool(r['blocked_reasons']) for r in near),
            'display_eligible_at_strategy_threshold':sum(r['eligible'] for r in near),
            'upper_below_70_count':sum(r['score_upper']<70 for r in near),
            'upper_at_least_70_unconfirmed_count':sum(r['score_upper']>=70 for r in near),
            'explicit_component_evidence_counts':{k:dict(v) for k,v in components.items()},
            'explicit_risk_reason_counts':dict(risk),'explicit_hard_block_reason_counts':dict(blocked),
            'quality_or_implementation_cause_not_inferred':True}


def build_diagnostics(coverage,candidates):
    grouped=defaultdict(list)
    for c in candidates:grouped[(c['instrument_id'],c['period'],c['strategy'])].append(c)
    out=[]
    for scope in coverage:
        inv=scope.get('observation_inventory')
        source=inv.get('by_strategy',{}) if isinstance(inv,dict) else {}
        for m in METHODS:
            st=scope['strategy_status'][m];rows=grouped[(scope['instrument_id'],scope['period'],m)]
            info={'instrument_id':scope['instrument_id'],'symbol':scope['symbol'],'pool':scope['pool'],
                  'execution_period':scope['period'],'strategy':m,'strategy_status':st,'scope_reason':scope.get('scope_reason'),
                  'display_threshold':60 if m in ('G5','G6') else 70}
            observed=source.get(m)
            info['original_observations']=observed
            if st!='COMPUTED':
                if isinstance(observed,dict) and observed.get('observation_counters'):info['partial_original_observations']=observed
                info['original_observations']=None
                info.update(candidate_detail_count=None,deduplicated_candidate_count=None,hard_blocked_count=None,
                            unblocked_count=None,display_eligible_count=None,unblocked_min=None,unblocked_max=None,
                            unblocked_mean=None,unblocked_median=None,unblocked_score_distribution=None,
                            unknown_score_detail_count=None,highest_reliable_six_components=None,highest_reliable_possible_upper=None,near70=None)
            else:
                active=[r for r in rows if not r['blocked_reasons']]
                values=[r['score_lower'] for r in active]
                distribution=dict.fromkeys(BINS,0)
                for value in values:distribution[_bin(value)]+=1
                best=min(active,key=lambda r:(-r['score_lower'],r['candidate_id'])) if active else None
                comp=best.get('components') if best else None
                hi={k:_bounds(comp.get(k)) if isinstance(comp,dict) else None for k in COMPONENTS} if best else None
                info.update(candidate_detail_count=len(rows),deduplicated_candidate_count=len({r['candidate_id'] for r in rows}),
                            hard_blocked_count=len(rows)-len(active),unblocked_count=len(active),
                            display_eligible_count=sum(r['eligible'] for r in active),
                            unblocked_min=min(values) if values else None,unblocked_max=max(values) if values else None,
                            unblocked_mean=mean(values) if values else None,unblocked_median=median(values) if values else None,
                            unblocked_score_distribution=distribution,unknown_score_detail_count=0,
                            highest_reliable_six_components=hi,
                            highest_reliable_possible_upper=best['score_upper'] if best else None,
                            near70=_near70(rows))
            out.append(info)
    return out
