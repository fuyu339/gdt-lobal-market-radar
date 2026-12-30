"""Strict same-source conditional nonhorizontal candidate role adapter.

Current role evidence alone is not an opportunity. Only the latest complete
PA shape and verified prior/current H4 role with unchanged original model or
static strict impulse identity may enter this opt-in current product path.
No formal, age, target/RR, Attention, star or multi-period score transport.
"""
from collections import Counter
import pandas as pd
from .hybrid_math import _stamp,digest,pattern_facts,_tr_atr,_c,_partial_R,_interval
from .hybrid_nonhorizontal_roles import ConditionalRole,current_roles,dynamic_roles_at,impulse_current,_project_index
from .hybrid_g3456_kernel import PrefixCache,Scope
from .hybrid_current_kernel import _frame_digest
from src.indicators import compute_indicators
from src.patterns import pinbar,engulfing

ALLOWED={'trendline','channel','impulse_origin','density'}

def role_key(p):
    if type(p)is not ConditionalRole or p.method not in ALLOWED or p.role not in ('support','resistance'):raise ValueError('NONH_PA_ROLE_TYPE')
    # Stable original model identity: dynamic projected bounds are NOT used
    # as identity because a valid line moves. Static impulse bounds are.
    return (p.method,p.role,p.zone_id,p.zone_version,p.anchor_labels,p.anchor_label_clock,p.source_period,
            p.source_identity,p.instrument_id,p.projection_model if p.projection_model is not None else tuple(float(x).hex() for x in p.bounds))

def _proof_bound(p,cache,index):
    f=cache.frame;s=cache.scope;prefix=f.iloc[:index+1]
    labels,h=_frame_digest(prefix)
    return (p.source_period==s.timeframe=='H4' and p.instrument_id==s.instrument_id and p.source_identity==s.source_id
        and p.source_label==labels[-1] and p.source_frame_sha256==h and p.captured_at==s.captured_at
        and p.captured_source_sha256 in (s.frame_digest,h) and p.historical_actual_known_at is None
        and p.formal is None and p.Attention is None and p.score is None
        and _stamp(p.modeled_at)<=_stamp(f.index[index]+pd.Timedelta(hours=4))
        and p.role in ('support','resistance') and len(set(p.reaction_ids))==len(p.reaction_ids)
        and (len(p.reaction_ids)==2 if p.method=='impulse_origin' else len(p.reaction_ids)>=1))

def _at(cache,index,synthetic):
    # Current and prior proof may share original captured frame digest.
    # Impulse prior uses the explicit derived-end computation on its own
    # legal prefix. It cannot use subsequent bars or current role evidence.
    if index==len(cache.frame)-1:return current_roles(cache,synthetic=synthetic)[1]
    dynamic,_,_=dynamic_roles_at(cache,index,synthetic=synthetic)
    frame=cache.frame.iloc[:index+1].copy();_,h=_frame_digest(frame)
    s=cache.scope;sub=Scope(s.instrument_id,s.source_id,s.timeframe,s.captured_at,h)
    opts={'origin_evidence_sink':cache.v2_impulse_origin_receipts} if hasattr(cache,'v2_impulse_origin_receipts')else {}
    impulse,_,_=impulse_current(frame,sub,synthetic=synthetic,**opts)
    from .hybrid_density_roles import density_roles_at
    density,_=density_roles_at(cache,index,synthetic=synthetic)
    return dynamic+impulse+density

def project(p,index):
    if p.projection_model is not None:return (_project_index(dict(p.projection_model),index),)*2
    return tuple(p.bounds)

