"""Owner-local PA/G12 reference layout. No source read, scoring or execution authority.

Uses the already constructed CurrentG12Evidence of the calling current prefix.
A current G1/G2 approach is not a G trigger: the frozen signal-low/high stop
cannot be assigned to an approach candle. PA protection is a nominal geometry
calculation only, with explicit tick basis. A local raw obstacle is not an
effective fused/higher-period first target, even if its edge is known.
"""
from math import isfinite
from src.indicators import compute_indicators
from src.production.g import buffers
from .hybrid_math import _stamp, identity, digest, pattern_facts, proximity
from .hybrid_local_evidence import CurrentG12Evidence
from .hybrid_g12_prospective import prospective_layout
from .hybrid_conditional_plan import known_local_obstacle

def _blank(reason):
    return {'scope':'PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY','M5':'LOCKED',
        'layout_bounds':None,'reference_current_close':None,'protective_structure_edge':None,
        'conditional_model_protection':None,'nominal_protection_valid':None,'nominal_risk_distance':None,
        'tick_basis':None,'local_raw_obstacle_edge':None,'local_raw_potential_space':None,
        'local_raw_obstacle_status':None,'nearest_known_local_obstacle':None,'prospective_layout':None,'target':None,'reference_RR':None,'gross_RR':None,
        'reference_target_valid':None,'actual_entry':None,'actual_stop':None,'formal_RR':None,
        'formal_eligible':None,'score_authority':False,'actual_order':False,'reason':reason}

def pa_protection(*,instrument,period,direction,structure_edge,current_close,atr_prior,tick_size,tick_basis):
    """Frozen PA buffer arithmetic on a same-owner verified adverse edge.

    Shared by horizontal and validated nonhorizontal role paths. No
    signal-score, global target, quote or cost authority is conveyed.
    """
    if (direction not in ('long','short') or tick_basis not in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK')
        or not all(type(v) in (int,float) and isfinite(v) and v>0
                   for v in (structure_edge,current_close,atr_prior,tick_size))):
        return _blank('PA_EXACT_GEOMETRY_TICK_UNPROVED')
    _,buf,tbuf=buffers(instrument,period,tick_size,atr_prior)
    stop=structure_edge-buf if direction=='long' else structure_edge+buf
    valid=isfinite(stop) and (0<stop<current_close if direction=='long'else stop>current_close>0)
    return {**_blank('PA_CONDITIONAL_PROTECTION_ONLY_FULL_FIRST_OBSTACLE_UNPROVED'if valid else'PA_NOMINAL_PROTECTION_INVALID'),
        'nominal_protection_valid':bool(valid),'tick_basis':tick_basis,
        'conditional_model_protection':stop if valid else None,
        'nominal_risk_distance':abs(current_close-stop)if valid else None,
        'conditional_target_buffer_basis':{'tick_size':tick_size,'atr_prior':atr_prior,'target_buffer':tbuf}if valid else None}

