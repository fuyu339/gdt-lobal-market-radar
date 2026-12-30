"""Shared V2 -> frozen PA/G execution archive entry.

Synthetic rehearsals use the same typed transport. Actual admission independently
re-reads the V2 source/registry and requires the actual frozen adapter to verify
the *identical* complete typed obstacle archive. Candidate registry completeness
alone is not historical clock authority. V1 is not widened; nonhorizontal actual archives require the separate,
independently reviewed actual V2 snapshot verifier.
"""
from dataclasses import replace
import sqlite3
import pandas as pd
from src.production.structure.formal_obstacle_v2 import Universe,PERIODS,verify,_rows,_time
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.pa_adapter import HistoricalPAEvidence,historical_prefix_digests,evaluate_pa_adapter
from src.production.integration.g_adapter import GAdapterInput,prefix_digest,run_g_adapter
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.pa import ObstacleEvidence
from src.production.g import Obstacle

def _blocked(reason):return {'status':'UNKNOWN','reason':reason,'formal_net_RR':None,'formal_trade_eligible':None,'source_authority_verified':False,'M5':'LOCKED','kernel_result':None,'formal_paths':{}}

def _root(u,frames,synthetic):
    if type(synthetic) is not bool or type(u)is not Universe or u.root.lane!=('SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY'):raise ValueError('V2_ACTUAL_REGISTRY_AUTHORITY_NOT_ESTABLISHED')
    ok,reason=verify(u)
    if not ok:raise ValueError(reason)
    r=u.root;t=_time(r.market_as_of)
    if set(frames)!=set(PERIODS) or historical_prefix_digests(frames,t)!=dict(r.prefix_digests):raise ValueError('V2_EXACT_SOURCE_PREFIX_MISMATCH')
    used={k:f.loc[f.index<=t]for k,f in frames.items()}
    if _availability_digests(used,t,_time(r.decision_at))!=dict(r.availability_digests):raise ValueError('V2_EXACT_AVAILABILITY_PREFIX_MISMATCH')
    return r,t

def _quote(q,c,synthetic):
    lane='SYNTHETIC' if synthetic else 'ACTUAL'
    if (type(q)is not QuoteArchiveInput or type(c)is not TimedCostInput or q.evidence_kind!=lane or c.basis.evidence_kind!=lane):raise ValueError('V2_TYPED_QUOTE_COST_LANE_REQUIRED')


def _actual_readback(u,frames,clock,db_path,registry_scope):
    # Independently re-read source and the complete separately reviewed
    # actual V2 clock; the frozen adapter independently repeats its gates.
    from .formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
    if type(clock)is not V2SnapshotClockEvidence or clock.universe!=u or clock.db_path!=db_path or clock.registry_scope!=registry_scope:
        raise ValueError('V2_ACTUAL_TYPED_SOURCE_REGISTRY_CLOCK_REQUIRED')
    r=u.root
    snapshot=verify_actual_clock(clock,frames,snapshot_id=r.snapshot_id,instrument_id=r.instrument_id,
            timeframe=r.execution_timeframe,market_as_of=r.market_as_of,latest_decision_at=clock.decision_at)
    if snapshot is None:raise ValueError('V2_ACTUAL_INDEPENDENT_COMPLETE_REVIEW_UNAVAILABLE')
    return snapshot



def _actual_current_source(r,frames,db_path,source_snapshot_id,market,as_of,native_calendar=None):
    """Bind later/current bars too, not just the frozen signal prefix."""
    from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source
    try:
        market=_time(market);cutoff=_time(as_of)
        if market>cutoff or cutoff>pd.Timestamp.now(tz='UTC'):
            raise ValueError('V2_ACTUAL_CURRENT_MARKET_OR_DECISION_INVALID')
        request=ActualAttentionRequest(db_path,source_snapshot_id or r.snapshot_id,r.instrument_id,r.execution_timeframe,market,cutoff)
        approved,_,_=_approved_current_source(request,market,cutoff,lambda *a,**k:None,**({} if native_calendar is None else {'native_calendar':native_calendar}))
        if (set(approved)!=set(frames) or any(not f.equals(approved[k]) for k,f in frames.items())):
            raise ValueError('V2_ACTUAL_CURRENT_SOURCE_FRAME_MISMATCH')
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,OSError,sqlite3.Error):
        raise ValueError('V2_ACTUAL_CURRENT_SOURCE_READBACK_UNVERIFIED') from None


def _completed(u,result,synthetic,formal_paths,count):
    return {**_blocked('V2_SYNTHETIC_FROZEN_KERNEL_ONLY' if synthetic else 'V2_ACTUAL_TYPED_KERNEL_RUN'),
            'status':'SYNTHETIC_KERNEL_RUN' if synthetic else 'ACTUAL_KERNEL_RUN',
            'universe_digest':u.proof_digest,'obstacle_count':count,'kernel_result':result,
            'source_authority_verified':not synthetic,
            'formal_paths':formal_paths}


