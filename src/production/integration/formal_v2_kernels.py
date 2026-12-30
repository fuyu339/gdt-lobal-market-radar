"""Reverse V2 -> frozen PA/G execution archive bridge, synthetic rehearsal only.
Actual source/quote/cost authority must be independently evidenced; never
substitute synthetic transport or a V1 horizontal proof.
"""
from dataclasses import replace
import pandas as pd
from src.production.structure.formal_obstacle_v2 import Universe,PERIODS,verify,_rows,_time
from src.production.structure.formal_replay import _availability_digests
from src.production.integration.pa_adapter import HistoricalPAEvidence,historical_prefix_digests,evaluate_pa_adapter
from src.production.integration.g_adapter import GAdapterInput,prefix_digest,run_g_adapter
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.pa import ObstacleEvidence
from src.production.g import Obstacle

def _blocked(reason):return {'status':'UNKNOWN','reason':reason,'formal_net_RR':None,'formal_trade_eligible':None,'source_authority_verified':False,'M5':'LOCKED','kernel_result':None}

def _root(u,frames):
    if type(u)is not Universe or u.root.lane!='SYNTHETIC_ONLY':raise ValueError('V2_ACTUAL_REGISTRY_AUTHORITY_NOT_ESTABLISHED')
    ok,reason=verify(u)
    if not ok:raise ValueError(reason)
    r=u.root;t=_time(r.market_as_of)
    if set(frames)!=set(PERIODS) or historical_prefix_digests(frames,t)!=dict(r.prefix_digests):raise ValueError('V2_EXACT_SOURCE_PREFIX_MISMATCH')
    used={k:f.loc[f.index<=t]for k,f in frames.items()}
    if _availability_digests(used,t,_time(r.decision_at))!=dict(r.availability_digests):raise ValueError('V2_EXACT_AVAILABILITY_PREFIX_MISMATCH')
    return r,t

def _quote(q,c):
    if (type(q)is not QuoteArchiveInput or type(c)is not TimedCostInput or q.evidence_kind!='SYNTHETIC' or c.basis.evidence_kind!='SYNTHETIC'):raise ValueError('V2_SYNTHETIC_TYPED_QUOTE_COST_REQUIRED')

def _origin(u,zone_id,version,bounds,role,stars,period,freeze_at):
    x=next((v for v in u.members if v.stable_id==zone_id),None)
    if (x is None or x.version!=version or x.bounds!=bounds or x.role!=role or x.stars!=stars or x.period!=period or _time(x.known_at)>_time(freeze_at)):raise ValueError('V2_FROZEN_ORIGIN_PAYLOAD_MISMATCH')

def run_synthetic_pa_v2(u,frames,asset,signal_idx,direction,context,historical,*,as_of,quote_archive,timed_cost):
    """Feed all V2 legal §29.1 obstacle types to genuine typed PA adapter."""
    try:
        r,t=_root(u,frames);_quote(quote_archive,timed_cost)
        if type(historical)is not HistoricalPAEvidence or historical.prior_clock is not None or historical.signal_clock is not None:raise ValueError('V2_LEGACY_ACTUAL_CLOCK_FORBIDDEN')
        if (r.instrument_id,r.snapshot_id,r.execution_timeframe)!=(asset['instrument_id'],historical.snapshot_id,historical.execution_timeframe) or _time(historical.signal_as_of)!=t or _time(frames[r.execution_timeframe].index[signal_idx])!=t or dict(historical.signal_prefix_digests)!=dict(r.prefix_digests):raise ValueError('V2_PA_EXACT_SIGNAL_ROOT_MISMATCH')
        z=historical.zone
        if z is None:raise ValueError('V2_PA_ORIGIN_MISSING')
        _origin(u,z.zone_id,z.zone_version,(z.zone_lower,z.zone_upper),z.kind,z.zone_stars,z.timeframe,historical.prior_as_of)
        obs=tuple(ObstacleEvidence(i,*b,role,confirmed,created,True,True,s,'support_resistance'if k=='horizontal'else k)for i,b,role,s,k,confirmed,created in _rows(u))
        h=replace(historical,obstacles=obs,obstacle_set_verified=True,evidence_reference=u.proof_digest)
        result=evaluate_pa_adapter(frames,asset,r.snapshot_id,signal_idx,direction,context,h,as_of=as_of,synthetic_fixture=True,quote_archive=quote_archive,timed_cost=timed_cost)
        return {**_blocked('V2_SYNTHETIC_FROZEN_KERNEL_ONLY'),'status':'SYNTHETIC_KERNEL_RUN','universe_digest':u.proof_digest,'obstacle_count':len(obs),'kernel_result':result}
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError)as ex:return _blocked(str(ex)if ex.__class__ is ValueError else 'V2_PA_INPUT_MALFORMED')

def run_synthetic_g_v2(u,frames,request):
    """Feed V2 archive to G; independently map role-effective close/index."""
    try:
        r,t=_root(u,frames)
        if type(request)is not GAdapterInput or request.synthetic_fixture is not True or request.market_as_of is not None or request.synthetic_scoped_receipt is not None:raise ValueError('V2_SYNTHETIC_G_REQUEST_REQUIRED')
        f,z,a,q=request.frame,request.zone,request.obstacles,request.quote
        if f is None or z is None or a is None or q is None:raise ValueError('V2_G_ARCHIVE_MISSING')
        _quote(q.quote_archive,q.timed_cost)
        if any(x is not None for x in(z.clock,a.clock,q.confirmation_clock)):raise ValueError('V2_LEGACY_ACTUAL_CLOCK_FORBIDDEN')
        if (r.instrument_id,r.snapshot_id,r.execution_timeframe)!=(f.instrument_id,f.snapshot_id,f.timeframe) or not frames[f.timeframe].equals(f.bars):raise ValueError('V2_G_EXACT_EXECUTION_PREFIX_MISMATCH')
        if type(a.signal_index)is not int or _time(a.as_of)!=t or _time(f.bars.index[a.signal_index])!=t or a.prefix_sha256!=prefix_digest(f.bars,a.signal_index):raise ValueError('V2_G_EXACT_SIGNAL_ROOT_MISMATCH')
        zz=z.zone;_origin(u,zz.zone_id,zz.version,(zz.lower,zz.upper),zz.role,zz.stars,zz.period,f.bars.index[zz.frozen_idx])
        idx=pd.DatetimeIndex(f.bars.index).tz_convert('UTC');obs=[]
        for i,b,role,s,k,confirmed,created in _rows(u):
            # Match frozen G archive contract: map current effective role
            # formation clock, not current quote or future bar timestamp.
            available=int(idx.searchsorted(max(_time(confirmed),_time(created)),side='left'))
            if available>a.signal_index:raise ValueError('V2_G_FUTURE_ROLE_AVAILABILITY')
            obs.append(Obstacle(i,*b,role,s,k,True,available,True))
        oa=replace(a,obstacles=tuple(obs),complete=True,proof_id=u.proof_digest)
        result=run_g_adapter(replace(request,obstacles=oa))
        return {**_blocked('V2_SYNTHETIC_FROZEN_KERNEL_ONLY'),'status':'SYNTHETIC_KERNEL_RUN','universe_digest':u.proof_digest,'obstacle_count':len(obs),'kernel_result':result}
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError)as ex:return _blocked(str(ex)if ex.__class__ is ValueError else 'V2_G_INPUT_MALFORMED')
