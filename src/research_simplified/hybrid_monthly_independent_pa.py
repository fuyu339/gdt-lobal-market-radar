"""Independent synthetic MN PA on exact completed D1 calendar months; horizontal roles only.
No provider admission, historical knowledge, formal eligibility, or actual fills.
"""
from collections import Counter
from datetime import date, timedelta
from math import isfinite
import pandas as pd
from src.indicators import compute_indicators
from src.patterns import pinbar, engulfing
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import WINDOWS, FORMAL_MINIMUM, _groups, _suffix, _aggregate
from .hybrid_math import (_stamp, digest, pattern_facts, _assess_math, PERIODS)
from .hybrid_current_reference import pa_protection
from .hybrid_candidate_detail import build as detail
from .hybrid_stage_evidence import build as stage_facts, attach_ownership
from .hybrid_conditional_plan import build as plan, known_local_obstacle

FORMAL_PRIOR_MONTHS = WINDOWS['MN']  # 60, not the limited basic minimum.
BASIC_GROUPS = FORMAL_MINIMUM['MN']  # 24, limited engineering scope only.


from .hybrid_weekly_independent_pa import _roles
from .hybrid_known_seven_path_reference import calculate as calculate_paths


KNOWN_SUBSET_SCOPE = 'MN_EXACT_COMPLETED_MONTH_KNOWN_HORIZONTAL_ROLE_SUBSET_ONLY'


def _inventory(known, *, instrument, sid, fullsha, label):
    proved=[{'identity':r['identity'],'method':'horizontal','role':r['role'],
             'bounds':[r['lower'],r['upper']],'proof_id':r['proof_id'],
             'role_scope':'CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL','formal':None}
            for r in known if r['stars']>=3]
    raw=[{'identity':r['identity'],'method':'horizontal','bounds':r['bounds'],
          'geometry':True,'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':r['role']}for r in proved]
    return {'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED',
            'publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
            'actual_global_first_obstacle_verified':False,
            'inventory_scope':KNOWN_SUBSET_SCOPE,'raw_geometry_universe_complete':False,
            'snapshot_id':sid,'instrument_id':instrument,'period':'MN',
            'current_market_label':label,'source_frame_sha256':fullsha,
            'raw_geometry_in_memory':raw,'known_geometry':proved}


def _path_reference(item, inventory):
    value=calculate_paths(item,inventory)
    value.pop('reference_sha256')
    value.update(geometry_scope=KNOWN_SUBSET_SCOPE,raw_geometry_universe_complete=False,
                 known_role_subset_count=len(inventory['known_geometry']),
                 known_role_subset_sha256=digest(inventory['known_geometry']),
                 monthly_current_role_receipt_sha256=item['monthly_independent_receipt']['receipt_sha256'],
                 future_role_must_be_rechecked=True)
    value['reference_sha256']=digest(value)
    return value

def verify_path_reference(item, summary, frame_sha):
    """Recompute every entry path from its bound current independent subset."""
    receipt=item['monthly_independent_receipt']
    proof=receipt['known_path_inventory']
    if (proof.get('inventory_scope')!=KNOWN_SUBSET_SCOPE
            or any(r.get('method')!='horizontal' for r in proof['known_geometry'])
            or proof.get('raw_geometry_universe_complete') is not False
            or proof.get('source_frame_sha256')!=frame_sha
            or len(proof['known_geometry'])!=receipt['known_path_role_subset_count']
            or len(proof['known_geometry'])!=summary['known_current_path_roles']
            or digest(proof['known_geometry'])!=receipt['known_path_role_subset_sha256']):
        raise ValueError('MN_PA_PATH_ROLE_BINDING')
    expected=_path_reference(item,proof)
    if expected!=item.get('monthly_known_role_path_reference'):
        raise ValueError('MN_PA_PATH_REFERENCE_BINDING')
    return True

