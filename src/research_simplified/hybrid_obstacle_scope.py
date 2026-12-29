"""Private current-reference diagnostic; conservative D02 raw geometry only.

This pure composition consumes independently enumerated period inventories from
the SAME current source owner. A binding hash is integrity, not source rights
or an independent role/fusion certificate. Even a complete geometric envelope
cannot establish a first effective barrier or frozen target. No score/market
access. Higher direction-only context is deliberately insufficient.
"""
from dataclasses import dataclass
from math import isfinite
from .hybrid_math import digest,_stamp
from src.production.structure.calculation import METHODS
from src.production.structure.hybrid_decision_geometry import build_decision_influence_graph
from src.production.structure.period_scope import configured_etf_scope,ETF,FOUR

@dataclass(frozen=True)
class RawPeriodScope:
    candidate_id:str
    snapshot_id:str
    instrument:str
    source:str
    period:str
    evaluation_at:str
    last_complete_at:str
    source_available_at:str
    frame_sha:str
    atr:float
    # tuple of (method, independently exact raw identity, lo, hi)
    raw:tuple
    method_counts:tuple
    independent_geometry_complete:bool
    frame_complete:bool
    binding_sha:str

def period_binding(q):
    return digest([q.candidate_id,q.snapshot_id,q.instrument,q.source,q.period,q.evaluation_at,
        q.last_complete_at,q.source_available_at,q.frame_sha,q.atr,q.raw,q.method_counts,
        q.independent_geometry_complete,q.frame_complete])

def _blank():
    return dict(scope='PRIVATE_CONDITIONAL_D02_NECESSARY_ENVELOPE_ONLY',M5='LOCKED',
        audited_periods=[],missing_periods=[],period_diagnostics={},cross_period_geometry_complete=False,
        potential_cross_period_impact=None,local_raw_edge_to_nominal_risk=None,
        target=None,reference_RR=None,net_RR=None,formal_RR=None,formal_eligible=None,
        score_authority=False,actual_order=False,reason='ROLE_FUSION_FIRST_OBSTACLE_CLOCK_AND_COST_UNPROVED')

def bind_current_reference(owner, *, evaluation_at, **event):
    """Call the exact current owner, not an external price or layout row."""
    from .hybrid_current_reference import CurrentReference
    if type(owner)is not CurrentReference or owner.sid!=digest([owner.instrument,owner.source,owner.period,evaluation_at,owner.h]):
        raise ValueError('OBSTACLE_REFERENCE_OWNER_SCOPE')
    reference=owner.calculate(**event)
    scope=(event['candidate_id'],owner.sid,owner.instrument,owner.source,_stamp(evaluation_at),event['direction'],owner.period,owner.h)
    return {'scope':scope,'reference':reference,'binding_sha':digest([scope,reference])}

