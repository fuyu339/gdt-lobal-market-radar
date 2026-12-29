"""Exact D1/H4 nested role verification on a fully complete synthetic clock grid.

No market source is admitted here: real provider daily session boundaries,
finer coverage and exact aggregation must be separately established. Derived
end clocks do not assert actual historical arrival. Original anchor indices
and geometry are independently matched across start and end label views.
"""
from collections import Counter
from dataclasses import replace
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_g3456_kernel import PrefixCache,Scope
from .hybrid_math import _stamp,_snapshot_exact,digest,proximity,pattern_facts
from .hybrid_nonhorizontal_roles import _dynamic_model,_proof
from .hybrid_nonhorizontal_candidates import role_key,project
from src.production.structure.role_audit import audit_dynamic_role
from src.production.structure.reviewer import _verify_reaction,_tr_atr
from src.production.structure import Reaction
from src.indicators import compute_indicators
from src.patterns import pinbar,engulfing

def _signature(q,fr):
    z=q['zone']
    return (q['method'],z.kind,tuple(int(fr.index.get_loc(t))for t in z.anchor_dates),
            float(z.zone_lower).hex(),float(z.zone_upper).hex(),z.created_idx,z.confirmed_idx)

class Context:
    def __init__(self,daily,finer,*,scope,finer_sha,captured_at,synthetic):
        if synthetic is not True or scope.timeframe!='D1' or scope.source_id!='SYNTHETIC_FIXTURE' or not scope.instrument_id.startswith('SYNTHETIC_'):
            raise PermissionError('NESTED_D1_ACTUAL_PROVIDER_SESSION_NOT_VERIFIED')
        if not 30<=len(daily)<=250 or _frame_digest(daily)[1]!=scope.frame_digest or _frame_digest(finer)[1]!=finer_sha:
            raise ValueError('NESTED_D1_FRAME_BINDING')
        if not daily.index.equals(pd.date_range(daily.index[0],periods=len(daily),freq='D',tz='UTC')) or daily.index[0]!=daily.index[0].normalize():
            raise ValueError('NESTED_D1_DAILY_GRID')
        expected=pd.date_range(daily.index[0],periods=6*len(daily),freq='4h',tz='UTC')
        if not finer.index.equals(expected):raise ValueError('NESTED_D1_FINER_COVERAGE')
        if pd.Timestamp(_stamp(captured_at))<expected[-1]+pd.Timedelta(hours=4) or pd.Timestamp(_stamp(scope.captured_at))<daily.index[-1]+pd.Timedelta(days=1):
            raise ValueError('NESTED_D1_CAPTURE_INCOMPLETE')
        # Six exact complete children per day. Rebuild ALL daily OHLC rather
        # than only the selected anchors, never align by price proximity.
        arr=[]
        for j in range(len(daily)):
            part=finer.iloc[j*6:(j+1)*6]
            arr.append((float(part.open.iloc[0]),float(part.high.max()),float(part.low.min()),float(part.close.iloc[-1]),True))
        rebuilt=pd.DataFrame(arr,index=daily.index,columns=['open','high','low','close','is_closed'])
        if _frame_digest(rebuilt)!=_frame_digest(daily):raise ValueError('NESTED_D1_AGGREGATION_MISMATCH')
        self.cache=PrefixCache(daily,scope);self.finer=finer.copy(deep=True)
        self.finer_sha=finer_sha;self.capture=captured_at;self.proofs={};self._member_quality={};self._current_cr={}
    def at(self,i):
        if _frame_digest(self.cache.frame)[1]!=self.cache.scope.frame_digest or _frame_digest(self.finer)[1]!=self.finer_sha:raise ValueError('NESTED_D1_SOURCE_CHANGED')
        if type(i)is not int or not 29<=i<len(self.cache.frame):raise ValueError('NESTED_D1_PREFIX')
        if i in self.proofs:return self.proofs[i]
        f=self.cache.frame.iloc[:i+1];s=self.cache.scope;root,(_,points,_),_=self.cache.root(i)
        y=f.copy(deep=True);y.index+=pd.Timedelta(days=1)
        fin=self.finer.iloc[:(i+1)*6].copy(deep=True);fin.index+=pd.Timedelta(hours=4)
        if fin.index[-1]!=y.index[-1]:raise ValueError('NESTED_D1_PREFIX_END')
        rr,(_,end_points,_),_=_snapshot_exact(y,'D1');lookup={}
        for q in rr[0]:
            if q['method'] in ('trendline','channel'):lookup.setdefault(_signature(q,y),[]).append(q)
        counts=Counter();roles=[];arrays=_tr_atr(y);start_atr=_tr_atr(f)[-1][-1];keys=Counter()
        from .hybrid_nested_current_attention import completed_context,calculate
        cr_context=completed_context(f,points,start_atr,y,end_points,arrays[-1][-1])
        for q in root[0]:
            m=q['method'];z=q['zone']
            if m not in ('trendline','channel'):continue
            counts[m+'|RAW']+=1
            if q['geometry'] is not True or q['anchor'] is not True:continue
            matches=lookup.get(_signature(q,f),[])
            if len(matches)!=1:continue
            v=matches[0];zz=v['zone']
            if v['geometry'] is not True or v['anchor'] is not True:continue
            a=audit_dynamic_role(y,zz,m)
            if a.state!='VERIFIED':continue
            try:model=_dynamic_model(y,zz,m,a,float(zz.zone_lower),float(zz.zone_upper))
            except (ValueError,TypeError,KeyError,IndexError,AttributeError):continue
            ids=[];ledger=[]
            for side,j,c,k,mag,end in a.reaction_ledger:
                rx=Reaction(y.index[j],y.index[c],y.index[end],j,c,k,mag,'CONFIRMED')
                eid=_verify_reaction(y,fin,replace(zz,kind=side),rx,arrays)
                if eid is None:break
                ids.append(eid);ledger.append((side,eid,mag))
            if not ids or len(ids)!=len(a.reaction_ledger)or len(ids)!=len(set(ids)):continue
            p=_proof(s,f,z,m,z.kind,y.index[a.known_idx],ids,model)
            key=role_key(p);keys[key]+=1
            receipt={'schema':'GDT_D1_H4_NESTED_DYNAMIC_ROLE_V1','M5':'LOCKED','lane':'SYNTHETIC_ONLY',
                'role_proof_id':p.proof_id,'role_key_sha256':digest(key),'source_frame_sha256':p.source_frame_sha256,
                'derived_daily_sha256':_frame_digest(y)[1],'derived_finer_sha256':_frame_digest(fin)[1],
                'complete_child_count':len(fin),'effective_end':_stamp(y.index[-1]),
                'recognition_at':p.modeled_at,'historical_actual_known_at':None,
                'nested_reactions_sha256':digest([[side,eid,float(v)]for side,eid,v in ledger]),
                'raw_member_role':p.role,'raw_member_method':p.method,
                'actual_provider_verified':False,'formal':None,'score_authority':False}
            cr=calculate(p,cr_context,(float(zz.zone_lower),float(zz.zone_upper)))
            if cr is not None:
                receipt['nested_current_CR_sha256']=digest(cr);self._current_cr[p.proof_id]=cr
            receipt['receipt_sha256']=digest(receipt)
            from .hybrid_nested_member_quality import make
            quality=make(p,receipt,ledger)
            if quality is not None:self._member_quality[p.proof_id]=quality
            roles.append((p,receipt));counts[m+'|NESTED_ROLE_PROVED']+=1
        out=tuple((p,r)for p,r in roles if keys[role_key(p)]==1)
        self.proofs[i]=(out,dict(counts))
        return self.proofs[i]
    def raw_member_T(self,p,receipt):
        """Consume only the exact context-produced member result."""
        from copy import deepcopy
        from .hybrid_nested_member_quality import verify
        quality=self._member_quality.get(p.proof_id)
        if quality is not None and verify(quality,receipt) is not None:
            return deepcopy(quality)
        return None
    def current_CR(self,p,receipt):
        from copy import deepcopy
        q=self._current_cr.get(p.proof_id)
        if q is not None and receipt.get('nested_current_CR_sha256')==digest(q):
            return deepcopy(q)
        return None
    def opportunities(self):
        f=self.cache.frame;n=len(f);s=self.cache.scope;latest,counts=self.at(n-1)
        ind=compute_indicators(f);b=f.iloc[-1];atr=float(ind.atr20.iloc[-1]);rows=[]
        sid=digest([s.instrument_id,s.source_id,'D1',s.captured_at,s.frame_digest])
        for p,r in latest:
            side='long'if p.role=='support'else'short';method='G1'if side=='long'else'G2';lo,hi=p.bounds
            pr=proximity(lower=lo,upper=hi,role=p.role,price=float(b.close),low=float(b.low),high=float(b.high),atr=atr)
            if not pr['approach']:continue
            rows.append({'candidate_id':digest([sid,method,role_key(p),side]),'strategy':method,'direction':side,
                'position_type':p.method,'origin_period':'D1','phase':'APPROACH_OBSERVED','bounds':list(p.bounds),
                'dynamic_model':dict(p.projection_model),'same_event_role':r,'approach':pr,
                'actual_trigger':None,'target':None,'reference_RR':None,'formal':None,'score_authority':False})
        # PA requires the *same* already valid dynamic role before the first
        # shape candle and at the signal cutoff; no retrospective A creation.
        shapes=[]
        for side in ('long','short'):
            if pinbar(b,side):shapes.append((side,'PINBAR',n-1))
            if engulfing(f.iloc[-2],b,side):shapes.append((side,'ENGULFING',n-2))
        for side,pattern,start in shapes:
            prior,_=self.at(start-1);by={role_key(p):(p,r)for p,r in latest}
            for p,r in prior:
                if p.role!=('support'if side=='long'else'resistance')or role_key(p)not in by:continue
                q,qr=by[role_key(p)]
                bounds=[{'bounds':list(project(p,k))}for k in range(start,n)]
                if project(p,n-1)!=q.bounds:continue
                facts=pattern_facts(f,start,n-1,side,pattern,float(ind.atr20_prev.iloc[start]),bounds)
                if facts is None:continue
                if any(float(f.iloc[k].close)<v['bounds'][0]if side=='long'else float(f.iloc[k].close)>v['bounds'][1]for k,v in zip(range(start,n),bounds)):continue
                rows.append({'candidate_id':digest([sid,'PA',role_key(p),side,pattern,_stamp(f.index[-1])]),
                    'strategy':'PA','direction':side,'position_type':p.method,'origin_period':'D1','phase':'STANDARD_SHAPE_OBSERVED',
                    'pattern':pattern,'bounds':list(q.bounds),'dynamic_model':dict(q.projection_model),
                    'prior_role':r,'same_event_role':qr,'signal_quality':facts['quality_checks'],
                    'actual_trigger':None,'target':None,'reference_RR':None,'formal':None,'score_authority':False})
        if len({x['candidate_id']for x in rows})!=len(rows):raise ValueError('NESTED_D1_DUPLICATE')
        return {'role_count':len(latest),'counts':counts,'approach_PA_counts':dict(Counter(x['strategy']for x in rows)),
            'actual_provider_verified':False,'lane':'SYNTHETIC_ONLY','M5':'LOCKED'},rows

    def score_approaches(self,*,tick_size,tick_basis):
        """Score only the independently proved current G1/G2 A+B rows.

        Use the unchanged phase-specific model, keep candidate score and
        provisional geometry distinct from eventual trade execution. This is
        synthetic engineering only, not provider admission or future fills.
        """
        from .hybrid_math import _assess_math,PERIODS
        from .hybrid_candidate_detail import build as detail
        from .hybrid_stage_evidence import build as facts,attach_ownership
        from .hybrid_g12_prospective import prospective_layout
        from .hybrid_conditional_plan import build as plan
        f=self.cache.frame;s=self.cache.scope;n=len(f);b=f.iloc[-1];last=_stamp(f.index[-1])
        sid=digest([s.instrument_id,s.source_id,'D1',s.captured_at,s.frame_digest])
        _,rows=self.opportunities()
        from .hybrid_g3456_kernel import _nested_dynamic_records
        bound,_=_nested_dynamic_records(self.cache,n-1,self)
        eligible={v['role_proof_id']:v for _,v in bound}
        proofs,_=self.at(n-1);by_id={p.proof_id:(p,r)for p,r in proofs}
        indicators=compute_indicators(f);atr=float(indicators.atr20_prev.iloc[-1]);proximity_atr=float(indicators.atr20.iloc[-1])
        out=[]
        for r in rows:
            if r['strategy']not in ('G1','G2'):continue
            p,proof=by_id[r['same_event_role']['role_proof_id']]
            checked=eligible.get(p.proof_id)
            if (proof!=r['same_event_role'] or r['bounds']!=list(p.bounds)
                or checked is None or checked['nested_d1_role_receipt']!=proof
                or checked['role']!=p.role or tuple(checked['owner_original_reaction_ids'])!=p.reaction_ids
                or proof['raw_member_role']!=p.role):raise ValueError('NESTED_D1_CANDIDATE_PROOF')
            key=role_key(p);cid=r['candidate_id'];side=r['direction'];lo,hi=p.bounds
            if cid!=digest([sid,r['strategy'],key,side]):raise ValueError('NESTED_D1_CANDIDATE_ID')
            # Canonical source scope includes period, as ownership replay
            # requires. Keep candidate identity (already bound to D1) intact.
            struct=digest([s.instrument_id,s.source_id,'D1',key])
            row={'lane':'SYNTHETIC_ONLY','source_receipt':'SYNTHETIC_FIXTURE','legal_source':True,'basic_data_usable':True,
                'pool':'global','instrument_id':s.instrument_id,'symbol':s.instrument_id,'candidate_id':cid,'snapshot_id':sid,
                'timeframe':'D1','method':'G','direction':side,'lifecycle':'UNKNOWN','local_geometry':True,
                'independent_anchor':True,'current_role':True,'technical_stage':'APPROACH_OBSERVED',
                'quality_checks':dict.fromkeys(('zone','trigger','confirm','confirmation_body','confirmation_distance')),
                'period_directions':dict.fromkeys(PERIODS),'reference_RR':None,'reference_target_valid':None,
                'reference_protection_valid':None,'reference_basis':'UNKNOWN','attention_interval':None,
                'attention_same_event':None,'age_complete_bars':None,'position_label':p.method,'signal_label':r['strategy']+' / D1_NESTED_DYNAMIC'}
            ref={'scope':'PRIVATE_CURRENT_CONDITIONAL_REFERENCE_ONLY','reference_current_close':float(b.close),'score_authority':False,
                'prospective_layout':prospective_layout(instrument=s.instrument_id,period='D1',direction=side,
                   lower=lo,upper=hi,current_close=float(b.close),atr_prior=atr,tick_size=tick_size,tick_basis=tick_basis),
                'nearest_known_local_obstacle':None}
            item=detail(score=_assess_math(row,threshold=70),strategy=r['strategy'],physical_id=digest([struct,r['strategy'],side]),
                structure_id=struct,origin_period='D1',market_label=last,captured_at=s.captured_at,synthetic=True,
                phase='APPROACH_OBSERVED',original_role=p.role,current_role=True,b_nominal=last,
                current_close=float(b.close),layout_bounds=[lo,hi],structure_edge=lo if side=='long'else hi,
                position_type=p.method,conditional_reference=ref,
                stage_score_evidence=facts(candidate_id=cid,strategy=r['strategy'],row=row,position_original_role=True,proximity=r['approach']))
            attach_ownership(item,source=s.source_id,frame_sha=s.frame_digest,zone_key=key,anchors=p.anchor_labels,
                origin_role_material={'role':p.role,'current_proof':proof,'original_reaction_ids':list(p.reaction_ids)},frame=f,signal_indices=(n-1,),proximity=r['approach'],proximity_atr=proximity_atr)
            item['projection_model']=dict(p.projection_model);item['projection_at']=proof['effective_end']
            item['nested_d1_role_receipt']=proof
            item['nested_d1_raw_member_T']=self.raw_member_T(p,proof)
            item['nested_d1_current_CR']=self.current_CR(p,proof)
            item['conditional_plan']=plan(item);out.append(item)
        return out

    def score_pa(self,*,tick_size,tick_basis):
        """Exact nested D1 current PA A+B; never historical/real provider admission.

        The role must be proved before the first shape bar and still hold at
        the signal cutoff under the unchanged original projected model. Only
        the frozen standard-pattern and independent phase facts are scored.
        Conditional protection/layout are not a fill or global obstacle proof.
        """
        from .hybrid_g3456_kernel import _nested_dynamic_records
        from .hybrid_math import _assess_math,PERIODS
        from .hybrid_candidate_detail import build as detail
        from .hybrid_stage_evidence import build as stage_facts,attach_ownership
        from .hybrid_current_reference import pa_protection
        from .hybrid_conditional_plan import build as plan
        f=self.cache.frame;s=self.cache.scope;n=len(f);i=n-1;b=f.iloc[i];last=_stamp(f.index[i])
        sid=digest([s.instrument_id,s.source_id,'D1',s.captured_at,s.frame_digest])
        _,rows=self.opportunities()
        rows=[r for r in rows if r['strategy']=='PA']
        if not rows:return []
        ind=compute_indicators(f);prefixes={}
        def checked_roles(j):
            if j not in prefixes:
                # Reuse the same nested G proof gate; D1 does not borrow H4
                # standalone current-role qualification.
                records,_=_nested_dynamic_records(self.cache,j,self)
                eligible={v['role_proof_id']:v['nested_d1_role_receipt'] for _,v in records}
                daily=f.iloc[:j+1].copy();daily.index+=pd.Timedelta(days=1)
                finer=self.finer.iloc[:(j+1)*6].copy();finer.index+=pd.Timedelta(hours=4)
                dsha,hsha=_frame_digest(daily)[1],_frame_digest(finer)[1]
                prefixes[j]={p.proof_id:(p,r)for p,r in self.at(j)[0]
                    if eligible.get(p.proof_id)==r and r['derived_daily_sha256']==dsha
                    and r['derived_finer_sha256']==hsha}
            return prefixes[j]
        current=checked_roles(i);out=[]
        for r in rows:
            side=r['direction'];pat=r['pattern'];cid=r['candidate_id']
            if pat not in ('PINBAR','ENGULFING') or side not in ('long','short'):
                raise ValueError('NESTED_D1_PA_SHAPE')
            start=i if pat=='PINBAR' else i-1;j=start-1
            prior_row=checked_roles(j).get(r['prior_role']['role_proof_id'])
            current_row=current.get(r['same_event_role']['role_proof_id'])
            if prior_row is None or current_row is None:raise ValueError('NESTED_D1_PA_PROOF_UNBOUND')
            p,pr=prior_row;q,qr=current_row;key=role_key(p)
            if (pr!=r['prior_role'] or qr!=r['same_event_role'] or role_key(q)!=key
                or p.role!=('support'if side=='long'else'resistance')
                or q.bounds!=tuple(r['bounds']) or p.method!=r['position_type']
                or dict(q.projection_model)!=r['dynamic_model']
                or project(p,j)!=p.bounds or project(p,i)!=q.bounds
                or cid!=digest([sid,'PA',key,side,pat,last])):
                raise ValueError('NESTED_D1_PA_PAIR_IDENTITY')
            bounds=[{'bounds':list(project(p,k))}for k in range(start,n)]
            atr=float(ind.atr20_prev.iloc[start])
            facts=pattern_facts(f,start,i,side,pat,atr,bounds)
            if (facts is None or facts['quality_checks']!=r['signal_quality']
                or any(float(f.iloc[k].close)<v['bounds'][0]if side=='long'else float(f.iloc[k].close)>v['bounds'][1]
                      for k,v in zip(range(start,n),bounds))):
                raise ValueError('NESTED_D1_PA_CURRENT_SHAPE_UNPROVED')
            sig=facts['signal'];struct=digest([s.instrument_id,s.source_id,key])
            edge=float(min(q.bounds[0],sig['low'])if side=='long'else max(q.bounds[1],sig['high']))
            row={'lane':'SYNTHETIC_ONLY','source_receipt':'SYNTHETIC_FIXTURE','legal_source':True,'basic_data_usable':True,
                'pool':'global','instrument_id':s.instrument_id,'symbol':s.instrument_id,'candidate_id':cid,'snapshot_id':sid,
                'timeframe':'D1','method':'PA','direction':side,'lifecycle':'UNKNOWN','local_geometry':True,
                'independent_anchor':True,'current_role':True,'technical_stage':facts['technical_stage'],
                'quality_checks':facts['quality_checks'],'period_directions':dict.fromkeys(PERIODS),
                'reference_RR':None,'reference_target_valid':None,'reference_protection_valid':None,
                'reference_basis':'UNKNOWN','attention_interval':None,'attention_same_event':None,'age_complete_bars':None,
                'position_label':p.method,'signal_label':'PA / '+pat+' / D1_NESTED_DYNAMIC'}
            ref=pa_protection(instrument=s.instrument_id,period='D1',direction=side,structure_edge=edge,
                current_close=float(b.close),atr_prior=atr,tick_size=tick_size,tick_basis=tick_basis)
            ref.update(layout_bounds=list(q.bounds),reference_current_close=float(b.close),protective_structure_edge=edge)
            item=detail(score=_assess_math(row,threshold=70),strategy='PA',physical_id=digest([struct,'PA',side,pat,last]),
                structure_id=struct,origin_period='D1',market_label=last,captured_at=s.captured_at,synthetic=True,
                phase='STANDARD_SHAPE_OBSERVED',original_role=p.role,current_role=True,a_nominal=p.source_label,b_nominal=last,
                pattern=pat,current_close=float(b.close),layout_bounds=list(q.bounds),structure_edge=edge,
                position_type=p.method,formation_clock_basis='NOMINAL_D1_SOURCE_LABEL_AND_EXACT_NESTED_H4_ROLE_PROOF',
                conditional_reference=ref,stage_score_evidence=stage_facts(candidate_id=cid,strategy='PA',row=row,
                    position_original_role=True,conditional_reference=ref))
            attach_ownership(item,source=s.source_id,frame_sha=s.frame_digest,zone_key=key,anchors=p.anchor_labels,
                origin_role_material={'role':p.role,'prior_proof':pr,'current_proof':qr,'original_reaction_ids':list(p.reaction_ids)},
                frame=f,signal_indices=tuple(range(start,n)),phase_material={'checks':facts['quality_checks'],
                    'atr_prior':atr,'projected_bounds':facts['projected_bounds']})
            item['prior_role_proof_id']=p.proof_id;item['current_role_proof_id']=q.proof_id
            item['projection_model']=dict(q.projection_model);item['projection_at']=qr['effective_end']
            item['nested_d1_prior_role_receipt']=pr;item['nested_d1_role_receipt']=qr
            item['nested_d1_raw_member_T']=self.raw_member_T(q,qr)
            item['nested_d1_current_CR']=self.current_CR(q,qr)
            item['conditional_local_evidence']=None;item['conditional_plan']=plan(item);out.append(item)
        return out
