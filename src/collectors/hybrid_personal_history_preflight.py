"""Offline four-period historical backfill preflight; never acquires market data.

The existing V1 collector and grants are intentionally unchanged. An independently
reviewed new scope must pin exact permitted labels and native source/calendar
before a separate transport adapter can use these date ranges. No response is
interpreted, no credential retrieved, no network performed by this module.
"""
from datetime import datetime, date, timedelta, timezone
from collections.abc import Mapping
from hashlib import sha256
import json, re, math
from src.research_simplified.hybrid_admission import ASSETS as CURRENT, PROVIDER
from .hybrid_personal_expansion_rights import ASSETS as EXPANSION, utc

ASSETS = {**CURRENT, **EXPANSION}
PERIODS = ('MN', 'W1', 'D1', 'H4')
SCHEMA = 'GDT_PRIVATE_HISTORY_RANGE_GRANT_V1'
HEX = re.compile(r'[0-9a-f]{64}')
UTC = timezone.utc

def h4_response_zones(meta,*,output_zone,reviewed_exchange_zone):
    # Provider's timezone is the requested output clock; exchange_timezone is
    # the instrument's exchange clock. Neither is interchangeable. Explicit
    # null/conflicting values are never treated as an omission.
    if output_zone!='UTC' or ('timezone' in meta and meta['timezone']!='UTC'):
        return False
    if 'exchange_timezone' in meta:
        return reviewed_exchange_zone=='Australia/Sydney' and meta['exchange_timezone']==reviewed_exchange_zone and meta.get('type')=='Physical Currency'
    return 'timezone' in meta or meta.get('type')=='Physical Currency'

def digest(raw):
    return sha256(raw).hexdigest()

def label(period, text):
    if period not in PERIODS or not isinstance(text, str):
        raise ValueError('HISTORY_LABEL')
    if period == 'H4':
        value = datetime.strptime(text, '%Y-%m-%d %H:%M:%S').replace(tzinfo=UTC)
        if value.strftime('%Y-%m-%d %H:%M:%S') != text:
            raise ValueError('HISTORY_LABEL')
        return value
    value = date.fromisoformat(text)
    if value.isoformat() != text:
        raise ValueError('HISTORY_LABEL')
    return datetime.combine(value, datetime.min.time(), tzinfo=UTC)

def format_label(period, value):
    return value.strftime('%Y-%m-%d %H:%M:%S') if period == 'H4' else value.date().isoformat()

def verified_scopes(grant_raw, provider_evidence, retention_evidence, review_raw, *, now):
    """Validate evidence binding only, not substantive legal truth. Owner review required."""
    if any(not isinstance(x, bytes) or not 0 < len(x) <= 1024*1024 for x in (grant_raw,provider_evidence,retention_evidence,review_raw)):
        raise ValueError('HISTORY_EVIDENCE_SIZE')
    g = json.loads(grant_raw)
    fields = {'schema','provider','account_plan','account_salt','account_binding','valid_from_utc','valid_until_utc','provider_evidence_sha256','retention_evidence_sha256','review_sha256','private_only','scopes'}
    if set(g) not in (fields,fields|{'retained_history_grant_pins'}) or g['schema'] != SCHEMA or g['provider'] != PROVIDER or g['account_plan'] != 'basic' or g['private_only'] is not True:
        raise ValueError('HISTORY_GRANT_SHAPE')
    if now.tzinfo is None or not utc(g['valid_from_utc']) <= now < utc(g['valid_until_utc']):
        raise ValueError('HISTORY_GRANT_EXPIRED')
    if any(not isinstance(g[k],str) or not HEX.fullmatch(g[k]) for k in ('account_salt','account_binding','provider_evidence_sha256','retention_evidence_sha256','review_sha256')):
        raise ValueError('HISTORY_GRANT_BINDING')
    if (digest(provider_evidence),digest(retention_evidence),digest(review_raw)) != (g['provider_evidence_sha256'],g['retention_evidence_sha256'],g['review_sha256']):
        raise ValueError('HISTORY_EVIDENCE_BINDING')
    review = json.loads(review_raw)
    expected = {k:v for k,v in g.items() if k not in ('schema','review_sha256')}
    expected.update(schema='GDT_PRIVATE_HISTORY_RANGE_REVIEW_V1',decision='APPROVED_PRIVATE_HISTORY_EXACT_RANGE')
    if review != expected:
        raise ValueError('HISTORY_REVIEW_SCOPE')
    if 'retained_history_grant_pins' in g:
        pins=g['retained_history_grant_pins']
        if not isinstance(pins,list) or not 0<len(pins)<=64 or any(not isinstance(x,str) or not HEX.fullmatch(x) for x in pins) or len(pins)!=len(set(pins)):raise ValueError('HISTORY_RETAINED_GRANT_PINS')
    if not isinstance(g['scopes'],dict) or not g['scopes']:
        raise ValueError('HISTORY_SCOPE_MISSING')
    for asset,scope in g['scopes'].items():
        if asset not in ASSETS or set(scope) != {'symbol','periods'} or scope['symbol'] != ASSETS[asset] or not isinstance(scope['periods'],dict) or not scope['periods']:
            raise ValueError('HISTORY_SCOPE_ASSET')
        for period,window in scope['periods'].items():
            if period not in PERIODS or set(window) not in ({'first','last','native_calendar_sha256','max_rows_per_request'},{'first','last','native_calendar_sha256','max_rows_per_request','source_availability_sha256'}) or not isinstance(window['native_calendar_sha256'],str) or not HEX.fullmatch(window['native_calendar_sha256']):
                raise ValueError('HISTORY_SCOPE_PERIOD')
            if 'source_availability_sha256' in window and (not isinstance(window['source_availability_sha256'],str) or not HEX.fullmatch(window['source_availability_sha256'])):raise ValueError('HISTORY_AVAILABILITY_PIN')
            if type(window['max_rows_per_request']) is not int or not 2<=window['max_rows_per_request']<=5000:
                raise ValueError('HISTORY_PAGE_LIMIT')
            lo,hi=map(lambda x:label(period,x),(window['first'],window['last']))
            if lo>hi or hi>=now.astimezone(UTC) or lo<now.astimezone(UTC)-timedelta(days=3660):
                raise ValueError('HISTORY_RANGE')
    return g, digest(grant_raw)