def match_pair(prior,current,cache,prior_index,signal_index,direction):
    """Validate exact original role identity and time; never transfer role by proximity."""
    if signal_index!=len(cache.frame)-1 or prior_index>=signal_index:return None
    if not _proof_bound(prior,cache,prior_index) or not _proof_bound(current,cache,signal_index):return None
    if prior.method not in ALLOWED or current.method not in ALLOWED:return None
    role='support' if direction=='long' else 'resistance'
    if prior.role!=role or current.role!=role or role_key(prior)!=role_key(current):return None
    if prior.method in ('impulse_origin','density') and (prior.projection_model is not None or current.projection_model is not None):return None
    if prior.method in ('trendline','channel') and prior.projection_model is None:return None
    if (tuple(float(x).hex() for x in project(prior,prior_index))!=tuple(float(x).hex() for x in prior.bounds) or
        tuple(float(x).hex() for x in project(prior,signal_index))!=tuple(float(x).hex() for x in current.bounds)):
        return None
    return role_key(prior)

def current_pa(cache,*,synthetic):
    """Owner-bound in-memory proof -> candidate facts, no score/price export."""
    f=cache.frame;s=cache.scope;n=len(f);counts=Counter();rows=[]
    if s.timeframe!='H4':
        return rows,{'NONHORIZONTAL_FINER_SOURCE_UNPROVED':1}
    if n<250:
        return rows,{'NONHORIZONTAL_PA_PREFIX_INSUFFICIENT':1}
    i=n-1;ind=compute_indicators(f);shapes=[]
    for d in ('long','short'):
        if pinbar(f.iloc[i],d):shapes.append((d,'PINBAR',i))
        if engulfing(f.iloc[i-1],f.iloc[i],d):shapes.append((d,'ENGULFING',i-1))
    if not shapes:return rows,{'NONHORIZONTAL_PA_NO_LATEST_STANDARD_SHAPE':1}
    latest=_at(cache,i,synthetic);pr={};seen=set()
    # The exact current-prefix oracle already belongs to this same source.
    # Compute R once for all matching opportunities; do not invent T or
    # historical actual-known time from nominal role proof.
    _,(_,points,_),_=cache.root(i)
    atr=_tr_atr(f)[-1][-1]
    rpart=_partial_R(f,points,atr)
    r_interval=_interval([rpart['R_structure'],rpart['R_slope'],None],[.4,.3,.3])
    price=float(f.close.iloc[-1])
    # D01 synthetic research remains outside this public production projection.
    d01=None

    latest_by={};quality_by={}
    for p in latest:
        if p.method in ALLOWED:latest_by.setdefault(role_key(p),[]).append(p)
    for d,pat,start in shapes:
        j=start-1
        if j not in pr:pr[j]=_at(cache,j,synthetic)
        prior_by={}
        for p in pr[j]:
            if p.method in ALLOWED:prior_by.setdefault(role_key(p),[]).append(p)
        for key,pairs in prior_by.items():
            if len(pairs)!=1 or len(latest_by.get(key,[]))!=1:
                counts['NONHORIZONTAL_PA_PRIOR_CURRENT_IDENTITY_UNPROVED']+=1;continue
            p=pairs[0];q=latest_by[key][0]
            if match_pair(p,q,cache,j,i,d) is None:
                counts['NONHORIZONTAL_PA_ROLE_OR_PROJECTION_UNPROVED']+=1;continue
            bounds=[{'bounds':list(project(p,k))} for k in range(start,i+1)]
            facts=pattern_facts(f,start,i,d,pat,float(ind.atr20_prev.iloc[start]),bounds)
            if facts is None:
                counts['NONHORIZONTAL_PA_SHAPE_LOCATION_UNPROVED']+=1;continue
            if any(float(f.iloc[k].close)<b['bounds'][0] if d=='long' else float(f.iloc[k].close)>b['bounds'][1]
                   for k,b in zip(range(start,i+1),bounds)):
                counts['NONHORIZONTAL_PA_ADVERSE_CLOSE']+=1;continue
            cid=digest([s.instrument_id,s.source_id,key,d,pat,_stamp(f.index[i])])
            if cid in seen:raise ValueError('NONH_PA_DUPLICATE')
            seen.add(cid)
            c=_c(max(0.,q.bounds[0]-price,price-q.bounds[1]),atr)
            attention={'schema':'GDT_NONHORIZONTAL_PA_SAME_EVENT_ATTENTION_V1',
                'lane':'SYNTHETIC_ONLY'if synthetic else'PRIVATE_CURRENT_PRODUCT',
                'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
                'physical_id':cid,'source_period':s.timeframe,'source_frame_sha256':s.frame_digest,
                'signal_nominal':_stamp(f.index[i]),'method':p.method,
                'prior_role_proof_id':p.proof_id,'current_role_proof_id':q.proof_id,
                'C':c,'T':None,'R_structure':rpart['R_structure'],'R_slope':rpart['R_slope'],'R_retracement':None,
                'R_interval':r_interval,'S_interval':_interval([c,None,r_interval],[.4,.3,.3]),
                'Attention':None,'reason':'LOCAL_C_R_EXACT_CURRENT_ROLE_ONLY_T_AND_RETRACEMENT_UNPROVED',
                'historical_actual_known_at':None,'score_authority':False,'formal_eligible':False}
            if q.proof_id not in quality_by:
                from .hybrid_nonhorizontal_roles import dynamic_raw_member_quality
                quality_by[q.proof_id]=dynamic_raw_member_quality(cache,q)
            quality=quality_by[q.proof_id]
            if quality is not None:
                attention['raw_member_T_partial']=quality
                attention['raw_member_conditional_S_interval']=_interval([c,quality['T_interval'],r_interval],[.4,.3,.3])
            if d01 is not None:
                rr=_interval([rpart['R_structure'],rpart['R_slope'],d01['research_R_retracement']],[.4,.3,.3])
                attention['synthetic_d01_research']=d01
                attention['synthetic_d01_R_interval']=rr
                attention['synthetic_d01_S_interval']=_interval([c,None,rr],[.4,.3,.3])
            attention['attention_evidence_sha256']=digest(attention)
            rows.append({'physical_id':cid,'structure_id':digest([s.instrument_id,s.source_id,key]),
                'method':p.method,'direction':d,'role':p.role,'pattern':pat,'technical_stage':facts['technical_stage'],
                'quality_checks':facts['quality_checks'],'prior_nominal':_stamp(f.index[j]),'signal_nominal':_stamp(f.index[i]),
                'current_bounds':list(q.bounds),'protective_structure_edge':float(min(q.bounds[0],facts['signal']['low']) if d=='long' else max(q.bounds[1],facts['signal']['high'])),
                'prior_role_proof_id':p.proof_id,'current_role_proof_id':q.proof_id,
                'owner_origin_key':key,'owner_anchor_labels':p.anchor_labels,'owner_original_reaction_ids':p.reaction_ids,'owner_projected_bounds':bounds,'projection_model':dict(p.projection_model) if p.projection_model else None,
                'current_role':True,'historical_actual_known_at':None,'conditional_role_attention':attention})
            counts[p.method+'|NONHORIZONTAL_PA_AB_CURRENT_PROVED']+=1
    return rows,dict(counts)


