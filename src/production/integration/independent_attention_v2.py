"""Private current Attention calculation independent of PA/G/RR/lifecycle.

Existing original Attention kernel and rank_boards are authoritative. The
narrow reviewed original horizontal universe has exact T inputs; V2
obstacle transport lacks original region existence/last-test T proof and
cannot silently recalculate a new first-recognized date. V2 still exposes
exact source R and independently reviewed RAW-member distance diagnostics,
not a full score/board. No provider requests, no public data, no A promotion.
"""
from dataclasses import dataclass
from contextlib import closing
import json,sqlite3,math
import pandas as pd
from src.production.structure import (WEIGHTS,compute_indicators,production_pivots,direction_and_R,
    attention_score,position_C)
from src.production.integration.pa_adapter import SnapshotClockEvidence,verify_snapshot_clock
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source,_safe_db_path
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.decisions import rank_boards
from src.production.data.pipeline import load_config

@dataclass(frozen=True)
class CurrentAttentionInput:
    source:ActualAttentionRequest
    freshness:object
    clock:object
    independently_registered_legacy_review_sha256:str|None=None
    native_calendar:object|None=None

def _utc(x):
    t=pd.Timestamp(x)
    if pd.isna(t) or t.tz is None:raise ValueError('ATTENTION_CLOCK_UNAWARE')
    return t.tz_convert('UTC')
def _unknown(reason):
    return {'schema':'GDT_INDEPENDENT_CURRENT_ATTENTION_V2','status':'UNKNOWN','reason':reason,'M5':'LOCKED',
            'actual_source_verified':False,'attention':None,'full_attention_verified':False,
            'rank_row':None,'formal_trade_eligible':None,'formal_net_RR':None,'actual_fill':None}
def _periods(frames):
    """Original period R/ATR/price only; no redundant PA/G or geometry scan."""
    out={}
    for tf,f in frames.items():
        ind=compute_indicators(f);pivots=production_pivots(f,tf)
        atr=float(ind.atr20.iloc[-1]) if len(f) else None
        out[tf]={**direction_and_R(f,pivots,ind),'atr20':atr if atr is not None and math.isfinite(atr) else None,
                'current_price':float(f.close.iloc[-1]) if len(f) else None}
    return out
def _legacy_result(zones,periods,frames,asset,screen_eligible,*,actual):
    grouped={tf:tuple(z for z in zones if z.timeframe==tf) for tf in WEIGHTS}
    att=attention_score(periods,grouped,frames,is_yield=asset['asset_class'].upper() in ('YIELD','TREASURY_YIELD'))
    complete=att['score'] is not None
    parents=[z for z in zones if z.timeframe in ('MN','W1') and z.active and z.role_status=='VALID']
    watch=bool(complete and screen_eligible is True and parents)
    row=None
    if watch:
        row={'instrument_id':asset['instrument_id'],'symbol':asset['symbol'],'pool':asset['pool'],
             'attention':att['score'],'structure_qualified':True,'zone_valid':True,'structure_state':'WATCH',
             'eligible':None,'formal_status':'UNKNOWN','display_plan':None}
        for k in ('premium_pct','comparable_valuation_verified'):
            if k in asset:row[k]=asset[k]
    return {**_unknown('ORIGINAL_C_T_R_COMPLETE' if complete else 'ORIGINAL_C_T_R_COMPONENT_MISSING'),
            'status':'ACTUAL_ATTENTION_VERIFIED' if complete and actual else 'SYNTHETIC_ATTENTION_REHEARSED' if complete else 'PARTIAL_ATTENTION_UNKNOWN',
            'actual_source_verified':actual,'full_attention_verified':bool(complete and actual),
            'attention':att['score'] if actual else None,'synthetic_attention':att['score'] if not actual else None,
            'components':att,'rank_row':row if actual else None,'synthetic_rank_row':row if not actual else None}

def rehearse_original_attention(frames,zones,asset,*,screen_eligible):
    """Pure fixture lane, explicitly not actual market authority."""
    if not str(asset.get('instrument_id','')).startswith('SYNTHETIC'):
        return _unknown('SYNTHETIC_SCOPE_REQUIRED')
    return _legacy_result(zones,_periods(frames),frames,asset,screen_eligible,actual=False)

