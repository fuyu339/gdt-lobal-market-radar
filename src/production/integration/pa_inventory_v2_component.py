"""Actual-only seven-class native V2 PA historical component transport.

Reuse the operator-pinned private formal_v2_transport and its source readback;
verify both original clocks, exact roles/versions and complete typed obstacle
universe. This is separate from V1 horizontal catalog, which is unchanged.
No creation of independent reviews, no historical backdating, no A claim.
"""
from contextlib import ExitStack
from dataclasses import dataclass,field
from pathlib import Path
from typing import Mapping
import sqlite3

import pandas as pd

from src.production.integration.formal_v2_transport import PreparedRequest,load_actual_evidence
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence,V2VerifiedSnapshot,verify_actual_clock
from src.production.integration.historical_inventory import CandidateSlot,VerifiedCalendar,_digest
from src.production.integration.pa_adapter import HistoricalPAEvidence,historical_prefix_digests,_utc,evaluate_pa_adapter
from src.production.integration.pa_parent_observations import parent_observations
from src.production.integration.pa_slot_resolution import resolve_pa_slot
from src.production.integration.pa_historical_lifecycle import PAClosedStep,birth_pa_paths,replay_pa_closes
from src.production.integration.pa_e1_lifecycle import PAE1Decision,replay_pa_e1
from src.production.structure.formal_obstacle_v2 import _rows,digest,PERIODS,METHODS
from src.production.pa import ZoneEvidence,ObstacleEvidence
from src.production.lifecycle import TERMINAL

SCHEMA='GDT_PA_V2_NATIVE_HISTORICAL_COMPONENT_V1'

@dataclass(frozen=True)
class V2PAClosedPacket:
    """Independently operator-pinned original private request for this close."""
    packet_name:str
    calendar:VerifiedCalendar|None

@dataclass(frozen=True)
class PAInventoryV2ComponentInput:
    root:Path
    packet_name:str
    path_packets:Mapping[str,tuple[V2PAClosedPacket,...]]=field(default_factory=dict)


def _out(reason,**extra):
    return {'schema':SCHEMA,'status':'NOT_RUN','reason':reason,'formal_eligible':None,'formal_net_RR':None,
            'formal_exhaustive':False,'live_inventory_ready':False,'formal_replay_verified':False,'M5':'LOCKED',**extra}


def _exact_source(prepared,frames,slot,end):
    if (type(prepared)is not PreparedRequest or prepared.synthetic is not False or prepared.strategy!='PA'
        or prepared.asset.get('synthetic_contract_transport_only') is True
        or any(str(v.get('source_id','')).upper().startswith(('SYNTHETIC','MOCK','FIXTURE')) for v in prepared.asset.get('periods',{}).values())
        or prepared.signal_idx!=slot.signal_idx or prepared.direction!=slot.direction
        or prepared.asset.get('instrument_id')!=slot.instrument_id
        or set(prepared.frames)!=set(PERIODS) or set(frames)!=set(PERIODS)
        or _utc(prepared.frames[slot.timeframe].index[-1])!=end
        or any(not p.equals(frames[k].loc[frames[k].index<=end]) for k,p in prepared.frames.items())):
        return False
    return True


