"""Actual complete-bar freshness at the consuming decision, not a historical cutoff.

No provider query, source grant, or substitute quote. An independently registered
calendar/source-status review binds exact immutable approved source bytes and
covers the tail after its last bar. The pure schedule component never is formal
source authority. Publication delay (legal latest available, not latest closed)
remains separate from market-current qualification.
"""
from dataclasses import dataclass
from hashlib import sha256
import json,sqlite3,re
from urllib.parse import urlsplit
import pandas as pd
from src.production.data.storage import digest
from src.production.data.pipeline import load_config
from src.production.data.entitlements import load_matrix
from src.production.integration.pa_adapter import historical_prefix_digests
from .formal_replay import _availability_digests
from .formal_obstacle_v2_source import (ActualAttentionRequest,_approved_current_source,
    _utc_nested_prefix_receipt,Blocked)

PERIODS=('MN','W1','D1','H4')
SCHEMA='GDT_V2_INDEPENDENT_CURRENT_FRESHNESS_V1'
MAX_BYTES=8*1024*1024
HEX=re.compile(r'[0-9a-f]{64}\Z')

@dataclass(frozen=True)
class CurrentFreshnessEvidence:
    raw:bytes
    independently_registered_sha256:str

def need(ok,reason):
    if not ok:raise ValueError(reason)
def clock(x):
    need(isinstance(x,str) or isinstance(x,pd.Timestamp),'CURRENT_CLOCK_TYPE')
    t=pd.Timestamp(x);need(not pd.isna(t) and t.tzinfo is not None,'CURRENT_CLOCK_AWARE');return t.tz_convert('UTC')
def _ts(x):
    t=pd.Timestamp(x);need(not pd.isna(t) and t.tzinfo is not None,'CURRENT_CLOCK_AWARE');return t.tz_convert('UTC')
def ref(x):return isinstance(x,str) and 0<len(x.strip())<=512 and not x.upper().startswith(('SYNTHETIC','MOCK','FIXTURE'))
def official(x):
    try:
        u=urlsplit(x);return u.scheme=='https' and bool(u.hostname) and u.username is None and u.password is None
    except (TypeError,ValueError,AttributeError):return False

def _unique(pairs):
    d={}
    for k,v in pairs:need(k not in d,'CURRENT_DUPLICATE_JSON_KEY');d[k]=v
    return d

def parse_registered(evidence):
    need(type(evidence)is CurrentFreshnessEvidence,'CURRENT_FRESHNESS_NOT_INDEPENDENTLY_REGISTERED')
    need(type(evidence.raw)is bytes and 0<len(evidence.raw)<=MAX_BYTES and isinstance(evidence.independently_registered_sha256,str) and HEX.fullmatch(evidence.independently_registered_sha256) and sha256(evidence.raw).hexdigest()==evidence.independently_registered_sha256,'CURRENT_FRESHNESS_TRUST_PIN_MISMATCH')
    x=json.loads(evidence.raw,object_pairs_hook=_unique)
    keys={'schema','config_hash','source_contract_sha256','source_snapshot_id','instrument_id','source_id','market_as_of','analysis_at','reviewed_at','independent_review_reference','official_calendar_url','official_publication_url','historical_calendar_sha256','source_prefix_digests','source_availability_digests','periods'}
    need(type(x)is dict and set(x)==keys and x['schema']==SCHEMA,'CURRENT_FRESHNESS_SCHEMA_INVALID')
    need(all(isinstance(x[k],str) and HEX.fullmatch(x[k]) for k in ('config_hash','source_contract_sha256')),'CURRENT_CONFIG_PIN_INVALID')
    need(all(ref(x[k])for k in ('instrument_id','source_id','source_snapshot_id','independent_review_reference')),'CURRENT_REVIEW_SCOPE_REFERENCE_INVALID')
    need(all(official(x[k])for k in ('official_calendar_url','official_publication_url')),'CURRENT_SOURCE_OFFICIAL_REFERENCE_MISSING')
    need(x['historical_calendar_sha256'] is None or isinstance(x['historical_calendar_sha256'],str) and HEX.fullmatch(x['historical_calendar_sha256']),'CURRENT_HISTORICAL_CALENDAR_PIN_INVALID')
    market,decision=clock(x['market_as_of']),clock(x['analysis_at'])
    need(market<=decision==clock(x['reviewed_at']),'CURRENT_REVIEW_NOT_AT_ANALYSIS_CLOCK')
    for k in ('source_prefix_digests','source_availability_digests'):
        need(type(x[k])is dict and set(x[k])==set(PERIODS) and all(isinstance(v,str) and HEX.fullmatch(v)for v in x[k].values()),'CURRENT_EXACT_SOURCE_DIGEST_SCOPE')
    need(type(x['periods'])is dict and set(x['periods'])==set(PERIODS),'CURRENT_TAIL_PERIOD_SCOPE')
    return x

