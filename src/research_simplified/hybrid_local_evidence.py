"""Current G1/G2 and latest-completed PA same-event local evidence only.

Exact original current-product C/T/R partial formulas and nearest obstacle
gate. No final target, net RR, cross-timeframe first barrier, or formal score.
"""
from collections import Counter
from math import isfinite
from src.patterns import pinbar, engulfing
from .hybrid_math import (_snapshot_exact, identity, digest, _tr_atr, _c,
                          _partial_R, _T_quality_scalars, _interval, _nearest)


class CurrentG12Evidence:
    def __init__(self,frame,period):
        if period not in ('D1','H4'):raise ValueError('CURRENT_EVENT_LOCAL_EVIDENCE_PERIOD')
        self.frame=frame;self.period=period;self.prior_cache={}
        (rows,stats,_),(_,points,self.exact),audits=_snapshot_exact(frame,period)
        _,_,_,ar=_tr_atr(frame);self.atr=ar[-1];self.price=float(frame.close.iloc[-1])
        if not isfinite(self.atr) or self.atr<=0:raise ValueError('CURRENT_LOCAL_EVIDENCE_ATR')
        self.points=tuple(points)
        self.r_atom=_partial_R(frame,points,self.atr)
        self.r_interval=_interval([self.r_atom['R_structure'],self.r_atom['R_slope'],None],[.4,.3,.3])
        self.geom=[];self.valid={};self.ids=Counter()
        for q in rows:
            z=q['zone'];m=q['method'];a=audits.get(z);role=q['role_kind'];valid=None
            if m=='horizontal' and a is not None and a.state=='MATCH':
                if a.expected_status=='VALID' and a.expected_role in ('support','resistance'):
                    valid=True;role=a.expected_role
                elif a.expected_status in ('INVALID','EXPIRED','FAILED_BREAK','CONVERSION_EXPIRED'):
                    valid=False
            ident=digest([m,identity(z,period,role)]) if m=='horizontal' and valid is True else digest([m,str(z.zone_id),str(z.zone_version),tuple(map(str,z.anchor_dates)),role,float(z.zone_lower).hex(),float(z.zone_upper).hex()])
            self.ids[ident]+=1
            self.geom.append({'id':ident,'lower':float(z.zone_lower),'upper':float(z.zone_upper),'geometry':q['geometry'],'role':role,'valid':valid})
            if m=='horizontal' and valid is True and q['geometry'] is True and q['anchor'] is True:
                self.valid.setdefault(identity(z,period,role),[]).append((ident,z,a))
        self.complete=all(v['detector_oracle_full_multiset_equal'] for v in stats.values()) and all(v==1 for v in self.ids.values())

    @staticmethod
    def _blank(reason="EXACT_LOCAL_ROLE_OR_GEOMETRY_UNPROVED"):
        return {'local_attention_interval':None,'attention_same_event':None,'attention_reason':reason,
               'attention_atoms':None,'local_first_obstacle_edge':None,'local_potential_space':None,
               'potential_obstacle_status':'RAW_SEVEN_METHOD_SCOPE_INCOMPLETE','local_reference_target':None,'reference_RR':None}
    def one(self,structure_identity,direction):
        blank=self._blank()
        matches=self.valid.get(structure_identity,[])
        if len(matches)!=1:return blank
        ident,z,a=matches[0];role=structure_identity[3]
        if self.ids[ident]!=1 or role!=('support' if direction=='long' else 'resistance'):return blank
        anchors=tuple(int(self.frame.index.get_loc(t)) for t in z.anchor_dates);lo,hi=float(z.zone_lower),float(z.zone_upper)
        original=a.original_kind or z.kind
        matched=[v for v in self.exact['horizontal'] if v[0]==original and tuple(v[3])==anchors and tuple(float(x).hex() for x in v[1:3])==(lo.hex(),hi.hex())]
        if len(matched)!=1:return blank
        C=_c(max(0.,lo-self.price,self.price-hi),self.atr)
        tc=dict(test_count=None,zone_age=None,reaction=None,freshness=None,methods=None)
        led=a.retained_ledger
        if (a.state=='MATCH' and a.expected_status=='VALID' and a.expected_role==role and a.original_kind==z.kind==role
            and led and len({x[0] for x in led})==len(led)==z.test_count
            and all(x[4]=='CONFIRMED' and x[2] is not None and 0<=x[0]<=x[2]<len(self.frame) for x in led)):
            known=_T_quality_scalars(len(led),max(x[3] for x in led),len(self.frame)-1-max(x[0] for x in led),('horizontal',))
            for k in ('test_count','reaction','methods'):tc[k]=known[k]
        T=_interval([tc[k] for k in ('test_count','zone_age','reaction','freshness','methods')],[.2]*5)
        S=_interval([C,T,self.r_interval],[.4,.3,.3])
        near,reason=_nearest(self.geom,direction=direction,entry=self.price,atr=self.atr,excluded=ident) if self.complete else (None,'RAW_SEVEN_METHOD_SCOPE_INCOMPLETE')
        edge=float(near['lower' if direction=='long' else 'upper']) if near else None
        return {**blank,'local_attention_interval':S,'attention_same_event':True,'attention_reason':'CONDITIONAL_SAME_CURRENT_EVENT',
            'attention_atoms':{'C':C,'T':tc,'R_structure':self.r_atom['R_structure'],'R_slope':self.r_atom['R_slope'],'R_retracement':None},
            'local_first_obstacle_edge':edge,'local_potential_space':abs(self.price-edge) if edge is not None else None,
            'potential_obstacle_status':reason}

    def one_pa(self,structure_identity,direction,pattern,prior_idx,signal_idx):
        """Strict latest-completed B, original A and current raw role match.

        Recheck exact independent prior prefix, not the current root treated as
        historical. This attaches only conditional local S, no historical
        release/actual age, K4/K5, formal target or reference RR.
        """
        n=len(self.frame)
        if signal_idx!=n-1 or pattern not in ('PINBAR','ENGULFING'):
            return self._blank('PA_LATEST_COMPLETE_EVENT_UNPROVED')
        start=signal_idx if pattern=='PINBAR' else signal_idx-1
        if prior_idx!=start-1 or prior_idx<19:
            return self._blank('PA_PRIOR_EVENT_CLOCK_UNPROVED')
        if not (pinbar(self.frame.iloc[signal_idx],direction) if pattern=='PINBAR' else engulfing(self.frame.iloc[start],self.frame.iloc[signal_idx],direction)):
            return self._blank('PA_STANDARD_SHAPE_UNPROVED')
        if prior_idx not in self.prior_cache:
            prefix=self.frame.iloc[:prior_idx+1]
            self.prior_cache[prior_idx]=_snapshot_exact(prefix,self.period)
        (rows,_,_),(_,_,exact),audits=self.prior_cache[prior_idx]
        original=[]
        role='support' if direction=='long' else 'resistance'
        for q in rows:
            z=q['zone'];a=audits.get(z)
            if q['method']!='horizontal' or a is None or q['geometry'] is not True or q['anchor'] is not True:
                continue
            if not (a.state=='MATCH' and a.expected_status=='VALID' and a.expected_role==role
                    and identity(z,self.period,role)==structure_identity):continue
            anchors=tuple(int(self.frame.index.get_loc(t)) for t in z.anchor_dates);lo,hi=float(z.zone_lower),float(z.zone_upper)
            kind=a.original_kind or z.kind
            matches=[v for v in exact['horizontal'] if v[0]==kind and tuple(v[3])==anchors and tuple(float(x).hex() for x in v[1:3])==(lo.hex(),hi.hex())]
            if len(matches)==1:original.append((z,kind))
        current=self.valid.get(structure_identity,[])
        if len(original)!=1 or len(current)!=1:
            return self._blank('PA_PRIOR_CURRENT_EXACT_IDENTITY_UNPROVED')
        z,kind=original[0];_,cur,a=current[0]
        if kind!=(a.original_kind or cur.kind) or z.kind!=cur.kind:
            return self._blank('PA_PRIOR_CURRENT_RAW_ROLE_MISMATCH')
        if any(float(self.frame.iloc[k].close)<float(z.zone_lower) if direction=='long' else float(self.frame.iloc[k].close)>float(z.zone_upper)
               for k in range(start,signal_idx+1)):
            return self._blank('PA_ADVERSE_CLOSE')
        result=self.one(structure_identity,direction)
        if result['attention_same_event'] is True:
            result['attention_reason']='PA_LATEST_B_PRIOR_CURRENT_EXACT_RAW_ROLE_CONDITIONAL'
        return result