def _verified_paths(plans,synthetic):
    from .formal_rr_join import verify_join_for_plan
    rows={}
    for p in plans:
        receipt=p.get('formal_path_rr_evidence')
        v=verify_join_for_plan(p,allow_synthetic=synthetic)
        if not synthetic and v.get('receipt_verified') is True and v.get('classification') in ('QUALIFIED','PROVED_NEGATIVE'):
            rows[p['path_id']]={'classification':v['classification'],'formal_net_RR':receipt['formal_net_RR'],
                  'formal_rr_pass':v['gate'],'receipt_sha256':receipt['receipt_sha256'],
                  'event_id':p['event_id'],'snapshot_id':p['snapshot_id'],'zone_id':p['zone_id'],
                  'instrument_id':p['instrument_id'],'timeframe':p['timeframe'],'direction':p['direction'],
                  'entry':p.get('entry'),'stop':p.get('stop'),'target':p.get('target'),'first_obstacle_id':p.get('first_obstacle_id'),
                  'rr_plan':p.get('rr_plan'),'rr_current':p.get('rr_current'),'formal_trade_eligible':None}
        elif synthetic:
            # Never transport a synthetic RR into an actual field.
            rows[p['path_id']]={'classification':'UNKNOWN','formal_net_RR':None,
                  'formal_rr_pass':None,'formal_trade_eligible':None,
                  'synthetic_classification':v.get('synthetic_classification'),
                  'synthetic_net_RR':receipt.get('synthetic_net_RR') if isinstance(receipt,dict) and v.get('receipt_verified') is True else None}
    return rows

def _origin(u,zone_id,version,bounds,role,stars,period,freeze_at):
    x=next((v for v in u.members if v.stable_id==zone_id),None)
    if (x is None or x.version!=version or x.bounds!=bounds or x.role!=role or x.stars!=stars or x.period!=period or _time(x.known_at)>_time(freeze_at)):raise ValueError('V2_FROZEN_ORIGIN_PAYLOAD_MISMATCH')

def run_pa_v2(u,frames,asset,signal_idx,direction,context,historical,*,as_of,quote_archive,timed_cost,synthetic=False,db_path=None,registry_scope=None,current_source_snapshot_id=None,native_calendar=None):
    """Feed all V2 legal §29.1 obstacle types to genuine typed PA adapter."""
    try:
        r,t=_root(u,frames,synthetic);_quote(quote_archive,timed_cost,synthetic)
        if type(historical)is not HistoricalPAEvidence:raise ValueError('V2_PA_ARCHIVE_REQUIRED')
        if synthetic and (historical.prior_clock is not None or historical.signal_clock is not None):raise ValueError('V2_LEGACY_ACTUAL_CLOCK_FORBIDDEN')
        if (r.instrument_id,r.snapshot_id,r.execution_timeframe)!=(asset['instrument_id'],historical.snapshot_id,historical.execution_timeframe) or _time(historical.signal_as_of)!=t or _time(frames[r.execution_timeframe].index[signal_idx])!=t or dict(historical.signal_prefix_digests)!=dict(r.prefix_digests):raise ValueError('V2_PA_EXACT_SIGNAL_ROOT_MISMATCH')
        z=historical.zone
        if z is None:raise ValueError('V2_PA_ORIGIN_MISSING')
        if synthetic:
            _origin(u,z.zone_id,z.zone_version,(z.zone_lower,z.zone_upper),z.kind,z.zone_stars,z.timeframe,historical.prior_as_of)
        else:
            from .formal_v2_clock import V2SnapshotClockEvidence
            if type(historical.prior_clock)is not V2SnapshotClockEvidence:raise ValueError('V2_ACTUAL_TYPED_SOURCE_REGISTRY_CLOCK_REQUIRED')
            prior=historical.prior_clock
            _origin(prior.universe,z.zone_id,z.zone_version,(z.zone_lower,z.zone_upper),z.kind,z.zone_stars,z.timeframe,prior.decision_at)
        obs=tuple(ObstacleEvidence(i,*b,role,confirmed,created,True,True,s,'support_resistance'if k=='horizontal'else k)for i,b,role,s,k,confirmed,created in _rows(u))
        if synthetic:
            h=replace(historical,obstacles=obs,obstacle_set_verified=True,evidence_reference=u.proof_digest)
        else:
            _actual_readback(u,frames,historical.signal_clock,db_path,registry_scope)
            if historical.obstacle_set_verified is not True or tuple(historical.obstacles)!=obs:
                raise ValueError('V2_ACTUAL_TYPED_ARCHIVE_NOT_EXACT_ADMITTED_SET')
            _actual_current_source(r,frames,db_path,current_source_snapshot_id,max(frame.index[-1] for frame in frames.values()),as_of,native_calendar)
            h=historical
        result=evaluate_pa_adapter(frames,asset,r.snapshot_id,signal_idx,direction,context,h,as_of=as_of,synthetic_fixture=synthetic,quote_archive=quote_archive,timed_cost=timed_cost,
                    market_as_of=None if synthetic else max(frame.index[-1] for frame in frames.values()))
        paths=_verified_paths(result.get('observed_plans',()),synthetic)
        if not synthetic and not paths:return _blocked('V2_ACTUAL_PA_ADAPTER_EVIDENCE_INCOMPLETE')
        return _completed(u,result,synthetic,paths,len(obs))
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,sqlite3.Error,OSError)as ex:return _blocked(str(ex)if ex.__class__ is ValueError else 'V2_PA_INPUT_MALFORMED')

