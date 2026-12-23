"""M1 P0.5 geometry-only counts; never run a transaction simulator."""
from collections import Counter, defaultdict
from hashlib import sha256
from inspect import signature
import json
from math import isfinite
import sqlite3
import pandas as pd
from . import development_window_v12 as gate

STRATEGIES = ('PA0', 'GR0', 'GB0')


def _digest_slots(slots):
    return sha256(json.dumps(slots, separators=(',', ':')).encode()).hexdigest()


def _blocked(reason):
    return {'status': 'BLOCKED', 'reason': reason, 'actual_position_fills': None,
            'qualified_orders': None, 'rows': []}


def _trigger_geometry(frame, c):
    """Earliest possible trigger only; does not examine anything after it."""
    side = c.direction
    if side not in ('long', 'short') or c.entry_type not in ('breakout', 'next_open'):
        return 'UNKNOWN_UNSUPPORTED_ORDER', None
    entry, stop, target = map(float, (c.intended_entry, c.stop, c.target))
    if not all(isfinite(x) and x > 0 for x in (entry, stop, target)):
        return 'UNKNOWN_INVALID_GEOMETRY', None
    if 'causal_factor' in frame:
        factor=float(frame.iloc[c.signal_idx]['causal_factor'])
        if c.breakout_idx is not None and factor != float(frame.iloc[c.breakout_idx]['causal_factor']):
            return 'UNKNOWN_CORPORATE_ACTION_BREAKOUT_RETEST', None
        tick=float(frame.iloc[c.signal_idx]['tick_size'])
        if any(abs(x/factor/tick-round(x/factor/tick))>1e-7 for x in (entry,stop,target)):
            return 'UNKNOWN_RAW_TICK_CONVERSION', None
    sign = 1 if side == 'long' else -1
    e, s, t = sign*entry, sign*stop, sign*target
    if not s < e < t:
        return 'REJECTED_PRICE_ORDER', None
    n = c.expiry_bars
    if n != (3 if c.entry_type == 'breakout' else 1):
        return 'UNKNOWN_ORDER_EXPIRY', None
    first, last = c.signal_idx + 1, min(len(frame), c.signal_idx + 1 + n)
    for i in range(first, last):
        r = frame.iloc[i]
        if 'causal_factor' in frame and r['causal_factor'] != frame.iloc[c.signal_idx]['causal_factor']:
            # Pending execution across an ex-date needs the future raw-order
            # and cash-entitlement adapter, not a false simulated trigger.
            return 'UNKNOWN_CORPORATE_ACTION_ORDER_WINDOW', None
        o = sign*float(r['open'])
        hi = float(r['high']) if sign == 1 else -float(r['low'])
        lo = float(r['low']) if sign == 1 else -float(r['high'])
        if o >= t:
            return 'MISSED_TARGET_AT_OPEN', None
        if o <= s:
            return 'PROTECTION_PASSED_AT_OPEN', None
        if c.entry_type == 'next_open' or o >= e:
            return 'GEOMETRIC_TRIGGER', i
        if hi >= e:
            if lo <= s:
                return 'PATH_UNKNOWN_TRIGGER_AND_PROTECTION', i
            if hi >= t:
                return 'PATH_UNKNOWN_TRIGGER_AND_TARGET', i
            return 'GEOMETRIC_TRIGGER', i
        if lo <= s:
            return 'UNKNOWN_PRE_ENTRY_PROTECTION', None
    if last < c.signal_idx + 1 + n:
        return 'RIGHT_CENSORED_ORDER_WINDOW', None
    return 'NOT_TRIGGERED', None


