"""Independent synthetic W1 PA from exact, complete D1 calendar children.

A latest completed W1 shape is an execution observation, not a D1 shape
using W1 as background. A current snapshot never establishes historical
arrival, formal eligibility, or an executable fill. No provider admission.
"""
from collections import Counter
from datetime import date, timedelta
from math import isfinite
import pandas as pd
from src.indicators import compute_indicators
from src.patterns import pinbar, engulfing
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import WINDOWS, FORMAL_MINIMUM, _groups, _suffix, _aggregate
from .hybrid_math import (_stamp, digest, identity, _snapshot_exact, _role_row,
                          pattern_facts, _assess_math, PERIODS)
from .hybrid_current_reference import pa_protection
from .hybrid_candidate_detail import build as detail
from .hybrid_stage_evidence import build as stage_facts, attach_ownership
from .hybrid_conditional_plan import build as plan

FORMAL_PRIOR_WEEKS = WINDOWS['W1']  # 156, not the limited basic minimum.
BASIC_GROUPS = FORMAL_MINIMUM['W1']  # 52, limited engineering scope only.


def _dynamic_key(frame, row):
    """Stable absolute model identity across rolling 156-week views.

    Recognition hashes include local indices/prefix and may legitimately
    differ after a rolling-window shift. Both independently recompute;
    equality is instead exact anchored model, version, and recognition clock.
    """
    z, m = row['zone'], row['model']
    base_end = frame.index[m['base_idx']] + pd.Timedelta(days=1)
    return ('W1',str(z.zone_id),str(z.zone_version),z.kind,
            tuple(_stamp(t)for t in z.anchor_dates),row['method'],
            _stamp(base_end),float(m['base_price']).hex(),
            float(m['slope']).hex(),float(m['offset']).hex(),
            m['recognition_at'])


def _roles(frame, *, daily=None, dynamic_args=None, period='W1'):
    if period not in ('W1','MN') or (period!='W1' and dynamic_args is not None):
        raise ValueError('INDEPENDENT_PA_ROLE_PERIOD_SCOPE')
    root, oracle, audits = _snapshot_exact(frame, period)
    raw = [q for q in root[0] if q['method'] == 'horizontal']
    counts = Counter((str(q['zone'].zone_id), str(q['zone'].zone_version),
                      tuple(q['zone'].anchor_dates)) for q in raw)
    out = {}
    sha = _frame_digest(frame)[1]
    for q in raw:
        z = q['zone']
        key = (str(z.zone_id), str(z.zone_version), tuple(z.anchor_dates))
        if counts[key] != 1:
            continue
        proof, _ = _role_row(q, audits.get(z), oracle[2], frame)
        if proof is None:
            continue
        role = proof['role_kind']
        k = identity(z, period, role)
        out[k] = {'role': role, 'source_root': _stamp(frame.index[-1]),
                  'zone_role_status': z.role_status,
                  'zone_confirmation': _stamp(z.confirmed_at),
                  'anchor_confirmations': [_stamp(t) for t in z.anchor_confirmation_dates],
                  'higher_frame_sha256': sha,'stars':float(z.zone_stars)}
    if dynamic_args is not None:
        from .hybrid_higher_hypothetical_corridor import synthetic_weekly_dynamic_proofs
        proved = synthetic_weekly_dynamic_proofs(frame, root, daily=daily, **dynamic_args)
        if proved is None:
            return out
        keys = Counter(_dynamic_key(frame,r)for r in proved)
        for r in proved:
            k = _dynamic_key(frame,r)
            if keys[k]!=1:
                continue
            z,model = r['zone'],r['model']
            out[k]={'role':z.kind,'source_root':_stamp(frame.index[-1]),
                    'position_method':r['method'],'model':model,
                    'model_identity':k,'nested_proof':r['proof'],
                    'recognition_end':r['recognition_end'],'completed_end':r['completed_end'],
                    'complete_idx':len(frame)-1,'higher_frame_sha256':sha}
    return out


