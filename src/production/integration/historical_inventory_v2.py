"""V2 point-in-time requirement producer, separated from frozen V1.

Every one of the 32 execution cutoffs must supply its independently admitted
actual raw/registry/calendar clock. Nothing here establishes a live inventory
or claims that candidate evaluations or old active-event seeds are complete.
"""
from dataclasses import asdict
from collections.abc import Mapping
import sqlite3
import pandas as pd
from src.patterns import valid_bar,pinbar,engulfing
from src.production.data.quality import MINIMUM
from src.production.pa import ZoneEvidence,ObstacleEvidence
from src.production.structure.formal_obstacle_v2 import Universe,PERIODS,verify,_rows
from src.production.structure.formal_replay import _availability_digests
from .formal_v2_clock import V2SnapshotClockEvidence,V2VerifiedSnapshot,V2Zone,verify_actual_clock
from .historical_inventory import (CatalogZone,VerifiedCutoffCatalog,_catalog_error,_slot,_utc,_iso,_digest,_check_str,_fail)
from .pa_adapter import historical_prefix_digest_series,historical_prefix_digests

def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _scope(frames,asset,snapshot_id,cutoff,rules_hash):
    c=_utc(cutoff);ix=asset.get('instrument_id');execution=tuple(asset.get('required_execution',()))
    _need(_check_str(ix) and _check_str(snapshot_id) and _check_str(rules_hash) and c is not None
          and bool(execution) and len(execution)==len(set(execution)) and set(execution)<={'D1','H4'}
          and set(frames)==set(PERIODS),'V2_REQUIREMENT_SCOPE_INVALID')
    for tf,f in frames.items():
        fields={'bar_start','bar_end','published_at','open','high','low','close','is_closed'}
        _need(isinstance(f,pd.DataFrame) and isinstance(f.index,pd.DatetimeIndex) and f.index.tz is not None
              and not f.index.hasnans and f.index.is_unique and f.index.is_monotonic_increasing and fields<=set(f)
              and len(f)>=MINIMUM[tf] and f.index[-1]<=c,'V2_REQUIREMENT_FRAME_SCOPE_INVALID:'+tf)
        previous=None
        for ixbar,row in f.iterrows():
            start,end,pub=(_utc(row[k]) for k in ('bar_start','bar_end','published_at'))
            _need(start is not None and end is not None and pub is not None and start<end==ixbar<=c
                  and end<=pub and (previous is None or previous<=start) and valid_bar(row),
                  'V2_REQUIREMENT_BAR_INVALID:'+tf)
            previous=end
    required={}
    for tf in sorted(execution):
        f=frames[tf]
        for i in range(len(f)-32,len(f)):
            close=_utc(f.index[i]);deadline=_utc(f.iloc[i+1]['bar_start']) if i+1<len(f) else c
            _need(close<=deadline<=c,'V2_REQUIREMENT_DEADLINE_INVALID:'+tf)
            required[(tf,_iso(close))]=(close,deadline)
    return c,required

