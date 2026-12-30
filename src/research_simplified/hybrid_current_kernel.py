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
from .hybrid_candidate_detail import build as candidate_detail
from .hybrid_local_evidence import CurrentG12Evidence
from .hybrid_current_reference import CurrentReference,pa_protection
from .hybrid_stage_evidence import build as stage_evidence, prior_reaction_quality, prior_reaction_claims, attach_ownership, attach_synthetic_distinct_r_structure_diagnostic
from .hybrid_conditional_plan import build as conditional_plan, known_local_obstacle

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


def _calculate_bound(frame, instrument, symbol, source, captured_at, frame_sha, *, synthetic, period="D1", return_private_details=False,prefix_cache=None,tick_size=None,tick_basis=None):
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
        from src.collectors.hybrid_personal_crypto import CLOCK
        t=t.tz_convert('UTC' if source==CLOCK else 'Australia/Sydney').tz_localize(None)
        phase=0 if source==CLOCK else 3
        if any(x.hour%4!=phase or x.minute or x.second for x in t):
            raise ValueError('CURRENT_H4_NATIVE_WALL_PHASE')
    delta=pd.Timedelta(days=1) if period=='D1' else pd.Timedelta(hours=4)
    if len(frame)!=250 or any(b-a!=delta for a,b in zip(t,t[1:])):
        raise ValueError('CURRENT_PREFIX_250_CONTIGUOUS_REQUIRED')
    q=frame.copy(deep=True);q.attrs['timeframe']=period
    valid, counts, direction = _root(q,len(q)-1)
    count=Counter();scores={'PA':[], 'G1':[], 'G2':[]};details=[];local_evidence=None;local_evidence_failed=False
    roots=Counter(identity(z,period,r) for z,r in valid)
    ind=compute_indicators(q);atr=float(ind.atr20.iloc[-1]);b=q.iloc[-1]
    sid=digest([instrument,source,period,captured_at,frame_sha])
    reference_owner=None
    def reference_for(**kwargs):
        nonlocal reference_owner
        if local_evidence is None:return None
        try:
            if reference_owner is None:
                reference_owner=CurrentReference(q,instrument=instrument,source=source,period=period,captured_at=captured_at,frame_sha=frame_sha,evidence=local_evidence,tick_size=tick_size,tick_basis=tick_basis)
            return reference_owner.calculate(**kwargs)
        except (ValueError,TypeError,KeyError,ArithmeticError):
            return None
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
        # Same current A+B event: new conditional Attention only if exact
        # independent geometry/role/root evidence proves it. No formal target.
        evidence=None
        try:
            if local_evidence is None and not local_evidence_failed:local_evidence=CurrentG12Evidence(q,period)
            if local_evidence is not None:evidence=local_evidence.one(ident,d)
        except (ValueError,TypeError,KeyError,ArithmeticError):
            local_evidence_failed=True
        if evidence is not None and evidence['attention_same_event'] is True:
            row['attention_interval']=evidence['local_attention_interval'];row['attention_same_event']=True
        count[strategy+'|LOCAL_ATTENTION_'+('KNOWN_CONDITIONAL' if row['attention_same_event'] is True else 'UNKNOWN')]+=1
        if evidence is not None:count[strategy+'|'+evidence['potential_obstacle_status']]+=1
        result=_assess_math(row,threshold=70);scores[strategy].append(result)
        if return_private_details:
            struct=digest([instrument,source,period,ident])
            reference=reference_for(candidate_id=result['candidate_id'],structure_identity=ident,strategy=strategy,direction=d)
            item=candidate_detail(score=result,strategy=strategy,physical_id=digest([struct,strategy,d]),
                structure_id=struct,origin_period=period,market_label=labels[-1],captured_at=captured_at,synthetic=synthetic,
                phase='APPROACH_OBSERVED',original_role=role,current_role=True,b_nominal=labels[-1],
                current_close=float(b.close),layout_bounds=[float(z.zone_lower),float(z.zone_upper)],
                structure_edge=float(z.zone_lower if d=='long' else z.zone_upper),conditional_reference=reference,
                stage_score_evidence=stage_evidence(candidate_id=result['candidate_id'],strategy=strategy,row=row,position_original_role=True,proximity=pr,local_evidence=evidence,conditional_reference=reference,historical_reaction_quality=prior_reaction_quality(local_evidence,ident,evidence)))
            attach_ownership(item,source=source,frame_sha=frame_sha,zone_key=ident,anchors=ident[4],
                origin_role_material={'role':role,'source_root':labels[-1],'zone_role_status':z.role_status,'zone_confirmation':_stamp(z.confirmed_at),'anchor_confirmations':[_stamp(v)for v in z.anchor_confirmation_dates]},
                frame=q,signal_indices=(len(q)-1,),proximity=pr,proximity_atr=atr,reaction_claims=prior_reaction_claims(local_evidence,ident,evidence))
            attach_synthetic_distinct_r_structure_diagnostic(item,evidence=local_evidence,identity=ident,source=source,frame_sha=frame_sha,signal_indices=(len(q)-1,))
            item['conditional_local_evidence']=evidence;item['conditional_plan']=conditional_plan(item);details.append(item)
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
                # Latest completed PA B has a distinct formation proof from G12.
                # Verify the original A in its own prior prefix before using
                # current same-role conditional local evidence.
                evidence=None
                try:
                    if local_evidence is None and not local_evidence_failed:local_evidence=CurrentG12Evidence(q,period)
                    if local_evidence is not None:evidence=local_evidence.one_pa(ident,d,pat,j,i)
                except (ValueError,TypeError,KeyError,ArithmeticError):
                    local_evidence_failed=True
                if evidence is not None and evidence['attention_same_event'] is True:
                    row['attention_interval']=evidence['local_attention_interval'];row['attention_same_event']=True
                count['PA|LOCAL_ATTENTION_'+('KNOWN_CONDITIONAL' if row['attention_same_event'] is True else 'UNKNOWN')]+=1
                if evidence is not None:count['PA|'+evidence['potential_obstacle_status']]+=1
                result=_assess_math(row,threshold=70);scores['PA'].append(result)
                if return_private_details:
                    struct=digest([instrument,source,period,ident]);sig=facts['signal']
                    reference=reference_for(candidate_id=cid,structure_identity=ident,strategy='PA',direction=d,pattern=pat,prior_idx=j,signal_idx=i)
                    item=candidate_detail(score=result,strategy='PA',physical_id=digest([struct,'PA',d,pat,labels[-1]]),
                        structure_id=struct,origin_period=period,market_label=labels[-1],captured_at=captured_at,synthetic=synthetic,
                        phase='STANDARD_SHAPE_OBSERVED',original_role=ident[3],current_role=True,a_nominal=labels[j],b_nominal=labels[-1],
                        pattern=pat,current_close=float(b.close),layout_bounds=[float(z.zone_lower),float(z.zone_upper)],
                        structure_edge=float(min(z.zone_lower,sig['low']) if d=='long' else max(z.zone_upper,sig['high'])),conditional_reference=reference,
                        stage_score_evidence=stage_evidence(candidate_id=cid,strategy='PA',row=row,position_original_role=True,local_evidence=evidence,conditional_reference=reference))
                    attach_ownership(item,source=source,frame_sha=frame_sha,zone_key=ident,anchors=ident[4],
                        origin_role_material={'role':ident[3],'prior_root':labels[j],'current_root':labels[-1],'zone_role_status':z.role_status,'zone_confirmation':_stamp(z.confirmed_at),'anchor_confirmations':[_stamp(v)for v in z.anchor_confirmation_dates]},
                        frame=q,signal_indices=tuple(range(start,i+1)),phase_material={'checks':facts['quality_checks'],'atr_prior':a,'projected_bounds':facts['projected_bounds']})
                    item['conditional_local_evidence']=evidence;item['conditional_plan']=conditional_plan(item);details.append(item)
    # Explicitly approved native H4 nonhorizontal opportunity A+B only.
    # No role proof at D1/W1/MN without finer same-source independent evidence.
    if period=='H4':
        try:
            from .hybrid_nonhorizontal_candidates import current_pa as nonh_pa
            from .hybrid_g3456_kernel import PrefixCache,Scope
            cache=prefix_cache
            expected=Scope(instrument,source,period,captured_at,frame_sha)
            if cache is None:cache=PrefixCache(q,expected)
            if type(cache)is not PrefixCache or cache.scope!=expected:raise ValueError('NONH_PA_CACHE_SCOPE')
            extra,diag=nonh_pa(cache,synthetic=synthetic)
            count.update(diag)
            for e in extra:
                cid=digest([sid,e['physical_id']])
                if cid in seen:raise ValueError('NONH_PA_CANDIDATE_DUPLICATE')
                seen.add(cid)
                row={'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CONDITIONAL_DEVELOPMENT',
                     'source_receipt':'SYNTHETIC_FIXTURE' if synthetic else frame_sha,
                     'legal_source':True,'basic_data_usable':True,'pool':'global','instrument_id':instrument,'symbol':symbol,
                     'candidate_id':cid,'snapshot_id':sid,'timeframe':period,'method':'PA','direction':e['direction'],'lifecycle':'UNKNOWN',
                     'local_geometry':True,'independent_anchor':True,'current_role':True,
                     'technical_stage':e['technical_stage'],'quality_checks':e['quality_checks'],
                     'period_directions':dict.fromkeys(('MN','W1','D1')),
                     'reference_RR':None,'reference_target_valid':None,'reference_protection_valid':None,'reference_basis':'UNKNOWN',
                     'attention_interval':None,'attention_same_event':None,'age_complete_bars':None,
                     'position_label':e['method'],'signal_label':'PA / '+e['pattern']}
                result=_assess_math(row,threshold=70);scores['PA'].append(result)
                if return_private_details:
                    start=i if e['pattern']=='PINBAR'else i-1
                    reference=pa_protection(instrument=instrument,period=period,direction=e['direction'],
                        structure_edge=e['protective_structure_edge'],current_close=float(b.close),
                        atr_prior=float(ind.atr20_prev.iloc[start]),tick_size=tick_size,tick_basis=tick_basis)
                    # Existing exact horizontal role root is a known-only subset,
                    # not an audited global target; no extra source scan.
                    known_rows=[dict(identity=str(z.zone_id),geometry=True,anchor=True,role_verified=True,
                        role=r,method='horizontal',stars=z.zone_stars,lower=float(z.zone_lower),upper=float(z.zone_upper))
                        for z,r in valid]
                    reference.update(layout_bounds=e['current_bounds'],reference_current_close=float(b.close),
                        protective_structure_edge=e['protective_structure_edge'],
                        nearest_known_local_obstacle=known_local_obstacle(rows=known_rows,direction=e['direction'],
                            entry=float(b.close),atr=float(ind.atr20_prev.iloc[-1])))
                    item=candidate_detail(score=result,strategy='PA',physical_id=e['physical_id'],
                        structure_id=e['structure_id'],origin_period=period,market_label=labels[-1],captured_at=captured_at,
                        synthetic=synthetic,phase='STANDARD_SHAPE_OBSERVED',original_role=e['role'],current_role=True,
                        a_nominal=e['prior_nominal'],b_nominal=e['signal_nominal'],pattern=e['pattern'],
                        current_close=float(b.close),layout_bounds=e['current_bounds'],structure_edge=e['protective_structure_edge'],
                        position_type=e['method'],formation_clock_basis='NOMINAL_H4_SOURCE_LABEL_AND_ROLE_PROOF',
                        conditional_reference=reference,
                        stage_score_evidence=stage_evidence(candidate_id=cid,strategy='PA',row=row,position_original_role=True,conditional_reference=reference))
                    attach_ownership(item,source=source,frame_sha=frame_sha,zone_key=e['owner_origin_key'],anchors=e['owner_anchor_labels'],
                        origin_role_material={'role':e['role'],'prior_proof':e['prior_role_proof_id'],'current_proof':e['current_role_proof_id'],'original_reaction_ids':list(e['owner_original_reaction_ids'])},
                        frame=q,signal_indices=tuple(range(start,i+1)),phase_material={'checks':e['quality_checks'],'atr_prior':float(ind.atr20_prev.iloc[start]),'projected_bounds':e['owner_projected_bounds']})
                    item['prior_role_proof_id']=e['prior_role_proof_id'];item['current_role_proof_id']=e['current_role_proof_id']
                    item['projection_model']=e['projection_model'];item['conditional_local_evidence']=None
                    item['conditional_role_attention']=e['conditional_role_attention']
                    item['conditional_plan']=conditional_plan(item);details.append(item)
        except (ValueError,TypeError,KeyError,ArithmeticError) as exc:
            # The horizontal result remains valid. Nonhorizontal branch
            # stops explicitly, never claims zero proved opportunities.
            count['NONHORIZONTAL_PA_BRANCH_FAILED_'+type(exc).__name__.upper()]+=1
    if _frame_digest(frame)!=(labels,actual):
        raise ValueError('CURRENT_FRAME_CHANGED')
    aggregate={'schema':'GDT_HYBRID_CURRENT_KERNEL_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'M5':'LOCKED','instrument_id':instrument,'period':period,'actual_report_generated_at':datetime.now(timezone.utc).isoformat(),
            'actual_capture_at':None if synthetic else captured_at,'historical_publication_at':None,
            'position_geometry_role_counts':counts,'modeled_direction':direction,'approach_counts':dict(count),
            'strategy_results':{**{s:summary(vals) for s,vals in scores.items()},**dict.fromkeys(('G3','G4','G5','G6'),'NOT_RUN'),**(dict.fromkeys(('G1','G2'),'NOT_RUN_REQUIRES_D1_ORIGIN') if period=='H4' else {})},
            'source_scope':'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA' if period=='H4' else period+'_HORIZONTAL_ONLY','whole_market_scan':False,'actual_0830':'NOT_RUN',
            'publication':'BLOCKED_PRIVATE_ONLY','formal':None,'raw_prices_returned':False}

    return (aggregate,details) if return_private_details else aggregate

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
