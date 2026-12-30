"""Private composite-source nominal recency, not executable-market freshness.

Forex v2 is documented 24/7 including weekends/holidays. The provider
publishes Sydney-native daily dates and observed UTC-start H4 phase 3.
The existing conservative completion/2 minute request guard is a floor,
not a provider complete/revised marker or guaranteed latency.
"""
from datetime import datetime,timedelta,timezone
from src.collectors import hybrid_twelve_current as intake

def _utc(stamp):
    d=stamp if isinstance(stamp,datetime) else datetime.fromisoformat(stamp)
    if d.tzinfo is None:raise ValueError('TAIL_AWARE_CLOCK_REQUIRED')
    return d.astimezone(timezone.utc)

def expected_label(period,as_of,*,requestable=False):
    """Latest nominal complete slot after the frozen two-minute floor."""
    guard=_utc(as_of)-timedelta(minutes=2)
    if period=='D1':
        # Documented native Sydney date; intake retains additional UTC
        # next-day completion guard, so requestable may intentionally lag.
        day=guard.astimezone(intake.SYDNEY).date()-timedelta(days=1)
        if requestable:day=min(day,guard.date()-timedelta(days=1))
        return day.isoformat()
    if period!='H4':raise ValueError('TAIL_PERIOD')
    slot=(guard-timedelta(hours=4)).replace(minute=0,second=0,microsecond=0)
    # Test the established observed phase on UTC instants, not naive wall
    # subtraction across DST. Use exact intake completion guard for both.
    for _ in range(8):
        if slot.astimezone(intake.SYDNEY).hour%4==3 and intake._h4_completion_floor(slot)<=guard:
            return slot.strftime(intake.H4_FMT)
        slot-=timedelta(hours=1)
    raise ValueError('TAIL_PHASE_UNAVAILABLE')

def completion_floor(period,label):
    start=intake._label(period,label)
    if period=='H4':return intake._h4_completion_floor(start)
    # Require both nominal Sydney day end and conservative UTC next day.
    local=datetime.combine(start.date()+timedelta(days=1),datetime.min.time(),tzinfo=intake.SYDNEY)
    return max(start+timedelta(days=1),local.astimezone(timezone.utc))

def diagnose(period,*,valid_labels,invalid_labels,admitted_pages,as_of):
    """Admitted pages contain only receipt-bound window/clocks/accepted labels.

    Return proof that a nominal mature composite slot is present, including
    raw/normalized receipt parity already checked upstream. Do not mistake it
    for an independently certified actual market close or executable quote.
    """
    now=_utc(as_of);wanted=expected_label(period,now);requestable=expected_label(period,now,requestable=True)
    labels=set(valid_labels);bad=set(invalid_labels)
    last=max(labels,default=None)
    pages=[p for p in admitted_pages if _utc(p['captured_at'])<=now]
    upper=max((p['upper'] for p in pages),default=None)
    def witnessed(label):
        floor=completion_floor(period,label)+timedelta(minutes=2)
        return [p for p in pages if p['lower']<=label<=p['upper']
                and label in p['accepted_labels'] and _utc(p['captured_at'])>=floor]
    def state(label):
        if label in bad:return 'NOMINAL_LABEL_INVALID_OHLC'
        if label in labels:
            return 'NOMINAL_LABEL_CAPTURE_BOUND' if witnessed(label) else 'NOMINAL_LABEL_CAPTURE_CLOCK_UNPROVED'
        covered=any(p['lower']<=label<=p['upper'] for p in pages)
        if covered:return 'REQUESTED_NOMINAL_LABEL_NOT_RETURNED'
        return 'CAPTURE_REQUEST_CUTOFF_BEHIND' if pages else 'NO_ADMITTED_CAPTURE'
    nominal=state(wanted)
    requested=state(requestable)
    # A later label is not proof of arbitrary intervening missing slots.
    if last is not None and last>wanted:
        nominal='LATEST_OBSERVED_BEYOND_MATURE_CUTOFF'
    out={'status':'AS_OF_LAST_OBSERVED_NOT_LATEST','latest_market_verified':False,'freshness':'UNKNOWN',
         'formal_trade_qualification':None,'publication':'BLOCKED_PRIVATE_ONLY',
         'source_native_nominal_expected_label':wanted,'conservative_requestable_label':requestable,
         'actual_last_label':last,'requested_end':upper,'nominal_status':nominal,
         'requestable_status':requested,'source_nominal_latest_verified':nominal=='NOMINAL_LABEL_CAPTURE_BOUND',
         'source_requestable_cutoff_verified':requested=='NOMINAL_LABEL_CAPTURE_BOUND',
         'latest_market_unverified_reason':'PROVIDER_NO_INDEPENDENT_COMPLETION_OR_REVISION_MARKER',
         'calendar':'FOREX_V2_24_7_COMPOSITE_WEEKEND_HOLIDAY_INCLUDED',
         'analysis_at':now.isoformat(),'missing_label_reason':nominal if nominal!='NOMINAL_LABEL_CAPTURE_BOUND' else 'NONE_NOMINAL_SCOPE'}
    if wanted!=requestable and nominal!='NOMINAL_LABEL_CAPTURE_BOUND':
        out['nominal_cutoff_guard']='SYDNEY_DATE_NEWER_THAN_CONSERVATIVE_UTC_REQUEST_GUARD'
    return out
