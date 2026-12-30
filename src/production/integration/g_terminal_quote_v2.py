"""Closed native original G terminal + two-sided first quote agreement.

No new ordering rule. Native UNKNOWN (including same-bar dual barriers,
first-reference order ambiguity), open-bar terminals and unquoted structural
or ADX vetoes stay UNKNOWN in this closed-prefix bridge.
"""
import pandas as pd

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def verify_closed_native_terminal(g,conflict,bars,j,reference_at,*,prior_status):
    """Independently agree native terminal index, quote boundary and OHLC."""
    _need(g.status in ('INVALID','COMPLETED','MISSED') and 'PATH_UNKNOWN' not in g.flags
          and g.last_status_idx==j and conflict is not None and conflict[0]==g.status,
          'G_TERMINAL_NATIVE_OR_FIRST_QUOTE_ORDER_UNKNOWN')
    observed=pd.Timestamp(conflict[2]);ref=pd.Timestamp(reference_at);end=pd.Timestamp(bars.index[j])
    start=pd.Timestamp(bars.iloc[j]['bar_start']) if 'bar_start' in bars else pd.Timestamp(bars.index[j-1])
    _need(observed.tz is not None and ref.tz is not None and start<observed<=end
          and bars.iloc[j].is_closed in (True,1),'G_TERMINAL_FIRST_BOUNDARY_NOT_IN_EXACT_CLOSED_BAR')
    b=bars.iloc[j];long=g.direction=='long'
    _need(g.direction in ('long','short') and g.stop is not None and g.target is not None,
          'G_TERMINAL_FROZEN_BARRIER_UNVERIFIED')
    stop=float(b.low)<=g.stop if long else float(b.high)>=g.stop
    target=float(b.high)>=g.target if long else float(b.low)<=g.target
    # The original native adapter refuses both-hit completed candles even
    # with a typed quote tape. Do not resolve that original scientific gate.
    _need(stop!=target and (stop if g.status=='INVALID' else target),'G_TERMINAL_NATIVE_CLOSED_BAR_BOUNDARY_DISAGREEMENT')
    last=g.transitions[-1] if g.transitions else {}
    _need(last.get('idx')==j and last.get('state')==g.status,'G_TERMINAL_NATIVE_TRANSITION_MISMATCH')
    allowed={'INVALID':{'FIRST_AVAILABLE_QUOTE_THROUGH_PROTECTION','POST_CONFIRM_PROTECTION_OR_ZONE_FAILED'},
             'MISSED':{'FIRST_AVAILABLE_QUOTE_ALREADY_AT_TARGET','TARGET_REACHED'},'COMPLETED':{'TARGET_REACHED'}}
    _need(last.get('reason') in allowed[g.status],'G_TERMINAL_NATIVE_BARRIER_REASON_UNSUPPORTED')
    if prior_status=='CONFIRMED':
        # The first tradable verified quote is observation, not execution.
        if g.status=='MISSED':
            _need(observed<=ref,'G_TERMINAL_TARGET_ALREADY_PAST_FIRST_REFERENCE_REQUIRED')
            flags={'entry_touch':False}
        elif observed<=ref:
            _need(g.status=='INVALID','G_TERMINAL_ENTRY_ORDER_UNKNOWN')
            flags={'entry_touch':False,'verified_sequence':'STOP_FIRST'}
        else:
            flags={'entry_touch':True,'verified_entry_path':True,'quote_verified':True,'verified_sequence':'ENTRY_FIRST'}
    else:
        _need(prior_status=='ELIGIBLE' and observed>ref and g.status in ('COMPLETED','INVALID'),
              'G_TERMINAL_PRIOR_ACTIVE_ORDER_UNKNOWN')
        flags={}
    return {'status':g.status,'observed_at':observed.isoformat(),'native_reason':last['reason'],
            'quote_reason':conflict[1],'advance_flags':flags,'technical_only':True,'actual_fill':None,'actual_pnl':None}