def _dynamic_projection(p, end):
    from .hybrid_nonhorizontal_roles import _project_index
    delta=pd.Timestamp(end)-pd.Timestamp(p['completed_end'])
    units=delta/pd.Timedelta(days=7)
    if units!=int(units) or units<0:
        raise ValueError('W1_PA_WHOLE_WEEK_PROJECTION')
    return _project_index(p['model'],p['complete_idx']+int(units))


def _known_w1_subset(current, daily_frame, elapsed, *, instrument, sid, fullsha, label):
    """Only exact independently proved roles, never a full-seven inventory.

    The shared known-path arithmetic does not imply a complete raw inventory.
    The caller retains this explicit limited scope; no formal role exclusions.
    """
    from .hybrid_higher_dynamic_g12 import _project_time
    known=[]
    for k,p in current.items():
        method=p.get('position_method','horizontal');role=p['role']
        if method=='horizontal':
            if p['stars']<3:
                continue
            lo,hi=map(float.fromhex,k[-2:])
            if any(float(daily_frame.loc[t,'close'])<lo if role=='support' else
                   float(daily_frame.loc[t,'close'])>hi for t in elapsed):
                continue
        else:
            lo=hi=_dynamic_projection(p,p['completed_end'])
            checks=[(float(daily_frame.loc[t,'close']),_project_time(p['model'],
                complete_idx=p['complete_idx'],completed_end=p['completed_end'],
                at=t+pd.Timedelta(days=1)))for t in elapsed]
            if any(a<b if role=='support' else a>b for a,b in checks):
                continue
        known.append({'identity':k,'method':method,'role':role,'bounds':[lo,hi],
            'proof_id':digest(p),'role_scope':('CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL'
                if method=='horizontal' else 'CURRENT_CONDITIONAL_DYNAMIC_PROJECTION'),'formal':None})
    raw=[{'identity':r['identity'],'method':r['method'],'bounds':r['bounds'],
          'geometry':True,'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':r['role']}for r in known]
    return {'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED',
        'publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
        'actual_global_first_obstacle_verified':False,
        'inventory_scope':'W1_EXACT_COMPLETED_WEEK_KNOWN_ROLE_SUBSET_ONLY',
        'raw_geometry_universe_complete':False,'snapshot_id':sid,'instrument_id':instrument,
        'period':'W1','current_market_label':label,'source_frame_sha256':fullsha,
        'raw_geometry_in_memory':raw,'known_geometry':known}


def _known_path_reference(item, inventory):
    """Run unchanged per-entry 4ATR, buffer, gross RR and OCO arithmetic."""
    from .hybrid_known_seven_path_reference import calculate
    v=calculate(item,inventory)
    v.pop('reference_sha256')
    v.update(geometry_scope=inventory['inventory_scope'],
             raw_geometry_universe_complete=False,
             known_role_subset_count=len(inventory['known_geometry']),
             known_role_subset_sha256=digest(inventory['known_geometry']),
             weekly_current_role_receipt_sha256=item['weekly_independent_receipt']['receipt_sha256'],
             future_projection_must_be_rechecked=True)
    v['reference_sha256']=digest(v)
    return v


def verify_path_reference(item, frame_sha):
    """Recompute each W1 path from the exact retained role subset."""
    receipt=item['weekly_independent_receipt'];inventory=receipt.get('known_path_inventory')
    if (not isinstance(inventory,dict)
            or inventory.get('inventory_scope')!='W1_EXACT_COMPLETED_WEEK_KNOWN_ROLE_SUBSET_ONLY'
            or inventory.get('raw_geometry_universe_complete') is not False
            or inventory.get('source_frame_sha256')!=frame_sha
            or len(inventory['known_geometry'])!=receipt.get('known_path_role_subset_count')
            or digest(inventory['known_geometry'])!=receipt.get('known_path_role_subset_sha256')):
        raise ValueError('W1_PA_PATH_ROLE_BINDING')
    if _known_path_reference(item,inventory)!=item.get('weekly_known_role_path_reference'):
        raise ValueError('W1_PA_PATH_REFERENCE_BINDING')
    return True


