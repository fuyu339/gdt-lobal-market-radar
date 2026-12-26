"""Pure current-prefix nonhorizontal role evidence. No source reader or scores.

Dynamic trend/channel proof reuses the independently audited original model
arithmetic. Strict impulse nominal end-label reconstruction preserves source
start labels and never asserts historical actual availability. These are
current conditional diagnostics; caller must independently admit the source.
"""
from collections import Counter
from dataclasses import dataclass,replace
from hashlib import sha256
from math import isfinite
import json,re
import pandas as pd
from .hybrid_math import _stamp,_snapshot_exact,_role_row,digest
from .hybrid_current_kernel import _frame_digest
from .hybrid_g3456_kernel import PrefixCache,Scope
from src.production.structure.role_audit import audit_dynamic_role
from src.production.structure.reviewer import _tr_atr,_verify_reaction
from src.production.structure import Reaction
from src.production.structure.impulse_auxiliary_role import audit_impulse_auxiliary_role,auxiliary_role_receipt_hash_bound,ROLE_STATUS

def _dynamic_model(frame,z,method,a,lo,hi):
    """Bind existing independent recognition proof, exact source projection."""
    rec=a.recognition
    def digest(v):return sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    if (a.state!='VERIFIED' or a.original_role!=z.kind or not isinstance(rec,dict)
        or rec.get('recognition_sha256')!=digest({k:v for k,v in rec.items()if k!='recognition_sha256'})
        or rec.get('raw_zone_id')!=z.zone_id or rec.get('method')!=method or rec.get('timeframe')!=z.timeframe or rec.get('role')!=z.kind):
        raise ValueError('DYNAMIC_RECOGNITION_IDENTITY_UNPROVED')
    k=rec['recognition_idx'];right=1 if z.timeframe=='MN'else 2;anchors=rec['anchor_time_price_confirmations']
    if not 0<=k<len(frame) or a.known_idx!=k or z.created_idx!=k or z.confirmed_idx!=k or _stamp(frame.index[k])!=_stamp(rec['market_recognition_at']):raise ValueError('DYNAMIC_RECOGNITION_CLOCK_UNPROVED')
    if len(anchors)!=(3 if method=='trendline'else 5)or tuple(_stamp(x[2])for x in anchors)!=tuple(_stamp(t)for t in z.anchor_dates):raise ValueError('DYNAMIC_RECOGNITION_ANCHORS_UNPROVED')
    for side,i,at,price,confirm in anchors:
        if not 0<=i<i+right<=k or _stamp(at)!=_stamp(frame.index[i])or _stamp(confirm)!=_stamp(frame.index[i+right])or float(price).hex()!=float(frame.iloc[i].low if side=='support'else frame.iloc[i].high).hex():raise ValueError('DYNAMIC_ANCHOR_CLOCK_PRICE_UNPROVED')
    rows=[(str(t),*map(float,v))for t,v in zip(frame.index[:k+1],frame[['open','high','low','close']].iloc[:k+1].itertuples(index=False,name=None))]
    if sha256(json.dumps(rows,separators=(',',':'),allow_nan=False).encode()).hexdigest()!=rec['origin_ohlc_prefix_sha256']:raise ValueError('DYNAMIC_ORIGINAL_PREFIX_UNPROVED')
    expected=('ORIGIN_CONFIRMED',)if method=='trendline'else('BASE_ORIGIN_CONFIRMED','ORIGIN_CONFIRMED')
    if tuple(v[0]for v in a.event_path)!=expected:raise ValueError('DYNAMIC_ORIGINAL_UNBROKEN_PATH_UNPROVED')
    model={'source_timeframe':z.timeframe,'base_idx':anchors[0][1],'base_price':float(anchors[0][3]),'slope':float(rec['slope_per_period']),
           'offset':float(rec['parallel_offset']),'recognition_idx':k,'recognition_at':_stamp(frame.index[k]),'recognition_sha256':rec['recognition_sha256']}
    value=_project_index(model,len(frame)-1)
    if (value.hex(),value.hex())!=(float(lo).hex(),float(hi).hex()) or value.hex()!=float(a.projected_boundary).hex():raise ValueError('DYNAMIC_CURRENT_PROJECTION_PARITY')
    return model