def _snapshot_catalog(s,*,rules_hash,synthetic):
    _need(type(s)is V2VerifiedSnapshot and type(s.universe)is Universe and verify(s.universe)[0]
          and s.universe.root.rules_hash==rules_hash and s.universe.root.lane==('SYNTHETIC_ONLY' if synthetic else 'ACTUAL_REVIEW_ONLY'),
          'V2_REQUIREMENT_TYPED_COMPLETE_SNAPSHOT_REQUIRED')
    # Identical obstacle archive as the existing typed formal PA/G kernels.
    # A directional candidate is NOT the same as every obstacle: Fib and
    # neutral roles never create an A origin, and §13.2 requires its two tests.
    u=s.universe
    expected=tuple(ObstacleEvidence(i,*b,role,confirmed,created,True,True,stars,'support_resistance' if k=='horizontal' else k)
                   for i,b,role,stars,k,confirmed,created in _rows(u))
    _need(s.obstacles==expected,'V2_REQUIREMENT_EXACT_OBSTACLE_ARCHIVE_MISMATCH')
    mm={m.stable_id:m for m in u.members};lookup={z.zone_id:z for z in s.zones}
    _need(len(lookup)==len(s.zones),'V2_REQUIREMENT_DUPLICATE_ZONE')
    expected_ids={m.stable_id for m in u.members if m.method!='fibonacci'
                  and not(m.method=='impulse_origin' and m.impulse_origin is None)}
    _need(set(lookup)==expected_ids,'V2_REQUIREMENT_TYPED_ZONE_MEMBERSHIP_MISMATCH')
    out=[]
    for z in s.zones:
        m=mm[z.zone_id];parent=mm.get(m.parent_id)
        if m.parent_id is not None:
            _need(parent is not None and parent.period in ('MN','W1') and parent.role==m.role
                  and parent.stars is not None and parent.stars>=3.5
                  and min(parent.bounds[1],m.bounds[1])>max(parent.bounds[0],m.bounds[0]),'V2_REQUIREMENT_MW_PARENT_ROLE_OR_OVERLAP_MISMATCH')
        confirmed=m.conversion.retest_at if m.conversion is not None else m.confirmed_at
        created=m.conversion.retest_at if m.conversion is not None else m.created_at
        evidence=('role_conversion',m.method) if m.conversion is not None else (m.method,)
        expected_zone=V2Zone(m.stable_id,m.version,m.period,m.role,*m.bounds,m.stars,True,created,confirmed,m.parent_id,
                             parent.stars if parent is not None else None,evidence)
        _need(z==expected_zone,'V2_REQUIREMENT_EXACT_TYPED_ZONE_PAYLOAD_MISMATCH')
        if z.kind not in ('support','resistance') or not z.associated_mn_w1 or z.timeframe not in ('MN','W1',s.execution_timeframe):
            continue
        p=z if z.timeframe in ('MN','W1') else lookup.get(z.parent_zone_id)
        _need(p is not None,'V2_REQUIREMENT_MW_PARENT_MISSING')
        # Frozen original role/parent/star qualification remains unchanged.
        out.append(CatalogZone(ZoneEvidence.from_structure(z,source_verified=True),
             ZoneEvidence.from_structure(p,source_verified=True),p.zone_id,True,s.zone_proof_id(z.zone_id)))
    return VerifiedCutoffCatalog(s.instrument_id,s.snapshot_id,s.execution_timeframe,s.as_of,rules_hash,
        s.prefix_digests,s.evidence_reference,'REBUILT_FROM_APPROVED_PREFIX',tuple(out),s.obstacles,True,True,True,True)

def _verify_timing(s,key,deadline,frames):
    r=s.universe.root;market=_utc(s.as_of);decision=_utc(r.decision_at)
    _need((s.execution_timeframe,_iso(market))==key and market<=decision<=_utc(r.actual_verified_at)<=_utc(r.registry_known_at)<=deadline,
          'V2_REQUIREMENT_CLOCK_NOT_KNOWN_BY_CONSUMING_BAR')
    used={k:f.loc[f.index<=market] for k,f in frames.items()}
    _need(historical_prefix_digests(used,market)==dict(r.prefix_digests)
          and _availability_digests(used,pd.Timestamp(r.market_as_of),pd.Timestamp(r.decision_at))==dict(r.availability_digests),
          'V2_REQUIREMENT_PREFIX_OR_AVAILABILITY_MISMATCH')
    # Future publication/revision cannot be made true by matching a digest.
    for f in used.values():
        for ix,row in f.iterrows():
            pub=_utc(row['published_at']);rev=_utc(row.get('revision_published_at',pub));ret=_utc(row.get('retrieved_at',rev))
            _need(pub is not None and rev is not None and ret is not None and ix<=pub<=rev<=ret<=decision,
                  'V2_REQUIREMENT_PUBLICATION_REVISION_NOT_AVAILABLE')

def _enumerate(frames,asset,scope,catalogs,*,synthetic):
    slots=[];cutoffs=[]
    # Same exact rules and CandidateSlot identity as frozen V1 producer.
    for tf in sorted(asset['required_execution']):
        f=frames[tf]
        for i in range(len(f)-30,len(f)):
            t=_iso(f.index[i]);signal=catalogs[tf,t];prev=catalogs[tf,_iso(f.index[i-1])];block=[]
            for d,kind in (('long','support'),('short','resistance')):
                patterns=[]
                if pinbar(f.iloc[i],d):patterns.append(('PINBAR',i))
                if engulfing(f.iloc[i-1],f.iloc[i],d):patterns.append(('ENGULFING',i-1))
                for rule,start in patterns:
                    prior=catalogs[tf,_iso(f.index[start-1])]
                    matches=[x for x in prior.zones if x.zone.kind==kind]
                    for x in sorted(matches,key=lambda a:a.zone.zone_id) or [None]:
                        block.append(_slot('PA',asset,tf,i,start,prior,signal,rule,d,x,scope['snapshot_id'],scope['rules_hash']))
            for item in sorted(prev.zones,key=lambda x:x.zone.zone_id):
                rules=(('G1','long'),('G4','short')) if item.zone.kind=='support' else (('G2','short'),('G3','long'))
                for rule,d in rules:block.append(_slot('G',asset,tf,i,i,prev,signal,rule,d,item,scope['snapshot_id'],scope['rules_hash']))
            by_method={m:[s.slot_id for s in block if s.method==m] for m in ('PA','G')}
            cutoffs.append({'timeframe':tf,'as_of':t,'source_snapshot_id':scope['snapshot_id'],'prefix_digests':dict(signal.prefix_digests),
                            'required_slot_ids':by_method,'catalog_evidence_id':signal.evidence_id,
                           'no_slot_basis':{'PA':'NO_CORE_PATTERN' if not by_method['PA'] else None,'G':'NO_PRIOR_ROLE_ZONE' if not by_method['G'] else None},
                           'active_event_transition_proof':'NOT_RUN'})
            slots.extend(block)
    _need(len({s.slot_id for s in slots})==len(slots),'DUPLICATE_REQUIREMENT_SLOT_ID')
    return {'status':'SYNTHETIC_V2_REQUIREMENTS_REHEARSED_ONLY' if synthetic else 'V2_REQUIREMENTS_VERIFIED_ADAPTER_EVALUATIONS_NOT_RUN',
            'requirements_verified':not synthetic,'synthetic_requirements_rehearsed':synthetic,
            'actual_source_verified':not synthetic,'formal_exhaustive':False,'live_inventory_ready':False,'M5':'LOCKED',
            'scope':scope,'reasons':[],'cutoffs':cutoffs,'slots':slots,
            'requirements_sha256':_digest({'scope':scope,'cutoffs':cutoffs,'slots':[asdict(s) for s in slots]})}