def merge(*,candidate_id,snapshot_id,instrument,source,evaluation_at,direction,execution_period,
          reference,owner_frame_pins,period_scopes):
    """Authority-neutral caller-owned geometry composition, never a signer.

    Every supplied period must be the exact independently checked owner frame
    for this decision. Missing inventory stays missing, not audited empty.
    Price-bearing results are private-only and cannot supply a scorer row.
    """
    out=_blank()
    if direction not in ('long','short') or execution_period not in FOUR:raise ValueError('OBSTACLE_DIRECTION_OR_PERIOD')
    scope=(candidate_id,snapshot_id,instrument,source,_stamp(evaluation_at),direction,execution_period,owner_frame_pins.get(execution_period))
    body=reference.get('reference')
    if reference.get('scope')!=scope or reference.get('binding_sha')!=digest([scope,body]) or not isinstance(body,dict):
        raise ValueError('OBSTACLE_REFERENCE_SAME_EVENT_BINDING')
    reference=body
    if reference.get('scope')!='PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY' or reference.get('score_authority') is not False or any(reference.get(k)is not None for k in ('target','reference_RR','formal_RR','actual_stop')):
        raise ValueError('OBSTACLE_REFERENCE_AUTHORITY')
    required=ETF if configured_etf_scope(instrument) is not None else FOUR
    if execution_period not in required:raise ValueError('OBSTACLE_EXECUTION_PERIOD')
    entry=reference.get('reference_current_close');risk=reference.get('nominal_risk_distance')
    if type(entry)not in(int,float)or not isfinite(entry)or entry<=0:
        return {**out,'missing_periods':list(required),'reason':'REFERENCE_PRICE_UNKNOWN'}
    # Pure diagnostic only: raw edge, not a buffered target or expected RR.
    edge=reference.get('local_raw_obstacle_edge')
    if (reference.get('nominal_protection_valid')is True and type(risk) in (int,float)
        and isfinite(risk) and risk>0 and type(edge) in (int,float) and isfinite(edge)
        and (edge>entry if direction=='long'else 0<edge<entry)):
        out['local_raw_edge_to_nominal_risk']=abs(edge-entry)/risk
    receipts={};atrs={};seen_periods=set()
    for q in period_scopes:
        if type(q)is not RawPeriodScope or q.period not in required or q.period in seen_periods:raise ValueError('OBSTACLE_SCOPE_DUPLICATE_OR_TYPE')
        seen_periods.add(q.period)
        if (q.candidate_id,q.snapshot_id,q.instrument,q.source,_stamp(q.evaluation_at))!=(candidate_id,snapshot_id,instrument,source,_stamp(evaluation_at)):
            raise ValueError('OBSTACLE_CROSS_EVENT_OR_SOURCE')
        if q.binding_sha!=period_binding(q) or owner_frame_pins.get(q.period)!=q.frame_sha:
            raise ValueError('OBSTACLE_OWNER_FRAME_BINDING')
        if not _stamp(q.last_complete_at)<=_stamp(q.source_available_at)<=_stamp(evaluation_at):
            raise ValueError('OBSTACLE_FUTURE_OR_INCOMPLETE_CLOCK')
        if q.frame_complete is not True or q.independent_geometry_complete is not True:continue
        if type(q.atr)not in(int,float)or not isfinite(q.atr)or q.atr<=0:raise ValueError('OBSTACLE_PERIOD_ATR')
        counts=dict(q.method_counts)
        if len(q.method_counts)!=len(METHODS)or set(counts)!=set(METHODS) or any(type(x)is not int or x<0 for x in counts.values()):raise ValueError('OBSTACLE_SEVEN_METHOD_INVENTORY')
        seen={m:0 for m in METHODS}
        for m,id,lo,hi in q.raw:
            if m not in counts or not isinstance(id,str)or not id or not all(type(v)in(int,float)and isfinite(v)and v>0 for v in (lo,hi))or lo>hi:
                raise ValueError('OBSTACLE_GEOMETRY')
            # Method-qualified identity avoids cross-method alias, but duplicate
            # versions within one method cannot silently become independent.
            key=(q.period,digest([m,id]))
            if key in receipts:raise ValueError('OBSTACLE_DUPLICATE_RAW_ID')
            receipts[key]=dict(timeframe=q.period,zone_id=key[1],method=m,geometry=(lo,hi),disposition='UNKNOWN',current_role=None)
            seen[m]+=1
        if seen!=counts:raise ValueError('OBSTACLE_INVENTORY_COUNT_MISMATCH')
        atrs[q.period]=q.atr
    out['audited_periods']=[p for p in required if p in atrs];out['missing_periods']=[p for p in required if p not in atrs]
    if not atrs:return out
    g=build_decision_influence_graph(receipts,{},atrs)
    if g['base_preserved']is not True or len(g['component_by_member_role'])!=2*len(receipts):raise ValueError('OBSTACLE_GRAPH_INCOMPLETE')
    role='resistance'if direction=='long'else'support'
    # Original first-obstacle 4ATR band is measured on execution timeframe,
    # not an invented per-higher-period threshold. If execution ATR is absent
    # no forward distance qualification can be made.
    a=atrs.get(execution_period)
    for p in atrs:
        nodes=[v for v in g['nodes'].values()if v['timeframe']==p and v['role']==role]
        forward=[] if a is None else ([v for v in nodes if v['bounds'][1]>=entry and v['bounds'][0]<=entry+4*a] if direction=='long' else [v for v in nodes if v['bounds'][0]<=entry and v['bounds'][1]>=entry-4*a])
        distances=[max(0.,v['bounds'][0]-entry)if direction=='long'else max(0.,entry-v['bounds'][1])for v in forward]
        out['period_diagnostics'][p]={'possible_support_or_resistance_components':len(nodes),
            'possible_forward_components':None if a is None else len(forward),
            'necessary_possible_distance_lower_bound':min(distances,default=None),
            'actual_role_and_fusion_verified':False,'effective_target':None}
    out['cross_period_geometry_complete']=not out['missing_periods']
    if a is not None:
        possible=any(v['possible_forward_components']>0 for p,v in out['period_diagnostics'].items() if p!=execution_period)
        out['potential_cross_period_impact']=True if possible else False if out['cross_period_geometry_complete'] else None
    return out