def _summarize_counts(frame, scan, start_idx, instrument, timeframe, *, etf_long_only=False):
    """Internal counting reducer; frame already confined to certified development window."""
    by = defaultdict(lambda: {'candidates': 0, 'risk_hint_only': 0,
                              'reasons': Counter(), 'geometry': Counter(), 'months': Counter(),
                              'short_risk_hints': 0,
                              'stages': defaultdict(Counter)})
    years = sorted({frame.index[i].year for i in range(start_idx, len(frame))}) if len(frame) > start_idx else []
    for year in years:
        for strategy in STRATEGIES:
            by[(year, strategy)]
    for c in scan.candidates:
        if not start_idx <= c.signal_idx < len(frame) or c.strategy not in STRATEGIES:
            return _blocked('CANDIDATE_OUTSIDE_CERTIFIED_SEGMENT')
        if c.breakout_idx is not None and c.breakout_idx < start_idx:
            return _blocked('CROSS_BOUNDARY_BREAKOUT')
        if getattr(c, 'rr_net_expected', None) is not None:
            return _blocked('SCANNER_EMITTED_FORBIDDEN_NUMERIC_RR')
        y = frame.index[c.signal_idx].year
        row = by[(y, c.strategy)]
        row['candidates'] += 1
        if etf_long_only and c.direction == 'short':
            row['short_risk_hints'] += 1
            continue
        row['risk_hint_only'] += 1
        result, i = _trigger_geometry(frame, c)
        row['geometry'][result] += 1
        if result in ('GEOMETRIC_TRIGGER', 'PATH_UNKNOWN_TRIGGER_AND_PROTECTION', 'PATH_UNKNOWN_TRIGGER_AND_TARGET'):
            row['months'][frame.index[i].strftime('%Y-%m')] += 1
    for e in scan.events:
        if e.strategy not in STRATEGIES or not start_idx <= e.bar_idx < len(frame):
            continue
        row = by[(frame.index[e.bar_idx].year, e.strategy)]
        row['reasons'][(e.status, e.reason)] += 1
        st = getattr(e, 'metadata', {}).get('precount_stages', {})
        for stage, status in st.items():
            if status not in ('PASS','REJECT','UNKNOWN'):
                return _blocked('INVALID_SCANNER_STAGE_EVIDENCE')
            row['stages'][stage][status] += 1
    rows=[]
    for (year, strategy), v in sorted(by.items()):
        clear = v['geometry']['GEOMETRIC_TRIGGER']
        ambiguous = sum(n for k,n in v['geometry'].items() if k.startswith('PATH_UNKNOWN'))
        unresolved = sum(n for k,n in v['geometry'].items() if k.startswith(('PATH_UNKNOWN','UNKNOWN_','RIGHT_CENSORED')))
        possible = clear + ambiguous
        n_eff_a = len(v['months'])
        avg = possible / n_eff_a if n_eff_a else 0
        n_eff_b = possible/(1+(avg-1)*.3) if possible else 0
        rows.append({'instrument':instrument,'timeframe':timeframe,'calendar_year_utc':year,
            'strategy':strategy,'available_bars':sum(frame.index[i].year == year for i in range(start_idx,len(frame))),
            'raw_signal_count':None,'geometric_candidates':v['candidates'],
            'planned_quality_unknown':v['risk_hint_only'],'qualified_orders':None,
            **({'short_risk_hints':v['short_risk_hints'],'long_geometric_candidates':v['risk_hint_only']} if etf_long_only else {}),
            'clear_geometric_triggers':clear,'ambiguous_trigger_count':ambiguous,
            'observed_geometric_trigger_including_ambiguity':possible,
            'unresolved_geometry_count':unresolved,'actual_position_fills':None,
            'geometry_counts':dict(v['geometry']),
            'reason_counts':[{'status':s,'reason':r,'count':n} for (s,r),n in sorted(v['reasons'].items())],
            'partial_stage_counts':{k:dict(c) for k,c in sorted(v['stages'].items())},
            'possible_trigger_month_counts':dict(sorted(v['months'].items())),
            'proxy_n_eff_a':n_eff_a,'proxy_n_eff_b_icc_03':n_eff_b,
            'proxy_n_eff_min':min(possible,n_eff_a,n_eff_b)})
    return {'status':'PARTIAL_COUNT_ONLY','reason':'GEOMETRY_ONLY_NOT_QUALIFIED_ORDERS_OR_COMPLETE_FUNNEL',
            'signal_cutoff':'NO_POST_WINDOW_ACCESS','portfolio_overlap_adjusted':False,
            'sample_goal_status':'NOT_ESTABLISHED','raw_funnel_complete':False,
            'actual_position_fills':None,'qualified_orders':None,'rows':rows}