def _paired(prepared,slot,latest_decision):
    """Return reconstructed original typed PA archive; never trust JSON flags."""
    h=prepared.historical
    if type(h)is not HistoricalPAEvidence or type(h.prior_clock)is not V2SnapshotClockEvidence or type(h.signal_clock)is not V2SnapshotClockEvidence:
        raise ValueError('V2_PA_COMPONENT_ORIGINAL_TYPED_CLOCKS_REQUIRED')
    pc,sc=h.prior_clock,h.signal_clock
    if (prepared.universe!=sc.universe or pc.db_path!=prepared.db_path or sc.db_path!=prepared.db_path
        or pc.registry_scope!=prepared.registry_scope or sc.registry_scope!=prepared.registry_scope
        or any(x.universe.root.lane!='ACTUAL_REVIEW_ONLY' or x.universe.root.rules_hash!=slot.rules_hash for x in (pc,sc))):
        raise ValueError('V2_PA_COMPONENT_EXACT_SOURCE_OR_REGISTRY_SCOPE_MISMATCH')
    if (h.pattern_name!=slot.rule or h.snapshot_id!=slot.snapshot_id or h.execution_timeframe!=slot.timeframe
        or h.instrument_id!=slot.instrument_id or _utc(h.prior_as_of)!=_utc(slot.prior_as_of)
        or _utc(h.signal_as_of)!=_utc(slot.cutoff) or slot.rule not in {'PINBAR','ENGULFING'}):
        raise ValueError('V2_PA_COMPONENT_SLOT_SIGNAL_SCOPE_MISMATCH')
    f=prepared.frames[slot.timeframe];start=slot.signal_idx-(slot.rule=='ENGULFING')
    if (slot.pattern_start_idx!=start or start<1 or type(slot.signal_idx)is not int
        or _utc(f.index[slot.signal_idx])!=_utc(slot.cutoff) or _utc(f.index[start-1])!=_utc(slot.prior_as_of)):
        raise ValueError('V2_PA_COMPONENT_EXACT_ORIGINAL_PATTERN_INDEX_REQUIRED')
    first_start=_utc(f.iloc[start]['bar_start']);sd=_utc(sc.decision_at)
    if first_start is None or sd is None or not _utc(slot.prior_as_of)<=first_start<=_utc(slot.cutoff)<=sd<=latest_decision:
        raise ValueError('V2_PA_COMPONENT_ORIGINAL_CLOCK_ORDER_UNPROVED')
    p=verify_actual_clock(pc,prepared.frames,snapshot_id=slot.snapshot_id,instrument_id=slot.instrument_id,
        timeframe=slot.timeframe,market_as_of=slot.prior_as_of,latest_decision_at=first_start)
    s=verify_actual_clock(sc,prepared.frames,snapshot_id=slot.snapshot_id,instrument_id=slot.instrument_id,
        timeframe=slot.timeframe,market_as_of=slot.cutoff,latest_decision_at=sd)
    if type(p)is not V2VerifiedSnapshot or type(s)is not V2VerifiedSnapshot:
        raise ValueError('V2_PA_COMPONENT_ORIGINAL_REGISTRY_CLOCK_UNVERIFIED')
    if (set((m.period,m.method) for m in s.universe.methods)!={(tf,m)for tf in PERIODS for m in METHODS}
        or set((m.period,m.method) for m in p.universe.methods)!={(tf,m)for tf in PERIODS for m in METHODS}):
        raise ValueError('V2_PA_COMPONENT_SEVEN_METHOD_INVENTORY_UNVERIFIED')
    lookup={z.zone_id:z for z in p.zones};zone=lookup.get(slot.zone_id)
    # V2 frozen origin map excludes Fibonacci and unproved impulse origin.
    if zone is None or zone.zone_version!=slot.zone_version or not zone.associated_mn_w1:
        raise ValueError('V2_PA_COMPONENT_FROZEN_ORIGIN_UNVERIFIED')
    parent=zone if zone.timeframe in {'MN','W1'} else lookup.get(zone.parent_zone_id)
    if parent is None or parent.kind!=zone.kind or parent.zone_stars is None or parent.zone_stars<3.5:
        raise ValueError('V2_PA_COMPONENT_FROZEN_HIGHER_PARENT_UNVERIFIED')
    obs=tuple(ObstacleEvidence(i,*b,role,confirmed,created,True,True,stars,
                 'support_resistance' if method=='horizontal' else method)
              for i,b,role,stars,method,confirmed,created in _rows(s.universe))
    if obs!=s.obstacles or obs!=tuple(h.obstacles):
        raise ValueError('V2_PA_COMPONENT_EXACT_COMPLETE_OBSTACLE_SET_MISMATCH')
    payload=['PA',slot.instrument_id,slot.snapshot_id,slot.timeframe,_utc(s.as_of).isoformat(),
        slot.rules_hash,slot.direction,slot.rule,_utc(p.as_of).isoformat(),zone.zone_id,zone.zone_version]
    expect=CandidateSlot(_digest(payload),'PA',slot.instrument_id,slot.snapshot_id,slot.timeframe,_utc(s.as_of).isoformat(),slot.rules_hash,
        slot.direction,slot.rule,slot.signal_idx,start,_utc(p.as_of).isoformat(),p.evidence_reference,s.evidence_reference,
        dict(p.prefix_digests),dict(s.prefix_digests),zone.zone_id,zone.zone_version,p.zone_proof_id(zone.zone_id))
    if slot!=expect:
        raise ValueError('V2_PA_COMPONENT_EXACT_ORIGINAL_SLOT_MISMATCH')
    z,par=ZoneEvidence.from_structure(zone,source_verified=True),ZoneEvidence.from_structure(parent,source_verified=True)
    ref=digest([p.evidence_reference,s.evidence_reference])
    if (h.zone!=z or h.parent_zone!=par or h.linked_parent_id!=par.zone_id or h.evidence_reference!=ref
        or dict(h.prior_prefix_digests)!=dict(p.prefix_digests) or dict(h.signal_prefix_digests)!=dict(s.prefix_digests)
        or dict(h.signal_market_directions)!=dict(s.direction_by_tf) or h.higher_retracement!=s.higher_retracement
        or h.higher_structure_verified!=s.higher_structure_verified):
        raise ValueError('V2_PA_COMPONENT_TYPED_ORIGINAL_ARCHIVE_MISMATCH')
    return HistoricalPAEvidence(slot.snapshot_id,slot.instrument_id,slot.timeframe,slot.rule,
        p.as_of,s.as_of,dict(p.prefix_digests),dict(s.prefix_digests),
        z,par,obs,par.zone_id,'REBUILT_FROM_APPROVED_PREFIX',ref,True,True,True,True,
        dict(s.direction_by_tf),s.higher_retracement,s.higher_structure_verified,True,pc,sc)


