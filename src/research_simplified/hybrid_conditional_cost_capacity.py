"""Private price-unit cost capacity for an already bound conditional path.

For an exact reference entry e, conditional stop s, and known-subset target t,
net RR >= 1.5 needs Cwin + 1.5*Closs <= |t-e|-1.5*|e-s|. This is *not* a
broker quote, actual cost, full first obstacle, executable target or formal RR.
Never add budgets across assets or mutually exclusive entry paths.
"""
from fractions import Fraction
from math import isfinite,nextafter,inf
from .hybrid_known_seven_path_reference import g_stage_entry_edge_comparison
from .hybrid_higher_obstacles import g_cross_period_entry_comparison
from .hybrid_h4_aux_obstacles import display as h4_display

THRESHOLD=Fraction(3,2) # frozen production formal net RR, not a new candidate gate


def _down(x):
    """Represent exact signed binary-reference result without rounding up."""
    v=float(x)
    if not isfinite(v):raise ValueError('COST_CAPACITY_RANGE')
    return nextafter(v,-inf) if Fraction(v)>x else v


def limit(entry,stop,target,direction):
    if direction not in ('long','short') or not all(type(v)in (int,float) and isfinite(v) and v>0 for v in (entry,stop,target)):
        raise ValueError('COST_CAPACITY_PRICE')
    e,s,t=map(Fraction,(entry,stop,target));sign=1 if direction=='long'else -1
    risk=sign*(e-s);reward=sign*(t-e)
    if risk<=0 or reward<=0:raise ValueError('COST_CAPACITY_GEOMETRY')
    budget=reward-THRESHOLD*risk
    status=('POSITIVE_CONDITIONAL_COST_CAPACITY'if budget>0 else 'ZERO_COST_ONLY_AT_THRESHOLD'if budget==0 else 'REFERENCE_ZERO_COST_BELOW_1_5')
    return {'status':status,'weighted_cost_capacity_price_per_unit':_down(budget),
            'weighted_cost_capacity_over_reference_risk':_down(budget/risk)}