def _monthly_at_signal(daily,f,signal_end,capture_at):
    """One same-owner MN nominal background, truncated to completed W1 B.

    This is independent higher-period direction arithmetic, not a candidate
    score atom, actual historical availability or native monthly source.
    """
    from .hybrid_higher_context import _calculate_bound,_period_bounds,CALENDAR
    end=pd.Timestamp(_stamp(signal_end));cap=pd.Timestamp(_stamp(capture_at))
    if (end!=end.normalize() or end.weekday()!=0 or end+pd.Timedelta(minutes=2)>cap):
        raise ValueError('W1_MN_SIGNAL_CLOCK')
    upper=end.date()-timedelta(days=1)
    prefix=f.loc[f.index.date<=upper].copy(deep=True)
    if not len(prefix) or prefix.index[-1].date()!=upper:raise ValueError('W1_MN_PREFIX_COMPLETENESS')
    invalid=[x for x in daily['invalid_labels'] if x<=upper.isoformat()]
    sha=_frame_digest(prefix)[1]
    try:
        q=_calculate_bound(prefix,daily['scope_start'],upper.isoformat(),invalid,capture_at,sha,
                           synthetic=True,calendar=CALENDAR,_periods=('MN',))['evidence']['MN']
    except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):
        # An auxiliary direction calculation cannot cancel a proved W1 PA.
        q={'direction':None,'reason':'MONTHLY_CONTEXT_CALCULATION_UNPROVED',
           'trailing_contiguous_groups':None,'trailing_end':None,'latest_nominal_completed_group':None,
           'ATR20_prev_label_ready':None,'formal_direction':None,'historical_actual_known_at':None}
    a,b=_period_bounds('MN',upper);wanted=b if b<=upper else a-timedelta(days=1)
    if q['reason']!='MONTHLY_CONTEXT_CALCULATION_UNPROVED' and (q['latest_nominal_completed_group']!=wanted.isoformat() or q['trailing_end']!=wanted.isoformat()):
        q.update(direction=None,reason='EXPECTED_COMPLETED_HIGHER_GROUP_UNPROVED')
    out={'schema':'GDT_SYNTHETIC_W1_SIGNAL_MN_BACKGROUND_V1','lane':'SYNTHETIC_ONLY','M5':'LOCKED',
        'publication':'BLOCKED_PRIVATE_ONLY','nominal_week_close':_stamp(end),'source_daily_frame_sha256':daily['frame_sha256'],
        'source_daily_prefix_sha256':sha,'source_receipts_sha256':digest(daily['receipt_sha256s']),
        'source_daily_prefix_last_label':upper.isoformat(),'expected_completed_month_end':wanted.isoformat(),
        'evidence':q,'score_authority':False,'actual_provider_admitted':False,'formal':None,
        'historical_actual_known_at':None,'raw_prices_returned':False}
    return {**out,'evidence_sha256':digest(out)}


