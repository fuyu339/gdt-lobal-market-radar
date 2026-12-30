"""Optional independently registered native FX calendar, V2 formal only.

No vendor calendars, rights grants, rows or prices are issued here. An operator's
separate trust file pins a genuine independently reviewed calendar artifact.
Calendar and OHLC checks are independent: observed candles never manufacture
the expected schedule or closure intervals. The canonical source configuration
and entitlement matrix must already admit the exact source.
"""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
from urllib.parse import urlsplit
import pandas as pd
from src.production.data.storage import digest

PERIODS=('MN','W1','D1','H4')
SCHEMA='GDT_V2_INDEPENDENT_NATIVE_FX_CALENDAR_V1'
MAX_BYTES=8*1024*1024

@dataclass(frozen=True)
class NativeFXCalendarEvidence:
    raw:bytes
    independently_registered_sha256:str

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _time(v):
    _need(isinstance(v,str),'NATIVE_FX_CALENDAR_CLOCK_TYPE')
    t=pd.Timestamp(v)
    _need(not pd.isna(t) and t.tz is not None,'NATIVE_FX_CALENDAR_CLOCK_AWARE')
    return t.tz_convert('UTC')

def _ts(v):
    t=pd.Timestamp(v);_need(not pd.isna(t) and t.tz is not None,'NATIVE_FX_CALENDAR_CLOCK_AWARE')
    return t.tz_convert('UTC')

def _ref(s):
    return isinstance(s,str) and 0<len(s.strip())<=512 and not s.upper().startswith(('SYNTHETIC','MOCK','FIXTURE'))

def _official(url):
    if not isinstance(url,str):return False
    try:
        u=urlsplit(url)
        return u.scheme=='https' and bool(u.hostname) and u.username is None and u.password is None
    except ValueError:return False

def _unique(pairs):
    d={}
    for k,v in pairs:
        _need(k not in d,'NATIVE_FX_DUPLICATE_CALENDAR_KEY');d[k]=v
    return d

def canonical_contract(asset,source_id,source_config):
    """Opt-in future canonical source declaration only, no implicit FX grant."""
    if asset.get('asset_class')!='FX' or source_id not in asset.get('source_candidates',()):return None
    source=(source_config.get('sources')or{}).get(source_id)
    if not isinstance(source,dict):return None
    entry=(source.get('formal_native_fx_calendars')or{}).get(asset['instrument_id'])
    if not isinstance(entry,dict) or set(entry)!={'timezone','price_unit','contract_id','adjustment_type','official_reference'}:return None
    if (entry['timezone']!=asset.get('timezone') or entry['price_unit']!=asset.get('price_unit')
            or not all(isinstance(entry[k],str) and entry[k] and entry[k] not in ('UNKNOWN','N/A') for k in ('timezone','price_unit','contract_id','adjustment_type'))
            or not _official(entry['official_reference'])):return None
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(entry['timezone'])
    except (ValueError,KeyError):return None
    return {**entry,'instrument_id':asset['instrument_id'],'symbol':asset['symbol'],'source_id':source_id,
            'contract_version':'V2_PINNED_NATIVE_FX_CALENDAR_V1','actual_calendar_verified':False,'formal_eligible':False}