def evaluate(detail, *, include_reference_geometry=False):
    """Rebuild stage and nearest-edge precedence, choose one scenario per path.

    Existing higher evidence, even when unknown, is preferred over a more
    optimistic local-only target. Invalid/resealed evidence authorizes nothing.
    The owner already replays the source inventory before handing off details.
    """
    local=detail.get('known_seven_path_reference')
    if not isinstance(local,dict) or detail.get('formal_trade_eligible') is not None or detail.get('actual_order') is not False:return []
    checked=g_stage_entry_edge_comparison(detail)
    if not checked:return []
    higher=(detail.get('higher_obstacle_diagnostic')or{}).get('known_combined_layout_paths')
    if higher is not None:
        checked=g_cross_period_entry_comparison(detail)
        if not checked:return []
    scope='COMBINED_KNOWN_SUBSET'if higher is not None else'LOCAL_KNOWN_SUBSET'
    advisory=detail.get('h4_aux_obstacle_advisory')
    production_status=detail.get('h4_aux_obstacle_status')
    # Explicit new daily coverage status is restrictive only. Legacy replays
    # without this field retain their documented known-subset capacity.
    unbound_status=('h4_aux_obstacle_status' in detail and
                    (production_status!='H4_ADVISORY_BOUND' or advisory is None))
    h4=None
    if advisory is not None:
        h4=h4_display(detail)
        if (higher is None or not isinstance(h4,list) or advisory.get('schema')!='GDT_PRIVATE_H4_AUX_OBSTACLE_ADVISORY_V2'
            or advisory.get('prior_reference_sha256')!=higher.get('reference_sha256')
            or len(h4)!=len(checked)):
            # Explicit but invalid auxiliary proof must not authorize the old capacity.
            h4=[None]*len(checked)
    out=[]
    for i,p in enumerate(checked):
        rr=p['combined_known_subset_gross_RR']if higher is not None else p['entry_known_subset_gross_RR']
        target=p['combined_known_subset_buffered_target']if higher is not None else p['entry_known_subset_buffered_target']
        reason=p['combined_subset_status']if higher is not None else p['entry_subset_status']
        row={'path':p['path'],'scope':scope,'conditional_target_status':reason,'stop_basis':p['stop_basis'],
             'status':'UNKNOWN_CONDITIONAL_TARGET','weighted_cost_capacity_price_per_unit':None,'weighted_cost_capacity_over_reference_risk':None,
             'cost_unit':'INSTRUMENT_PRICE_PER_POSITION_UNIT','cost_win':None,'cost_loss':None,'actual_entry':None,
             'global_first_obstacle':None,'effective_target':None,'formal_net_RR':None,'formal_trade_eligible':None,'score_authority':False,
             'dynamic_recheck_required':p['dynamic_recheck_required']}
        if h4 is not None:
            a=h4[i];state=a.get('status') if isinstance(a,dict) else None
            # Preserve the original exact path, reference entry/stop and old gross ratio.
            bound=(isinstance(a,dict) and a.get('path')==p['path']
                   and a.get('reference_entry')==p['reference_entry']
                   and a.get('reference_stop')==p['reference_stop']
                   and a.get('previous_conditional_gross_RR')==rr)
            row['scope']='H4_AUX_CONSERVATIVE_KNOWN_SUBSET'
            row['H4_aux_status']=state if bound else 'UNKNOWN_UNBOUND_H4_ADVISORY'
            if bound and a.get('conditional_dynamic_recheck_required') is True:row['dynamic_recheck_required']=True
            if bound and state=='H4_NEARER_CONDITIONAL_REFERENCE' and rr is not None and target is not None:
                candidate=a.get('lower_conditional_buffered_target')
                side=detail['direction'];sign=1 if side=='long' else -1
                e=p['reference_entry'];s=p['reference_stop']
                if (type(candidate) in (int,float) and isfinite(candidate) and candidate>0
                    and 0<sign*(candidate-e)<sign*(target-e)
                    and a.get('lower_conditional_gross_RR')==abs(candidate-e)/abs(e-s)):
                    target=candidate;rr=a['lower_conditional_gross_RR'];reason=state
                    row['conditional_target_status']=state
                else:bound=False
            elif bound and state=='H4_EDGE_NO_POSITIVE_BUFFERED_SPACE':
                row['status']='H4_EDGE_NO_POSITIVE_BUFFERED_SPACE';row['conditional_target_status']=state
                target=rr=None
            elif bound and state=='H4_OVERLAP_OR_TIE_WITHHOLDS_REFERENCE':
                row['status']='H4_OVERLAP_OR_TIE_WITHHOLDS_REFERENCE';row['conditional_target_status']=state
                target=rr=None
            elif bound and state=='PRIOR_UNKNOWN_RETAINED' and rr is None:
                row['conditional_target_status']=state;target=rr=None
            else:
                # UNCHANGED_OR_UNPROVED explicitly does not prove H4 precedence.
                row['conditional_target_status']=state if bound else 'UNKNOWN_UNBOUND_H4_ADVISORY'
                target=rr=None
            if not bound:
                row['H4_aux_status']='UNKNOWN_UNBOUND_H4_ADVISORY';row['conditional_target_status']='UNKNOWN_UNBOUND_H4_ADVISORY'
                target=rr=None
        if unbound_status:
            row['scope']='H4_AUX_CONSERVATIVE_KNOWN_SUBSET'
            row['H4_aux_status']=production_status if production_status in ('H4_SOURCE_NOT_ADMITTED','H4_AUDIT_FAILED','H4_CANDIDATE_UNBOUND') else 'UNKNOWN_UNBOUND_H4_ADVISORY'
            row['status']='UNKNOWN_CONDITIONAL_TARGET';row['conditional_target_status']=row['H4_aux_status']
            target=rr=None
        if rr is not None and target is not None:
            try:
                row.update(limit(p['reference_entry'],p['reference_stop'],target,detail['direction']))
                if include_reference_geometry:
                    row['scenario_geometry']={'entry':p['reference_entry'],'stop':p['reference_stop'],'target':target}
            except (ValueError,OverflowError):return []
        out.append(row)
    return out


def normalized_display(detail):
    """The lightweight private daily digest never prints price units."""
    return [{k:p[k]for k in ('path','scope','status','weighted_cost_capacity_over_reference_risk','dynamic_recheck_required')}for p in evaluate(detail)]


def summarize(details):
    """Price-free counts only, no cross-asset/cross-path budget sums."""
    from collections import Counter
    count=Counter();states=Counter();scope=Counter()
    for d in details:
        count['candidates']+=1
        ref=d.get('known_seven_path_reference')or{};expected=len(ref.get('paths',()))
        count['reference_paths']+=expected
        rows=evaluate(d)
        if len(rows)!=expected:
            count['unbound_reference_paths']+=expected;continue
        for p in rows:
            count['evaluated_paths']+=1;states[p['status']]+=1;scope[p['scope']]+=1
    return {**count,'path_status_counts':dict(states),'reference_scope_counts':dict(scope),
            'threshold':1.5,'actual_costs':'UNKNOWN','formal_net_RR':'UNKNOWN','price_values_exported':False,
            'budgets_are_per_path_not_summed':True,'M5':'LOCKED'}
