"""Narrow independently registered complete-market-inception root for V2.

No inception date or source grant is inferred from cached data. The only
supported root is a source-specific official first-trading-time review for
the existing canonical Binance Spot UTC adapter, with its complete actual
raw source history from that exact first possible bucket. Later-starting
caches, missing first possible native buckets and FX without an
authoritative inception are deliberately not admitted. The independent
review artifact must be registered by the lawful operator; this module does
not issue pins or fetch data. No V1 or strategy thresholds are changed.
"""
from dataclasses import dataclass
from hashlib import sha256
import json,re,sqlite3
from urllib.parse import urlsplit
import pandas as pd
from src.production.data.pipeline import load_config
from src.production.data.entitlements import load_matrix
from src.production.data.quality import MINIMUM
from src.production.data.storage import digest
from src.production.integration.pa_adapter import historical_prefix_digests
from .formal_replay import _availability_digests
from .formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source,_utc_nested_prefix_receipt,Blocked

SCHEMA='GDT_V2_OFFICIAL_MARKET_INCEPTION_REVIEW_V1'
NATIVE_SCHEMA='GDT_V2_OFFICIAL_NATIVE_FX_MARKET_INCEPTION_REVIEW_V1'
PERIODS=('MN','W1','D1','H4')
HEX=re.compile(r'[a-f0-9]{64}\Z')
MAX_BYTES=1024*1024

@dataclass(frozen=True)
class OfficialMarketInceptionEvidence:
    raw:bytes
    independently_registered_sha256:str

def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _ts(v):
    t=pd.Timestamp(v);_need(not pd.isna(t) and t.tzinfo is not None,'GENESIS_CLOCK_AWARE_REQUIRED')
    return t.tz_convert('UTC')
def _iso(v):return _ts(v).isoformat()
def _ref(v):return isinstance(v,str) and 0<len(v.strip())<=512 and not v.upper().startswith(('SYNTHETIC','MOCK','FIXTURE'))
def _unique(pairs):
    out={}
    for k,v in pairs:_need(k not in out,'GENESIS_DUPLICATE_REVIEW_KEY');out[k]=v
    return out
def _official(v):
    try:
        p=urlsplit(v)
        # A provider-owned official record, not third-party historical cache
        # or merely the general kline endpoint documentation.
        return p.scheme=='https' and (p.hostname=='binance.com' or p.hostname.endswith('.binance.com')) and not p.username and not p.password and len(p.path)>1
    except (TypeError,ValueError,AttributeError):return False

def _https_host(v):
    try:
        p=urlsplit(v)
        return p.hostname if p.scheme=='https' and p.hostname and not p.username and not p.password and len(p.path)>1 else None
    except (TypeError,ValueError,AttributeError):return None

def _parse(e):
    _need(type(e)is OfficialMarketInceptionEvidence,'GENESIS_INDEPENDENT_REVIEW_REQUIRED')
    _need(type(e.raw)is bytes and 0<len(e.raw)<=MAX_BYTES and isinstance(e.independently_registered_sha256,str)
          and HEX.fullmatch(e.independently_registered_sha256) and sha256(e.raw).hexdigest()==e.independently_registered_sha256,
          'GENESIS_INDEPENDENT_REVIEW_PIN_MISMATCH')
    x=json.loads(e.raw,object_pairs_hook=_unique)
    keys={'schema','config_hash','source_contract_sha256','instrument_id','source_id','source_snapshot_id',
          'market_as_of','decision_at','reviewed_at','official_inception_at','official_inception_url','official_inception_document_sha256',
          'independent_inception_review_reference','earlier_market_nonexistence_review_reference',
          'source_prefix_digests','source_availability_digests'}
    _need(type(x)is dict and ((set(x)==keys and x['schema']==SCHEMA) or
          (set(x)==keys|{'historical_calendar_sha256'} and x['schema']==NATIVE_SCHEMA and
           isinstance(x['historical_calendar_sha256'],str) and HEX.fullmatch(x['historical_calendar_sha256']))),
          'GENESIS_EXACT_REVIEW_SCOPE_INVALID')
    _need(all(isinstance(x[k],str) and HEX.fullmatch(x[k]) for k in ('config_hash','source_contract_sha256','official_inception_document_sha256')),
          'GENESIS_REVIEW_DIGEST_INVALID')
    _need(all(_ref(x[k]) for k in ('instrument_id','source_id','source_snapshot_id','independent_inception_review_reference','earlier_market_nonexistence_review_reference'))
          and (_official(x['official_inception_url']) if x['schema']==SCHEMA else _https_host(x['official_inception_url'])),'GENESIS_OFFICIAL_INCEPTION_AND_EARLIER_NONEXISTENCE_UNVERIFIED')
    inception,market,decision,reviewed=(_ts(x[k]) for k in ('official_inception_at','market_as_of','decision_at','reviewed_at'))
    _need(inception<market<=reviewed<=decision,'GENESIS_INCEPTION_OR_REVIEW_CLOCK_INVALID')
    for k in ('source_prefix_digests','source_availability_digests'):
        _need(type(x[k])is dict and set(x[k])==set(PERIODS) and all(isinstance(v,str) and HEX.fullmatch(v) for v in x[k].values()),
              'GENESIS_FOUR_PERIOD_SOURCE_DIGEST_SCOPE')
    return x