def _monthly_candidate_context(item,common):
    role_receipt=item['weekly_independent_receipt'];d=common['evidence']['direction']
    e={'schema':'GDT_SYNTHETIC_W1_PA_MN_CONTEXT_V1','candidate_id':item['candidate_id'],'snapshot_id':item['snapshot_id'],
        'weekly_receipt_sha256':role_receipt['receipt_sha256'],'common':common,
        'alignment':'UNKNOWN' if d is None else 'ALIGNED' if d==item['direction'] else 'OPPOSED',
        'score_authority':False,'formal':None,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    return {**e,'context_sha256':digest(e)}


def verify_monthly_candidate_context(item,common=None):
    try:
        v=item['weekly_monthly_context'];q=v['common'];wr=item['weekly_independent_receipt'];e=q['evidence']
        if common is not None and q!=common:return False
        return (item.get('lane')=='SYNTHETIC_ONLY' and item.get('execution_period')=='W1' and item.get('strategy')=='PA'
            and q.get('schema')=='GDT_SYNTHETIC_W1_SIGNAL_MN_BACKGROUND_V1' and q.get('lane')=='SYNTHETIC_ONLY'
            and q.get('M5')=='LOCKED' and q.get('publication')=='BLOCKED_PRIVATE_ONLY'
            and q.get('score_authority') is False and q.get('actual_provider_admitted') is False
            and q.get('formal') is None and q.get('historical_actual_known_at') is None and q.get('raw_prices_returned') is False
            and q.get('source_daily_frame_sha256')==wr['source_daily_frame_sha256']
            and q.get('source_receipts_sha256')==wr['source_receipts_sha256']
            and q.get('nominal_week_close')==wr['nominal_week_close']
            and q.get('source_daily_prefix_last_label')==str(pd.Timestamp(_stamp(item['B_nominal_observation'])).date())
            and q.get('evidence_sha256')==digest({k:v for k,v in q.items()if k!='evidence_sha256'})
            and e.get('direction') in (None,'long','short') and e.get('formal_direction') is None
            and e.get('historical_actual_known_at') is None
            and (e.get('direction') is None or (e.get('reason')=='INDEPENDENT_BOTH_DIRECTIONS_AGREE_NOMINAL_ONLY'
                and e.get('ATR20_prev_label_ready') is True and e.get('trailing_end')==q['expected_completed_month_end']==e.get('latest_nominal_completed_group')))
            and v==_monthly_candidate_context(item,q))
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return False


def evaluate(daily, *, asset, instrument, source, execution_capture_at, analysis_at,
             synthetic, tick_size=None, tick_basis=None, include_dynamic=False):
    """Scoped independent W1 PA, using the exact higher-context calendar."""
    if synthetic is not True or not instrument.startswith('SYNTHETIC_') or source != 'SYNTHETIC_FIXTURE':
        return {'status': 'NOT_RUN_REAL_W1_EXECUTION_ADMISSION_UNPROVED', 'M5': 'LOCKED'}, []
    f = daily['frame']
    cap = pd.Timestamp(_stamp(daily['captured_at']))
    if (daily.get('asset') != asset or daily.get('period') != 'D1'
            or cap != pd.Timestamp(_stamp(execution_capture_at))
            or cap > pd.Timestamp(_stamp(analysis_at))
            or _frame_digest(f)[1] != daily['frame_sha256']):
        raise ValueError('W1_PA_SOURCE_FRAME_CAPTURE')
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
        raise ValueError('W1_PA_SOURCE_CLOCK')
    f = f.copy(deep=True)
    f.index = f.index.tz_convert('UTC')
    groups = _groups('W1', start, upper, valid, invalid)
    good = _suffix(groups, len(groups))
    n = len(good)
    base = dict(M5='LOCKED', lane='SYNTHETIC_ONLY', formal=None,
                execution_period='W1', position_scope=('HORIZONTAL_AND_NESTED_DYNAMIC' if include_dynamic else 'HORIZONTAL_ONLY'),
                basic_minimum_groups=BASIC_GROUPS,
                formal_prior_required=FORMAL_PRIOR_WEEKS,
                full_contiguous_groups=n, candidate_count=0,
                source_daily_frame_sha256=daily['frame_sha256'],
                source_receipts_sha256=digest(receipts), actual_capture_at=None,
                historical_actual_known_at=None)
    if n < BASIC_GROUPS:
        return {**base, 'status': 'INSUFFICIENT_CONTIGUOUS_W1_GROUPS'}, []
    end = good[-1][1]
    elapsed = pd.date_range(end + timedelta(days=1), upper, tz='UTC')
    if not elapsed.isin(f.index).all():
        return {**base, 'status': 'ELAPSED_D1_CONTINUITY_UNPROVED'}, []
    # Include up to 156 prior weeks plus both shape constituents; per-root
    # geometry remains bounded to the existing 156-week W1 window.
    w = _aggregate(f, good[-(FORMAL_PRIOR_WEEKS + 2):])
    w.attrs['timeframe'] = 'W1'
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
                derived_weekly_sha256=_frame_digest(w)[1],
                standard_shapes=len(shapes), elapsed_daily_closes=len(elapsed),
                formal_prior_groups_minimum=max(0, n-2),
                formal_prior_groups_for_pinbar=max(0, n-1),
                formal_history_count_only=(n-2 >= FORMAL_PRIOR_WEEKS))
    if not shapes:
        return {**base, 'status': 'COMPLETE_NO_CURRENT_W1_PA_SHAPE'}, []
    mn_background=_monthly_at_signal(daily,f,base['nominal_signal_end'],execution_capture_at)
    base['monthly_background']=mn_background
    fullsha = _frame_digest(w)[1]
    sid = digest([instrument, source, 'W1', execution_capture_at, fullsha])
    cache = {}
    def roots(j):
        if j not in cache:
            cache[j] = _roles(w.iloc[max(0,j-FORMAL_PRIOR_WEEKS+1):j+1].copy(),
                daily=f,dynamic_args=dict(synthetic=True,instrument=instrument,source=source,
                    captured_at=execution_capture_at) if include_dynamic else None)
        return cache[j]
    current = roots(i)
    inventory=_known_w1_subset(current,f,elapsed,instrument=instrument,sid=sid,
        fullsha=fullsha,label=_stamp(w.index[-1]))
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
            if method in ('trendline','channel'):
                # Both prefixes independently regenerate same absolute
                # structure, model, recognition and role. A lost/reused
                # original reaction cannot support a new current candidate.
                if not set(p['nested_proof']['nested_reaction_ids'])<=set(q['nested_proof']['nested_reaction_ids']):
                    continue
                bounds=[{'bounds':[_dynamic_projection(p,w.index[j]+pd.Timedelta(days=1))]*2}
                        for j in range(first,i+1)]
                if float(bounds[-1]['bounds'][0]).hex()!=float(_dynamic_projection(q,w.index[i]+pd.Timedelta(days=1))).hex():
                    continue
                from .hybrid_higher_dynamic_g12 import _project_time
                post=[(float(f.loc[t,'close']),_project_time(q['model'],
                    complete_idx=q['complete_idx'],completed_end=q['completed_end'],
                    at=t+pd.Timedelta(days=1)))for t in elapsed]
                adverse=any(a<b if side=='long' else a>b for a,b in post)
                counts[method+'|SAME_PRIOR_CURRENT_ROLE']+=1
            else:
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
                'timeframe':'W1','method':'PA','direction':side,'lifecycle':'UNKNOWN',
                'local_geometry':True,'independent_anchor':True,'current_role':True,
                'technical_stage':facts['technical_stage'],'quality_checks':facts['quality_checks'],
                'period_directions':dict.fromkeys(PERIODS),'reference_RR':None,
                'reference_target_valid':None,'reference_protection_valid':None,
                'reference_basis':'UNKNOWN','attention_interval':None,'attention_same_event':None,
                'age_complete_bars':None,'position_label':method,
                'signal_label':'PA / '+shape+' / W1_INDEPENDENT'}
            # W1 plans use only the completed weekly shape close, never an
            # uncompleted W1 bar or a later D1 close as the historic signal.
            ref = pa_protection(instrument=instrument,period='W1',direction=side,
                structure_edge=edge,current_close=float(b.close),atr_prior=atr,
                tick_size=tick_size,tick_basis=tick_basis)
            ref.update(layout_bounds=[lo,hi],reference_current_close=float(b.close),
                       protective_structure_edge=edge)
            if method!='horizontal':
                ref['future_projection_must_be_rechecked']=True
            item = detail(score=_assess_math(row,threshold=70),strategy='PA',
                physical_id=digest([struct,'PA',side,shape,last]),structure_id=struct,
                origin_period='W1',market_label=last,captured_at=execution_capture_at,
                synthetic=True,phase='STANDARD_SHAPE_OBSERVED',original_role=role,current_role=True,
                a_nominal=_stamp(w.index[first-1]),b_nominal=last,pattern=shape,
                current_close=float(b.close),layout_bounds=[lo,hi],structure_edge=edge,
                position_type=method,
                formation_clock_basis=('NOMINAL_COMPLETED_W1_GROUP_EXACT_NESTED_D1_DYNAMIC_ROLE' if method!='horizontal' else 'NOMINAL_COMPLETED_W1_GROUP_EXACT_D1_CHILDREN'),
                conditional_reference=ref,stage_score_evidence=stage_facts(candidate_id=cid,strategy='PA',
                    row=row,position_original_role=True,conditional_reference=ref))
            attach_ownership(item,source=source,frame_sha=fullsha,zone_key=k,anchors=k[4],
                origin_role_material={'role':role,'prior_role':p,'current_role':current[k]},
                frame=w,signal_indices=tuple(range(first,i+1)),
                phase_material={'checks':facts['quality_checks'],'atr_prior':atr,
                                'projected_bounds':facts['projected_bounds']})
            prior_count = n-(i-first+1)
            receipt = {'schema':'GDT_W1_INDEPENDENT_PA_V1','source_daily_frame_sha256':daily['frame_sha256'],
                'source_receipts_sha256':digest(receipts),'derived_weekly_sha256':fullsha,
                'prior_role':p,'current_role':current[k],'identity':k,
                'prior_complete_weeks':prior_count,'formal_prior_required':FORMAL_PRIOR_WEEKS,
                'formal_history_count_only':prior_count>=FORMAL_PRIOR_WEEKS,
                'nominal_week_close':base['nominal_signal_end'],'elapsed_daily_closes':len(elapsed),
                'known_path_inventory':inventory,
                'known_path_role_subset_count':len(inventory['known_geometry']),
                'known_path_role_subset_sha256':digest(inventory['known_geometry']),
                'actual_provider_admitted':False,'formal':None,'M5':'LOCKED'}
            receipt['receipt_sha256'] = digest(receipt)
            if method in ('trendline','channel'):
                receipt.update(position_method=method,signal_projected_bounds= facts['projected_bounds'],
                    model_identity=k)
                receipt['receipt_sha256']=digest({a:b for a,b in receipt.items()if a!='receipt_sha256'})
                item['projection_model']=dict(q['model'])
                item['projection_at']=q['completed_end']
                item['prior_role_proof_id']=digest(p)
                item['current_role_proof_id']=digest(q)
                item['risk'].append('W1_DYNAMIC_ROLE_REPROJECT_BEFORE_FUTURE_LAYOUT')
            item['weekly_independent_receipt'] = receipt
            item['weekly_monthly_context']=_monthly_candidate_context(item,mn_background)
            item['conditional_local_evidence'] = None
            item['conditional_plan'] = plan(item)
            item['weekly_known_role_path_reference']=_known_path_reference(item,inventory)
            out.append(item)
    if len({x['candidate_id'] for x in out}) != len(out):
        raise ValueError('W1_PA_DUPLICATE')
    return {**base,'status':'COMPLETE_CURRENT_W1_PA','counts':dict(counts),
            'candidate_count':len(out),
            'known_role_subset_counts':dict(Counter(r['method'] for r in inventory['known_geometry'])),
            'conditional_reference_path_counts':dict(Counter(p['status']for d in out
                for p in d['weekly_known_role_path_reference']['paths']))},out