def _metadata(request):
    # Read source metadata from same approved snapshot (the current source
    # resolver already validates exact configuration, manifest and raw IDs).
    path=_safe_db_path(request.db_path,create=False)
    if path is None:raise ValueError('ATTENTION_SOURCE_DB_UNAVAILABLE')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        row=db.execute('SELECT manifest_json FROM snapshots WHERE snapshot_id=?',(request.snapshot_id,)).fetchone()
    return next(a for a in json.loads(row[0])['assets'] if a['instrument_id']==request.instrument_id)

def _actual_legacy(inp,frames,asset,market,decision,periods):
    c=inp.clock;claim=c.snapshot
    pin=inp.independently_registered_legacy_review_sha256
    if not isinstance(pin,str) or len(pin)!=64 or pin!=claim.evidence_reference:
        return _unknown('ATTENTION_LEGACY_INDEPENDENT_REVIEW_PIN_MISSING')
    proof=json.loads(claim.proof_manifest)
    if proof.get('impulse_completion_scope')!='NO_RAW_IMPULSE_THRESHOLD_CANDIDATES':
        return _unknown('ATTENTION_LEGACY_NONACTUAL_OR_INCOMPLETE_REVIEW')
    for group in ('chronology','methods','zones'):
        if not isinstance(proof.get(group),list) or any(not isinstance(r.get('reference'),str)
            or not r['reference'].strip() or r['reference'].upper().startswith(('SYNTHETIC','MOCK','FIXTURE')) for r in proof[group]):
            return _unknown('ATTENTION_LEGACY_INDEPENDENT_REFERENCES_UNVERIFIED')
    s=verify_snapshot_clock(c,frames,snapshot_id=inp.source.snapshot_id,instrument_id=inp.source.instrument_id,
            timeframe=inp.source.execution_tf,market_as_of=market,latest_decision_at=decision,require_obstacle_set=False)
    if s is None or not s.structure_verified or set(s.prefix_digests)!=set(frames):
        return _unknown('ATTENTION_ORIGINAL_REVIEWED_CLOCK_UNVERIFIED')
    # Current freshness independently certifies latest closed bar; compare
    # actual source and original R direction recomputation.
    if dict(s.prefix_digests)!=historical_prefix_digests(frames,market) or any(periods[k]['direction']!=v for k,v in s.direction_by_tf.items()):
        return _unknown('ATTENTION_CURRENT_SOURCE_OR_DIRECTION_MISMATCH')
    return _legacy_result(s.zones,periods,frames,asset,s.screen_eligible,actual=True)

def _actual_v2(inp,frames,asset,market,decision,periods):
    c=inp.clock;r=c.universe.root
    if (str(c.db_path)!=str(inp.source.db_path) or (c.source_snapshot_id or r.snapshot_id)!=inp.source.snapshot_id
        or c.native_calendar!=inp.native_calendar):return _unknown('ATTENTION_V2_SOURCE_OR_CALENDAR_MISMATCH')
    s=verify_actual_clock(c,frames,snapshot_id=r.snapshot_id,instrument_id=inp.source.instrument_id,
            timeframe=inp.source.execution_tf,market_as_of=market,latest_decision_at=decision)
    if s is None:return _unknown('ATTENTION_V2_ACTUAL_ROLE_REGISTRY_UNVERIFIED')
    # V2 reviewed raw member zones are not reviewed fused Attention regions.
    # Report C only as nearest RAW geometry diagnostic (no full C authority),
    # exact source-derived original R and no synthesized T or overall score.
    diagnostic={}
    for tf,w in WEIGHTS.items():
        if not w:continue
        p=periods[tf];zs=[z for z in s.zones if z.timeframe==tf and z.active and z.kind in ('support','resistance')]
        near=min(zs,key=lambda z:(max(0,z.zone_lower-p['current_price'],p['current_price']-z.zone_upper),z.zone_id)) if zs else None
        diagnostic[tf]={'C':None,'T':None,'R':p['R'],'S':None,'raw_member_distance_diagnostic':
            position_C(near,p['current_price'],p['atr20'],is_yield=asset['asset_class'].upper() in ('YIELD','TREASURY_YIELD')) if near else None}
    return {**_unknown('V2_ORIGINAL_REVIEWED_FUSED_T_AGE_AND_REACTION_TRANSPORT_MISSING'),
            'actual_source_verified':True,'status':'ACTUAL_PARTIAL_ATTENTION_COMPONENTS','period_scores':diagnostic}