def crypto_next(t,tf):
    t=_ts(t)
    if tf=='H4':need(t==t.floor('4h'),'CURRENT_CRYPTO_BOUNDARY');return t+pd.Timedelta(hours=4)
    if tf=='D1':need(t==t.floor('D'),'CURRENT_CRYPTO_BOUNDARY');return t+pd.Timedelta(days=1)
    if tf=='W1':need(t==t.floor('D') and t.weekday()==0,'CURRENT_CRYPTO_BOUNDARY');return t+pd.Timedelta(days=7)
    if tf=='MN':need(t==t.floor('D') and t.day==1,'CURRENT_CRYPTO_BOUNDARY');return t+pd.offsets.MonthBegin()
    raise ValueError('CURRENT_PERIOD_INVALID')

def _tail_component(x,*,last_observed,market,decision,contract):
    """Validate the independent review's tail; never grants formal authority.

    Every instant after last observed close until decision is explicitly
    covered by an interval; missing gaps default to UNKNOWN. Future tails may
    contain only the final interval intersecting decision, not more schedule.
    """
    need(set(last_observed)==set(PERIODS),'CURRENT_LAST_OBSERVED_SCOPE')
    kind=contract.get('contract_version');crypto=kind=='BINANCE_SPOT_REST_DEFAULT_UTC_BOUNDARIES_V1'
    need(crypto or kind=='V2_PINNED_NATIVE_FX_CALENDAR_V1','CURRENT_UNSUPPORTED_CANONICAL_SOURCE')
    market,decision=_ts(market),_ts(decision)
    need(clock(x['market_as_of'])==market and clock(x['analysis_at'])==decision,'CURRENT_TAIL_CLOCK_MISMATCH')
    out={}
    for tf in PERIODS:
        p=x['periods'][tf];need(type(p)is dict and set(p)=={'last_observed_close','revision_review_reference','tail'},'CURRENT_TAIL_SHAPE')
        need(ref(p['revision_review_reference']),'CURRENT_REVISION_REVIEW_REFERENCE_MISSING')
        last=_ts(last_observed[tf]);need(last==clock(p['last_observed_close'])<=market<=decision,'CURRENT_LAST_OBSERVED_MISMATCH')
        rr=p['tail'];need(type(rr)is list and len(rr)<=200000,'CURRENT_TAIL_LIMIT')
        cursor=last;missing=0;pending=0;closed=False;forming=False
        for row in rr:
            need(type(row)is dict and set(row)=={'start','end','kind','due_at','publication_status','reference'},'CURRENT_TAIL_ROW_SHAPE')
            a,b=clock(row['start']),clock(row['end']);need(a==cursor and a<b and a<decision and ref(row['reference']),'CURRENT_TAIL_GAP_OVERLAP_OR_REFERENCE')
            if row['kind']=='CLOSED':
                need(not crypto and row['due_at'] is None and row['publication_status']=='NOT_APPLICABLE','CURRENT_UNVERIFIED_CLOSURE')
                closed=a<=decision<=b;forming=False
            else:
                need(row['kind']=='BAR','CURRENT_TAIL_KIND')
                if crypto:need(b==crypto_next(a,tf),'CURRENT_CRYPTO_EXPECTED_INTERVAL_MISMATCH')
                due=clock(row['due_at']);need(b<=due,'CURRENT_PUBLICATION_DUE_BEFORE_BAR_CLOSE')
                status=row['publication_status']
                if b>decision:
                    need(status=='FORMING','CURRENT_FORMING_STATUS_MISMATCH');forming=True;closed=False
                elif b<=market:
                    # The historical source approval includes every expected
                    # complete bar through its market cutoff, not pending ones.
                    raise ValueError('CURRENT_TAIL_CONTRADICTS_APPROVED_HISTORICAL_PREFIX')
                else:
                    need(status in ('PENDING_PUBLICATION','PUBLISHED','MISSING_OR_UNKNOWN'),'CURRENT_COMPLETE_BAR_STATUS_INVALID')
                    if status=='PENDING_PUBLICATION' and decision<due:pending+=1
                    else:missing+=1
                    forming=False;closed=False
            cursor=b
        need(cursor>=decision and (last<decision or not rr),'CURRENT_TAIL_NOT_COVERED_TO_DECISION')
        disposition=('MISSING_EXPECTED_COMPLETE_BAR' if missing else 'EXPECTED_PUBLICATION_DELAY' if pending else 'CLOSED_LATEST_COMPLETE' if closed else 'FORMING_NEXT_LATEST_COMPLETE' if forming else 'LATEST_COMPLETE_AT_DECISION')
        out[tf]={'status':disposition,'last_observed_close':last.isoformat(),'missing_due_or_published_count':missing,'reviewed_pending_publication_count':pending}
    missing=any(p['missing_due_or_published_count'] for p in out.values());delay=any(p['reviewed_pending_publication_count'] for p in out.values())
    return {'status':'MISSING_EXPECTED_COMPLETE_BAR' if missing else 'EXPECTED_PUBLICATION_DELAY' if delay else 'LATEST_COMPLETE_SUPPORTED_BY_CURRENT_REVIEW',
            'periods':out,'latest_legal_available_supported':not missing,'latest_complete_supported':not missing and not delay,'source_authority_verified':False,'actual_latest_market_verified':None,'M5':'LOCKED'}

