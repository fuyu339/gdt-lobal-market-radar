"""Pre-registered opportunity score, separated from formal trade qualification.

This calculator authenticates shape/arithmetic, not the upstream data source.
Actual observations must be supplied by an independently source-bound private
adapter. No price acquisition, order, official report, or M5 access here.
"""
from __future__ import annotations
from datetime import datetime,timezone
from hashlib import sha256
from math import isfinite
from pathlib import Path
import json,re

FROZEN=Path(__file__).resolve().parents[2]/'docs/research-v1.2/simplified-candidate-score-v0.1-frozen.json'
FROZEN_SHA='d4a7a1dab278764573b520c20147a49b071f4b373f8c1f5576e80cdbca1ad98f'
TRANSPORT=FROZEN.with_name('simplified-candidate-transport-v0.1a-frozen.json')
TRANSPORT_SHA='af32cfb4fe464f4a6c6d8ec284f89ca496b03ccd261c8809a90c9c960c44c6c1'
DISPLAY_PLAN=FROZEN.with_name('simplified-candidate-display-v0.2-frozen.json')
DISPLAY_PLAN_SHA='9f1303583287bc44923e1bdfd2e1b41f6b53d0358575fc9ff85da78a18a305d9'
DISPLAY_THRESHOLDS=(70,80,85,90)
CURRENT_THRESHOLD=70
LEGACY_THRESHOLD=85
EVIDENCE_PLAN=FROZEN.with_name('simplified-candidate-evidence-metadata-v0.2a-frozen.json')
EVIDENCE_PLAN_SHA='3ad8ae5d5574bc0400cf2902daae00679c695967f57d5b1d090f31574aebbab1'
EVIDENCE_METADATA_FIELDS={'evidence_exact_weight','evidence_range_width','evidence_metadata_sha'}
def evidence_metadata(parts,lo,hi):
    if sha256(EVIDENCE_PLAN.read_bytes()).hexdigest()!=EVIDENCE_PLAN_SHA:raise ValueError('EVIDENCE_METADATA_PIN')
    if not isinstance(parts,dict) or set(parts)!=set(WEIGHTS):raise ValueError('EVIDENCE_METADATA_SCOPE')
    try:
        n=len(parts['signal']['evidence'])
        if n not in (4,6):raise ValueError('EVIDENCE_ATOM_SCOPE')
        weights={'position':(15,10,5),'signal':(20,6,2,2)if n==4 else(20,2,2,2,2,2),'confluence':(5,5,5),'space':(10,),'attention':(10,),'freshness':(5,)}
        exact=0
        for k,w in weights.items():
            ev=parts[k]['evidence']
            if not isinstance(ev,list)or len(ev)!=len(w)or any(x not in ('UNKNOWN','KNOWN','KNOWN_TRUE','KNOWN_FALSE','CONDITIONAL_INTERVAL')for x in ev):raise ValueError('EVIDENCE_ATOM_SCOPE')
            exact+=sum(v for v,x in zip(w,ev)if x in ('KNOWN','KNOWN_TRUE','KNOWN_FALSE'))
    except (KeyError,TypeError)as exc:raise ValueError('EVIDENCE_ATOM_SCOPE')from exc
    width=round(round(_num(hi,'EVIDENCE_WIDTH'),10)-round(_num(lo,'EVIDENCE_WIDTH'),10),10)
    if not 0<=width<=100 or not 0<=exact<=100:raise ValueError('EVIDENCE_WIDTH')
    return {'evidence_exact_weight':exact,'evidence_range_width':width,'evidence_metadata_sha':EVIDENCE_PLAN_SHA}
def display_policy(threshold):
    if type(threshold) is not int or threshold not in DISPLAY_THRESHOLDS:raise ValueError('DISPLAY_THRESHOLD_SCOPE')
    # Original historical 85 records must retain the exact v0.1 shape.
    if threshold==LEGACY_THRESHOLD:return {}
    if sha256(DISPLAY_PLAN.read_bytes()).hexdigest()!=DISPLAY_PLAN_SHA:raise ValueError('DISPLAY_POLICY_PIN')
    return {'display_policy':{'schema':'SIMPLIFIED-CANDIDATE-DISPLAY-0.2','freeze_sha':DISPLAY_PLAN_SHA,'threshold':threshold}}