def dynamic_g_records_at(cache,index,*,synthetic):
    """Strict original dynamic A observations for shared G state machine.

    The projected endpoint is NOT identity. Stable original recognition
    model, anchors/version/role remain frozen; proof IDs appear in private
    diagnostics only. No candidate or C-role credit from this function.
    """
    proofs,diag,_=dynamic_roles_at(cache,index,synthetic=synthetic)
    s=cache.scope;records=[];keys=Counter()
    for p in proofs:
        if p.method not in ('trendline','channel') or p.projection_model is None or not _proof_bound(p,cache,index):continue
        k=role_key(p)
        # stable lineage consumes one original A even if a different
        # qualifying version appears later, as prior dynamic implementation.
        lineage=digest([s.instrument_id,s.source_id,s.timeframe,p.method,p.zone_id,p.anchor_labels,p.role])
        key=(lineage,p.zone_version,k)
        keys[key]+=1
        records.append((key,{'method':p.method,'role':p.role,'lineage':lineage,'idx':index,
            'bounds':tuple(p.bounds),'role_proof_id':p.proof_id,'projection_model':dict(p.projection_model),'owner_anchor_labels':p.anchor_labels,'owner_original_reaction_ids':p.reaction_ids,
            '_original_dynamic_proof':p}))
    return [(k,r) for k,r in records if keys[k]==1],diag