def _project_index(model,i):
    if type(i)is not int or i<model['recognition_idx']:raise ValueError('DYNAMIC_PROJECTION_BEFORE_RECOGNITION')
    v=model['base_price']+model['slope']*(i-model['base_idx'])+model['offset']
    if not isfinite(v)or v<=0:raise ValueError('DYNAMIC_PROJECTION_INVALID')
    return float(v)


@dataclass(frozen=True)
class ConditionalRole:
    """A narrowly bound mathematical role observation, not formal authority."""
    method: str
    role: str
    zone_id: str
    zone_version: str
    anchor_labels: tuple
    anchor_label_clock: str
    source_period: str
    source_identity: str
    instrument_id: str
    source_frame_sha256: str
    captured_source_sha256: str
    source_label: str
    modeled_at: str
    captured_at: str
    bounds: tuple
    proof_id: str
    reaction_ids: tuple
    projection_model: tuple | None
    historical_actual_known_at: None = None
    formal: None = None
    Attention: None = None
    score: None = None
    scope: str = 'CURRENT_CONDITIONAL_NOMINAL_ONLY'


def _bind(frame,scope,synthetic):
    if type(scope)is not Scope or scope.timeframe not in ('D1','H4') or not 20<=len(frame)<=250:
        raise ValueError('NONHORIZONTAL_SCOPE')
    labels,h=_frame_digest(frame)
    if h!=scope.frame_digest or _stamp(scope.captured_at)<labels[-1]:
        raise ValueError('NONHORIZONTAL_SOURCE_BINDING')
    if synthetic and (not scope.instrument_id.startswith('SYNTHETIC_') or scope.source_id!='SYNTHETIC_FIXTURE'):
        raise ValueError('NONHORIZONTAL_SYNTHETIC_SCOPE')
    if scope.timeframe=='H4':
        # Same contiguous UTC-start requirement used by strict current impulse
        # product proof. Do not bridge a DST transition or fabricate missing
        # bars; the owner may supply a shorter legal continuous suffix.
        if any(b-a!=pd.Timedelta(hours=4) for a,b in zip(frame.index,frame.index[1:])):
            raise ValueError('NONHORIZONTAL_NATIVE_H4_GAP')
        if _stamp(frame.index[-1]+pd.Timedelta(hours=4))>_stamp(scope.captured_at):
            raise ValueError('NONHORIZONTAL_UNFINISHED_H4')
        if not synthetic and any(t.hour%4!=3 or t.minute or t.second for t in frame.index.tz_convert('Australia/Sydney')):
            raise ValueError('NONHORIZONTAL_NATIVE_WALL_PHASE')
    elif any(b-a!=pd.Timedelta(days=1) for a,b in zip(frame.index,frame.index[1:])):
        raise ValueError('NONHORIZONTAL_D1_GAP')
    return labels,h


def _proof(scope,prefix,z,method,role,known,reaction_ids,model,*,source_label=None):
    labels,h=_frame_digest(prefix)
    frozen=tuple(sorted(model.items())) if model is not None else None
    proofid=digest([scope.instrument_id,scope.source_id,scope.timeframe,h,scope.frame_digest,
                    scope.captured_at,source_label or labels[-1],
                    method,str(z.zone_id),str(z.zone_version),role,
                    tuple(_stamp(x)for x in z.anchor_dates),known,tuple(reaction_ids),
                    tuple(float(v).hex()for v in (z.zone_lower,z.zone_upper)),frozen])
    return ConditionalRole(method,role,str(z.zone_id),str(z.zone_version),
        tuple(_stamp(x)for x in z.anchor_dates),
        "DERIVED_NOMINAL_END" if method=="impulse_origin" else "SOURCE_LABEL",
        scope.timeframe,scope.source_id,
        scope.instrument_id,h,scope.frame_digest,source_label or labels[-1],_stamp(known),scope.captured_at,
        (float(z.zone_lower),float(z.zone_upper)),proofid,tuple(reaction_ids),frozen)