def policy_threshold(record):
    if not isinstance(record,dict):raise ValueError('DISPLAY_POLICY_SCOPE')
    if 'display_policy' not in record:return LEGACY_THRESHOLD
    p=record['display_policy']
    if not isinstance(p,dict) or set(p)!={'schema','freeze_sha','threshold'}:raise ValueError('DISPLAY_POLICY_SCOPE')
    t=p['threshold']
    if t==LEGACY_THRESHOLD or display_policy(t)!={'display_policy':p}:raise ValueError('DISPLAY_POLICY_SCOPE')
    return t
WEIGHTS={'position':30,'signal':30,'confluence':15,'space':10,'attention':10,'freshness':5}
CHECKS={'PA':('K1','K2','K3','K4','K5'),'G':('zone','trigger','confirm','confirmation_body','confirmation_distance')}
STAGES={'CONFIRMED_LOCAL':20,'GEOMETRY_OBSERVED':14,'APPROACH_OBSERVED':6,'NO_LOCAL_SIGNAL':0}
TERMINAL={'INVALID','EXPIRED','MISSED','COMPLETED','NO_LOCAL_SIGNAL'}
LIFECYCLE=TERMINAL|{'ACTIVE','OBSERVE','UNKNOWN'}
PERIODS=('MN','W1','D1')
LANES={'SYNTHETIC_ONLY','PRIVATE_CONDITIONAL_DEVELOPMENT'}
EXPIRY=datetime.fromisoformat('2026-12-25T03:25:40.429528+00:00')
ALLOWED={'lane','source_receipt','legal_source','basic_data_usable','pool','instrument_id','symbol','candidate_id','snapshot_id','timeframe','method','direction','lifecycle','local_geometry','independent_anchor','current_role','technical_stage','quality_checks','period_directions','reference_RR','reference_target_valid','reference_protection_valid','reference_basis','attention_interval','attention_same_event','age_complete_bars','position_label','signal_label'}
def _num(v,name):
    if type(v) not in (int,float) or not isfinite(v):raise ValueError(name)
    return float(v)
def _tri(v):
    if v is not None and type(v) is not bool:raise ValueError('TRISTATE')
    return v
def _nonempty(v):return type(v)is str and bool(v.strip()) and len(v)<=160
def _fact(v,weight):return (0.,float(weight),'UNKNOWN')if v is None else(float(weight),float(weight),'KNOWN_TRUE')if v else(0.,0.,'KNOWN_FALSE')
def _bound(v,weight):
    if v is None:return (0.,float(weight),'UNKNOWN')
    x=_num(v,'POINTS')
    if not 0<=x<=weight:raise ValueError('POINTS')
    return (x,x,'KNOWN')
def _sum(xs):
    return {'lower':sum(v[0]for v in xs),'upper':sum(v[1]for v in xs),'evidence':[v[2]for v in xs]}
def _freeze():
    if sha256(FROZEN.read_bytes()).hexdigest()!=FROZEN_SHA:raise ValueError('CANDIDATE_FREEZE_PIN')
def _grade(v,threshold=LEGACY_THRESHOLD):
    if v<threshold:return '后台研究'
    return '极高质量·优先关注'if v>=95 else '高质量·重点关注'if v>=90 else '较高质量·值得关注'if v>=85 else '潜在机会·关注'if v>=80 else '一般机会·观察'