def parse_registered(evidence,*,asset,source_id,config,matrix,snapshot_id,market,decision):
    """Validate independent schedule binding before reading actual data rows."""
    _need(type(evidence)is NativeFXCalendarEvidence,'NATIVE_FX_CALENDAR_NOT_REGISTERED')
    raw=evidence.raw
    _need(type(raw)is bytes and 0<len(raw)<=MAX_BYTES and sha256(raw).hexdigest()==evidence.independently_registered_sha256,
          'NATIVE_FX_CALENDAR_TRUST_PIN_MISMATCH')
    contract=canonical_contract(asset,source_id,config[1])
    _need(contract is not None,'NATIVE_FX_CANONICAL_SOURCE_CONTRACT_MISSING')
    x=json.loads(raw,object_pairs_hook=_unique)
    keys={'schema','config_hash','contract','source_snapshot_id','cutoff','decision_at','reviewed_at',
          'independent_review_reference','coverage_start','periods','h4_closures'}
    _need(type(x)is dict and set(x)==keys and x['schema']==SCHEMA and x['config_hash']==digest([*config,matrix])
          and x['contract']==contract and x['source_snapshot_id']==snapshot_id,'NATIVE_FX_CALENDAR_SOURCE_CONFIG_OR_SNAPSHOT_MISMATCH')
    cut,dec=_ts(market),_ts(decision)
    _need(_time(x['cutoff'])==cut and _time(x['decision_at'])==dec and cut<=_time(x['reviewed_at'])<=dec
          and _ref(x['independent_review_reference']),'NATIVE_FX_CALENDAR_REVIEW_CLOCK_MISMATCH')
    start=_time(x['coverage_start'])
    _need(start<cut and type(x['periods'])is dict and set(x['periods'])==set(PERIODS),'NATIVE_FX_CALENDAR_SCOPE_MISSING')
    rows={}
    for tf,rr in x['periods'].items():
        _need(type(rr)is list and 0<len(rr)<=200000,'NATIVE_FX_CALENDAR_PERIOD_EMPTY_OR_LIMIT')
        prev=None;out=[]
        for a in rr:
            _need(type(a)is list and len(a)==3 and isinstance(a[2],str),'NATIVE_FX_CALENDAR_ROW_SHAPE')
            s,e=_time(a[0]),_time(a[1])
            _need(start<=s<e<=cut and (prev is None or prev<=s),'NATIVE_FX_CALENDAR_INTERVAL_OVERLAP_OR_FUTURE')
            _need(date.fromisoformat(a[2]).isoformat()==a[2],'NATIVE_FX_CALENDAR_TRADE_DATE')
            out.append((s,e,a[2]));prev=e
        rows[tf]=tuple(out)
    # Explicit reviewed closure schedule, separately recorded from price data.
    # A missing H4 must never be silently treated as a weekend/holiday.
    closures=x['h4_closures']
    _need(type(closures)is list and len(closures)<=200000,'NATIVE_FX_CALENDAR_CLOSURE_SHAPE')
    closed=[]
    for a in closures:
        _need(type(a)is list and len(a)==3 and _ref(a[2]),'NATIVE_FX_CALENDAR_CLOSURE_REFERENCE_MISSING')
        s,e=_time(a[0]),_time(a[1]);_need(start<=s<e<=cut,'NATIVE_FX_CALENDAR_CLOSURE_CLOCK')
        closed.append((s,e))
    combined=sorted([(s,e) for s,e,_ in rows['H4']]+closed)
    _need(combined[0][0]==start and combined[-1][1]==cut and all(a[1]==b[0] for a,b in zip(combined,combined[1:])),
          'NATIVE_FX_H4_COVERAGE_GAP_OR_OVERLAP')
    return {'rows':rows,'contract':contract,'sha256':evidence.independently_registered_sha256,
            'coverage_start':start,'cutoff':cut,'decision_at':dec}

def expected_starts(frame,tf,schedule):
    """Exact approved/raw row identity against the independently expected schedule."""
    expected=schedule['rows'][tf];c=schedule['contract']
    required={'instrument_id','source_id','timeframe','timezone','price_unit','contract_id','adjustment_type','trade_date','bar_start','bar_end'}
    _need(required<=set(frame) and len(frame)==len(expected),'NATIVE_FX_CALENDAR_ROW_COUNT_OR_FIELDS')
    for k in ('instrument_id','source_id','timezone','price_unit','contract_id','adjustment_type'):
        _need(frame[k].notna().all() and frame[k].eq(c[k]).all(),'NATIVE_FX_CALENDAR_ROW_SOURCE_DEFINITION_MISMATCH')
    _need(frame.timeframe.eq(tf).all(),'NATIVE_FX_CALENDAR_PERIOD_MISMATCH')
    observed=tuple((_ts(r.bar_start),_ts(r.bar_end),r.trade_date) for r in frame.itertuples())
    _need(observed==expected and tuple(map(_ts,frame.index))==tuple(e for _,e,_ in expected),'NATIVE_FX_CALENDAR_EXPECTED_INTERVAL_MISMATCH')
    return [s for s,_,_ in expected]

def exact_h4_nesting(frames,schedule):
    """All completed higher candles must equal full explicitly scheduled H4 set.

    Nontrading gaps need no raw bar because the registered independent schedule
    accounts for every instant. No upper bar may split a native H4 candle.
    """
    try:
        _need(set(frames)==set(PERIODS),'NATIVE_FX_NESTING_PERIOD_SCOPE')
        for tf,f in frames.items():expected_starts(f,tf,schedule)
        raw=frames['H4'];rseq=schedule['rows']['H4'];starts=pd.DatetimeIndex(s for s,_,_ in rseq);ends=pd.DatetimeIndex(e for _,e,_ in rseq)
        for tf in ('MN','W1','D1'):
            previous_end=None
            for (_,r),(start,end,_) in zip(frames[tf].iterrows(),schedule['rows'][tf]):
                lo=int(ends.searchsorted(start,side='right'));hi=int(starts.searchsorted(end,side='left'))
                _need(lo<hi and starts[lo]>=start and ends[hi-1]<=end,'NATIVE_FX_NESTING_H4_PARTIAL_OR_EMPTY')
                _need(previous_end is None or lo==previous_end,'NATIVE_FX_NESTING_UNACCOUNTED_TRADE_BETWEEN_HIGHER_PERIODS')
                previous_end=hi
                p=raw.iloc[lo:hi]
                expected=(float(p.open.iloc[0]),float(p.high.max()),float(p.low.min()),float(p.close.iloc[-1]))
                _need(expected==tuple(float(r[k]) for k in ('open','high','low','close')),'NATIVE_FX_NESTING_OHLC_MISMATCH')
        return True
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):return False