def evaluate(daily, *, asset, instrument, source, execution_capture_at, analysis_at,
             synthetic, tick_size=None, tick_basis=None):
    """Scoped independent MN PA, using the exact higher-context calendar."""
    if synthetic is not True or not instrument.startswith('SYNTHETIC_') or source != 'SYNTHETIC_FIXTURE':
        return {'status': 'NOT_RUN_REAL_MN_EXECUTION_ADMISSION_UNPROVED', 'M5': 'LOCKED'}, []
    f = daily['frame']
    cap = pd.Timestamp(_stamp(daily['captured_at']))
    if (daily.get('asset') != asset or daily.get('period') != 'D1'
            or cap != pd.Timestamp(_stamp(execution_capture_at))
            or cap > pd.Timestamp(_stamp(analysis_at))
            or _frame_digest(f)[1] != daily['frame_sha256']):
        raise ValueError('MN_PA_SOURCE_FRAME_CAPTURE')
    start = date.fromisoformat(daily['scope_start'])
    upper = date.fromisoformat(daily['scope_upper'])
    valid = set(f.index.tz_convert('UTC').date)
    invalid = {date.fromisoformat(i) for i in daily['invalid_labels']}
    receipts = daily.get('receipt_sha256s')
    if (not receipts or not all(type(x) is str and len(x) == 64
            and set(x) <= set('0123456789abcdef') for x in receipts)
            or not valid or not start <= upper
            or upper > (cap - pd.Timedelta(minutes=2)).date() - timedelta(days=1)
            or valid & invalid or len(invalid) != len(daily['invalid_labels'])
            or any(t != t.normalize() or not start <= t.date() <= upper
                   for t in f.index.tz_convert('UTC'))
            or any(not start <= i <= upper for i in invalid)):
        raise ValueError('MN_PA_SOURCE_CLOCK')
    f = f.copy(deep=True)
    f.index = f.index.tz_convert('UTC')
    groups = _groups('MN', start, upper, valid, invalid)
    good = _suffix(groups, len(groups))
    n = len(good)
    base = dict(M5='LOCKED', lane='SYNTHETIC_ONLY', formal=None,
                execution_period='MN', position_scope='HORIZONTAL_ONLY',
                basic_minimum_groups=BASIC_GROUPS,
                formal_prior_required=FORMAL_PRIOR_MONTHS,
                full_contiguous_groups=n, candidate_count=0,
                source_daily_frame_sha256=daily['frame_sha256'],
                source_receipts_sha256=digest(receipts), actual_capture_at=None,
                historical_actual_known_at=None)
    if n < BASIC_GROUPS:
        return {**base, 'status': 'INSUFFICIENT_CONTIGUOUS_MN_GROUPS'}, []
    end = good[-1][1]
    elapsed = pd.date_range(end + timedelta(days=1), upper, tz='UTC')
    if not elapsed.isin(f.index).all():
        return {**base, 'status': 'ELAPSED_D1_CONTINUITY_UNPROVED'}, []
    # Include up to 60 prior months plus both shape constituents; per-root
    # geometry remains bounded to the existing 60-month MN window.
    w = _aggregate(f, good[-(FORMAL_PRIOR_MONTHS + 2):])
    w.attrs['timeframe'] = 'MN'
    i = len(w) - 1
    b = w.iloc[i]
    shapes = []
    for side in ('long', 'short'):
        if pinbar(b, side):
            shapes.append((side, 'PINBAR', i))
        if engulfing(w.iloc[i-1], b, side):
            shapes.append((side, 'ENGULFING', i-1))
    base.update(last_complete_group=end.isoformat(),
                nominal_signal_end=_stamp(w.index[-1] + pd.Timedelta(days=1)),
                derived_monthly_sha256=_frame_digest(w)[1],
                standard_shapes=len(shapes), elapsed_daily_closes=len(elapsed),
                formal_prior_groups_minimum=max(0, n-2),
                formal_prior_groups_for_pinbar=max(0, n-1),
                formal_history_count_only=(n-2 >= FORMAL_PRIOR_MONTHS))
    if not shapes:
        return {**base, 'status': 'COMPLETE_NO_CURRENT_MN_PA_SHAPE'}, []
    fullsha = _frame_digest(w)[1]
    sid = digest([instrument, source, 'MN', execution_capture_at, fullsha])
    cache = {}
    def roots(j):
        if j not in cache:
            cache[j] = _roles(w.iloc[max(0,j-FORMAL_PRIOR_MONTHS+1):j+1].copy(), period='MN')
        return cache[j]
    current = roots(i)
    known=[]
    for k,p in current.items():
        lo,hi=map(float.fromhex,k[-2:])
        role=p['role']
        if any(float(f.loc[t,'close'])<lo if role=='support' else float(f.loc[t,'close'])>hi for t in elapsed):
            continue
        known.append(dict(identity=k,method='horizontal',role=role,lower=lo,upper=hi,
                          geometry=True,anchor=True,role_verified=True,stars=p['stars'],proof_id=digest(p)))
    inventory=_inventory(known,instrument=instrument,sid=sid,fullsha=fullsha,label=_stamp(w.index[-1]))
    ind = compute_indicators(w)
    out, counts = [], Counter()
    for side, shape, first in shapes:
        prior = roots(first-1)
        role = 'support' if side == 'long' else 'resistance'
        atr = float(ind.atr20_prev.iloc[first])
        if not isfinite(atr) or atr <= 0:
            counts['ATR_UNPROVED'] += 1
            continue
        for k, p in prior.items():
            if k[3] != role or k not in current:
                continue
            q=current[k]
            method=p.get('position_method','horizontal')
            lo,hi=map(float.fromhex,k[-2:])
            bounds=[{'bounds':[lo,hi]}for _ in range(first,i+1)]
            adverse=any(float(f.loc[t,'close'])<lo if side=='long' else float(f.loc[t,'close'])>hi for t in elapsed)
            counts['SAME_PRIOR_CURRENT_ROLE']+=1
            if adverse or any(float(w.iloc[j].close)<v['bounds'][0] if side=='long'
                              else float(w.iloc[j].close)>v['bounds'][1]
                              for j,v in zip(range(first,i+1),bounds)):
                counts['ROLE_ADVERSE_CLOSE']+=1
                continue
            lo,hi=bounds[-1]['bounds']
            facts = pattern_facts(w,first,i,side,shape,atr,bounds)
            if facts is None:
                counts['SHAPE_POSITION_NOT_MATCHED'] += 1
                continue
            last = _stamp(w.index[-1]); sig = facts['signal']
            struct = digest([instrument,source,k])
            cid = digest([sid,'PA',k,side,shape,last])
            edge = float(min(lo,sig['low']) if side == 'long' else max(hi,sig['high']))
            row = {'lane':'SYNTHETIC_ONLY','source_receipt':'SYNTHETIC_FIXTURE',
                'legal_source':True,'basic_data_usable':True,'pool':'global',
                'instrument_id':instrument,'symbol':instrument,'candidate_id':cid,'snapshot_id':sid,
                'timeframe':'MN','method':'PA','direction':side,'lifecycle':'UNKNOWN',
                'local_geometry':True,'independent_anchor':True,'current_role':True,
                'technical_stage':facts['technical_stage'],'quality_checks':facts['quality_checks'],
                'period_directions':dict.fromkeys(PERIODS),'reference_RR':None,
                'reference_target_valid':None,'reference_protection_valid':None,
                'reference_basis':'UNKNOWN','attention_interval':None,'attention_same_event':None,
                'age_complete_bars':None,'position_label':method,
                'signal_label':'PA / '+shape+' / MN_INDEPENDENT'}
            # MN plans use only the completed monthly shape close, never an
            # uncompleted MN bar or a later D1 close as the historic signal.
            ref = pa_protection(instrument=instrument,period='MN',direction=side,
                structure_edge=edge,current_close=float(b.close),atr_prior=atr,
                tick_size=tick_size,tick_basis=tick_basis)
            ref.update(layout_bounds=[lo,hi],reference_current_close=float(b.close),
                       protective_structure_edge=edge)
            # Local verified subset only: a known raw edge does not establish an
            # effective global first obstacle, target, or reference_RR.
            local=known_local_obstacle(rows=known,direction=side,entry=float(b.close),atr=atr,excluded=k)
            ref['nearest_known_local_obstacle']=local
            ref['local_raw_obstacle_status']=local['status'] if local else None
            ref['local_raw_obstacle_edge']=local['nearest_known_edge'] if local else None
            ref['local_raw_potential_space']=local['distance'] if local else None
            item = detail(score=_assess_math(row,threshold=70),strategy='PA',
                physical_id=digest([struct,'PA',side,shape,last]),structure_id=struct,
                origin_period='MN',market_label=last,captured_at=execution_capture_at,
                synthetic=True,phase='STANDARD_SHAPE_OBSERVED',original_role=role,current_role=True,
                a_nominal=_stamp(w.index[first-1]),b_nominal=last,pattern=shape,
                current_close=float(b.close),layout_bounds=[lo,hi],structure_edge=edge,
                position_type=method,
                formation_clock_basis='NOMINAL_COMPLETED_MN_GROUP_EXACT_D1_CHILDREN',
                conditional_reference=ref,stage_score_evidence=stage_facts(candidate_id=cid,strategy='PA',
                    row=row,position_original_role=True,conditional_reference=ref))
            attach_ownership(item,source=source,frame_sha=fullsha,zone_key=k,anchors=k[4],
                origin_role_material={'role':role,'prior_role':p,'current_role':current[k]},
                frame=w,signal_indices=tuple(range(first,i+1)),
                phase_material={'checks':facts['quality_checks'],'atr_prior':atr,
                                'projected_bounds':facts['projected_bounds']})
            prior_count = n-(i-first+1)
            receipt = {'schema':'GDT_MN_INDEPENDENT_PA_V1','source_daily_frame_sha256':daily['frame_sha256'],
                'source_receipts_sha256':digest(receipts),'derived_monthly_sha256':fullsha,
                'prior_role':p,'current_role':current[k],'identity':k,
                'prior_complete_months':prior_count,'formal_prior_required':FORMAL_PRIOR_MONTHS,
                'formal_history_count_only':prior_count>=FORMAL_PRIOR_MONTHS,
                'nominal_month_close':base['nominal_signal_end'],'elapsed_daily_closes':len(elapsed),
                'known_horizontal_role_subset_sha256':digest(known),
                'known_horizontal_role_subset_count':len(known),
                'known_path_inventory':inventory,
                'known_path_role_subset_count':len(inventory['known_geometry']),
                'known_path_role_subset_sha256':digest(inventory['known_geometry']),
                'known_local_obstacle_sha256':digest(local),
                'actual_provider_admitted':False,'formal':None,'M5':'LOCKED'}
            item['conditional_local_evidence'] = None
            item['conditional_plan'] = plan(item)
            receipt['conditional_plan_sha256']=item['conditional_plan']['plan_sha256']
            receipt['receipt_sha256'] = digest(receipt)
            item['monthly_independent_receipt'] = receipt
            item['monthly_known_role_path_reference']=_path_reference(item,inventory)
            out.append(item)
    if len({x['candidate_id'] for x in out}) != len(out):
        raise ValueError('MN_PA_DUPLICATE')
    return {**base,'status':'COMPLETE_CURRENT_MN_PA','counts':dict(counts),
            'candidate_count':len(out),
            'known_current_horizontal_roles':len(known),
            'known_current_path_roles':len(inventory['known_geometry']),
            'conditional_reference_path_counts':dict(Counter(p['status']for d in out
                for p in d['monthly_known_role_path_reference']['paths'])),
            'known_local_status_counts':dict(Counter(d['conditional_reference']['local_raw_obstacle_status'] for d in out))},out