def verify_schedule_component(evidence,*,last_observed,market,decision,contract):
    """Synthetic/isolated schedule check; explicitly never actual market proof."""
    try:return _tail_component(parse_registered(evidence),last_observed=last_observed,market=market,decision=decision,contract=contract)
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):return {'status':'CURRENT_SCHEDULE_COMPONENT_UNKNOWN','source_authority_verified':False,'actual_latest_market_verified':None,'M5':'LOCKED'}

def verify_actual_current_freshness(request,evidence,*,native_calendar=None):
    """Reopen actual approved source, validate current independent tail/revision review.

    Input bytes/pins are restricted and independently registered by the normal
    private runtime. No caller frames/candidate `_fresh=true` accepted. Actual
    reference strings in the registered review refer to independent source
    status/catalog evidence, not a synthetic fixture or new permission.
    """
    def blocked(reason):return {'status':reason,'source_authority_verified':False,'actual_latest_market_verified':None,'latest_legal_available_verified':None,'M5':'LOCKED'}
    try:
        need(type(request)is ActualAttentionRequest,'CURRENT_ACTUAL_SOURCE_REQUEST_REQUIRED');x=parse_registered(evidence)
        market,decision=_ts(request.market_as_of),_ts(request.decision_at)
        need(market<=decision<=pd.Timestamp.now(tz='UTC'),'CURRENT_ACTUAL_CLOCK_FUTURE_OR_INVERTED')
        need((x['source_snapshot_id'],x['instrument_id'])==(request.snapshot_id,request.instrument_id) and clock(x['market_as_of'])==market and clock(x['analysis_at'])==decision,'CURRENT_REQUEST_SCOPE_MISMATCH')
        config=load_config();matrix=load_matrix();need(x['config_hash']==digest([*config,matrix]),'CURRENT_SOURCE_CONFIG_MISMATCH')
        calendar_sha=None if native_calendar is None else native_calendar.independently_registered_sha256
        need(x['historical_calendar_sha256']==calendar_sha,'CURRENT_HISTORICAL_CALENDAR_PIN_MISMATCH')
        frames,source,contract=_approved_current_source(request,market,decision,lambda *a,**kw:None,native_calendar=native_calendar)
        need(source==x['source_id'] and x['source_contract_sha256']==digest(contract) and x['official_calendar_url']==contract.get('official_reference'),'CURRENT_SOURCE_CONTRACT_MISMATCH')
        if native_calendar is None:
            need(_utc_nested_prefix_receipt(frames,market,decision,request.instrument_id,source)['verified'] is True,'CURRENT_EXACT_SOURCE_NESTING_UNVERIFIED')
        # Existing native admission route independently validates exact scheduled H4 nesting.
        need(set(frames)==set(PERIODS) and all(not f.empty for f in frames.values()),'CURRENT_APPROVED_PERIOD_SCOPE')
        need(historical_prefix_digests(frames,market)==x['source_prefix_digests'] and _availability_digests(frames,market,decision)==x['source_availability_digests'],'CURRENT_EXACT_SOURCE_REVISION_OR_PREFIX_MISMATCH')
        tail=_tail_component(x,last_observed={k:f.index[-1]for k,f in frames.items()},market=market,decision=decision,contract=contract)
        return {**tail,'source_authority_verified':True,'latest_legal_available_verified':True if tail['latest_legal_available_supported'] else None,
                'actual_latest_market_verified':True if tail['latest_complete_supported'] else None,'analysis_at':decision.isoformat(),'market_as_of':market.isoformat(),'review_sha256':evidence.independently_registered_sha256}
    except Blocked as e:return blocked(str(e).split(':',1)[0])
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,sqlite3.Error,OSError) as e:
        return blocked(str(e) if type(e)is ValueError and re.fullmatch('[A-Z0-9_]+',str(e)) else 'CURRENT_FRESHNESS_EVIDENCE_UNKNOWN')