def run_g_v2(u,frames,request,*,synthetic=False,db_path=None,registry_scope=None,current_source_snapshot_id=None,native_calendar=None):
    """Feed V2 archive to G; independently map role-effective close/index."""
    try:
        r,t=_root(u,frames,synthetic)
        if type(request)is not GAdapterInput or request.synthetic_fixture is not synthetic or request.synthetic_scoped_receipt is not None or (request.market_as_of is None)!=synthetic:raise ValueError('V2_G_REQUEST_LANE_OR_CLOCK_MISMATCH')
        f,z,a,q=request.frame,request.zone,request.obstacles,request.quote
        if f is None or z is None or a is None or q is None:raise ValueError('V2_G_ARCHIVE_MISSING')
        _quote(q.quote_archive,q.timed_cost,synthetic)
        if synthetic and any(x is not None for x in(z.clock,a.clock,q.confirmation_clock)):raise ValueError('V2_LEGACY_ACTUAL_CLOCK_FORBIDDEN')
        if (r.instrument_id,r.snapshot_id,r.execution_timeframe)!=(f.instrument_id,f.snapshot_id,f.timeframe) or not frames[f.timeframe].equals(f.bars):raise ValueError('V2_G_EXACT_EXECUTION_PREFIX_MISMATCH')
        if type(a.signal_index)is not int or _time(a.as_of)!=t or _time(f.bars.index[a.signal_index])!=t or a.prefix_sha256!=prefix_digest(f.bars,a.signal_index):raise ValueError('V2_G_EXACT_SIGNAL_ROOT_MISMATCH')
        zz=z.zone
        if synthetic:
            _origin(u,zz.zone_id,zz.version,(zz.lower,zz.upper),zz.role,zz.stars,zz.period,f.bars.index[zz.frozen_idx])
        else:
            from .formal_v2_clock import V2SnapshotClockEvidence
            if type(z.clock)is not V2SnapshotClockEvidence or type(q.confirmation_clock)is not V2SnapshotClockEvidence:
                raise ValueError('V2_ACTUAL_TYPED_SOURCE_REGISTRY_CLOCK_REQUIRED')
            _origin(z.clock.universe,zz.zone_id,zz.version,(zz.lower,zz.upper),zz.role,zz.stars,zz.period,z.clock.decision_at)
        idx=pd.DatetimeIndex(f.bars.index).tz_convert('UTC');obs=[]
        for i,b,role,s,k,confirmed,created in _rows(u):
            # Match frozen G archive contract: map current effective role
            # formation clock, not current quote or future bar timestamp.
            available=int(idx.searchsorted(max(_time(confirmed),_time(created)),side='left'))
            if available>a.signal_index:raise ValueError('V2_G_FUTURE_ROLE_AVAILABILITY')
            obs.append(Obstacle(i,*b,role,s,k,True,available,True))
        if synthetic:
            request=replace(request,obstacles=replace(a,obstacles=tuple(obs),complete=True,proof_id=u.proof_digest))
        else:
            _actual_readback(u,frames,a.clock,db_path,registry_scope)
            if a.complete is not True or tuple(a.obstacles)!=tuple(obs):
                raise ValueError('V2_ACTUAL_TYPED_ARCHIVE_NOT_EXACT_ADMITTED_SET')
            if not isinstance(request.approved_structure_frames,dict) or any(k not in request.approved_structure_frames
                    or not v.equals(request.approved_structure_frames[k]) for k,v in frames.items() if k!=f.timeframe):
                raise ValueError('V2_ACTUAL_G_STRUCTURE_FRAMES_NOT_EXACT')
            _actual_current_source(r,frames,db_path,current_source_snapshot_id,request.market_as_of,request.cutoff,native_calendar)
        result=run_g_adapter(request)
        from .g_adapter import decision_plan_from_g_event
        plans=[decision_plan_from_g_event(e,evidence=result.evidence) for e in result.events.values()]
        paths=_verified_paths(plans,synthetic)
        if not synthetic and not paths:return _blocked('V2_ACTUAL_G_ADAPTER_EVIDENCE_INCOMPLETE')
        return _completed(u,result,synthetic,paths,len(obs))
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,sqlite3.Error,OSError)as ex:return _blocked(str(ex)if ex.__class__ is ValueError else 'V2_G_INPUT_MALFORMED')


def run_synthetic_pa_v2(u,frames,asset,signal_idx,direction,context,historical,*,as_of,quote_archive,timed_cost):
    """Legacy rehearsal invocation delegates to shared typed entry."""
    return run_pa_v2(u,frames,asset,signal_idx,direction,context,historical,as_of=as_of,quote_archive=quote_archive,timed_cost=timed_cost,synthetic=True)


def run_synthetic_g_v2(u,frames,request):
    """Legacy rehearsal invocation delegates to shared typed entry."""
    return run_g_v2(u,frames,request,synthetic=True)
