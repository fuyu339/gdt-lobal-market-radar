"""Portable current-prefix calculation kernel: horizontal PA and D1 G1/G2 tested path.

Reuses independent seven-method geometry/role root and frozen G12/score math.
No collection, private price reader, formal/research authorization or reports.
A future private caller must be registered as a real source owner; this module
does not accept arbitrary caller callbacks as proof of data rights.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
import pandas as pd
from .hybrid_math import (_root, _stamp, PRICE, identity, digest, summary, proximity,
                          pattern_facts, _assess_math, validate_definition)
from src.patterns import pinbar, engulfing
from src.indicators import compute_indicators

# Stage-5 exact one-use readers are intentionally NOT registered here.
# Actual owner registration is a distinct deployment task and must bind
# source response, rights, completion, dates and authenticated local custody.
REGISTERED_CURRENT_OWNERS = ()


def _frame_digest(frame):
    if not isinstance(frame, pd.DataFrame) or frame.empty or len(frame) > 10000:
        raise ValueError('CURRENT_FRAME')
    if frame.columns.has_duplicates or set(frame) != set((*PRICE, 'is_closed')):
        raise ValueError('CURRENT_FRAME_SCHEMA')
    labels = tuple(_stamp(t) for t in frame.index)
    if list(labels) != sorted(set(labels)):
        raise ValueError('CURRENT_FRAME_ORDER')
    rows = []
    for row in frame.itertuples():
        vals = tuple(float(getattr(row,k)) for k in PRICE)
        if not all(isfinite(v) and v>0 for v in vals) or not vals[2] <= min(vals[0],vals[3]) <= max(vals[0],vals[3]) <= vals[1] or row.is_closed != True:
            raise ValueError('CURRENT_FRAME_OHLC')
        rows.append(tuple(v.hex() for v in vals))
    return labels, sha256(json.dumps([labels,rows],separators=(',',':')).encode()).hexdigest()


def _calculate_bound(frame, instrument, symbol, source, captured_at, frame_sha, *, synthetic, period="D1"):
    """Pure arithmetic only; no authority conferred by this internal function."""
    validate_definition()
    labels, actual = _frame_digest(frame)
    if actual != frame_sha or _stamp(captured_at) < labels[-1]:
        raise ValueError('CURRENT_CAPTURE_BINDING')
    # Exactly existing max250 local prefix arithmetic. No evidence bridging
    # gaps; caller must present a contiguous owner-verified D1 period suffix.
    if period not in ('D1','H4'):raise ValueError('CURRENT_KERNEL_PERIOD')
    t=pd.DatetimeIndex(frame.index)
    # H4 original provider start labels stay intact. For actual scopes only,
    # compare Sydney wall cadence validated on prior observed provider data.
    if period=='H4' and not synthetic:
        t=t.tz_convert('Australia/Sydney').tz_localize(None)
        if any(x.hour%4!=3 or x.minute or x.second for x in t):
            raise ValueError('CURRENT_H4_NATIVE_WALL_PHASE')
    delta=pd.Timedelta(days=1) if period=='D1' else pd.Timedelta(hours=4)
    if len(frame)!=250 or any(b-a!=delta for a,b in zip(t,t[1:])):
        raise ValueError('CURRENT_PREFIX_250_CONTIGUOUS_REQUIRED')
    q=frame.copy(deep=True);q.attrs['timeframe']=period
    valid, counts, direction = _root(q,len(q)-1)
    count=Counter();scores={'PA':[], 'G1':[], 'G2':[]}
    roots=Counter(identity(z,period,r) for z,r in valid)
    ind=compute_indicators(q);atr=float(ind.atr20.iloc[-1]);b=q.iloc[-1]
    sid=digest([instrument,source,period,captured_at,frame_sha])
    for z,role in valid if period=='D1' else []:
        ident=identity(z,period,role)
        if roots[ident] != 1:
            count['AMBIGUOUS_STRUCTURE']+=1;continue
        strategy='G1' if role=='support' else 'G2'
        d='long' if role=='support' else 'short'
        pr=proximity(lower=float(z.zone_lower),upper=float(z.zone_upper),role=role,
                     price=float(b.close),low=float(b.low),high=float(b.high),atr=atr)
        count[strategy+'|'+pr['status']]+=1
        if not pr['approach']:continue
        # Preserve frozen arithmetic and original G12 evidence unknowns,
        # owner-specific identity and capture are not hardcoded to EURJPY.
        row={'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CONDITIONAL_DEVELOPMENT',
             'source_receipt':'SYNTHETIC_FIXTURE' if synthetic else frame_sha,
             'legal_source':True,'basic_data_usable':True,'pool':'global',
             'instrument_id':instrument,'symbol':symbol,'candidate_id':digest([sid,strategy,ident,d]),'snapshot_id':sid,
             'timeframe':period,'method':'G','direction':d,'lifecycle':'UNKNOWN',
             'local_geometry':True,'independent_anchor':True,'current_role':True,
             'technical_stage':'APPROACH_OBSERVED',
             'quality_checks':dict.fromkeys(('zone','trigger','confirm','confirmation_body','confirmation_distance')),
             'period_directions':{'MN':None,'W1':None,'D1':direction if period=='D1' else None},
             'reference_RR':None,'reference_target_valid':None,'reference_protection_valid':None,
             'reference_basis':'UNKNOWN','attention_interval':None,'attention_same_event':None,
             'age_complete_bars':None,'position_label':'horizontal','signal_label':strategy+' / CURRENT_APPROACH_ONLY'}
        scores[strategy].append(_assess_math(row,threshold=70))
    # Original current PA algorithm: observed complete standard shape at
    # latest prefix, independent same-role A before shape and at current label,
    # no adverse close, no plan/target/RR/age supplied from future data.
    i=len(q)-1;prior_roots={};cm=defaultdict(list);seen=set()
    for z,r in valid:cm[identity(z,period,r)].append(z)
    for d in ('long','short'):
        shapes=[]
        if pinbar(b,d):shapes.append(('PINBAR',i))
        if engulfing(q.iloc[i-1],b,d):shapes.append(('ENGULFING',i-1))
        for pat,start in shapes:
            count['PA|'+pat+'|'+d+'|STANDARD_SHAPE']+=1
            j=start-1
            if j<19:continue
            if j not in prior_roots:prior_roots[j]=_root(q,j)[0]
            pm=defaultdict(list)
            for z,r in prior_roots[j]:pm[identity(z,period,r)].append(z)
            for ident,lst in pm.items():
                if len(lst)!=1 or ident[3]!=('support' if d=='long' else 'resistance'):continue
                z=lst[0];a=float(ind.atr20_prev.iloc[start])
                facts=pattern_facts(q,start,i,d,pat,a,[{'bounds':[float(z.zone_lower),float(z.zone_upper)]} for _ in range(start,i+1)])
                if facts is None:continue
                count['PA|MODELED_A_B_NEAR']+=1
                if len(cm.get(ident,()))!=1:
                    count['PA|CURRENT_ROLE_IDENTITY_UNKNOWN']+=1;continue
                if any(float(q.iloc[k].close)<float(z.zone_lower) if d=='long' else float(q.iloc[k].close)>float(z.zone_upper) for k in range(start,i+1)):
                    count['PA|ADVERSE_CLOSE']+=1;continue
                cid=digest([sid,'PA',ident,d,pat,labels[-1]])
                if cid in seen:raise ValueError('CURRENT_PA_DUPLICATE')
                seen.add(cid)
                row={'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CONDITIONAL_DEVELOPMENT',
                     'source_receipt':'SYNTHETIC_FIXTURE' if synthetic else frame_sha,
                     'legal_source':True,'basic_data_usable':True,'pool':'global','instrument_id':instrument,'symbol':symbol,
                     'candidate_id':cid,'snapshot_id':sid,'timeframe':period,'method':'PA','direction':d,'lifecycle':'UNKNOWN',
                     'local_geometry':True,'independent_anchor':True,'current_role':True,
                     'technical_stage':facts['technical_stage'],'quality_checks':facts['quality_checks'],
                     'period_directions':{'MN':None,'W1':None,'D1':direction if period=='D1' else None},
                     'reference_RR':None,'reference_target_valid':None,'reference_protection_valid':None,'reference_basis':'UNKNOWN',
                     'attention_interval':None,'attention_same_event':None,'age_complete_bars':None,'position_label':'horizontal','signal_label':'PA / '+pat}
                scores['PA'].append(_assess_math(row,threshold=70))
    if _frame_digest(frame)!=(labels,actual):
        raise ValueError('CURRENT_FRAME_CHANGED')
    return {'schema':'GDT_HYBRID_CURRENT_KERNEL_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'M5':'LOCKED','instrument_id':instrument,'period':period,'actual_report_generated_at':datetime.now(timezone.utc).isoformat(),
            'actual_capture_at':None if synthetic else captured_at,'historical_publication_at':None,
            'position_geometry_role_counts':counts,'modeled_direction':direction,'approach_counts':dict(count),
            'strategy_results':{**{s:summary(vals) for s,vals in scores.items()},**dict.fromkeys(('G3','G4','G5','G6'),'NOT_RUN'),**(dict.fromkeys(('G1','G2'),'NOT_RUN_REQUIRES_D1_ORIGIN') if period=='H4' else {})},
            'source_scope':period+'_HORIZONTAL_ONLY','whole_market_scan':False,'actual_0830':'NOT_RUN',
            'publication':'BLOCKED_PRIVATE_ONLY','formal':None,'raw_prices_returned':False}


def run_registered_current(owner_id, capture_metadata):
    # Do not call a caller-provided reader or an expired study reader. Even
    # structurally valid metadata remains blocked until real owner registered.
    if owner_id not in REGISTERED_CURRENT_OWNERS:
        raise PermissionError('CURRENT_OWNER_NOT_REGISTERED')
    # Deliberate denial even if a future registry entry is added without
    # implementing and validating a real owner adapter.
    raise PermissionError('CURRENT_OWNER_READER_NOT_IMPLEMENTED')


def run_synthetic(frame, *, fixture_id, captured_at, period="D1"):
    if type(fixture_id)is not str or not fixture_id.startswith('SYNTHETIC_'):
        raise ValueError('SYNTHETIC_ID_REQUIRED')
    labels,frame_sha=_frame_digest(frame)
    # No synthetic input can claim an actual market or a real capture.
    return _calculate_bound(frame,fixture_id,fixture_id,'SYNTHETIC_FIXTURE',captured_at,frame_sha,synthetic=True,period=period)
