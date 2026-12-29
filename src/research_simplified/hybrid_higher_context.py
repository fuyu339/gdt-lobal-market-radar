"""Private-product higher-period context from admitted provider-native D1.

Explicit 24/7 nominal post-v2 calendar only. Current capture vs period labels
remain separate, no historical publication, formal qualification, or score
transport. No data fetching or source owner enrollment.
"""
from datetime import date, datetime, timedelta, timezone
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_math import _direction, _stamp
from src.indicators import compute_indicators
from src.production.structure import production_pivots, direction_and_R
from src.production.structure.reviewer import oracle

WINDOWS={'D1':250,'W1':156,'MN':60}
FORMAL_MINIMUM={'D1':250,'W1':52,'MN':24}
CALENDAR='PROVIDER_24_7_POST_V2_NOMINAL_DAILY'
POST_V2=date(2025,11,1)
COLUMNS=['open','high','low','close','is_closed']


def _period_bounds(period,day):
    if period=='D1':return day,day
    if period=='W1':
        lo=day-timedelta(days=day.weekday())
        return lo,lo+timedelta(days=6)
    if period=='MN':
        lo=day.replace(day=1)
        return lo,date(day.year+(day.month==12),day.month%12+1,1)-timedelta(days=1)
    raise ValueError('HIGHER_PERIOD')


def _groups(period,start,upper,valid,invalid):
    """Every completed provider nominal calendar group within declared scope."""
    if period=='D1':start_day=start
    else:
        a,b=_period_bounds(period,start)
        start_day=a if a==start else b+timedelta(days=1)
    groups=[];day=start_day
    while day<=upper:
        a,b=_period_bounds(period,day)
        if b>upper:break
        labels={a+timedelta(days=i) for i in range((b-a).days+1)}
        bad=labels&invalid;missing=labels-valid-invalid
        groups.append((a,b,len(missing),len(bad),not missing and not bad and labels<=valid))
        day=b+timedelta(days=1)
    return groups


def _suffix(groups,window):
    good=[]
    for g in reversed(groups):
        if not g[-1] or len(good)>=window:break
        good.append(g)
    return list(reversed(good))


def _aggregate(f,groups):
    rows=[]
    for a,b,*_ in groups:
        x=f.loc[(f.index.date>=a)&(f.index.date<=b)]
        expected=pd.date_range(a,b,freq='D',tz='UTC')
        if not x.index.equals(expected):raise ValueError('HIGHER_EXACT_GROUP_LABELS')
        vals=(float(x.open.iloc[0]),float(x.high.max()),float(x.low.min()),float(x.close.iloc[-1]))
        scalar=list(x[['open','high','low','close']].itertuples(index=False,name=None))
        check=(float(scalar[0][0]),max(float(v[1]) for v in scalar),min(float(v[2]) for v in scalar),float(scalar[-1][3]))
        if tuple(v.hex() for v in vals)!=tuple(v.hex() for v in check):raise ValueError('HIGHER_GROUP_AGG_PARITY')
        rows.append((pd.Timestamp(b,tz='UTC'),*vals,True))
    out=pd.DataFrame(rows,columns=['label',*COLUMNS]).set_index('label')
    if len(out):out.index=pd.DatetimeIndex(out.index)
    else:out.index=pd.DatetimeIndex([],tz='UTC')
    return out


