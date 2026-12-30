"""Independent original GB technical replay to canonical birth parity.

Formal G3/G4 only; G5/G6 are observation labels, never canonical formal
strategies. This is an in-memory technical diagnostic, not an authenticated
calendar/catalog/quote archive or a transactional lifecycle receipt.
"""
from copy import deepcopy
from math import isfinite
import pandas as pd
from src.production.g import FrozenZone,replay_g
from src.production.lifecycle import make_event,advance_event,DEFAULT_TTL
from src.production.integration.g_adapter import prefix_digest

def _blank(reason):
    return {'schema':'GDT_GB_TECHNICAL_CANONICAL_BRIDGE_V1','status':'BLOCKED','reason':reason,
            'M5':'LOCKED','formal_exhaustive':False,'live_inventory_ready':False,'actual_fill':None,
            'formal_trade_eligible':None,'canonical_birth':None,'canonical_current':None,
            'original_event_id':None,'original_status':None,'canonical_parity':None}

def bridge(bars,zone,obstacles=(),*,instrument_id,instrument,timeframe,tick_size,path,expected_bar_ends,
           obstacles_complete=False):
    """Reproduce B at its own prefix; check first C on its own prefix.
    All later bars only follow the original fixed pre-stop/target. Never
    construct an entry/quote, rewrite TTL or convert a mismatch to PASS.
    """
    if path not in ('G3','G4'):return _blank('NO_FORMAL_G5_G6_OR_OTHER_GB_PATH')
    if not isinstance(zone,FrozenZone)or zone.role!=('resistance'if path=='G3'else'support')or zone.valid is not True:
        return _blank('ORIGINAL_ZONE_ROLE_OR_VALIDITY_UNPROVED')
    try:
        idx=pd.DatetimeIndex(bars.index);expected=pd.DatetimeIndex(expected_bar_ends)
        if idx.tz is None or expected.tz is None or not idx.equals(expected)or not idx.is_unique or not idx.is_monotonic_increasing or len(idx)<30 or not bars['is_closed'].eq(True).all():
            return _blank('COMPLETE_EXPECTED_BAR_CALENDAR_UNPROVED')
        prefix_digest(bars,len(bars)-1)
    except (ValueError,TypeError,KeyError,AttributeError):return _blank('COMPLETE_EXPECTED_BAR_CALENDAR_UNPROVED')
    def replay(end):
        return replay_g(bars.iloc[:end+1],zone,obstacles,instrument=instrument,timeframe=timeframe,tick_size=tick_size,
                        obstacles_complete=obstacles_complete,history_complete=True)[path]
    whole=replay(len(bars)-1);i=whole.breakout_idx
    if type(i)is not int:return {**_blank('ORIGINAL_BREAKOUT_NOT_PROVED'),'original_status':whole.status}
    b=replay(i)
    if b.breakout_idx!=i or b.signal_idx!=i or b.event_id!=whole.event_id or b.pre_stop is None or b.status!='WAIT_RETEST':
        return {**_blank('B_PREFIX_NOT_LIVE_WAIT_RETEST_OR_SAME_ID'),'original_status':whole.status}
    if not isfinite(b.pre_stop)or b.pre_stop<=0 or b.target!=whole.target or b.pre_stop!=whole.pre_stop:
        return _blank('B_FROZEN_BOUNDARY_OR_TARGET_CHANGED')
    if any(type(o.available_idx)is not int or o.available_idx>i for o in obstacles):return _blank('OBSTACLE_ARCHIVE_NOT_B_PREFIX')
    # Target may be absent in a diagnostic birth, never formal eligible.
    target=b.target if b.gates.get('target')is True else None
    event=make_event(instrument=instrument_id,timeframe=timeframe,zone_id=zone.zone_id,strategy=path,
        direction=b.direction,signal_time=idx[i].isoformat(),ttl=DEFAULT_TTL['GB_WAIT_RETEST'],status='WAIT_RETEST',
        frozen={'entry':None,'stop':b.pre_stop,'target':target,'entry_style':'post_confirmation_quote',
                'zone_version':zone.version,'zone_lower':zone.lower,'zone_upper':zone.upper})
    out={**_blank('CANONICAL_STATE_NOT_YET_PROVED'),'status':'TECHNICAL_BIRTH_ONLY','canonical_birth':deepcopy(event),
         'original_event_id':whole.event_id,'original_status':whole.status,'breakout_prefix_sha256':prefix_digest(bars,i),
         'breakout_index':i,'first_retest_index':whole.confirmation_idx,'target_known_at_B':target is not None,
         'entry_known':False,'G5_G6_observation_only':True,'canonical_event_id':event['event_id']}
    c=whole.confirmation_idx;c_adx=None
    if c is not None:
        at_c=replay(c)
        if at_c.event_id!=b.event_id or at_c.confirmation_idx!=c or at_c.stop!=b.pre_stop or at_c.target!=target:
            return {**out,'reason':'FIRST_RETEST_PREFIX_OR_FROZEN_PROTECTION_MISMATCH'}
        out['first_retest_prefix_sha256']=prefix_digest(bars,c);c_adx=at_c.adx_pass
    # Exact original transitions supply only their own bar's evidence. No
    # later quote is imported, no inferred order or revised stop.
    terminal_idx=whole.last_status_idx if whole.status in ('INVALID','EXPIRED','MISSED','COMPLETED','UNKNOWN')else None
    for j in range(i+1,min(len(bars)-1,i+12)+1):
        if terminal_idx is not None and j>terminal_idx:break
        row=bars.iloc[j];bar={k:float(row[k])for k in ('open','high','low','close')}
        bar.update(bar_end=idx[j].isoformat(),is_closed=True)
        if j==c and c_adx is not False:bar['strategy_confirmation_verified']=True
        # Original close-through invalidation is independent evidence, not
        # an invented execution path. ADX/final-bar veto remains source rule.
        if j==terminal_idx and whole.status=='INVALID':bar['invalidated']=True
        event=advance_event(event,[bar])
        if event['status'] in ('INVALID','EXPIRED','MISSED','COMPLETED','PATH_UNKNOWN','UNKNOWN'):break
    out['canonical_current']=event
    original=whole.status;canonical=event['status']
    # WAIT_ENTRY and CONFIRMED describe the same unfilled observation only
    # at the exact C close. Other discrepancies remain explicitly blocked.
    parity=canonical==original or (canonical=='CONFIRMED' and original=='WAIT_ENTRY' and c is not None and len(bars)-1==c)
    # Same terminal label at a different bar is NOT parity.
    original_last=terminal_idx if terminal_idx is not None else len(bars)-1
    parity=parity and pd.Timestamp(event['last_bar_time'])==idx[original_last]
    if c is not None and original_last>=c:
        parity=parity and event['confirmed_age']==min(6,original_last-c)
    out['original_last_processed_index']=original_last
    out['canonical_parity']=parity
    out['status']='TECHNICAL_CANONICAL_PARITY_ONLY'if parity else'TECHNICAL_CANONICAL_MISMATCH'
    out['reason']='TRANSACTIONAL_SLOT_BIRTH_AND_AUTHENTICATED_ARCHIVES_STILL_REQUIRED'if parity else'ORIGINAL_GB_DUAL_CLOCK_OR_PATH_STATE_NEEDS_CANONICAL_BRIDGE_REVIEW'
    return out