def dynamic_roles_at(cache,index,*,synthetic):
    """Use the same exact current-prefix root as other strategy consumers.

    No detector/independent-oracle rerun if the root is already cached.
    Model versions remain bound to this source geometry, never a later fit.
    """
    f=cache.frame;scope=cache.scope
    labels,h=_bind(f,scope,synthetic)
    if not 19<=index<len(f):raise ValueError('NONHORIZONTAL_ROOT')
    root,oracle,_=cache.root(index)
    rows=root[0];prefix=f.iloc[max(0,index-249):index+1]
    arrays=_tr_atr(prefix);counts=Counter();out=[]
    for q in rows:
        m=q['method'];z=q['zone']
        if m not in ('trendline','channel'):continue
        counts[m+'|RAW_ROW']+=1
        if q['geometry']is not True or q['anchor']is not True:
            counts[m+'|GEOMETRY_OR_ANCHOR_UNKNOWN']+=1;continue
        counts[m+'|GEOMETRY_ANCHOR_EXACT']+=1
        a=audit_dynamic_role(prefix,z,m)
        if a.state!='VERIFIED':
            why=a.reasons[0]if a.reasons else'ROLE_UNPROVED';counts[m+'|AUDIT_'+why]+=1;continue
        counts[m+'|ORIGINAL_DYNAMIC_AUDIT_VERIFIED']+=1
        try:model=_dynamic_model(prefix,z,m,a,float(z.zone_lower),float(z.zone_upper))
        except (ValueError,KeyError,TypeError,AttributeError,IndexError):
            counts[m+'|ORIGINAL_MODEL_IDENTITY_UNPROVED']+=1;continue
        counts[m+'|ORIGINAL_MODEL_PROVED']+=1
        if scope.timeframe!='H4':
            counts[m+'|FINER_NESTED_SOURCE_CLOCK_OR_COVERAGE_UNPROVED']+=1;continue
        ids=[]
        for side,i,c,j,v,end in a.reaction_ledger:
            rr=Reaction(prefix.index[i],prefix.index[c],prefix.index[end],i,c,j,v,'CONFIRMED')
            eid=_verify_reaction(prefix,prefix,replace(z,kind=side),rr,arrays)
            if eid is None:break
            ids.append(eid)
        if not ids or len(ids)!=len(a.reaction_ledger)or len(ids)!=len(set(ids)):
            counts[m+'|FINEST_NATIVE_REACTION_ID_UNPROVED']+=1;continue
        counts[m+'|CURRENT_CONDITIONAL_NATIVE_ROLE_PROVED']+=1
        counts[m+'|ROLE_'+z.kind.upper()]+=1
        # Exact original identity key is constructed before any new receipt.
        key=digest([scope.timeframe,m,str(z.zone_id),str(z.zone_version),
                    tuple(_stamp(x)for x in z.anchor_dates),model])
        rp=_proof(scope,prefix,z,m,z.kind,prefix.index[a.known_idx],ids,model)
        out.append((key,rp))
    mult=Counter(k for k,_ in out)
    unique=[p for k,p in out if mult[k]==1]
    if _frame_digest(f)!=(labels,h):raise ValueError('NONHORIZONTAL_SOURCE_CHANGED')
    return unique,dict(counts),root[2]


