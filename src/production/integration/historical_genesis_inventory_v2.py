"""Separate V2 complete history demands rooted in official market inception.

The frozen rolling 30-bar requirement producer is unchanged. This optional
actual root enumerates *every* possible original PA/G signal after the
independently proven prewarmup boundary, not merely today's zones or a
cache-first assumption. Even the first eligible prior catalogue and all
subsequent earlier potential events are required. It does not itself
produce a current A inventory until every slot/lifecycle is recomputed.
"""
from dataclasses import asdict
from collections.abc import Mapping
import sqlite3
import pandas as pd
from src.patterns import pinbar,engulfing
from src.production.structure.formal_genesis_seed_v2 import (verify_actual_official_genesis,rehearse_genesis_warmup,_native_warmup_bounds)
from src.production.structure.formal_replay import _availability_digests
from .formal_v2_clock import V2SnapshotClockEvidence,V2VerifiedSnapshot,verify_actual_clock
from .historical_inventory_v2 import _scope,_verify_timing,_snapshot_catalog
from .historical_inventory import _catalog_error,_slot,_digest,_utc,_iso,_fail
from .pa_adapter import historical_prefix_digest_series,historical_prefix_digests

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _make_requirements(frames,asset,scope,cats,bounds,*,synthetic):
    slots=[];cutoffs=[]
    for tf in sorted(asset['required_execution']):
        f=frames[tf];start=bounds[tf]['first_possible_signal_index'];first_prior=bounds[tf]['first_qualified_prior_index']
        for i in range(start,len(f)):
            t=_iso(f.index[i]);signal=cats[tf,t];prev=cats[tf,_iso(f.index[i-1])]
            block=[];prewarmup=[]
            for d,kind in (('long','support'),('short','resistance')):
                patterns=[]
                if pinbar(f.iloc[i],d):patterns.append(('PINBAR',i))
                if engulfing(f.iloc[i-1],f.iloc[i],d):patterns.append(('ENGULFING',i-1))
                for rule,pstart in patterns:
                    # Original PA historical prior has the same frozen
                    # minimum data gate. First possible one-bar signal may
                    # find an engulfing whose prior2 predates this gate.
                    if pstart-1<first_prior:
                        prewarmup.append(rule+':'+d);continue
                    prior=cats[tf,_iso(f.index[pstart-1])]
                    matches=[x for x in prior.zones if x.zone.kind==kind]
                    for x in sorted(matches,key=lambda a:a.zone.zone_id) or [None]:
                        block.append(_slot('PA',asset,tf,i,pstart,prior,signal,rule,d,x,scope['snapshot_id'],scope['rules_hash']))
            for item in sorted(prev.zones,key=lambda x:x.zone.zone_id):
                rules=(('G1','long'),('G4','short')) if item.zone.kind=='support' else (('G2','short'),('G3','long'))
                for rule,d in rules:block.append(_slot('G',asset,tf,i,i,prev,signal,rule,d,item,scope['snapshot_id'],scope['rules_hash']))
            methods={m:[s.slot_id for s in block if s.method==m]for m in ('PA','G')}
            cutoffs.append({'timeframe':tf,'as_of':t,'source_snapshot_id':scope['snapshot_id'],'prefix_digests':dict(signal.prefix_digests),
                'required_slot_ids':methods,'catalog_evidence_id':signal.evidence_id,
                'no_slot_basis':{'PA':'ORIGINAL_NO_CORE_OR_PRIOR_WARMUP_PATTERN' if not methods['PA'] else None,
                                 'G':'NO_PRIOR_ROLE_ZONE' if not methods['G'] else None},
                'prewarmup_pattern_omissions':prewarmup,'active_event_transition_proof':'NOT_RUN'})
            slots.extend(block)
    _need(len({s.slot_id for s in slots})==len(slots),'GENESIS_DUPLICATE_REQUIREMENT_SLOT')
    return {'status':'SYNTHETIC_V2_GENESIS_REQUIREMENTS_ONLY' if synthetic else 'ACTUAL_V2_GENESIS_REQUIREMENTS_VERIFIED',
            'requirements_verified':not synthetic,'synthetic_requirements_rehearsed':synthetic,
            'source_authority_verified':not synthetic,'initial_pre_warmup_seed_verified':not synthetic,
            'initial_active_seed_verified':False,'formal_exhaustive':False,'live_inventory_ready':False,'M5':'LOCKED',
            'scope':scope,'cutoffs':cutoffs,'slots':slots,'reasons':[],
            'requirements_sha256':_digest({'scope':scope,'cutoffs':cutoffs,'slots':[asdict(s)for s in slots]})}