def pre_label_before_priority(page,cutoff):
    return label(page['period'],page['lower_label'])<cutoff.replace(hour=0,minute=0,second=0,microsecond=0)

def plan(grant_raw, provider_evidence, retention_evidence, review_raw, *, attempts, now, local_rolling_reserved, provider_daily_used, reserve_credits, remaining_seconds, provider_usage_observed_at, priority_years=None):
    """Return bounded exact disjoint date ranges; unknown/rejected attempts also block.

    Caller supplies actual privately read meter totals and attempts, not estimates.
    Includes one usage query in budget accounting and retains V1 unknown debit 110.
    This is only an offline preflight, never an executable transport authorization.
    """
    grant,pin=verified_scopes(grant_raw,provider_evidence,retention_evidence,review_raw,now=now)
    if priority_years not in (None,7):raise ValueError('HISTORY_PRIORITY_TARGET')
    cutoff=None
    if priority_years is not None:
        t=now.astimezone(UTC)
        try:cutoff=t.replace(year=t.year-priority_years)
        except ValueError:cutoff=t.replace(year=t.year-priority_years,day=28)
    if any(type(x) is not int or x < 0 for x in (local_rolling_reserved,provider_daily_used,reserve_credits,remaining_seconds)) or reserve_credits<10:
        raise ValueError('HISTORY_BUDGET')
    usage_at=utc(provider_usage_observed_at)
    if usage_at.date()!=now.astimezone(UTC).date() or not timedelta(0)<=now-usage_at<=timedelta(minutes=5):
        raise ValueError('HISTORY_PROVIDER_USAGE_EPOCH')
    attempts=tuple(attempts)
    if any(not isinstance(row,Mapping) or not {'asset','period','lower_label','upper_label'}<=set(row) for row in attempts):
        raise ValueError('HISTORY_ATTEMPT_LEDGER')
    credit_budget=max(0,790-110-reserve_credits-max(local_rolling_reserved,provider_daily_used)-1)
    time_budget=0
    while time_budget<credit_budget and 60.1*math.ceil((time_budget+2)/7)+25*(time_budget+2)<=remaining_seconds:
        time_budget+=1
    limit=min(credit_budget,time_budget)
    # Preserve native calendar labels as query bounds only: no OHLC, calendar or
    # completeness is inferred from a date span. Conservative fewer than the exact reviewed page limit.
    steps={'H4':timedelta(hours=4),'D1':timedelta(days=1),'W1':timedelta(days=7),'MN':timedelta(days=28)}
    ranges=[]
    for asset in ASSETS:
        if asset not in grant['scopes']:continue
        for period in PERIODS:
            w=grant['scopes'][asset]['periods'].get(period)
            if w is None:continue
            lo,hi=map(lambda x:label(period,x),(w['first'],w['last']))
            unit=timedelta(seconds=1) if period=='H4' else timedelta(days=1)
            covered=[]
            for row in attempts:
                if row['asset']==asset and row['period']==period:
                    a,b=map(lambda x:label(period,x),(row['lower_label'],row['upper_label']))
                    if a>b:raise ValueError('HISTORY_ATTEMPT_RANGE')
                    covered.append((a,b))   # all statuses, including UNKNOWN
            cursor=lo
            gaps=[]
            for a,b in sorted(covered):
                if b<cursor or a>hi:continue
                if a>cursor:gaps.append((cursor,min(hi,a-unit)))
                cursor=max(cursor,b+unit)
                if cursor>hi:break
            if cursor<=hi:gaps.append((cursor,hi))
            if cutoff is not None:
                split=cutoff.replace(hour=0,minute=0,second=0,microsecond=0)
                recent=[];older=[]
                for a,b in gaps:
                    if a<split:older.append((a,min(b,split-unit)))
                    if b>=split:recent.append((max(a,split),b))
                gaps=recent+older
            for a,b in gaps:
                while a<=b:
                    end=min(b,a+steps[period]*(w['max_rows_per_request']-2));ranges.append({'asset':asset,'symbol':ASSETS[asset],'period':period,'lower_label':format_label(period,a),'upper_label':format_label(period,end),'reviewed_max_rows_per_request':w['max_rows_per_request'],'grant_sha256':pin,'native_calendar_sha256':w['native_calendar_sha256'],'executable':False});a=end+unit
    if cutoff is not None:ranges.sort(key=lambda x:(pre_label_before_priority(x,cutoff),))
    return {'status':'OFFLINE_HISTORY_PREFLIGHT_ONLY','pending_pages':len(ranges),'pages':ranges[:limit],'deferred_pages':max(0,len(ranges)-limit),'price_credit_budget':credit_budget,'time_credit_budget':time_budget,'market_API_calls':0,'source_validation':'NOT_RUN','live_transport':'NOT_IMPLEMENTED'}