def impulse_current(frame,scope,*,synthetic):
    """Strict two-test H4 nominal role proof with derived bar-end labels.

    Uses separate geometry on derived ends; source rows remain untouched.
    D1 cannot acquire this native proof without verified finer calendar.
    """
    labels,h=_bind(frame,scope,synthetic)
    if scope.timeframe!='H4':
        return [],{}, {'FINER_NESTED_SOURCE_CLOCK_OR_COVERAGE_UNPROVED':1}
    starts=frame.index.tz_convert('UTC');ends=starts+pd.Timedelta(hours=4)
    f=frame[['open','high','low','close','is_closed']].copy(deep=True)
    f.index=ends;f['bar_start']=starts;f['bar_end']=ends
    f['instrument_id']=scope.instrument_id;f['source_id']=scope.source_id;f['timeframe']='H4'
    if not f[['open','high','low','close','is_closed']].reset_index(drop=True).equals(frame[['open','high','low','close','is_closed']].reset_index(drop=True)):
        raise ValueError('NONHORIZONTAL_IMPULSE_VALUE_CHANGED')
    if {'published_at','retrieved_at','revision','revision_published_at'}&set(f.columns):
        raise ValueError('NONHORIZONTAL_IMPULSE_FABRICATED_VINTAGE')
    expected=tuple(_stamp(t)for t in ends);market=_stamp(ends[-1])
    (rows,stats,_),(_,_,exact),_=_snapshot_exact(f,'H4')
    counts=Counter();reasons=Counter();out=[]
    for q in rows:
        if q['method']!='impulse_origin':continue
        z=q['zone'];counts['RAW_IMPULSE_GEOMETRY']+=1
        if q['geometry']is not True or q['anchor']is not True:
            reasons['INDEPENDENT_GEOMETRY_OR_ANCHOR_UNKNOWN']+=1;continue
        anchors=tuple(int(f.index.get_loc(t))for t in z.anchor_dates);lo,hi=float(z.zone_lower),float(z.zone_upper)
        matching=[r for r in exact['impulse_origin']if r[0]==z.kind and tuple(r[3])==anchors and tuple(float(x).hex()for x in r[1:3])==(lo.hex(),hi.hex())]
        if len(matching)!=1:
            reasons['EXACT_DERIVED_GEOMETRY_UNPROVED']+=1;continue
        counts['EXACT_DERIVED_GEOMETRY']+=1
        # Existing pure nominal reconstruction ABI. Synthetic input still
        # explicitly synthetic at outer boundary; no actual source grant.
        r=audit_impulse_auxiliary_role(f,f,z,expected_bar_ends=expected,market_as_of=market,decision_at=market,
            instrument_id=scope.instrument_id,source_id=scope.source_id,lane='AUTHORIZED_DEVELOPMENT_RECONSTRUCTION',expected_finest_bar_ends=expected)
        why=r.get('reason')or'UNKNOWN';why=why if re.fullmatch('[A-Z0-9_]+',why)else'PURE_AUDIT_SOURCE_OR_PROVENANCE_UNKNOWN'
        reasons[why]+=1
        if r['status']!=ROLE_STATUS or not auxiliary_role_receipt_hash_bound(r):continue
        pair=r['current_pair_observations'];known=r['research_auxiliary_role_known_at'];role=r['research_auxiliary_direction']
        if (r['raw_zone_id']!=z.zone_id or r['instrument_id']!=scope.instrument_id or r['source_id']!=scope.source_id or role!=z.kind or role not in ('support','resistance')
            or len(pair)!=2 or len({x['same_source_event_id']for x in pair})!=2 or pair[1]['anchor_index']-pair[0]['anchor_index']<5
            or any(x['reaction_atr_at_own_availability']<.5 or x['actual_registry_known_at']is not None for x in pair)
            or tuple(float(x).hex()for x in r['frozen_geometry'])!=(lo.hex(),hi.hex()) or r['adverse_boundary_times']
            or r['actual_role_known_at'] is not None or r['actual_source_authority_verified'] is not False or r['formal_role_eligible'] is not False
            or known is None or _stamp(known)>market):
            reasons['STRICT_CURRENT_ROLE_TRANSPORT_UNPROVED']+=1;continue
        counts['STRICT_CURRENT_NOMINAL_TWO_TEST_ROLE_PROVED']+=1;counts['ROLE_'+role.upper()]+=1
        counts['EARLIER_PREFIX_PROVED'if r['role_early_prefix_verified']is True else'CURRENT_ONLY_NO_EARLIER_PREFIX_PROOF']+=1
        p=_proof(scope,frame,z,'impulse_origin',role,known,
                 [x['same_source_event_id']for x in pair],None,source_label=labels[-1])
        out.append(p)
    if _frame_digest(frame)!=(labels,h):raise ValueError('NONHORIZONTAL_SOURCE_CHANGED')
    return out,dict(counts),dict(reasons)