def compute_actual_attention(inp,*,source_receipts=None):
    """Fresh actual market/clock independently; no quote, RR or strategy scan."""
    try:
        if type(inp)is not CurrentAttentionInput or type(inp.source)is not ActualAttentionRequest or type(inp.clock) not in (SnapshotClockEvidence,V2SnapshotClockEvidence):
            return _unknown('ATTENTION_TYPED_CURRENT_INPUT_REQUIRED')
        from src.production.structure.formal_current_freshness import verify_actual_current_freshness,parse_registered
        from src.production.structure.formal_replay import _availability_digests
        req=inp.source;market,decision=_utc(req.market_as_of),_utc(req.decision_at)
        fresh=verify_actual_current_freshness(req,inp.freshness,native_calendar=inp.native_calendar)
        if source_receipts is not None:
            from .current_source_report_freshness import _receipt
            source_receipts.append(_receipt(req,inp.freshness,inp.native_calendar,fresh))
        if fresh.get('source_authority_verified') is not True or fresh.get('actual_latest_market_verified') is not True:
            return _unknown('ATTENTION_CURRENT_ACTUAL_FRESHNESS_UNVERIFIED')
        frames,source,_=_approved_current_source(req,market,decision,lambda *a,**k:None,native_calendar=inp.native_calendar)
        if set(frames)!=set(WEIGHTS):return _unknown('ATTENTION_EXACT_FOUR_PERIOD_SCOPE_REQUIRED')
        # The actual freshness proof and independently re-read source must
        # refer to the identical data, not a revision between readbacks.
        binding=parse_registered(inp.freshness)
        if (binding['source_id']!=source or binding['source_prefix_digests']!=historical_prefix_digests(frames,market)
            or binding['source_availability_digests']!=_availability_digests(frames,market,decision)):
            return _unknown('ATTENTION_FRESHNESS_SOURCE_REVISIONS_CHANGED')
        asset=_metadata(req);periods=_periods(frames)
        result=_actual_legacy(inp,frames,asset,market,decision,periods) if type(inp.clock)is SnapshotClockEvidence else _actual_v2(inp,frames,asset,market,decision,periods)
        # Independently reconciled today's raw source is sufficient to
        # prospectively observe raw versions. It does not certify V2 role,
        # T/Attention, full inventory, or any trade decision.
        return {**result,'actual_current_source_reconciled':True,'market_as_of':market.isoformat(),'decision_at':decision.isoformat()}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,StopIteration,OSError,sqlite3.Error,ImportError):
        return _unknown('ATTENTION_ACTUAL_SOURCE_OR_PROOF_MALFORMED')

def compute_actual_attention_boards(inputs,*,source_receipts=None):
    """Rank only directly recomputed actual rows, disclose incomplete roster."""
    requested=tuple(inputs);known=set();duplicates=set();out=[]
    for inp in requested:
        iid=inp.source.instrument_id if type(inp)is CurrentAttentionInput and type(inp.source)is ActualAttentionRequest else None
        if iid in known:duplicates.add(iid)
        else:known.add(iid);out.append((iid,compute_actual_attention(inp,source_receipts=source_receipts) if source_receipts is not None else compute_actual_attention(inp)))
    rows=[r['rank_row'] for iid,r in out if iid not in duplicates and r.get('full_attention_verified') is True and r.get('rank_row')]
    boards=rank_boards(rows)['boards']
    expected={a['instrument_id'] for a in load_config()[0]['instruments'] if a['pool'] in ('global','etf')}
    complete={iid for iid,r in out if iid not in duplicates and r.get('full_attention_verified') is True}
    return {'schema':'GDT_PRIVATE_INDEPENDENT_ATTENTION_BOARDS_V2','M5':'LOCKED',
            'coverage':'FULL' if expected<=complete else 'PARTIAL_VERIFIED_SUBSET' if complete else 'UNKNOWN',
            'expected_asset_count':len(expected),'verified_asset_count':len(expected&complete),'requested_asset_count':len(known),
            'global_attention':boards['global_attention'],'etf_attention':boards['etf_attention'],
            'per_asset':[{**r,'instrument_id':iid} for iid,r in out],'formal_trade_eligible':None}