def _build(frames,asset,*,snapshot_id,cutoff,rules_hash,genesis,clocks,synthetic):
    scope={'instrument_id':asset.get('instrument_id'),'snapshot_id':snapshot_id,'cutoff':_iso(cutoff),'rules_hash':rules_hash}
    try:
        c,_=_scope(frames,asset,snapshot_id,cutoff,rules_hash)
        expected='GENESIS_SYNTHETIC_WARMUP_BOUND_ONLY' if synthetic else 'ACTUAL_OFFICIAL_GENESIS_PRE_WARMUP_BOUND_VERIFIED'
        _need(genesis.get('status')==expected and genesis.get('source_authority_verified') is (not synthetic),
              'GENESIS_ACTUAL_OFFICIAL_ROOT_UNVERIFIED')
        if not synthetic:
            from src.production.data.pipeline import load_config
            canonical=[a for a in load_config()[0]['instruments']if a['instrument_id']==asset['instrument_id']]
            _need(len(canonical)==1 and all(asset.get(k)==v for k,v in canonical[0].items()),'GENESIS_CANONICAL_ASSET_SCOPE')
            market=max(_utc(f.index[-1])for f in frames.values())
            # Approved source can extend beyond the last closed period if no
            # bar expected in that interval. Exact source market cutoff is
            # part of the official review and must cover every supplied row.
            approved_market=_utc(genesis['market_as_of'])
            _need(market<=approved_market<=c and _utc(genesis['decision_at'])==c
                  and historical_prefix_digests(frames,approved_market)==genesis['source_prefix_digests']
                  and _availability_digests(frames,approved_market,c)==genesis['source_availability_digests'],
                  'GENESIS_CURRENT_SOURCE_BYTES_OR_CLOCK_MISMATCH')
            scope['official_genesis_review_sha256']=genesis['review_sha256']
        else:scope['official_genesis_review_sha256']='SYNTHETIC_ONLY'
        bounds=genesis['first_possible_signals'];scope['first_possible_signals']=bounds
        scope['warmup_complete_at']=genesis['warmup_complete_at']
        required={}
        for tf,b in sorted(bounds.items()):
            f=frames[tf];j=b['first_qualified_prior_index'];i=b['first_possible_signal_index']
            _need(j+1==i and _iso(f.index[j])==b['first_qualified_prior_close']
                  and _iso(f.index[i])==b['first_possible_signal_close'],'GENESIS_EARLIEST_SIGNAL_BINDING_MISMATCH')
            for k in range(j,len(f)):
                market=_utc(f.index[k]);deadline=_utc(f.iloc[k+1]['bar_start']) if k+1<len(f) else c
                _need(market<=deadline<=c,'GENESIS_ORIGINAL_CONSUMING_CLOCK_BOUND')
                required[tf,_iso(market)]=(market,deadline)
        _need(isinstance(clocks,Mapping) and set(clocks)==set(required),'GENESIS_COMPLETE_ALL_PRIOR_ROOTS_REQUIRED')
        cats={};prefix=historical_prefix_digest_series(frames,{t for t,_ in required.values()})
        for key,(market,deadline) in required.items():
            obj=clocks[key]
            if synthetic:
                _need(type(obj)is V2VerifiedSnapshot and obj.universe.root.lane=='SYNTHETIC_ONLY','GENESIS_SYNTHETIC_CLOCK_REQUIRED')
                s=obj
            else:
                _need(type(obj)is V2SnapshotClockEvidence,'GENESIS_ACTUAL_TYPED_CLOCK_REQUIRED')
                s=verify_actual_clock(obj,frames,snapshot_id=snapshot_id,instrument_id=asset['instrument_id'],
                    timeframe=key[0],market_as_of=market,latest_decision_at=deadline)
                _need(s is not None,'GENESIS_ACTUAL_ROOT_SOURCE_REGISTRY_OR_CLOCK_UNVERIFIED')
            # Actual clock verifier already independently rereads all raw
            # source availability/versions and exact consuming deadline.
            # Only synthetic fixtures need the explicit extra prefix check.
            if synthetic:_verify_timing(s,key,deadline,frames)
            catalog=_snapshot_catalog(s,rules_hash=rules_hash,synthetic=synthetic)
            err=_catalog_error(catalog,key[0],market,asset,frames,snapshot_id,rules_hash,prefix[key[1]])
            _need(err is None,'GENESIS_ORIGINAL_CATALOG:'+str(err))
            cats[key]=catalog
        return _make_requirements(frames,asset,scope,cats,bounds,synthetic=synthetic)
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        return {**_fail([str(ex)],scope=scope),'source_authority_verified':False,
                'initial_pre_warmup_seed_verified':False,'initial_active_seed_verified':False,'M5':'LOCKED'}

def enumerate_actual_v2_genesis_requirements(frames,asset,*,snapshot_id,cutoff,rules_hash,genesis_request,genesis_evidence,catalog_clocks,native_calendar=None):
    """Full earlier root and every later possible signal: no rolling omission."""
    genesis=verify_actual_official_genesis(genesis_request,genesis_evidence,native_calendar=native_calendar)
    return _build(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,genesis=genesis,clocks=catalog_clocks,synthetic=False)

def rehearse_v2_genesis_requirements(frames,asset,*,snapshot_id,cutoff,rules_hash,official_inception_at,market_as_of,synthetic_snapshots,synthetic_native_schedule=None):
    if synthetic_native_schedule is None:
        genesis=rehearse_genesis_warmup(frames,asset,official_inception_at=official_inception_at,market_as_of=market_as_of)
    else:
        # This branch is rehearsal-only. Calendar parsing and exact native
        # nesting are the same components used by actual inception; none of
        # the schedule fields grants actual source authority here.
        try:
            genesis={'status':'GENESIS_SYNTHETIC_WARMUP_BOUND_ONLY','source_authority_verified':False,
                     **_native_warmup_bounds(frames,asset,official_inception_at,market_as_of,synthetic_native_schedule)}
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError) as ex:
            return {**_fail([str(ex)]),'source_authority_verified':False,'initial_active_seed_verified':False,'M5':'LOCKED'}
    return _build(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,genesis=genesis,clocks=synthetic_snapshots,synthetic=True)