def precount_development(*, instrument, timeframe, snapshot, source,
                         warmup_start, signal_start, end, include_event_audit=False):
    """Read only a specifically approved, physically isolated M1 window.

    Requires exact precount_segments registration, canonical UTC slot digest
    and verified execution scale. ETF needs its separate verified adapter.
    """
    try:
        freeze = json.loads((gate.DOCS/'freeze_manifest.json').read_text(encoding='utf-8'))
        payload = (gate.DOCS/'split_manifest.json').read_bytes()
        split = json.loads(payload)
        if sha256(payload).hexdigest() != freeze.get('fixed_file_sha256',{}).get('docs/research-v1.2/split_manifest.json'):
            return _blocked('BLOCKED_V12_SPLIT_HASH_MISMATCH')
        g = gate._validate_grant(freeze, split, instrument, timeframe, snapshot, source, warmup_start, end, usage='M1_GEOMETRY_PRECOUNT')
        gate._utc_z(signal_start)
        if not warmup_start < signal_start < end or timeframe not in ('D1','H4'):
            return _blocked('BLOCKED_V12_SIGNAL_WINDOW')
        segments = [x for x in g.get('precount_segments',[]) if
                   (x.get('warmup_start_utc'),x.get('signal_start_utc'),x.get('end_utc')) == (warmup_start,signal_start,end)]
        if len(segments)!=1:
            return _blocked('BLOCKED_V12_EXACT_PRECOUNT_SEGMENT_REQUIRED')
        seg = segments[0]
        if seg.get('segment_name') not in ('TRAIN','VALIDATION') or seg.get('execution_scale_verified') is not True:
            return _blocked('BLOCKED_V12_PRECOUNT_SEGMENT_INCOMPLETE')
        is_etf = seg.get('asset_class') == 'ETF'
        if is_etf:
            if (timeframe != 'D1' or seg.get('quote_side') != 'TRADE'
                    or seg.get('causal_adjustment_verified') is not True
                    or seg.get('long_only') is not True
                    or seg.get('scope') != 'SINGLE_ASSET_GEOMETRY_DIAGNOSTIC'):
                return _blocked('BLOCKED_V12_ETF_GEOMETRY_EVIDENCE')
        elif seg.get('asset_class') not in ('FX','GOLD') or seg.get('quote_side') not in ('BID','ASK','MID'):
            return _blocked('BLOCKED_V12_EXECUTION_SCALE_OR_QUOTE_SIDE')
        if not isinstance(seg.get('slot_count'),int) or seg['slot_count']<=0 or not isinstance(seg.get('slot_end_sha256'),str):
            return _blocked('BLOCKED_V12_CALENDAR_SLOT_RECEIPT_REQUIRED')
        from src.strategies import scan_signals
        if not {'count_only','instrument_id','timeframe'}.issubset(signature(scan_signals).parameters):
            return _blocked('V12_COUNT_ONLY_SCANNER_NOT_AVAILABLE')
        data = gate.read_development_window(instrument=instrument,timeframe=timeframe,
                    snapshot=snapshot,source=source,start=warmup_start,end=end,usage='M1_GEOMETRY_PRECOUNT')
    except (PermissionError,ValueError,KeyError,TypeError,OSError,sqlite3.Error) as exc:
        return _blocked(type(exc).__name__ + ': ' + str(exc))
    slots = [r['bar_end'] for r in data]
    if len(slots) != seg['slot_count'] or len(set(slots))!=len(slots) or slots!=sorted(slots) or _digest_slots(slots)!=seg['slot_end_sha256']:
        return _blocked('CALENDAR_SLOT_COVERAGE_NOT_EXACT')
    try:
        if any(gate._utc_z(r['bar_start']) < warmup_start or gate._utc_z(r['bar_end']) > end or r['bar_start']>=r['bar_end'] for r in data):
            return _blocked('ROW_OUTSIDE_CERTIFIED_SEGMENT')
        if {str(r['bid_ask_type']).upper() for r in data}!={seg['quote_side']}:
            return _blocked('MIXED_OR_UNKNOWN_QUOTE_SIDE')
        ticks={float(r['tick_size']) for r in data}
        if len(ticks)!=1 or not all(isfinite(t) and t>0 for t in ticks):
            return _blocked('INCONSISTENT_TICK_SIZE')
        starts=[i for i,r in enumerate(data) if r['bar_start']>=signal_start]
        need=250 if timeframe=='D1' else 500
        if not starts or starts[0]<need:
            return _blocked('INSUFFICIENT_CERTIFIED_WARMUP')
        start_idx=starts[0]
        frame=pd.DataFrame(data,index=pd.to_datetime(slots,utc=True))
        frame['is_closed']=True
        from src.patterns import valid_bar
        if not all(valid_bar(row) for _,row in frame.iterrows()):
            return _blocked('REJECTED_INVALID_OR_MISSING_OHLC')
        opts = {}
        if is_etf:
            if set(frame['adjustment_type']) != {'RAW_WITH_CAUSAL_FACTOR'}:
                return _blocked('BLOCKED_V12_ETF_RAW_SCALE_REQUIRED')
            factors = frame['adjustment_factor'].astype(float)
            if not all(isfinite(x) and x>0 for x in factors) or any(b<a for a,b in zip(factors, factors.iloc[1:])):
                return _blocked('BLOCKED_V12_ETF_CAUSAL_FACTOR_INVALID')
            # Technical calculations in an invariant coordinate. The tick is
            # scaled with the causal factor as of the current close. Raw bars
            # remain in SQLite; no adjusted series can reach a simulator.
            frame['causal_factor'] = factors
            for col in ('open','high','low','close'):
                frame[col] = frame[col].astype(float) * factors
            opts['tick_by_bar'] = tuple(next(iter(ticks))*factors)
        scan=scan_signals(frame,next(iter(ticks)),strategies=STRATEGIES,
                          setup_start_idx=start_idx,count_only=True,
                          instrument_id=instrument,timeframe=timeframe,**opts)
        for event in scan.events:
            if getattr(event,'metadata',{}).get('rr_net_expected') is not None:
                return _blocked('SCANNER_EMITTED_FORBIDDEN_NUMERIC_RR')
        result=_summarize_counts(frame,scan,start_idx,instrument,timeframe,etf_long_only=is_etf)
        result['segment']=seg['segment_name']
        result['quote_side_observed_geometry']=seg['quote_side']
        if g.get('qualification_scope') == 'B_SHORT_GEOMETRY_ONLY':
            result.update(qualification_scope='B_SHORT_GEOMETRY_ONLY',
                          formal_five_year_qualification=False,
                          m2_execution_allowed=False,
                          sample_goal_status='INCONCLUSIVE_SHORT_HISTORY_SECTION_7_1')
        if is_etf:
            result['scope']='SINGLE_ASSET_ETF_GEOMETRY_DIAGNOSTIC_ONLY'
            result['trade_execution']='NOT_RUN'
        if include_event_audit:
            # Authorized callers must keep this exact event+price proof in
            # private development storage. It has no realized return or fill.
            candidates=[]
            for c in scan.candidates:
                status, trigger_idx = ('ETF_SHORT_RISK_HINT_ONLY', None) if is_etf and c.direction=='short' else _trigger_geometry(frame,c)
                key = [instrument,timeframe,snapshot,c.strategy,c.direction,c.signal_time,str(c.zone_id),str(c.zone_version),c.pattern,c.breakout_idx]
                event_id = sha256(json.dumps(key,separators=(',',':')).encode()).hexdigest()
                row = c.to_dict()
                row.update({"event_id":event_id,"geometry_status":status,
                            "geometric_trigger_idx":trigger_idx,
                            "geometric_trigger_time": None if trigger_idx is None else str(frame.index[trigger_idx]),
                            "actual_order":None,"actual_fill":None,"trade_execution":"NOT_RUN"})
                if is_etf:
                    factor=float(frame.iloc[c.signal_idx]['causal_factor'])
                    tick=float(frame.iloc[c.signal_idx]['tick_size'])
                    row.update({"causal_factor_at_signal":factor,"raw_tick":tick,
                                "raw_plan_entry_geometry":c.intended_entry/factor,
                                "raw_plan_stop_geometry":c.stop/factor,
                                "raw_plan_target_geometry":c.target/factor})
                candidates.append(row)
            if len({x['event_id'] for x in candidates})!=len(candidates):
                return _blocked('NONUNIQUE_EVENT_ID')
            result['private_candidate_audit']=candidates
            result['private_scanner_events']=[e.to_dict() for e in scan.events if start_idx<=e.bar_idx<len(frame)]
        return result
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return _blocked('V12_COUNTING_INPUT_OR_SCANNER_CONTRACT_INVALID')