def _next(t,tf):
    if tf=='H4':return t+pd.Timedelta(hours=4)
    if tf=='D1':return t+pd.Timedelta(days=1)
    if tf=='W1':return t+pd.Timedelta(days=7)
    if tf=='MN':return t+pd.offsets.MonthBegin()
    raise ValueError('GENESIS_PERIOD_UNSUPPORTED')

def _warmup_bounds(frames,asset,inception,market):
    """Conservative frozen minimum-history bound, not source permission.

    Native H4 starts at the official first tradable instant's UTC containing
    bucket. A later first cache bar is not allowed. For each higher period
    use the earliest full UTC bucket supported by those native H4 bars:
    the existing exact H4 nesting gate cannot approve an upper interval
    whose leading raw H4s predate market inception. This is the original
    complete-source constraint, not a new listing/partial OHLC rule.
    """
    start=_ts(inception);market=_ts(market)
    h4start=start.floor('4h');day=h4start.floor('D')
    monday=day-pd.Timedelta(days=day.weekday())
    month=day.replace(day=1)
    floors={'H4':h4start,'D1':day,'W1':monday,'MN':month}
    first={tf:(t if t>=h4start else _next(t,tf)) for tf,t in floors.items()}
    _need(set(frames)==set(PERIODS) and set(asset.get('required_execution',()))<=set(('D1','H4'))
          and bool(asset.get('required_execution')),'GENESIS_FOUR_PERIOD_EXECUTION_SCOPE')
    minimum_ends={}
    for tf in PERIODS:
        f=frames[tf]
        _need(isinstance(f,pd.DataFrame) and isinstance(f.index,pd.DatetimeIndex) and f.index.tz is not None
              and f.index.is_unique and f.index.is_monotonic_increasing and len(f)>=MINIMUM[tf]
              and {'bar_start','bar_end','is_closed'}<=set(f),'GENESIS_COMPLETE_PREFIX_REQUIRED:'+tf)
        expected=first[tf]
        for idx,row in f.iterrows():
            nxt=_next(expected,tf)
            _need(_ts(row.bar_start)==expected and _ts(row.bar_end)==_ts(idx)==nxt
                  and row.is_closed in (True,1) and nxt<=market,'GENESIS_MISSING_INITIAL_OR_LATER_EXPECTED_BUCKET:'+tf)
            expected=nxt
        _need(_next(expected,tf)>market,'GENESIS_TAIL_BUCKET_MISSING:'+tf)
        minimum_ends[tf]=_ts(f.index[MINIMUM[tf]-1])
    # Any actual V2 role/source clock requires all four periods' frozen
    # minimum approved raw observations. The very first possible signal
    # still needs a preceding complete, qualified catalog; PINBAR/G need
    # prior1, engulfing prior2. Use the earliest possible bound, never TTL.
    warm=max(minimum_ends.values());out={}
    for tf in sorted(asset['required_execution']):
        f=frames[tf];j=int(f.index.searchsorted(warm,side='left'));i=j+1
        _need(j<len(f) and i<len(f),'GENESIS_NO_POST_WARMUP_SIGNAL_WINDOW:'+tf)
        out[tf]={'first_qualified_prior_index':j,'first_possible_signal_index':i,
                 'first_qualified_prior_close':_iso(f.index[j]),'first_possible_signal_close':_iso(f.index[i])}
    return {'native_first_possible_h4_start':_iso(h4start),'first_complete_period_start':{k:_iso(v)for k,v in first.items()},
            'warmup_complete_at':_iso(warm),'minimum_complete_at':{k:_iso(v)for k,v in minimum_ends.items()},
            'first_possible_signals':out}