def current_roles(cache,*,synthetic):
    """Single current root: merge only independently proved structural roles.

    Density, Fib and gap remain UNKNOWN independently of geometry. Does not
    generate strategy rows or award a score; formal/actual knowledge unproved.
    """
    scope=cache.scope;f=cache.frame;_bind(f,scope,synthetic)
    root,oracle,audits=cache.root(len(f)-1)
    rows=root[0];exact=oracle[2]
    counts=Counter();roles=[]
    for r in rows:
        q,reason=_role_row(r,audits.get(r['zone']),exact,f)
        if r['method']=='horizontal':
            counts['horizontal|'+reason]+=1
            if q is not None:
                z=r['zone'];roles.append(_proof(scope,f,z,'horizontal',q['role_kind'],f.index[-1],(),None))
        elif r['method']in ('density','fibonacci','gap'):
            counts[r['method']+'|ROLE_UNKNOWN']+=1
    dynamic,dcounts,direction=dynamic_roles_at(cache,len(f)-1,synthetic=synthetic)
    impulse,icounts,ireasons=impulse_current(f,scope,synthetic=synthetic)
    roles.extend(dynamic);roles.extend(impulse)
    return {'schema':'GDT_COMMON_CURRENT_ROLE_DIAGNOSTIC_V1',
            'lane':'SYNTHETIC_ONLY'if synthetic else'PRIVATE_CURRENT_CONDITIONAL_ONLY',
            'M5':'LOCKED','role_counts':dict(Counter(x.method for x in roles)),
            'horizontal_density_fibonacci_gap_counts':dict(counts),
            'dynamic_counts':dcounts,'impulse_counts':icounts,'impulse_reasons':ireasons,
            'actual_historical_known_at':None,'formal':None,'Attention':None,'score':None,
            'raw_prices_returned':False,'cache_unique_start_label_roots':len(cache.cache),
            'modeled_direction':direction}, roles


def run_synthetic(frame,*,fixture_id,period,captured_at):
    _,h=_frame_digest(frame);scope=Scope(fixture_id,'SYNTHETIC_FIXTURE',period,captured_at,h)
    return current_roles(PrefixCache(frame,scope),synthetic=True)


def inventory_handoff(cache,*,synthetic,return_private_details=False):
    """Safe aggregate and optional exact private role evidence, never scores."""
    from dataclasses import asdict
    aggregate,roles=current_roles(cache,synthetic=synthetic)
    aggregate={**aggregate,'status':'COMPUTED_CURRENT_ROLE_DIAGNOSTICS_ONLY',
               'candidate_eligibility_changed':False,'strategy_score_changed':False,
               'role_counts_by_method':{m:(aggregate['role_counts'].get(m,0) if m=='horizontal' or
                   (cache.scope.timeframe=='H4' and m in ('trendline','channel','impulse_origin')) else None)
                   for m in ('horizontal','trendline','channel','impulse_origin','density','fibonacci','gap')},
               'seven_method_role_status':{
                   'horizontal':'INDEPENDENT_CURRENT_MODEL_CHECKED',
                   'trendline':'CURRENT_CONDITIONAL_ROLE_CHECKED' if cache.scope.timeframe=='H4' else 'UNKNOWN_FINER_GRID',
                   'channel':'CURRENT_CONDITIONAL_ROLE_CHECKED' if cache.scope.timeframe=='H4' else 'UNKNOWN_FINER_GRID',
                   'impulse_origin':'STRICT_NOMINAL_ROLE_CHECKED' if cache.scope.timeframe=='H4' else 'UNKNOWN_FINER_GRID',
                   'density':'UNKNOWN_ROLE','fibonacci':'UNKNOWN_ROLE_NO_INDEPENDENT_A','gap':'UNKNOWN_ROLE'}}
    if not return_private_details:return aggregate,None
    roles=[asdict(p) for p in roles]
    # Normalize tuples to JSON so byte/digest binding survives private save.
    roles=json.loads(json.dumps(roles,allow_nan=False,ensure_ascii=False))
    return aggregate,{'schema':'GDT_PRIVATE_CURRENT_ROLE_PROOF_HANDOFF_V1',
        'lane':aggregate['lane'],'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
        'source_frame_sha256':cache.scope.frame_digest,'proofs':roles,'proof_count':len(roles),
        'proofs_sha256':digest(roles),'private_reference_prices_present':bool(roles)}
