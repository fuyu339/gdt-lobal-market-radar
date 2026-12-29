"""Portable nominal G3–G6 current replay, synthetic entry only until owner enrolled.

Same frozen A/B/C/D functions as exact G18/G19 studies; separate source binding.
No source acquisition, publication, historical known clock or broker tick claim.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
from copy import deepcopy
from math import isfinite
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_math import (_stamp, _snapshot_exact, _role_row, digest, summary,
                          _basis, _advance, _interval_breakout, _replay, _stage,
                          _assess_math, validate_definition, interval_breakout as dynamic_breakout, replay as dynamic_replay)
from src.indicators import compute_indicators
from .hybrid_candidate_detail import build as candidate_detail
from .hybrid_stage_evidence import build as stage_evidence,attach_ownership
from .hybrid_conditional_plan import build as conditional_plan,known_local_obstacle
from src.production.g import buffers

STRATEGIES=('G3','G4','G5','G6')

@dataclass(frozen=True)
class Scope:
    instrument_id:str
    source_id:str
    timeframe:str
    captured_at:str
    frame_digest:str

class PrefixCache:
    """Private in-process exact mathematical cache, not an admission gate."""
    def __init__(self,frame,scope):
        self.frame=frame.copy(deep=True);self.scope=scope;self.cache={};self.requests=0
        if _frame_digest(frame)[1]!=scope.frame_digest:raise ValueError('HYBRID_G3456_DIGEST')
    def root(self,i):
        if not 19<=i<len(self.frame):raise ValueError('HYBRID_G3456_ROOT')
        self.requests+=1
        if i not in self.cache:self.cache[i]=_snapshot_exact(self.frame.iloc[max(0,i-249):i+1],self.scope.timeframe)
        return deepcopy(self.cache[i])


def _nested_dynamic_records(cache,index,context):
    """Consume only same-cache internally generated D1/H4 synthetic proof."""
    from .hybrid_nonhorizontal_candidates import role_key,project
    f=cache.frame;s=cache.scope
    proofs,diag=context.at(index)
    records=[];keys=Counter()
    for p,receipt in proofs:
        _,prefix_sha=_frame_digest(f.iloc[:index+1])
        end=_stamp(f.index[index]+pd.Timedelta(days=1))
        if (p.method not in ('trendline','channel') or p.projection_model is None
            or p.source_period!='D1' or p.instrument_id!=s.instrument_id or p.source_identity!=s.source_id
            or p.captured_source_sha256!=s.frame_digest or p.source_frame_sha256!=prefix_sha
            or p.source_label!=_stamp(f.index[index]) or p.captured_at!=s.captured_at
            or _stamp(p.modeled_at)>end or p.historical_actual_known_at is not None
            or p.formal is not None or p.Attention is not None or p.score is not None
            or not p.reaction_ids or len(set(p.reaction_ids))!=len(p.reaction_ids)
            or receipt.get('schema')!='GDT_D1_H4_NESTED_DYNAMIC_ROLE_V1'
            or receipt.get('lane')!='SYNTHETIC_ONLY' or receipt.get('M5')!='LOCKED'
            or receipt.get('actual_provider_verified') is not False or receipt.get('score_authority') is not False
            or receipt.get('formal') is not None or receipt.get('historical_actual_known_at') is not None
            or receipt.get('role_proof_id')!=p.proof_id or receipt.get('source_frame_sha256')!=prefix_sha
            or receipt.get('effective_end')!=end or receipt.get('recognition_at')!=p.modeled_at
            or receipt.get('complete_child_count')!=(index+1)*6
            or receipt.get('receipt_sha256')!=digest({k:v for k,v in receipt.items() if k!='receipt_sha256'})
            or tuple(project(p,index))!=p.bounds):continue
        k=role_key(p)
        if receipt.get('role_key_sha256')!=digest(k):continue
        lineage=digest([s.instrument_id,s.source_id,s.timeframe,p.method,p.zone_id,p.anchor_labels,p.role])
        key=(lineage,p.zone_version,k);keys[key]+=1
        records.append((key,{'method':p.method,'role':p.role,'lineage':lineage,'idx':index,
            'bounds':tuple(p.bounds),'role_proof_id':p.proof_id,'projection_model':dict(p.projection_model),
            'owner_anchor_labels':p.anchor_labels,'owner_original_reaction_ids':p.reaction_ids,
            'nested_d1_role_receipt':dict(receipt),'nested_d1_raw_member_T':context.raw_member_T(p,receipt)}))
    return [(k,r)for k,r in records if keys[k]==1],diag


def _compute(cache,tick,*,synthetic,return_private_details=False,nested_context=None):
    """Internal math. Owner must verify captured precision before actual use."""
    validate_definition()
    s=cache.scope;f=cache.frame;n=len(f)
    if n<60 or s.timeframe not in ('D1','H4'):raise ValueError('HYBRID_G3456_HISTORY')
    if nested_context is not None:
        from .hybrid_nested_d1_dynamic import Context
        if (synthetic is not True or type(nested_context)is not Context
            or nested_context.cache is not cache or s.timeframe!='D1'
            or s.source_id!='SYNTHETIC_FIXTURE' or not s.instrument_id.startswith('SYNTHETIC_')):
            raise PermissionError('G3456_NESTED_SYNTHETIC_SAME_CACHE_REQUIRED')
        if n>250:raise ValueError('G3456_NESTED_D1_PREFIX_SCOPE')
    ind=compute_indicators(f)
    active={};retired=set();consumed=set();seen=set();counts=Counter();methods=Counter()
    strats={p:Counter() for p in STRATEGIES};scores={p:[] for p in STRATEGIES};details=[]
    from .hybrid_g_phase_attention import PhaseAttention
    stage_attention=PhaseAttention(cache)
    start=max(19,n-31);original_quality=Counter();dynamic_diag=Counter();dynamic_checked=False;density_diag=Counter();density_checked=False;impulse_diag=Counter();impulse_checked=False;known_current_rows=None
    if s.timeframe=='H4' or nested_context is not None:
        from .hybrid_nonhorizontal_candidates import dynamic_g_records_at,project_dynamic_record,density_g_records_at,impulse_g_records_at
    for j in range(start,n):
        root,oracle,audits=cache.root(j);rows=root[0];exact=oracle[2];prefix=f.iloc[max(0,j-249):j+1]
        raw_keys=Counter((x['method'],str(x['zone'].zone_id),tuple(_stamp(t) for t in x['zone'].anchor_dates)) for x in rows)
        records={};ambiguous=set()
        for r in rows:
            z=r['zone'];m=r['method'];counts['A_ROOT_ROW_OBSERVATIONS']+=1
            if raw_keys[m,str(z.zone_id),tuple(_stamp(t) for t in z.anchor_dates)]!=1:
                methods[m+'|A_AMBIGUOUS_IDENTITY']+=1;continue
            q,reason=_role_row(r,audits.get(z),exact,prefix);methods[m+'|'+reason]+=1
            if q is None:continue
            d='long' if q['role_kind']=='resistance' else 'short';family='G5' if d=='long' else 'G6'
            strats[family]['A_LOCAL_ORIGINAL_ROLE_PROVED']+=1
            lineage,key,_=_basis(q,s)
            if lineage in consumed or key in retired:continue
            if key in records or key in ambiguous:
                records.pop(key,None);ambiguous.add(key);counts['A_DUPLICATE_SCOPE']+=1;continue
            records[key]=active.get(key,{'q':q,'role':q['role_kind'],'method':'horizontal','idx':j,'lineage':lineage,'bounds':(float(z.zone_lower),float(z.zone_upper)), 'left_censored':j==start})
        if s.timeframe=='H4' or nested_context is not None:
            try:
                dynamic,diag=(_nested_dynamic_records(cache,j,nested_context) if nested_context is not None
                    else dynamic_g_records_at(cache,j,synthetic=synthetic));dynamic_diag.update(diag);dynamic_checked=True
                new_records={};cr_context=None
                for key,r in dynamic:
                    d='long' if r['role']=='resistance' else 'short';family='G5' if d=='long' else 'G6'
                    strats[family]['A_LOCAL_ORIGINAL_DYNAMIC_ROLE_PROVED']+=1
                    if r['lineage'] in consumed or key in retired:continue
                    if key in records or key in new_records:raise ValueError('HYBRID_DYNAMIC_A_DUPLICATE')
                    if key not in active and synthetic and nested_context is None and s.source_id=='SYNTHETIC_FIXTURE':
                        from .hybrid_nonhorizontal_roles import dynamic_raw_member_quality
                        proof=r.get('_original_dynamic_proof')
                        try:q=dynamic_raw_member_quality(cache,proof,index=j) if proof is not None else None
                        except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError,IndexError):q=None
                        k=r['method']+'|'+r['role']
                        original_quality[k+'|A_NEW_VERSION']+=1
                        if q is None:original_quality[k+'|T_UNPROVED']+=1
                        else:
                            original_quality[k+'|T_PROVED']+=1
                            original_quality[k+'|T_INTERVAL_'+'_'.join(str(int(v)) for v in q['T_interval'])]+=1
                            from .hybrid_nonhorizontal_roles import original_h4_member_CR
                            try:
                                if cr_context is None:
                                    from .hybrid_math import _tr_atr,_partial_R
                                    atr=_tr_atr(prefix)[-1][-1]
                                    cr_context=(float(prefix.close.iloc[-1]),atr,_partial_R(prefix,oracle[1],atr))
                                cr=original_h4_member_CR(cache,proof,q,j,context=cr_context)
                            except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError,IndexError):cr=None
                            if cr is None:original_quality[k+'|CR_UNPROVED']+=1
                            else:
                                original_quality[k+'|CR_PROVED']+=1
                                for atom in ('C','R_structure','R_slope'):
                                    original_quality[k+'|'+atom+'_'+str(cr[atom])]+=1
                                original_quality[k+'|CONDITIONAL_S_'+ '_'.join(format(v,'.4g')for v in cr['conditional_member_S_interval'])]+=1
                    new_records[key]=active.get(key,{k:v for k,v in r.items() if k!='_original_dynamic_proof'}|{'left_censored':j==start})
                records.update(new_records)
            except (ValueError,TypeError,KeyError,ArithmeticError):
                # Unproved dynamic state cannot remain active across a root.
                counts['DYNAMIC_ROLE_ROOT_UNPROVED']+=1
        if s.timeframe=='H4':
            try:
                density,diag=density_g_records_at(cache,j,synthetic=synthetic);density_diag.update(diag);density_checked=True
                new_records={}
                for key,r in density:
                    family='G5' if r['role']=='resistance' else 'G6'
                    strats[family]['A_LOCAL_ORIGINAL_DENSITY_ROLE_PROVED']+=1
                    if r['lineage'] in consumed or key in retired:continue
                    if key in records or key in new_records:raise ValueError('HYBRID_DENSITY_A_DUPLICATE')
                    new_records[key]=active.get(key,{**r,'left_censored':j==start})
                records.update(new_records)
            except (ValueError,TypeError,KeyError,ArithmeticError):
                counts['DENSITY_ROLE_ROOT_UNPROVED']+=1
            try:
                impulse,diag=impulse_g_records_at(cache,j,synthetic=synthetic);impulse_diag.update(diag);impulse_checked=True
                new_records={}
                for key,r in impulse:
                    family='G5' if r['role']=='resistance' else 'G6'
                    strats[family]['A_LOCAL_ORIGINAL_IMPULSE_ROLE_PROVED']+=1
                    if r['lineage'] in consumed or key in retired:continue
                    if key in records or key in new_records:raise ValueError('HYBRID_IMPULSE_A_DUPLICATE')
                    new_records[key]=active.get(key,{**r,'left_censored':j==start})
                records.update(new_records)
            except (ValueError,TypeError,KeyError,ArithmeticError):
                counts['IMPULSE_ROLE_ROOT_UNPROVED']+=1
        old=set(active);_advance(active,retired,records);counts['A_OBSERVED_NEW_VERSION']+=len(set(active)-old)
        counts['A_RETIRED_VERSION']+=len(old-set(active))
        if j==n-1 or tick is None:continue
        for key,r in list(active.items()):
            if r['lineage'] in consumed:continue
            d='long' if r['role']=='resistance' else 'short';family='G5' if d=='long' else 'G6';lo,hi=r['bounds']
            is_dynamic=r['method'] in ('trendline','channel')
            if is_dynamic:
                def projection(k):return project_dynamic_record(r,k)
                i,why=dynamic_breakout(f,ind,left=j,right=j+1,direction=d,instrument=s.instrument_id,timeframe=s.timeframe,tick=tick,projection=projection)
            else:i,why=_interval_breakout(f,ind,left=j,right=j+1,lower=lo,upper=hi,direction=d,instrument=s.instrument_id,timeframe=s.timeframe,tick=tick)
            strats[family][why]+=1
            if i is None:
                if why in ('B_ATR_UNKNOWN','B_DYNAMIC_PROJECTION_UNKNOWN'):retired.add(key);active.pop(key,None)
                continue
            if nested_context is not None and is_dynamic:counts['NESTED_D1_DYNAMIC_B_EFFECTIVE']+=1
            consumed.add(r['lineage']);active.pop(key,None)
            state=dynamic_replay(f,ind,freeze_idx=r['idx'],direction=d,instrument=s.instrument_id,timeframe=s.timeframe,tick=tick,projection=projection) if is_dynamic else _replay(f,ind,freeze_idx=r['idx'],lower=lo,upper=hi,direction=d,instrument=s.instrument_id,timeframe=s.timeframe,tick=tick)
            if state['breakout_idx']!=i:counts['B_PREFIX_PARITY_UNPROVED']+=1;continue
            phase=_stage(state,d,n-1)
            if phase is None:counts['PHASE_UNKNOWN']+=1;continue
            strategy=phase['strategy'];pc=strats[strategy];pc['PHASE_ROWS']+=1;pc['MODELED_STATE_'+state['status']]+=1
            if nested_context is not None and is_dynamic:counts['NESTED_D1_DYNAMIC_PHASE_'+state['status']]+=1
            if strategy in ('G3','G4'):pc['C_FIRST_CONFIRMED']+=1;pc['EARLY_PHASE_REPLACED_BY_C']+=1
            if state['second_idx'] is not None:pc['D_SECOND_LAYOUT_OBSERVED']+=1
            if state['status'] not in ('ACTIVE','OBSERVE'):
                pc['TERMINAL_NOT_CURRENT_CANDIDATE']+=1;continue
            physical=digest([s.instrument_id,s.source_id,s.timeframe,r['lineage'],key,_stamp(f.index[i]),'CURRENT_NOMINAL_A_B'])
            if physical in seen:raise ValueError('HYBRID_G3456_DUPLICATE_PHASE')
            seen.add(physical);cid=digest([physical,strategy,phase['phase'],_stamp(f.index[phase['signal_idx']])])
            # The actual product readers both preserve current role unknown.
            # D1 confluence is a same-nominal-event root, not today's bias.
            dirs={'MN':None,'W1':None,'D1':cache.root(phase['signal_idx'])[0][2] if s.timeframe=='D1' else None}
            row={'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CONDITIONAL_DEVELOPMENT',
                  'source_receipt':'SYNTHETIC_FIXTURE' if synthetic else s.frame_digest,
                  'legal_source':True,'basic_data_usable':True,'pool':'global',
                  'instrument_id':s.instrument_id,'symbol':s.instrument_id,'candidate_id':cid,
                  'snapshot_id':digest([s.instrument_id,s.source_id,s.timeframe,s.captured_at,s.frame_digest]),
                  'timeframe':s.timeframe,'method':'G','direction':d,'lifecycle':'UNKNOWN',
                  'local_geometry':True,'independent_anchor':True,'current_role':None,
                  'technical_stage':phase['technical_stage'],
                  'quality_checks':{'zone':None,'trigger':True,'confirm':phase['confirm'],'confirmation_body':phase['body'],'confirmation_distance':phase['distance']},
                  'period_directions':dirs,'reference_RR':None,'reference_target_valid':None,'reference_protection_valid':None,
                  'reference_basis':'UNKNOWN','attention_interval':None,'attention_same_event':None,'age_complete_bars':None,
                  'position_label':r['method'],'signal_label':strategy+' / '+phase['phase']}
            # Original stage5 overlay: same 70 scoring arithmetic, 60 display
            # threshold for G5/G6 only, never infer qualification from upper bound.
            result=_assess_math(row,threshold=70);scores[strategy].append(result);pc['CURRENT_MODELED_PHASE']+=1
            if return_private_details:
                item=candidate_detail(score=result,strategy=strategy,physical_id=physical,
                    structure_id=digest([s.instrument_id,s.source_id,s.timeframe,r['lineage'],key]),
                    origin_period=s.timeframe,market_label=_stamp(f.index[-1]),captured_at=s.captured_at,synthetic=synthetic,
                    phase=phase['phase'],original_role=r['role'],current_role=None,
                    a_nominal=_stamp(f.index[r['idx']]),b_nominal=_stamp(f.index[i]),
                    c_nominal=None if state['first_idx'] is None else _stamp(f.index[state['first_idx']]),
                    d_nominal=None if state['second_idx'] is None else _stamp(f.index[state['second_idx']]),
                    current_close=float(f.close.iloc[-1]),layout_bounds=projection(n-1)['bounds'] if is_dynamic else [lo,hi],
                    model_protection=None if state['stop'] is None else float(state['stop']),position_type=r['method'],
                    stage_score_evidence=stage_evidence(candidate_id=cid,strategy=strategy,row=row,position_original_role=True,replay_state=state,phase=phase,projection_verified=is_dynamic,current_close=float(f.close.iloc[-1])))
                origin_z=r.get('q',{}).get('zone')
                anchor_labels=r.get('owner_anchor_labels') if origin_z is None else tuple(_stamp(v)for v in origin_z.anchor_dates)
                role_material={'role':r['role'],'source_root':_stamp(f.index[r['idx']]),'proof_id':r.get('role_proof_id'),
                    'original_reaction_ids':list(r.get('owner_original_reaction_ids',())),'zone_role_status':None if origin_z is None else origin_z.role_status,
                    'zone_confirmation':None if origin_z is None else _stamp(origin_z.confirmed_at)}
                b_atr=float(ind.atr20_prev.iloc[i]);b_buffer,_,target_buffer=buffers(s.instrument_id,s.timeframe,tick,b_atr)
                attach_ownership(item,source=s.source_id,frame_sha=s.frame_digest,zone_key=key,anchors=anchor_labels,
                    origin_role_material=role_material,frame=f,signal_indices=(i,) if state['first_idx']is None else (i,state['first_idx']),
                    phase_material={**state,'breakout_bounds':projection(i)['bounds']if is_dynamic else [lo,hi],'breakout_atr':b_atr,'breakout_buffer':b_buffer,
                        'protection_prefix_bounds':[projection(j)['bounds'] if is_dynamic else [lo,hi] for j in range(i+1,n)],
                        'C_prefix_bounds':None if state['first_idx'] is None else [projection(j)['bounds'] if is_dynamic else [lo,hi] for j in range(i+1,state['first_idx']+1)],
                        'nominal_lifecycle':{'phase_age':phase['age'],'structure_status':state['structure_status'],
                            'first_body':state['first_body'],'first_distance':state['first_distance'],
                            'C_bounds':None if state['first_idx'] is None else (projection(state['first_idx'])['bounds']if is_dynamic else [lo,hi]),
                            'C_prior_ATR':None if state['first_idx'] is None else float(ind.atr20_prev.iloc[state['first_idx']]),
                            'C_prior10_median_body':None if state['first_idx'] is None else float((f.close-f.open).abs().iloc[state['first_idx']-10:state['first_idx']].median())},
                        'layout_basis':{'current_bounds':item['layout_geometry_bounds'],'breakout_bounds':projection(i)['bounds']if is_dynamic else [lo,hi],
                            'tick_size':tick,'atr_prior':b_atr,'target_buffer':target_buffer,'stop_buffer':b_buffer,
                            'projection_kind':'DYNAMIC_CURRENT_ONLY'if is_dynamic else'STATIC_ORIGINAL_ZONE',
                            'B_label':_stamp(f.index[i]),'C_label':None if state['first_idx']is None else _stamp(f.index[state['first_idx']]),
                            'D_label':None if state['second_idx']is None else _stamp(f.index[state['second_idx']])}},
                    projection_material={'current_bounds':projection(n-1)['bounds'],'original_model':r['projection_model'],'exact_role_proof':r['role_proof_id']}if is_dynamic else None)
                if is_dynamic:
                    item['prior_role_proof_id']=r['role_proof_id'];item['current_role_proof_id']=None
                    if 'nested_d1_role_receipt' in r:
                        item['nested_d1_role_receipt']=deepcopy(r['nested_d1_role_receipt'])
                        item['nested_d1_raw_member_T']=deepcopy(r['nested_d1_raw_member_T'])
                    item['projection_model']=r['projection_model']
                    item['A_projected_bounds']=projection(r['idx'])['bounds'];item['B_projected_bounds']=projection(i)['bounds']
                    item['C_projected_bounds']=None if state['first_idx'] is None else projection(state['first_idx'])['bounds']
                    item['D_projected_bounds']=None if state['second_idx'] is None else projection(state['second_idx'])['bounds']
                if known_current_rows is None:
                    known_current_rows=[]
                    root_now,oracle_now,audits_now=cache.root(n-1)
                    prefix_now=f.iloc[max(0,n-250):n]
                    for rr in root_now[0]:
                        zz=rr['zone'];qq,_=_role_row(rr,audits_now.get(zz),oracle_now[2],prefix_now)
                        if qq is not None:
                            known_current_rows.append(dict(identity=str(zz.zone_id),geometry=True,anchor=True,role_verified=True,role=qq['role_kind'],method=rr['method'],stars=zz.zone_stars,lower=float(zz.zone_lower),upper=float(zz.zone_upper)))
                item['nearest_known_local_obstacle']=known_local_obstacle(rows=known_current_rows,direction=d,entry=float(f.close.iloc[-1]),atr=float(ind.atr20_prev.iloc[-1]),excluded=str(origin_z.zone_id)if origin_z is not None else None)
                try:
                    item['conditional_g_phase_attention']=stage_attention.calculate(item,r,state,phase,projection if is_dynamic else None,synthetic=synthetic)
                except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):
                    item['conditional_g_phase_attention']=None
                try:
                    from .hybrid_g_stage_layout import calculate as stage_layout
                    item['conditional_g_stage_layout']=stage_layout(cache,ind,item,r,state,phase,projection if is_dynamic else None,tick)
                except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):
                    item['conditional_g_stage_layout']=None
                item['conditional_plan']=conditional_plan(item);details.append(item)
    stats={}
    for p,vals in scores.items():
        threshold=60 if p in ('G5','G6') else 70
        stats[p]=summary(vals)|{'threshold':threshold,
            'at_display_threshold':sum(not v['blocked_reasons'] and v['score_lower']>=threshold for v in vals),
            'status':'MODELED_CURRENT_ONLY' if tick is not None else 'NOT_RUN_B_C_D_PRECISION_UNKNOWN'}
    if _frame_digest(f)[1]!=s.frame_digest:raise ValueError('HYBRID_G3456_FRAME_CHANGED')
    aggregate={'schema':'HYBRID_G3456_KERNEL_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'period':s.timeframe,'M5':'LOCKED','methods':dict(methods),'counts':dict(counts),'strategy_counts':{p:dict(c) for p,c in strats.items()},
            'scores':stats,'actual_age':None,'historical_actual_known_at':None,'reference_RR':None,'formal':None,
            'actual_capture_at':None if synthetic else s.captured_at,
            'precision':'SYNTHETIC_ASSUMED_NOT_BROKER' if synthetic and tick is not None else 'UNKNOWN' if tick is None else 'OWNER_CONDITIONAL_QUANTUM',
            'left_censor':'FIRST_OBSERVED_NOT_TRUE_BIRTH','current_model_phase_count':len(seen),
            'original_H4_dynamic_A_member_quality':{'scope':'SYNTHETIC_NEW_VERSION_ORIGINAL_A_ONLY_NOT_C_ROLE_NOT_FUSED_T','counts':dict(original_quality),'score_authority':False,'Attention':None} if synthetic and s.timeframe=='H4' else None,
            'dynamic_role_diagnostics':dict(dynamic_diag),'dynamic_role_scope':('D1_SYNTHETIC_EXACT_NESTED_H4_TREND_CHANNEL' if nested_context is not None else 'H4_CONDITIONAL_TREND_CHANNEL') if dynamic_checked else 'NOT_RUN_OR_UNPROVED',
            'density_G3456':'H4_STRICT_CURRENT_PREFIX_A' if density_checked else 'NOT_RUN_OR_UNPROVED','density_role_diagnostics':dict(density_diag),
            'impulse_G3456':'H4_STRICT_CURRENT_PREFIX_TWO_TEST_A' if impulse_checked else 'NOT_RUN_OR_UNPROVED','impulse_role_diagnostics':dict(impulse_diag),
            'cache':{'requests':cache.requests,'unique_prefixes':len(cache.cache)},'raw_prices_returned':False,
            'whole_market_scan':False,'publication':'BLOCKED_PRIVATE_ONLY','actual_0830':'NOT_RUN'}

    return (aggregate,details) if return_private_details else aggregate

def run_registered_current(owner_id,capture_metadata):
    # No source owner exists yet, arbitrary callbacks never grant admission.
    raise PermissionError('HYBRID_G3456_CURRENT_OWNER_NOT_REGISTERED')


def run_synthetic(frame,*,fixture_id,period,captured_at,assumed_tick=None):
    if type(fixture_id)is not str or not fixture_id.startswith('SYNTHETIC_') or period not in ('D1','H4'):
        raise ValueError('HYBRID_G3456_SYNTHETIC_SCOPE')
    labels,h=_frame_digest(frame)
    if labels[-1]>_stamp(captured_at):raise ValueError('HYBRID_G3456_CAPTURE')
    if assumed_tick is not None and (type(assumed_tick) not in (float,int) or not isfinite(assumed_tick) or assumed_tick<=0):
        raise ValueError('HYBRID_G3456_SYNTHETIC_TICK')
    delta=pd.Timedelta(days=1) if period=='D1' else pd.Timedelta(hours=4)
    if any(b-a!=delta for a,b in zip(frame.index,frame.index[1:])):raise ValueError('HYBRID_G3456_GAP')
    scope=Scope(fixture_id,'SYNTHETIC_FIXTURE',period,_stamp(captured_at),h)
    return _compute(PrefixCache(frame,scope),assumed_tick,synthetic=True)

def run_synthetic_nested(daily,finer,*,fixture_id,captured_at,assumed_tick=None,return_private_details=False):
    """Explicit exact paired synthetic entry; no real-provider acceptance."""
    from .hybrid_nested_d1_dynamic import Context
    if type(fixture_id)is not str or not fixture_id.startswith('SYNTHETIC_'):
        raise ValueError('G3456_NESTED_SYNTHETIC_SCOPE')
    if assumed_tick is not None and (type(assumed_tick)not in (float,int)or not isfinite(assumed_tick)or assumed_tick<=0):
        raise ValueError('HYBRID_G3456_SYNTHETIC_TICK')
    scope=Scope(fixture_id,'SYNTHETIC_FIXTURE','D1',_stamp(captured_at),_frame_digest(daily)[1])
    context=Context(daily,finer,scope=scope,finer_sha=_frame_digest(finer)[1],captured_at=captured_at,synthetic=True)
    return _compute(context.cache,assumed_tick,synthetic=True,return_private_details=return_private_details,nested_context=context)