def assess(row, *, now=None, threshold=LEGACY_THRESHOLD):
    policy=display_policy(threshold)
    _freeze()
    if not isinstance(row,dict) or set(row)!=ALLOWED:raise ValueError('CANDIDATE_INPUT_SCHEMA')
    if row['lane'] not in LANES or row['method']not in CHECKS or row['pool']not in ('global','etf') or row['direction'] not in ('long','short') or row['timeframe']not in ('MN','W1','D1','H4','H1') or row['lifecycle'] not in LIFECYCLE:raise ValueError('CANDIDATE_SCOPE')
    if not all(_nonempty(row[k])for k in ('instrument_id','symbol','candidate_id','snapshot_id','position_label','signal_label')):raise ValueError('IDENTITY')
    if row['lane']=='SYNTHETIC_ONLY':
        if not row['instrument_id'].startswith('SYNTHETIC_') or not row['symbol'].startswith('SYNTHETIC_') or row['source_receipt']!='SYNTHETIC_FIXTURE':raise ValueError('SYNTHETIC_SCOPE')
    else:
        # A fixed current grant is an upper boundary, not general source
        # authentication. Never accept a caller's later expiration.
        stamp=now or datetime.now(timezone.utc)
        if stamp.tzinfo is None or stamp>=EXPIRY:raise ValueError('PRIVATE_GRANT_EXPIRED')
        if not isinstance(row['source_receipt'],str)or not re.fullmatch(r'[0-9a-f]{64}',row['source_receipt']):raise ValueError('SOURCE_RECEIPT_MISSING')
    legal,usable=_tri(row['legal_source']),_tri(row['basic_data_usable'])
    for k in ('local_geometry','independent_anchor','current_role','reference_target_valid','reference_protection_valid','attention_same_event'):_tri(row[k])
    checks=row['quality_checks'];directions=row['period_directions']
    if not isinstance(checks,dict) or not isinstance(directions,dict)or set(directions)!=set(PERIODS):raise ValueError('FEATURE_SCOPE')
    aggregate_K13=row['method']=='PA' and set(checks)=={'K13_count','K4','K5'}
    if aggregate_K13:
        if sha256(TRANSPORT.read_bytes()).hexdigest()!=TRANSPORT_SHA or type(checks['K13_count']) is not int or not 0<=checks['K13_count']<=3:raise ValueError('K13_EXACT_COUNT')
        qpoints=[_bound(2*checks['K13_count'],6),_fact(_tri(checks['K4']),2),_fact(_tri(checks['K5']),2)]
    elif set(checks)==set(CHECKS[row['method']]):qpoints=[_fact(_tri(checks[x]),2)for x in CHECKS[row['method']]]
    else:raise ValueError('FEATURE_SCOPE')
    if any(v not in ('long','short','range',None)for v in directions.values()):raise ValueError('DIRECTION_EVIDENCE')
    stage=row['technical_stage'];age=row['age_complete_bars'];rr=row['reference_RR']
    if stage is not None and stage not in STAGES:raise ValueError('STAGE')
    if age is not None and (type(age)is not int or age<0):raise ValueError('AGE')
    if rr is not None:rr=_num(rr,'REFERENCE_RR')
    if row['reference_basis'] not in ('CONDITIONAL_ESTIMATE','VERIFIED_REFERENCE','UNKNOWN'):raise ValueError('RR_BASIS')
    rr_usable=rr is not None and row['reference_target_valid'] is True and row['reference_protection_valid'] is True and row['reference_basis']!='UNKNOWN'
    position=_sum([_fact(row['local_geometry'],15),_fact(row['independent_anchor'],10),_fact(row['current_role'],5)])
    signal=_sum([_bound(STAGES.get(stage),20),*qpoints])
    confluence=_sum([_bound(None if directions[x]is None else 5 if directions[x]==row['direction'] else 2.5 if directions[x]=='range' else 0,5)for x in PERIODS])
    space=_sum([_bound(10*max(0,min(1,rr/2))if rr_usable else None,10)])
    att=row['attention_interval']
    if att is not None:
        if not isinstance(att,(list,tuple))or len(att)!=2:raise ValueError('ATTENTION_INTERVAL')
        lo,hi=map(lambda x:_num(x,'ATTENTION_INTERVAL'),att)
        if not 0<=lo<=hi<=100:raise ValueError('ATTENTION_INTERVAL')
    attention=_sum([(lo/10,hi/10,'CONDITIONAL_INTERVAL'if lo!=hi else'KNOWN')if att is not None and row['attention_same_event']is True else(0.,10.,'UNKNOWN')])
    freshness=_sum([_bound(None if age is None else 5 if age<=1 else 4 if age<=3 else 2 if age<=5 else 0,5)])
    parts=dict(position=position,signal=signal,confluence=confluence,space=space,attention=attention,freshness=freshness)
    low=sum(z['lower']for z in parts.values());high=sum(z['upper']for z in parts.values())
    assert 0<=low<=high<=100+1e-9
    reasons=[]
    if legal is not True or usable is not True:reasons.append('DATA_OR_PERMISSION_UNESTABLISHED')
    if row['lifecycle']in TERMINAL or (age is not None and age>=6):reasons.append('KNOWN_TERMINAL_OR_OUTSIDE_NATIVE_WINDOW')
    if row['current_role']is False or row['local_geometry']is False:reasons.append('KNOWN_CURRENT_LOCATION_INVALID')
    if stage=='NO_LOCAL_SIGNAL':reasons.append('KNOWN_NO_LOCAL_SIGNAL')
    # No actual order/execution gate, quote, net RR, parent, formal score or M5 involved.
    if rr_usable:
        rr_status='REFERENCE_BELOW_1'if rr<1 else 'REFERENCE_BELOW_1_5'if rr<1.5 else'REFERENCE_AT_LEAST_1_5'
    else:rr_status='UNKNOWN_REFERENCE_NOT_ESTABLISHED'
    if row['lifecycle']=='UNKNOWN':risk=['UNKNOWN_LIFECYCLE']
    else:risk=[]
    if not rr_usable or rr<1.5:risk.append(rr_status)
    if rr_usable and row['reference_basis']=='CONDITIONAL_ESTIMATE':risk.append('CONDITIONAL_RR_NOT_ACTUAL_EXECUTION')
    if row['lane']=='SYNTHETIC_ONLY':risk.append('SYNTHETIC_ONLY_NOT_REAL_MARKET')
    else:risk.append('PRIVATE_HISTORICAL_NOMINAL_CLOCK_NOT_ACTUAL_0830')
    return {'schema':'SIMPLIFIED-CANDIDATE-0.1','frozen_sha':FROZEN_SHA,**{k:row[k]for k in ('lane','pool','instrument_id','symbol','candidate_id','snapshot_id','timeframe','method','direction','position_label','signal_label')},'score_lower':round(low,10),'score_upper':round(high,10),'display_eligible':not reasons and low>=threshold,'label':_grade(low,threshold),'components':parts,'blocked_reasons':reasons,'reference_RR':rr if rr_usable else None,'reference_RR_status':rr_status,'risk':risk,'formal_trade_eligible':None,'M5':'LOCKED','actual_order':False,**policy,**(evidence_metadata(parts,low,high)if policy else {})}
