"""Four-period private *current* context; never transports a score.

The caller is the registered same-owner reader. Market-close labels and
independent capture clocks remain distinct; no historical publication claim.
"""
from datetime import date, timedelta
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import CALENDAR, POST_V2, _calculate_bound, _period_bounds
from .hybrid_math import _stamp
from src.indicators import compute_indicators
from src.production.structure import production_pivots, direction_and_R
from src.production.structure.reviewer import oracle
from .hybrid_math import _direction


def evaluate(daily,*,asset,execution_period,execution_frame,execution_frame_sha,
             execution_capture_at,analysis_at,synthetic):
    if daily.get('asset')!=asset or daily.get('period')!='D1' or execution_period!='H4':
        raise ValueError('MULTIPERIOD_OWNER_ASSET_OR_PERIOD')
    f=daily['frame']
    if _frame_digest(f)[1]!=daily['frame_sha256'] or _frame_digest(execution_frame)[1]!=execution_frame_sha:
        raise ValueError('MULTIPERIOD_SOURCE_FRAME_BINDING')
    receipts=daily['receipt_sha256s']
    if not receipts or not all(isinstance(x,str) and len(x)==64 and set(x)<=set('0123456789abcdef') for x in receipts):
        raise ValueError('MULTIPERIOD_DAILY_RECEIPTS_MISSING')
    capd=pd.Timestamp(_stamp(daily['captured_at']));caph=pd.Timestamp(_stamp(execution_capture_at))
    now=pd.Timestamp(_stamp(analysis_at))
    end=execution_frame.index[-1].tz_convert('UTC')+pd.Timedelta(hours=4)
    if not end+pd.Timedelta(minutes=2)<=caph<=now or capd>now:
        raise ValueError('MULTIPERIOD_ACTUAL_CAPTURE_CLOCK')
    # Verify the whole source envelope before slicing. A valid frame digest
    # does not prove that rows are inside the declared capture scope.
    start=date.fromisoformat(daily['scope_start']);declared=date.fromisoformat(daily['scope_upper'])
    latest_capture_date=(capd-pd.Timedelta(minutes=2)).date()-timedelta(days=1)
    if (not start<=declared or (not synthetic and start<POST_V2) or declared>latest_capture_date):
        raise ValueError('MULTIPERIOD_DECLARED_DAILY_SCOPE')
    index=f.index.tz_convert('UTC');invalid_labels=daily['invalid_labels']
    invalid_dates={date.fromisoformat(x) for x in invalid_labels}
    if (not (index==index.normalize()).all() or any(not start<=x<=declared for x in index.date)
        or len(invalid_dates)!=len(invalid_labels) or invalid_dates&set(index.date)
        or any(not start<=x<=declared for x in invalid_dates)):
        raise ValueError('MULTIPERIOD_DAILY_LABEL_SCOPE')
    # Only completed days inside the proven declared source are used; keep
    # the expected H4-cutoff date separate to expose out-of-date groups.
    expected_date=end.date()-timedelta(days=1)
    expected=expected_date.isoformat()
    upper_date=min(expected_date,declared,latest_capture_date)
    filtered=f.loc[index.date<=upper_date].copy(deep=True);filtered.index=filtered.index.tz_convert('UTC')
    invalid=[x for x in invalid_labels if x<=upper_date.isoformat()]
    if not len(filtered):raise ValueError('MULTIPERIOD_NO_COMPLETED_DAILY_PREFIX')
    context=_calculate_bound(filtered,daily['scope_start'],upper_date.isoformat(),invalid,capd.isoformat(),
                              _frame_digest(filtered)[1],synthetic=synthetic,calendar=CALENDAR)
    e=context['evidence'];d=e['D1']
    stale=upper_date<expected_date or d['trailing_end']!=expected
    if stale:d.update(direction=None,reason='EXPECTED_DAILY_LABEL_UNVERIFIED_AS_OF_H4_CLOSE')
    for period in ('W1','MN'):
        a,b=_period_bounds(period,expected_date)
        required=b if b<=expected_date else a-timedelta(days=1)
        ev=e[period]
        if (ev['latest_nominal_completed_group']!=required.isoformat()
            or ev['trailing_end']!=required.isoformat()):
            ev.update(direction=None,reason='EXPECTED_COMPLETED_HIGHER_GROUP_UNPROVED')
    # H4 is independent execution-period context, not a higher-period vote.
    n=len(execution_frame);direction=None;why='INSUFFICIENT_ATR_OR_DIRECTION'
    if n>=21:
        indicators=compute_indicators(execution_frame)
        if pd.notna(indicators.atr20_prev.iloc[-1]) and indicators.atr20_prev.iloc[-1]>0:
            prod=direction_and_R(execution_frame,production_pivots(execution_frame,'H4'),indicators)['direction']
            _,points=oracle(execution_frame,'H4',include_points=True)
            review=_direction(points)
            if (prod,review) in (('UP','long'),('DOWN','short')):
                direction=review;why='INDEPENDENT_BOTH_DIRECTIONS_AGREE_NOMINAL_ONLY'
    return {'schema':'GDT_HYBRID_CURRENT_MULTIPERIOD_V1','status':'CURRENT_BACKGROUND_ONLY',
            'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'asset':asset,'execution_period':'H4','execution_nominal_close':end.isoformat(),
            'evaluation_clock':now.isoformat(),'daily_capture_at':capd.isoformat(),
            'execution_capture_at':caph.isoformat(),'daily_expected_label':expected,
            'daily_source_last_label':filtered.index[-1].date().isoformat(),
            'daily_missing_expected':stale,'daily_receipts_verified_by_caller':len(receipts),
            'source_periods':['D1','H4'],'derived_not_native':['W1','MN'],
            'evidence':{**e,'H4':{'direction':direction,'reason':why,'execution_context_only':True,
                                  'trailing_contiguous_groups':n,'formal_direction':None}},
            'candidate_formation_alignment':'UNKNOWN_NOT_PROVED',
            'historical_actual_known_at':None,'score_transport_allowed':False,
            'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','raw_prices_returned':False}