def _native_warmup_bounds(frames,asset,inception,market,schedule):
    """A complete independently registered native inception calendar, never a cache-first inference."""
    from .formal_native_fx_calendar import exact_h4_nesting
    _need(schedule['coverage_start']==_ts(inception) and schedule['cutoff']==_ts(market)
          and exact_h4_nesting(frames,schedule),
          'GENESIS_NATIVE_INCEPTION_CALENDAR_OR_NESTING_UNVERIFIED')
    _need(bool(asset.get('required_execution')) and set(asset['required_execution'])<=set(('D1','H4')),
          'GENESIS_FOUR_PERIOD_EXECUTION_SCOPE')
    ends={}
    for tf in PERIODS:
        f=frames[tf]
        _need(len(f)>=MINIMUM[tf] and f.index.is_unique and f.index.is_monotonic_increasing
              and 'is_closed' in f and f.is_closed.isin((True,1)).all(),
              'GENESIS_NATIVE_COMPLETE_PREFIX_REQUIRED:'+tf)
        ends[tf]=_ts(f.index[MINIMUM[tf]-1])
    warm=max(ends.values());out={}
    for tf in sorted(asset['required_execution']):
        f=frames[tf];j=int(f.index.searchsorted(warm,side='left'));i=j+1
        _need(i<len(f),'GENESIS_NO_POST_WARMUP_SIGNAL_WINDOW:'+tf)
        out[tf]={'first_qualified_prior_index':j,'first_possible_signal_index':i,
                 'first_qualified_prior_close':_iso(f.index[j]),'first_possible_signal_close':_iso(f.index[i])}
    return {'native_first_possible_h4_start':_iso(schedule['rows']['H4'][0][0]),
            'first_complete_period_start':{k:_iso(schedule['rows'][k][0][0]) for k in PERIODS},
            'warmup_complete_at':_iso(warm),'minimum_complete_at':{k:_iso(v) for k,v in ends.items()},
            'first_possible_signals':out}

def rehearse_genesis_warmup(frames,asset,*,official_inception_at,market_as_of):
    """Math component on deterministic fixtures; cannot assert actual seed."""
    try:return {'status':'GENESIS_SYNTHETIC_WARMUP_BOUND_ONLY','source_authority_verified':False,
                'initial_active_seed_verified':False,'M5':'LOCKED',**_warmup_bounds(frames,asset,official_inception_at,market_as_of)}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError) as ex:
        return {'status':'GENESIS_WARMUP_BOUND_UNVERIFIED','reason':str(ex),'source_authority_verified':False,'initial_active_seed_verified':False,'M5':'LOCKED'}