def density_g_records_at(cache,index,*,synthetic):
    """Static §12.3 role at each prefix, no future/current-role transfer.

    The independent density audit originates at the original neutral zone,
    then establishes direction with its first valid retest.  This adapter
    consumes only that strict A proof; subsequent B/C still use shared G
    gates and the original frozen bounds.
    """
    from .hybrid_density_roles import density_roles_at
    proofs,diag=density_roles_at(cache,index,synthetic=synthetic)
    s=cache.scope;records=[];keys=Counter()
    for p in proofs:
        if (p.method!='density' or p.projection_model is not None
            or p.anchor_label_clock!='DERIVED_NOMINAL_END' or not _proof_bound(p,cache,index)):continue
        k=role_key(p)
        lineage=digest([s.instrument_id,s.source_id,s.timeframe,p.method,p.zone_id,p.anchor_labels,p.role])
        key=(lineage,p.zone_version,k)
        keys[key]+=1
        records.append((key,{'method':p.method,'role':p.role,'lineage':lineage,'idx':index,
            'bounds':tuple(p.bounds),'role_proof_id':p.proof_id,'owner_anchor_labels':p.anchor_labels,
            'owner_original_reaction_ids':p.reaction_ids}))
    return [(k,r) for k,r in records if keys[k]==1],diag


def impulse_g_records_at(cache,index,*,synthetic):
    """Strict §13.2 two-test original A on an exact H4 prefix.

    The existing derived-end audit is replayed on the bounded source
    prefix only; neither the final role nor later reactions establish A.
    """
    s=cache.scope
    if s.timeframe!='H4':return [],{'FINER_NESTED_SOURCE_CLOCK_OR_COVERAGE_UNPROVED':1}
    if type(index)is not int or not 19<=index<len(cache.frame):raise ValueError('IMPULSE_G_ROOT')
    prefix=cache.frame.iloc[:index+1].copy(deep=True);_,h=_frame_digest(prefix)
    sub=Scope(s.instrument_id,s.source_id,s.timeframe,s.captured_at,h)
    opts={'origin_evidence_sink':cache.v2_impulse_origin_receipts} if hasattr(cache,'v2_impulse_origin_receipts')else {}
    proofs,counts,reasons=impulse_current(prefix,sub,synthetic=synthetic,**opts)
    diag={**counts,**{'REASON_'+k:v for k,v in reasons.items()}}
    records=[];keys=Counter()
    for p in proofs:
        if (p.method!='impulse_origin' or p.projection_model is not None
            or p.anchor_label_clock!='DERIVED_NOMINAL_END' or not _proof_bound(p,cache,index)):continue
        k=role_key(p)
        lineage=digest([s.instrument_id,s.source_id,s.timeframe,p.method,p.zone_id,p.anchor_labels,p.role])
        key=(lineage,p.zone_version,k)
        keys[key]+=1
        records.append((key,{'method':p.method,'role':p.role,'lineage':lineage,'idx':index,
            'bounds':tuple(p.bounds),'role_proof_id':p.proof_id,'owner_anchor_labels':p.anchor_labels,
            'owner_original_reaction_ids':p.reaction_ids}))
    return [(k,r) for k,r in records if keys[k]==1],diag


def project_dynamic_record(record,index):
    if record.get('projection_model') is None:raise ValueError('NONH_G_DYNAMIC_MODEL_REQUIRED')
    v=_project_index(record['projection_model'],index)
    return {'bounds':[v,v]}