def _build(frames,asset,*,snapshot_id,cutoff,rules_hash,clocks,synthetic):
    scope={'instrument_id':asset.get('instrument_id'),'snapshot_id':snapshot_id,'cutoff':_iso(cutoff),'rules_hash':rules_hash}
    try:
        c,required=_scope(frames,asset,snapshot_id,cutoff,rules_hash)
        _need(isinstance(clocks,Mapping) and set(clocks)==set(required),'V2_REQUIREMENT_EXACT_32_CUTOFF_CLOCK_SCOPE_MISSING_OR_EXTRA')
        if not synthetic:
            from src.production.data.pipeline import load_config
            canonical=[a for a in load_config()[0]['instruments'] if a['instrument_id']==asset['instrument_id']]
            _need(len(canonical)==1 and all(asset.get(k)==v for k,v in canonical[0].items()),'V2_REQUIREMENT_CANONICAL_ASSET_MISMATCH')
        cats={};prefix=historical_prefix_digest_series(frames,{t for t,_ in required.values()})
        for key,(market,deadline) in required.items():
            obj=clocks[key]
            if synthetic:
                _need(type(obj)is V2VerifiedSnapshot and obj.universe.root.lane=='SYNTHETIC_ONLY','V2_REQUIREMENT_SYNTHETIC_SNAPSHOT_REQUIRED')
                s=obj
            else:
                _need(type(obj)is V2SnapshotClockEvidence,'V2_REQUIREMENT_ACTUAL_TYPED_CLOCK_REQUIRED')
                # Independent raw/calendar/registry/role/availability read of
                # this historic cutoff, not the present-day zone catalogue.
                s=verify_actual_clock(obj,frames,snapshot_id=snapshot_id,instrument_id=asset['instrument_id'],
                        timeframe=key[0],market_as_of=market,latest_decision_at=deadline)
                _need(s is not None,'V2_REQUIREMENT_ACTUAL_SOURCE_REGISTRY_CALENDAR_UNVERIFIED:'+key[0]+'@'+key[1])
            _verify_timing(s,key,deadline,frames)
            cat=_snapshot_catalog(s,rules_hash=rules_hash,synthetic=synthetic)
            err=_catalog_error(cat,key[0],market,asset,frames,snapshot_id,rules_hash,prefix[key[1]])
            _need(err is None,'V2_REQUIREMENT_CATALOG:'+str(err))
            cats[key]=cat
        return _enumerate(frames,asset,scope,cats,synthetic=synthetic)
    except (ValueError,TypeError,AttributeError,KeyError,OverflowError,IndexError,sqlite3.Error,OSError) as ex:
        return {**_fail([str(ex)],scope=scope),'actual_source_verified':False,'synthetic_requirements_rehearsed':False,'M5':'LOCKED'}

def enumerate_actual_v2_requirements(frames,asset,*,snapshot_id,cutoff,rules_hash,catalog_clocks):
    """Complete eligible slot *requirements* only; no synthetic authority."""
    return _build(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
                  clocks=catalog_clocks,synthetic=False)

def rehearse_v2_requirements(frames,asset,*,snapshot_id,cutoff,rules_hash,synthetic_snapshots):
    """Synthetic-only pure enumeration exercise; never admissible to runner."""
    return _build(frames,asset,snapshot_id=snapshot_id,cutoff=cutoff,rules_hash=rules_hash,
                  clocks=synthetic_snapshots,synthetic=True)