def recompute_pa_v2_inventory_component(frames,asset,slot,component,*,cutoff,rules_hash):
    """Actual-only trusted-packet PA path birth and optional close replay.

    Each close packet is separately owner-pinned; no caller-provided quote
    archives or historical verdicts. The current context is used only for
    source metadata; all future quote/cost inputs are stripped at birth.
    """
    try:
        from src.production.__main__ import rule_hash
        c=_utc(cutoff)
        if (not isinstance(slot,CandidateSlot) or slot.method!='PA' or not isinstance(component,PAInventoryV2ComponentInput)
            or not isinstance(component.path_packets,Mapping) or c is None or c>pd.Timestamp.now(tz='UTC')
            or rules_hash!=rule_hash() or slot.rules_hash!=rules_hash or asset.get('instrument_id')!=slot.instrument_id
            or slot.timeframe not in asset.get('required_execution',())):
            return _out('V2_PA_COMPONENT_SCOPE_TYPE_OR_RULESET_UNVERIFIED')
        end=_utc(frames[slot.timeframe].index[-1])
        if end is None or end>c:return _out('V2_PA_COMPONENT_CURRENT_SOURCE_CUTOFF_UNVERIFIED')
        with ExitStack() as stack:
            p=stack.enter_context(load_actual_evidence(component.root,component.packet_name,analysis_at=c,assets={slot.instrument_id}))
            if not _exact_source(p,frames,slot,end) or _utc(p.as_of)>c:
                return _out('V2_PA_COMPONENT_CURRENT_SOURCE_NOT_EXACT')
            h=_paired(p,slot,c);known=_utc(h.signal_clock.decision_at)
            b=birth_pa_paths(frames,p.asset,slot,p.context,h,known_at=known)
            if b.get('status')=='TECHNICAL_NEGATIVE_SLOT_RECOMPUTED' and b.get('lane')=='ACTUAL_REVIEW_ONLY':
                out=_out('V2_PA_ORIGINAL_TECHNICAL_SIGNAL_FALSE',slot_id=slot.slot_id,
                    signal_state='FALSE',birth_bridge_sha256=b['bridge_sha256'],technical_paths={},canonical_pa_signal_event_id=None)
                out['status']='V2_PA_TECHNICAL_NEGATIVE_SLOT_RECOMPUTED';out['component_sha256']=_digest(out)
                return out
            if b.get('status')!='PARTIAL_TECHNICAL_PATH_BIRTHS' and not isinstance(b.get('pending_e1'),dict):
                return _out('V2_PA_COMPONENT_TECHNICAL_BIRTH_UNPROVED',birth_reason=b.get('reason'),signal_state=b.get('signal_state'))
            paths={e['frozen']['path_id']:e for e in b['births']}
            mapped=set(paths)|({'E1'} if isinstance(b.get('pending_e1'),dict) else set())
            if set(component.path_packets)-mapped:
                return _out('V2_PA_COMPONENT_UNMAPPED_PATH_PACKET_FORBIDDEN')
            results={};replays={}
            for path in sorted(mapped):
                e=paths.get(path)
                packets=component.path_packets.get(path,())
                if not isinstance(packets,tuple) or not all(isinstance(x,V2PAClosedPacket) for x in packets):
                    return _out('V2_PA_COMPONENT_TYPED_ORIGINAL_CLOSE_PACKET_REQUIRED')
                if not packets:
                    results[path]={'status':'FIRST_ACTUAL_QUOTE_NOT_OBSERVED','technical_state':'UNKNOWN'} if path=='E1' else {
                        'status':'BIRTH_ONLY_TRANSITIONS_NOT_RUN','event_id':e['event_id']}
                    continue
                steps=[]
                for item in packets:
                    q=stack.enter_context(load_actual_evidence(component.root,item.packet_name,analysis_at=c,assets={slot.instrument_id}))
                    ce=_utc(q.frames[slot.timeframe].index[-1]);at=_utc(q.as_of)
                    cal=item.calendar
                    # E1 can observe the original first quote with the
                    # same last complete signal candle. E2-E7 retain their
                    # original completed-close-only contract.
                    if path=='E1':
                        valid_time=ce is not None and _utc(slot.cutoff)<=ce
                        valid_calendar=cal is None or (isinstance(cal,VerifiedCalendar) and _utc(cal.cutoff)==ce)
                    else:
                        valid_time=ce is not None and _utc(slot.cutoff)<ce
                        valid_calendar=isinstance(cal,VerifiedCalendar) and _utc(cal.cutoff)==ce
                    if not valid_time or not valid_calendar or at is None or not ce<=at<=c or not _exact_source(q,frames,slot,ce):
                        return _out('V2_PA_COMPONENT_CLOSE_PACKET_SOURCE_OR_CLOCK_MISMATCH')
                    # This reuses the same original paired clocks, not a
                    # later reconstruction from the new packet's chart.
                    qh=q.historical
                    if (type(qh)is not HistoricalPAEvidence or type(qh.prior_clock)is not V2SnapshotClockEvidence or type(qh.signal_clock)is not V2SnapshotClockEvidence
                        or qh.prior_clock.universe!=h.prior_clock.universe or qh.signal_clock.universe!=h.signal_clock.universe
                        or qh.prior_clock.independently_registered_review_sha256!=h.prior_clock.independently_registered_review_sha256
                        or qh.signal_clock.independently_registered_review_sha256!=h.signal_clock.independently_registered_review_sha256
                        or _utc(qh.prior_clock.decision_at)!=_utc(h.prior_clock.decision_at)
                        or _utc(qh.signal_clock.decision_at)!=known):
                        return _out('V2_PA_COMPONENT_CLOSE_PACKET_ORIGINAL_PAIR_MISMATCH')
                    if path=='E1':
                        steps.append(PAE1Decision(q.frames,at,q.context,q.quote_archive,q.timed_cost,item.calendar))
                    else:
                        steps.append(PAClosedStep(q.frames,item.calendar,at,q.context,q.quote_archive,q.timed_cost))
                if path=='E1':
                    replay=replay_pa_e1(frames,p.asset,slot,p.context,h,tuple(steps),known_at=known)
                    replays[path]=replay
                    state=replay.get('technical_state');obs=replay.get('observations') or []
                    last=_utc(obs[-1]['last_complete_bar']) if obs else None
                    results[path]={'status':replay.get('status'),'reason':replay.get('reason'),
                        'event_id':replay.get('canonical_e1_child_id'),'technical_state':state,
                        'last_bar_time':None if last is None else last.isoformat(),
                        'terminal_or_latest_close_observed':state in TERMINAL or (state not in (None,'UNKNOWN','PATH_UNKNOWN') and last==end),
                        'bridge_sha256':replay.get('component_sha256')}
                else:
                    replay=replay_pa_closes(frames,p.asset,slot,p.context,h,tuple(steps),path_id=path,known_at=known)
                    replays[path]=replay
                    ev=replay.get('event') or {};state=ev.get('status');last=_utc(ev.get('last_bar_time'))
                    results[path]={'status':replay.get('status'),'reason':replay.get('reason'),
                        'event_id':e['event_id'],'technical_state':state,'last_bar_time':None if last is None else last.isoformat(),
                        'terminal_or_latest_close_observed':state in TERMINAL or (state not in (None,'UNKNOWN','PATH_UNKNOWN') and last==end),
                        'bridge_sha256':replay.get('bridge_sha256')}
            # No new PA+ or OCO event. Original adapter supplies the current
            # label only when independent original causal sibling/path
            # observations support it. Missing packet/clock remains UNKNOWN.
            from dataclasses import replace
            current=replace(p.context,atr20_before=None,atr20_verified=None,midpoint_structure_proven=None)
            label_adapter=evaluate_pa_adapter(p.frames,p.asset,slot.snapshot_id,slot.signal_idx,slot.direction,current,h,
                as_of=p.as_of,pattern_name=slot.rule,market_as_of=end,quote_archive=p.quote_archive,timed_cost=p.timed_cost) if replays else {}
            labels=parent_observations(b,replays,label_adapter,p.frames[slot.timeframe],slot)
            coverage=resolve_pa_slot(b,replays,label_adapter,p.frames[slot.timeframe],p.asset,slot,p.quote_archive,current,
                decision_at=p.as_of,cutoff=c)
            out=_out('V2_PA_COMPONENT_PARTIAL_NOT_FORMAL_INVENTORY',slot_id=slot.slot_id,
                canonical_pa_signal_event_id=b['canonical_pa_signal_event_id'],birth_bridge_sha256=b['bridge_sha256'],
                original_review_sha256=[h.prior_clock.independently_registered_review_sha256,h.signal_clock.independently_registered_review_sha256],
                obstacle_count=len(h.obstacles),technical_paths=results,unmapped_paths=b['unmapped_paths'],PA_plus=labels['PA_plus'],parent_observations=labels,technical_slot_resolution=coverage)
            out['status']='V2_PA_TECHNICAL_SLOT_ALL_EIGHT_RESOLVED' if coverage['technical_slot_complete'] else 'PARTIAL_V2_PA_COMPONENT_RECOMPUTED';out['component_sha256']=_digest(out)
            return out
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError,sqlite3.Error,OSError) as ex:
        # Codes from original private loader are safe; no path, secret, or
        # private provider data is reflected in public diagnostics.
        reason=str(ex)
        if not reason or len(reason)>100 or any(ch not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_:' for ch in reason):
            reason='V2_PA_COMPONENT_SOURCE_OR_CONTRACT_REJECTED'
        return _out(reason)