class CurrentReference:
    def __init__(self,frame,*,instrument,source,period,captured_at,frame_sha,evidence,tick_size=None,tick_basis=None):
        # Import at call time; the current kernel can later use this adapter
        # without importing its own frame validation during module import.
        from .hybrid_current_kernel import _frame_digest
        labels,h=_frame_digest(frame)
        if h!=frame_sha or _stamp(captured_at)<labels[-1] or period not in ('D1','H4'):
            raise ValueError('REFERENCE_SCOPE')
        if type(evidence)is not CurrentG12Evidence or evidence.period!=period or _frame_digest(evidence.frame)[1]!=h:
            raise ValueError('REFERENCE_EXACT_LOCAL_OWNER')
        if tick_size is not None and (type(tick_size)not in(int,float)or not isfinite(tick_size)or tick_size<=0 or tick_basis not in ('OWNER_VERIFIED_TICK','EXPLICIT_CONDITIONAL_TICK')):
            raise ValueError('REFERENCE_TICK_BASIS')
        if tick_size is None and tick_basis is not None:raise ValueError('REFERENCE_TICK_WITHOUT_VALUE')
        self.frame=frame;self.evidence=evidence;self.labels=labels;self.h=h
        self.instrument=instrument;self.source=source;self.period=period;self.tick=tick_size;self.tick_basis=tick_basis
        self.sid=digest([instrument,source,period,captured_at,frame_sha])
        self.ind=compute_indicators(frame)

    def calculate(self,*,candidate_id,structure_identity,strategy,direction,pattern=None,prior_idx=None,signal_idx=None):
        from .hybrid_current_kernel import _frame_digest
        out=_blank('EXACT_CURRENT_EVENT_UNPROVED')
        if _frame_digest(self.frame)[1]!=self.h or _frame_digest(self.evidence.frame)[1]!=self.h:return out
        if direction not in ('long','short') or strategy not in ('PA','G1','G2'):return out
        role='support' if direction=='long' else 'resistance'
        if not isinstance(structure_identity,tuple) or len(structure_identity)!=7 or structure_identity[3]!=role:return out
        matches=self.evidence.valid.get(structure_identity,[])
        if len(matches)!=1:return out
        rid,z,_=matches[0]
        if identity(z,self.period,role)!=structure_identity or self.evidence.ids[rid]!=1:return out
        n=len(self.frame)-1;last=self.frame.iloc[n];lo,hi=float(z.zone_lower),float(z.zone_upper)
        close=float(last.close);edge=lo if direction=='long'else hi
        if strategy=='PA':
            if pattern not in ('PINBAR','ENGULFING') or signal_idx!=n:return out
            start=n if pattern=='PINBAR'else n-1
            if prior_idx!=start-1 or prior_idx<19:return out
            if candidate_id!=digest([self.sid,'PA',structure_identity,direction,pattern,self.labels[-1]]):return out
            atr=float(self.ind.atr20_prev.iloc[start]);facts=pattern_facts(self.frame,start,n,direction,pattern,atr,[{'bounds':[lo,hi]}for _ in range(start,n+1)])
            if facts is None:return out
            ev=self.evidence.one_pa(structure_identity,direction,pattern,prior_idx,signal_idx)
            if ev['attention_same_event']is not True:return out
            sig=facts['signal'];edge=min(lo,float(sig['low']))if direction=='long'else max(hi,float(sig['high']))
        else:
            if self.period!='D1' or strategy!=('G1' if role=='support'else'G2') or any(x is not None for x in (pattern,prior_idx,signal_idx)):return out
            if candidate_id!=digest([self.sid,strategy,structure_identity,direction]):return out
            if not proximity(lower=lo,upper=hi,role=role,price=close,low=float(last.low),high=float(last.high),atr=float(self.ind.atr20.iloc[n]))['approach']:return out
            ev=self.evidence.one(structure_identity,direction)
            if ev['attention_same_event']is not True:return out
        out.update(layout_bounds=[lo,hi],reference_current_close=close,protective_structure_edge=edge,
            local_raw_obstacle_edge=ev['local_first_obstacle_edge'],local_raw_potential_space=ev['local_potential_space'],
            local_raw_obstacle_status=ev['potential_obstacle_status'])
        known_rows=[]
        for key,items in self.evidence.valid.items():
            if len(items)!=1:continue
            oid,oz,oa=items[0]
            if self.evidence.ids[oid]!=1 or oa is None or oa.state!='MATCH' or oa.expected_status!='VALID':continue
            known_rows.append(dict(identity=oid,geometry=True,anchor=True,role_verified=True,role=oa.expected_role,
                method='horizontal',stars=getattr(oz,'zone_stars',None),lower=float(oz.zone_lower),upper=float(oz.zone_upper)))
        out['nearest_known_local_obstacle']=known_local_obstacle(rows=known_rows,direction=direction,entry=close,atr=float(self.ind.atr20_prev.iloc[n]),excluded=rid)
        if strategy!='PA':
            out['prospective_layout']=prospective_layout(instrument=self.instrument,period=self.period,direction=direction,
                lower=lo,upper=hi,current_close=close,atr_prior=float(self.ind.atr20_prev.iloc[n]),tick_size=self.tick,tick_basis=self.tick_basis)
            out['reason']='G12_APPROACH_ONLY_NO_FROZEN_TRIGGER_PROTECTION_OR_TARGET';return out
        if self.tick is None:
            out['reason']='PA_EXACT_GEOMETRY_TICK_UNPROVED';return out
        protection=pa_protection(instrument=self.instrument,period=self.period,direction=direction,
            structure_edge=edge,current_close=close,atr_prior=atr,tick_size=self.tick,tick_basis=self.tick_basis)
        for k in ('nominal_protection_valid','tick_basis','conditional_model_protection','nominal_risk_distance',
                  'conditional_target_buffer_basis','reason'):
            out[k]=protection.get(k)
        return out