def verify_actual_official_genesis(request,evidence,*,native_calendar=None):
    """Independently reopen exact canonical approved RAW source from inception.

    On success this proves the no-formal-event *pre-warmup boundary*, not a
    current empty inventory. Every later possible signal through the current
    scope still must be recomputed; an old unresolved path cannot be dropped.
    """
    def blocked(reason):return {'status':reason,'source_authority_verified':False,'initial_pre_warmup_seed_verified':False,
                                'initial_active_seed_verified':False,'M5':'LOCKED'}
    try:
        _need(type(request)is ActualAttentionRequest,'GENESIS_ACTUAL_SOURCE_REQUEST_REQUIRED');x=_parse(evidence)
        market,decision=_ts(request.market_as_of),_ts(request.decision_at);start=_ts(x['official_inception_at'])
        _need((x['source_snapshot_id'],x['instrument_id'])==(request.snapshot_id,request.instrument_id)
              and _ts(x['market_as_of'])==market and _ts(x['decision_at'])==decision and decision<=pd.Timestamp.now(tz='UTC'),
              'GENESIS_ACTUAL_SOURCE_SCOPE_OR_DECISION_MISMATCH')
        config=load_config();matrix=load_matrix();_need(x['config_hash']==digest([*config,matrix]),'GENESIS_CANONICAL_CONFIG_MISMATCH')
        assets=[a for a in config[0]['instruments'] if a['instrument_id']==request.instrument_id]
        native=x['schema']==NATIVE_SCHEMA
        _need(len(assets)==1 and ((not native and native_calendar is None and assets[0].get('asset_class')=='CRYPTO_SPOT' and x['source_id']=='binance_spot_rest')
          or (native and assets[0].get('asset_class')=='FX' and native_calendar is not None)),
          'GENESIS_EXISTING_OFFICIAL_SOURCE_INCEPTION_UNSUPPORTED')
        # A new FX calendar cannot itself create a rights grant, nor may its
        # first cache row be construed as a market's earlier nonexistence.
        frames,source,contract=_approved_current_source(request,market,decision,lambda *a,**k:None,native_calendar=native_calendar)
        _need(source==x['source_id'] and x['source_contract_sha256']==digest(contract)
              and x['official_inception_url']!=contract.get('official_reference'),
              'GENESIS_EXACT_APPROVED_SOURCE_INCEPTION_CONTRACT_MISMATCH')
        _need(historical_prefix_digests(frames,market)==x['source_prefix_digests']
              and _availability_digests(frames,market,decision)==x['source_availability_digests'],
              'GENESIS_ACTUAL_COMPLETE_SOURCE_OR_REVISION_OR_NESTING_UNVERIFIED')
        if native:
            from .formal_native_fx_calendar import parse_registered
            _need(contract.get('contract_version')=='V2_PINNED_NATIVE_FX_CALENDAR_V1'
                  and _https_host(x['official_inception_url'])==_https_host(contract.get('official_reference'))
                  and x['historical_calendar_sha256']==native_calendar.independently_registered_sha256,
                  'GENESIS_NATIVE_OFFICIAL_REVIEW_OR_CALENDAR_MISMATCH')
            schedule=parse_registered(native_calendar,asset=assets[0],source_id=source,config=config,matrix=matrix,
                                      snapshot_id=request.snapshot_id,market=market,decision=decision)
            bounds=_native_warmup_bounds(frames,assets[0],start,market,schedule)
        else:
            _need(contract.get('contract_version')=='BINANCE_SPOT_REST_DEFAULT_UTC_BOUNDARIES_V1'
                  and _utc_nested_prefix_receipt(frames,market,decision,request.instrument_id,source)['verified'] is True,
                  'GENESIS_ACTUAL_COMPLETE_SOURCE_OR_REVISION_OR_NESTING_UNVERIFIED')
            bounds=_warmup_bounds(frames,assets[0],start,market)
        return {'status':'ACTUAL_OFFICIAL_GENESIS_PRE_WARMUP_BOUND_VERIFIED','source_authority_verified':True,
                'initial_pre_warmup_seed_verified':True,'initial_active_seed_verified':False,
                'initial_pre_warmup_active_event_ids':[],'review_sha256':evidence.independently_registered_sha256,
                'market_as_of':_iso(market),'decision_at':_iso(decision),'official_inception_at':_iso(start),
                'source_prefix_digests':x['source_prefix_digests'],'source_availability_digests':x['source_availability_digests'],
                'M5':'LOCKED',**bounds}
    except Blocked as ex:return blocked(str(ex).split(':',1)[0])
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,OSError,sqlite3.Error) as ex:
        return blocked(str(ex) if type(ex)is ValueError and re.fullmatch('[A-Z0-9_:]+',str(ex)) else 'GENESIS_EVIDENCE_UNVERIFIED')