def _calculate_bound(daily,scope_start,scope_upper,invalid_labels,captured_at,frame_sha,*,synthetic,calendar,_periods=None):
    if _periods is not None and _periods!=('MN',):raise ValueError('HIGHER_SELECTED_PERIOD_SCOPE')
    if calendar!=CALENDAR:raise ValueError('HIGHER_PROVIDER_CALENDAR_UNPROVED')
    labels,h=_frame_digest(daily)
    if h!=frame_sha:raise ValueError('HIGHER_SOURCE_FRAME_BINDING')
    cap=pd.Timestamp(_stamp(captured_at));start=date.fromisoformat(scope_start);upper=date.fromisoformat(scope_upper)
    if not start<=upper or (not synthetic and start<POST_V2) or upper>(cap-timedelta(minutes=2)).date()-timedelta(days=1):
        raise ValueError('HIGHER_DECLARED_DAILY_SCOPE')
    index=daily.index.tz_convert('UTC')
    if not (index==index.normalize()).all() or any(t.date()<start or t.date()>upper for t in index):
        raise ValueError('HIGHER_PROVIDER_NATIVE_DAILY_LABEL')
    if len(set(invalid_labels))!=len(invalid_labels):raise ValueError('HIGHER_DUPLICATE_INVALID_LABEL')
    invalid={date.fromisoformat(v) for v in invalid_labels}
    valid=set(index.date)
    if valid&invalid or any(not start<=x<=upper for x in invalid):raise ValueError('HIGHER_INVALID_CONFLICT_OR_SCOPE')
    f=daily.copy(deep=True);f.index=index
    output={}
    for period in WINDOWS if _periods is None else _periods:
        groups=_groups(period,start,upper,valid,invalid)
        trailing=_suffix(groups,WINDOWS[period]);x=_aggregate(f,trailing)
        n=len(x);direction=None;reason='INSUFFICIENT_CONTIGUOUS_COMPLETED_NATIVE_GROUPS'
        # Existing ATR20 previous value needs 21 completed groups. No
        # directional output on insufficient history, even if pivots exist.
        if n>=21:
            ind=compute_indicators(x)
            if pd.notna(ind.atr20_prev.iloc[-1]) and float(ind.atr20_prev.iloc[-1])>0:
                prod=direction_and_R(x,production_pivots(x,period),ind)['direction']
                _,points=oracle(x,period,include_points=True);review=_direction(points)
                if (prod,review) in (('UP','long'),('DOWN','short')):
                    direction=review;reason='INDEPENDENT_BOTH_DIRECTIONS_AGREE_NOMINAL_ONLY'
                else:reason='DIRECTION_NOT_PROVED_OR_RANGE_UNKNOWN'
            else:reason='ATR20_PREVIOUS_UNPROVED'
        output[period]={'direction':direction,'reason':reason,'completed_group_count':len(groups),
            'fully_valid_groups':sum(g[-1] for g in groups),'incomplete_groups':sum(not g[-1] for g in groups),
            'missing_labels':sum(g[2] for g in groups),'invalid_labels':sum(g[3] for g in groups),
            'latest_nominal_completed_group':groups[-1][1].isoformat() if groups else None,
            'trailing_contiguous_groups':n,'trailing_start':trailing[0][0].isoformat() if trailing else None,
            'trailing_end':trailing[-1][1].isoformat() if trailing else None,
            'window_cap':WINDOWS[period],'ATR20_prev_label_ready':n>=21,
            'formal_minimum_groups':FORMAL_MINIMUM[period],'formal_warmup_count_met':n>=FORMAL_MINIMUM[period],
            'formal_direction':None,'historical_actual_known_at':None}
    if _frame_digest(daily)!=(labels,h):raise ValueError('HIGHER_FRAME_MUTATED')
    return {'schema':'GDT_HYBRID_HIGHER_CONTEXT_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
        'M5':'LOCKED','calendar':calendar,'actual_source_capture_at':None if synthetic else cap.isoformat(),
        'scope_start':scope_start,'scope_upper':scope_upper,'evidence':output,'derived_not_native':['W1','MN'],
        'source_owner_authenticated_by_this_module':False,'score_transport_allowed':False,'actual_0830':'NOT_RUN',
        'publication':'BLOCKED_PRIVATE_ONLY','raw_prices_returned':False}


def run_registered_current(owner_id,capture_metadata):
    # No authenticated higher-period source adapter enrolled. Never let
    # arbitrary input or a saved same-event mismatch transport score.
    raise PermissionError('CURRENT_HIGHER_OWNER_NOT_REGISTERED')


def run_synthetic(daily,*,fixture_id,scope_start,scope_upper,invalid_labels,captured_at):
    if not isinstance(fixture_id,str) or not fixture_id.startswith('SYNTHETIC_'):
        raise ValueError('HIGHER_SYNTHETIC_ID_REQUIRED')
    _,h=_frame_digest(daily)
    return _calculate_bound(daily,scope_start,scope_upper,invalid_labels,captured_at,h,synthetic=True,calendar=CALENDAR)