def rank(rows,*,now=None,threshold=LEGACY_THRESHOLD):
    policy=display_policy(threshold)
    if not isinstance(rows,list):raise ValueError('ROWS')
    if not rows:return {'lane':'EMPTY_INPUT','status':'NO_ARCHIVED_INPUT_NOT_NO_MARKET_OPPORTUNITY','boards':{'global':[],'etf':[]},'diagnostic':[],'formal_A':None,'formal_B':None,**policy}
    lanes={r['lane']for r in rows};snapshots={r['snapshot_id']for r in rows}
    if len(lanes)!=1 or len(snapshots)!=1:raise ValueError('MIXED_SOURCE_LANES_OR_SNAPSHOTS')
    ids={(r['instrument_id'],r['candidate_id'])for r in rows}
    if len(ids)!=len(rows):raise ValueError('DUPLICATE_CANDIDATE')
    buckets={};scores=[assess(r,now=now,threshold=threshold)for r in rows]
    for r in scores:buckets.setdefault((r['pool'],r['instrument_id']),[]).append(r)
    boards={'global':[],'etf':[]}
    for (pool,ident),group in buckets.items():
        eligible=[r for r in group if r['display_eligible']]
        if not eligible:continue
        best=sorted(eligible,key=lambda r:(-r['score_lower'],r['candidate_id']))[0].copy()
        # Opposing independently observed (not known-invalid) directions are
        # always signaled, even if one is a below-threshold background candidate.
        active=[r for r in group if not r['blocked_reasons']]
        best['direction_conflict']=len({r['direction']for r in active})>1
        best['display_direction']='CONFLICT'if best['direction_conflict']else best['direction']
        best['related_methods']=sorted({r['method']for r in active})
        boards[pool].append(best)
    for pool in boards:
        boards[pool]=sorted(boards[pool],key=lambda r:(-r['score_lower'],r['instrument_id'],r['candidate_id']))[:10]
    return {'lane':next(iter(lanes)),'status':'PRIVATE_CANDIDATE_ONLY','boards':boards,'diagnostic':scores,'formal_A':None,'formal_B':None,**policy}
