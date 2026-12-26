"""Four-period private *current* context; never transports a score.

The caller is the registered same-owner reader. Market-close labels and
independent capture clocks remain distinct; no historical publication claim.
"""
from datetime import timedelta
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import CALENDAR, _calculate_bound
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
    # Daily candle label is start of provider nominal day. Only days ended
    # before/equal the H4 nominal closing boundary enter current context.
    expected=(end.date()-timedelta(days=1)).isoformat()
    filtered=f.loc[f.index.date<=pd.Timestamp(expected).date()].copy(deep=True)
    invalid=[x for x in daily['invalid_labels'] if x<=expected]
    if not len(filtered):raise ValueError('MULTIPERIOD_NO_DAILY_PREFIX')
    # Calendar groups after the actual declared D1 request are missing,
    # not silently dropped; D1 stale cannot become a current direction.
    upper=min(expected,((capd-pd.Timedelta(minutes=2)).date()-timedelta(days=1)).isoformat())
    if upper<expected:
        # D1 capture preceded latest nominal D1 completion. Mark the
        # actual absence explicitly, and calculate only covered prefix.
        filtered=filtered.loc[filtered.index.date<=pd.Timestamp(upper).date()]
        invalid=[x for x in invalid if x<=upper]
    if not len(filtered):raise ValueError('MULTIPERIOD_NO_COMPLETED_DAILY_PREFIX')
    context=_calculate_bound(filtered,daily['scope_start'],upper,invalid,capd.isoformat(),
                              _frame_digest(filtered)[1],synthetic=synthetic,calendar=CALENDAR)
    e=context['evidence'];d=e['D1']
    stale=upper<expected or daily['scope_upper']<expected or d['trailing_end']!=expected
    if stale:d.update(direction=None,reason='EXPECTED_DAILY_LABEL_UNVERIFIED_AS_OF_H4_CLOSE')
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
