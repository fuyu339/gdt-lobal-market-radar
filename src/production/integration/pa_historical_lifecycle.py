"""Narrow causal PA birth/closed-bar bridge; not an exhaustive A inventory.

The original PA rule engine selects signal geometry. The original generic
lifecycle advances technical path events. No quote, cost or confirmation
from a later decision is allowed into the signal birth. E1 has no known
entry at that cutoff; E8 is OCO observation; PA+ is an enhancement label.
Unknown entry histories cannot be resolved by a later bar.
"""
from dataclasses import dataclass,replace
from hashlib import sha256
import json
from math import isfinite
from copy import deepcopy
from typing import Mapping
import pandas as pd

from src.production.integration.pa_adapter import (
    HistoricalPAEvidence, _utc, _verify_approved, _verify_historical,
    historical_prefix_digests, evaluate_pa_adapter, verify_snapshot_clock,
)
from src.production.integration.historical_inventory import CandidateSlot, VerifiedCalendar, _digest
from src.production.lifecycle import make_event,advance_event,DEFAULT_TTL,TERMINAL
from src.production.pa import PAContext,evaluate_pa,pa_plus_confirmation_e,TRUE,FALSE
from src.patterns import valid_bar

SCHEMA='GDT_PA_CAUSAL_TECHNICAL_PATH_BRIDGE_V1'

def _safe(reason,**extra):
    return {'schema':SCHEMA,'status':'NOT_RUN','reason':reason,'formal_eligible':None,
            'formal_exhaustive':False,'live_inventory_ready':False,'M5':'LOCKED',**extra}

def _hash(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),
                             allow_nan=False,default=str).encode()).hexdigest()

def _seal(record):
    return {**record,'bridge_sha256':_hash(record)}

def _valid_seal(record):
    return isinstance(record,dict) and record.get('bridge_sha256')==_hash({k:v for k,v in record.items() if k!='bridge_sha256'})

def _scope(slot,h):
    return [slot.method,slot.instrument_id,slot.snapshot_id,slot.timeframe,slot.cutoff,
            slot.rules_hash,slot.direction,slot.rule,slot.prior_as_of,slot.zone_id,slot.zone_version]

def birth_pa_paths(frames,asset,slot,context,historical,*,known_at=None,synthetic_fixture=False):
    """Recompute a *single* frozen PA slot at its actual signal decision.

    Receipt transport is explicitly partial: no full seven-method source
    universe, no sibling slot collision resolution, no full replay envelope.
    Actual lane requires original registered historical snapshots via the
    existing adapter's clock checks; synthetic legacy timestamps never
    establish actual source/market eligibility.
    """
    try:
        from src.production.__main__ import rule_hash
        h=historical
        if not isinstance(slot,CandidateSlot) or not isinstance(h,HistoricalPAEvidence) or not isinstance(context,PAContext):
            return _safe('PA_TYPED_BIRTH_INPUT_REQUIRED')
        sig=_utc(slot.cutoff);prior=_utc(slot.prior_as_of)
        if (sig is None or prior is None or slot.method!='PA' or slot.rules_hash!=rule_hash()
            or slot.slot_id!=_digest(_scope(slot,h)) or slot.instrument_id!=asset.get('instrument_id')
            or slot.snapshot_id!=h.snapshot_id or slot.timeframe!=context.timeframe or slot.timeframe not in {'D1','H4'}
            or slot.direction not in {'long','short'} or slot.rule not in {'PINBAR','ENGULFING'}):
            return _safe('PA_SLOT_SCOPE_OR_RULESET_MISMATCH')
        if (slot.zone_id!=(h.zone.zone_id if h.zone else None)
            or slot.zone_version!=(h.zone.zone_version if h.zone else None)
            or h.evidence_reference!=_digest([slot.prior_evidence_id,slot.signal_evidence_id])
            or dict(slot.prior_prefix_digests)!=dict(h.prior_prefix_digests)
            or dict(slot.signal_prefix_digests)!=dict(h.signal_prefix_digests)):
            return _safe('PA_SLOT_HISTORICAL_BINDING_MISMATCH')
        k=_utc(known_at)
        if synthetic_fixture is True and known_at is None:k=sig
        if k is None or k<sig:return _safe('PA_SIGNAL_DECISION_CLOCK_UNVERIFIED')
        explicit=h.signal_clock is not None or h.prior_clock is not None
        if not synthetic_fixture and (not explicit or k!=_utc(h.signal_clock.decision_at)):
            return _safe('PA_ACTUAL_SIGNAL_DECISION_CLOCK_REQUIRED')
        if explicit and k!=_utc(h.signal_clock.decision_at):
            return _safe('PA_SIGNAL_DECISION_NOT_ORIGINAL')
        if context.scoped_targets is not None or context.scoped_target_lane is not None:
            return _safe('PA_SCOPED_RESEARCH_TARGET_FORBIDDEN')
        # Birth consumes only bars available to the original decision.
        prefix={tf:f.loc[f.index<=sig].copy() for tf,f in frames.items()}
        f=prefix[slot.timeframe]
        if not len(f) or _utc(f.index[-1])!=sig or slot.signal_idx!=len(f)-1 or slot.pattern_start_idx!=slot.signal_idx-(slot.rule=='ENGULFING'):
            return _safe('PA_SIGNAL_INDEX_OR_PATTERN_START_MISMATCH')
        if h.zone is not None and (not isinstance(slot.zone_freeze_proof_id,str) or not slot.zone_freeze_proof_id):
            return _safe('PA_ZONE_FREEZE_PROOF_MISSING')
        if explicit and h.zone is not None:
            # V2 clocks carry a complete typed Universe, not a caller's
            # .snapshot object. Independently open its original prior
            # registry/source before comparing the exact zone proof.
            from .formal_v2_clock import V2SnapshotClockEvidence,V2VerifiedSnapshot
            is_v2=type(h.prior_clock) is V2SnapshotClockEvidence
            if is_v2:
                if type(h.signal_clock) is not V2SnapshotClockEvidence:
                    return _safe('PA_V2_MIXED_CLOCK_LANES_FORBIDDEN')
                deadline=_utc(f.iloc[slot.pattern_start_idx]['bar_start'])
                zproof=verify_snapshot_clock(h.prior_clock,prefix,snapshot_id=h.snapshot_id,
                    instrument_id=slot.instrument_id,timeframe=slot.timeframe,market_as_of=prior,
                    latest_decision_at=deadline)
                if type(zproof) is not V2VerifiedSnapshot:
                    return _safe('PA_V2_ORIGINAL_ZONE_CLOCK_UNVERIFIED')
            else:
                if type(h.signal_clock) is V2SnapshotClockEvidence:
                    return _safe('PA_V2_MIXED_CLOCK_LANES_FORBIDDEN')
                zproof=h.prior_clock.snapshot
            if slot.zone_freeze_proof_id!=zproof.zone_proof_id(h.zone.zone_id):
                return _safe('PA_ZONE_FREEZE_PROOF_MISMATCH')
        # Post-signal references are ignored, never hashed or copied.
        c=replace(context,quote=None,quote_current=None,cost_win=None,cost_loss=None,
                  costs_verified=None,cost_source=None,cost_basis=None,path_references={},
                  live_quote_path=None,typed_full_quote_path=None,analysis_cutoff=k,
                  atr20_before=None,atr20_verified=None,midpoint_structure_proven=None)
        errors=_verify_approved(prefix,asset,c,sig,decision_at=k if explicit else None)
        errors+=_verify_historical(h,prefix,asset,c,h.snapshot_id,slot.signal_idx,slot.rule,decision_at=k if explicit else None)
        if errors:return _safe('PA_ORIGINAL_CAUSAL_VERIFIER_REJECTED',reasons=errors)
        r=evaluate_pa(f,slot.direction,slot.signal_idx,h.zone,h.obstacles,c,cutoff_idx=slot.signal_idx,pattern_name=slot.rule)
        if r.PA_Signal!=TRUE:
            if r.PA_Signal==FALSE:
                # The original typed dual-clock/source/role verification
                # completed above. A proven technology negative is not
                # missing input, and creates no canonical event or path.
                return _seal({**_safe('PA_SIGNAL_INSUFFICIENT',signal_state=FALSE),
                    'status':'TECHNICAL_NEGATIVE_SLOT_RECOMPUTED',
                    'lane':'SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_REVIEW_ONLY',
                    'slot_id':slot.slot_id,'births':[],'canonical_pa_signal_event_id':None,
                    'original_signal_result_sha256':_hash(r.to_dict())})
            return _safe('PA_SIGNAL_UNPROVED',signal_state=r.PA_Signal)
        rd=r.to_dict();events=[];unmapped={};pending_e1=None;original_paths={}
        # Preserve the original §30.2 strategy-level canonical identity.
        # Path-specific observations below remain children, not independent
        # strategy births or extra opportunities.
        parent=make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,
            strategy='PA',direction=slot.direction,signal_time=sig.isoformat(),
            frozen={},ttl=DEFAULT_TTL['PA_WAIT_ENTRY'],status='SIGNAL')
        signal_event_id=parent['event_id']
        for p in r.paths:
            if not p.path_id.startswith('E8_'):
                # Preserve exact original kernel disposition, not merely a
                # caller's omitted path or a boolean complete flag. For the
                # combined E3 rejection, only a provably unsafe geometric
                # midpoint is a definitive negative; missing independent
                # structure proof alone remains UNKNOWN.
                negative=None
                if p.status=='INVALID':
                    if p.reason=='ZONE_STOP_DOES_NOT_PROTECT_SIGNAL_STRUCTURE' and p.path_id=='E4':
                        negative=p.reason
                    elif p.reason=='PRICE_ORDER_INVALID':
                        negative=p.reason
                    elif p.path_id in {'E3_BODY','E3_RANGE'} and p.reason=='MIDPOINT_STRUCTURE_PROTECTION_UNPROVEN':
                        atr=rd['evidence'].get('atr20_before_pattern')
                        if isinstance(atr,(int,float)) and isfinite(atr) and atr>0 and h.zone is not None and c.tick_verified is True:
                            eurh4=c.instrument.upper().replace('/','').replace('_','')=='EURUSD' and c.timeframe=='H4'
                            buffer=.0005 if eurh4 else max(c.tick,.1*atr)
                            if p.stop>h.zone.zone_lower-buffer if slot.direction=='long' else p.stop<h.zone.zone_upper+buffer:
                                negative='ORIGINAL_MIDPOINT_GEOMETRY_OUTSIDE_PROTECTION'
                    original_paths[p.path_id]={'status':p.status,'reason':p.reason,'definitive_negative':negative,
                        'path_result_sha256':_hash(p.__dict__)}
                else:
                    original_paths[p.path_id]={'status':p.status,'reason':p.reason,'definitive_negative':None,
                        'path_result_sha256':_hash(p.__dict__)}
            if p.path_id=='E1':
                unmapped[p.path_id]='FIRST_ACTUAL_QUOTE_NOT_KNOWN_AT_BIRTH'
                if (p.intended_entry is None and p.entry_type=='next_quote'
                    and all(isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) and v>0 for v in (p.stop,p.target))
                    and (p.stop<p.target if slot.direction=='long' else p.target<p.stop)):
                    # E1 is still not an event birth with a filled price.
                    # Preserve only signal-frozen geometry for the future
                    # actual first-quote adapter observation.
                    pending_e1={'entry':None,'entry_rule':'NEXT_AVAILABLE_ACTUAL_QUOTE_AFTER_SIGNAL',
                        'stop':p.stop,'target':p.target,'first_obstacle':rd['evidence']['path_obstacles'][p.path_id],
                        'signal_known_at':k.isoformat(),'zone_version':slot.zone_version,'zone_freeze_proof_id':slot.zone_freeze_proof_id,
                        'signal_engine_event_id':r.event_id,'canonical_pa_signal_event_id':signal_event_id,
                        'signal_ohlc':rd['evidence']['signal_ohlc'],'engine_birth_sha256':_hash(rd),'path_id':'E1'}
                continue
            if p.path_id.startswith('E8_'):unmapped[p.path_id]='OCO_OBSERVATION_ONLY';continue
            if p.status!='WAIT_ENTRY' or p.entry_type not in {'breakout','limit'}:
                unmapped[p.path_id]=p.reason;continue
            if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) and v>0 for v in (p.intended_entry,p.stop,p.target)):
                unmapped[p.path_id]='GEOMETRY_UNPROVED';continue
            long=slot.direction=='long'
            if not (p.stop<p.intended_entry<p.target if long else p.target<p.intended_entry<p.stop):
                unmapped[p.path_id]='PRICE_ORDER_UNPROVED';continue
            fz={'entry':p.intended_entry,'stop':p.stop,'target':p.target,'entry_style':p.entry_type,
                'signal_engine_event_id':r.event_id,'canonical_pa_signal_event_id':signal_event_id,'path_id':p.path_id,'zone_id':slot.zone_id,'zone_version':slot.zone_version,
                'rules_hash':slot.rules_hash,'slot_id':slot.slot_id,'zone_freeze_proof_id':slot.zone_freeze_proof_id,
                'prior_prefix_digests':dict(h.prior_prefix_digests),'signal_prefix_digests':dict(h.signal_prefix_digests),
                'signal_known_at':k.isoformat(),'signal_ohlc':rd['evidence']['signal_ohlc'],
                'first_obstacle':rd['evidence']['path_obstacles'][p.path_id],
                'engine_birth_sha256':_hash(rd),'synthetic_fixture':synthetic_fixture is True}
            # The lifecycle helper hashes exact path-specific strategy scope.
            # Original PA signal identity remains separately visible, not
            # superseded by the path-specific technical observation ID.
            e=make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,
                          strategy='PA_'+p.path_id,direction=slot.direction,signal_time=sig.isoformat(),
                          frozen=fz,ttl=DEFAULT_TTL['PA_WAIT_ENTRY'],status='WAIT_ENTRY')
            events.append(e)
        return _seal({'schema':SCHEMA,'status':'PARTIAL_TECHNICAL_PATH_BIRTHS' if events else 'NOT_RUN',
            'lane':'SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_REVIEW_ONLY',
            'formal_eligible':None,'formal_exhaustive':False,'live_inventory_ready':False,'M5':'LOCKED',
            'slot_id':slot.slot_id,'signal_state':r.PA_Signal,'canonical_pa_signal_event_id':signal_event_id,'birth_event_ids':[e['event_id'] for e in events],
            'births':events,'pending_e1':pending_e1,'unmapped_paths':unmapped,'original_paths':original_paths,'PA_plus':'NOT_RUN_LATER_ENHANCEMENT_REQUIRED',
            'formal_net_RR':None,'original_signal_result_sha256':_hash(rd)})
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
        return _safe('PA_BIRTH_CONTRACT_REJECTED')

def _advance_pa_close(receipt,frames,asset,slot,context,historical,calendar,*,path_id,
                     known_at=None,synthetic_fixture=False,quote_context=None,quote_archive=None,timed_cost=None):
    """Advance exactly one next complete, independently verified execution bar.

    Caller must preserve the previously returned receipt. It is reconstructed
    at the original signal prefix before use. No future decision can replace
    a censored previous transition. For actual entry only an original typed
    PA adapter recomputation at this cutoff can authorize advancement.
    """
    try:
        if not _valid_seal(receipt):return _safe('PA_BIRTH_OR_TRANSITION_RECEIPT_INTEGRITY_UNPROVED')
        if receipt.get('status')=='PARTIAL_TECHNICAL_PATH_BIRTHS':
            original=receipt
            evs=[e for e in receipt['births'] if e['frozen']['path_id']==path_id]
            if len(evs)!=1:return _safe('PA_PATH_BIRTH_MISSING_OR_AMBIGUOUS')
            event=evs[0]
        else:
            original=receipt['original_birth'];event=receipt['event']
            if receipt.get('status')!='TECHNICAL_TRANSITION_BOUND' or event['frozen']['path_id']!=path_id:
                return _safe('PA_PREVIOUS_TRANSITION_UNKNOWN_OR_TERMINAL')
        if not _valid_seal(original) or receipt.get('lane')!=('SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_REVIEW_ONLY'):
            return _safe('PA_BIRTH_LANE_OR_INTEGRITY_MISMATCH')
        fz=event['frozen'];sig=_utc(slot.cutoff)
        reconstructed=birth_pa_paths(frames,asset,slot,context,historical,known_at=fz['signal_known_at'],
                                    synthetic_fixture=synthetic_fixture)
        if original!=reconstructed:return _safe('PA_CAUSAL_BIRTH_RECONSTRUCTION_MISMATCH')
        born=next((e for e in original['births'] if e['event_id']==event['event_id']),None)
        if born is None or event['frozen']!=born['frozen'] or event['version']!=1 or event['actual_fill'] is not None or event['actual_pnl'] is not None:
            return _safe('PA_FROZEN_EVENT_OR_VERSION_MISMATCH')
        if event['status'] in TERMINAL:return receipt
        if event['status'] in {'UNKNOWN','PATH_UNKNOWN'}:
            return _safe('PA_PREVIOUS_PATH_CENSORED_NO_RETROSPECTIVE_RESOLUTION',event=deepcopy(event))
        f=frames[slot.timeframe];end=_utc(f.index[-1]);last=_utc(event['last_bar_time']);k=_utc(known_at)
        if synthetic_fixture and k is None:k=end
        if end is None or last is None or k is None or not last<end<=k:return _safe('PA_NEXT_CLOSE_CLOCK_MISSING')
        if not synthetic_fixture and k>pd.Timestamp.now(tz='UTC'):
            return _safe('PA_FUTURE_DECISION_CLOCK_FORBIDDEN')
        last_known=_utc(fz['signal_known_at'] if receipt is original else receipt['decision_at'])
        if last_known is None or k<last_known:return _safe('PA_DECISION_CLOCK_NONMONOTONIC')
        previous_prefix=fz['signal_prefix_digests'] if receipt is original else receipt['transition_prefix_digests']
        if historical_prefix_digests(frames,last)!=previous_prefix:
            return _safe('PA_PRIOR_TRANSITION_PREFIX_REVISED_NO_REPLAY')
        if not isinstance(calendar,VerifiedCalendar) or (calendar.instrument_id,calendar.timeframe,_utc(calendar.cutoff))!=(slot.instrument_id,slot.timeframe,end):
            return _safe('PA_NEXT_CLOSE_CALENDAR_SCOPE_UNVERIFIED')
        if not (calendar.verified is True and calendar.continuity_verified is True and calendar.latest_expected_complete_verified is True and calendar.evidence_id and calendar.source_id):
            return _safe('PA_NEXT_CLOSE_CALENDAR_UNVERIFIED')
        ends=[_utc(t) for t in calendar.expected_bar_ends]
        if None in ends or ends!=sorted(set(ends)) or ends[-1:]!=[end] or last not in ends or ends[ends.index(last)+1:]!=[end]:
            return _safe('PA_GAP_OR_MORE_THAN_ONE_EXPECTED_BAR')
        if list(f.loc[(f.index>last)&(f.index<=end)].index)!=[end]:
            return _safe('PA_GAP_OR_MORE_THAN_ONE_SOURCE_BAR')
        if _verify_approved(frames,asset,context,end,decision_at=k if not synthetic_fixture else None):
            return _safe('PA_NEXT_CLOSE_APPROVED_SOURCE_UNPROVED')
        b=f.iloc[-1]
        if not valid_bar(b):return _safe('PA_NEXT_BAR_INVALID')
        bar_start=_utc(b['bar_start'])
        if bar_start is None or bar_start<last_known:
            return _safe('PA_BAR_BEGAN_BEFORE_PRIOR_DECISION_NO_INTRABAR_BACKFILL')
        bar={'bar_end':end.isoformat(),'is_closed':True,**{key:float(b[key]) for key in ('open','high','low','close')}}
        long=slot.direction=='long'
        hit=(bar['high']>=fz['entry'] if long else bar['low']<=fz['entry']) if fz['entry_style']=='breakout' else (bar['low']<=fz['entry'] if long else bar['high']>=fz['entry'])
        boundary=(bar['low']<=fz['stop'] or bar['high']>=fz['target']) if long else (bar['high']>=fz['stop'] or bar['low']<=fz['target'])
        quote_receipt=None
        if event['status']=='WAIT_ENTRY' and hit and not boundary:
            # Do not infer formal entry from OHLC. Only complete original
            # typed source/quote/cost replay (same signal and immutable path)
            # with its first reference inside this very bar can advance.
            if quote_context is None or quote_archive is None or timed_cost is None:
                return _safe('PA_ENTRY_TOUCH_WITHOUT_TYPED_QUOTE_PATH',event=deepcopy(event))
            out=evaluate_pa_adapter(frames,asset,slot.snapshot_id,slot.signal_idx,slot.direction,
                  quote_context,historical,as_of=k,pattern_name=slot.rule,synthetic_fixture=synthetic_fixture,
                  market_as_of=None if synthetic_fixture else end,quote_archive=quote_archive,timed_cost=timed_cost)
            pd=out.get('result') or {}
            path=next((p for p in pd.get('paths',[]) if p['path_id']==path_id),None)
            clock=out.get('pa_execution_clock_evidence',{}).get(path_id)
            if not path or not isinstance(clock,dict) or (path['intended_entry'],path['stop'],path['target'])!=(fz['entry'],fz['stop'],fz['target']):
                return _safe('PA_ENTRY_TYPED_SOURCE_OR_FROZEN_GEOMETRY_UNPROVED',event=deepcopy(event))
            ref=_utc((clock.get('clock_times') or {}).get('reference_at'))
            if (path['status']!='CURRENT' or path.get('trigger_idx')!=len(f)-1 or ref is None or not last<ref<=end
                or not _utc(fz['signal_known_at'])<ref or clock.get('lane')!=('SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_SOURCE_ADAPTER_ONLY')
                or (not synthetic_fixture and clock.get('actual_clock_verified') is not True)):
                return _safe('PA_ENTRY_TYPED_CLOCK_OR_PATH_UNPROVED',event=deepcopy(event))
            bar.update(verified_entry_path=True,quote_verified=True)
            quote_receipt=clock.get('receipt_sha256')
            if not isinstance(quote_receipt,str) or len(quote_receipt)!=64:
                return _safe('PA_ENTRY_TYPED_RECEIPT_HASH_UNPROVED',event=deepcopy(event))
        # Unknown simultaneous entry/boundary is deliberately passed to
        # original state machine without fabricated order flags.
        advanced=advance_event(event,[bar])
        if advanced['frozen']!=fz or advanced['event_id']!=event['event_id']:return _safe('PA_EVENT_MUTATED')
        pe,pi=pa_plus_confirmation_e(f,slot.direction,slot.signal_idx,len(f)-1,fz['signal_ohlc']['high'],fz['signal_ohlc']['low'])
        return _seal({'schema':SCHEMA,'status':'TECHNICAL_TRANSITION_BOUND','lane':original['lane'],
            'original_birth':original,'event':advanced,'previous_bridge_sha256':receipt['bridge_sha256'],
            'calendar_evidence_id':calendar.evidence_id,'observed_at':end.isoformat(),
            'decision_at':k.isoformat(),'transition_prefix_digests':historical_prefix_digests(frames,end),
            'entry_clock_receipt_sha256':quote_receipt,'formal_eligible':None,'formal_net_RR':None,
            'formal_exhaustive':False,'live_inventory_ready':False,'M5':'LOCKED',
            'PA_plus_e':pe,'PA_plus_confirmation_at':None if pi is None else str(f.index[pi]),
            'PA_plus':'NOT_RUN_FULL_ENHANCEMENT_AND_NET_RR_REQUIRED'})
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
        return _safe('PA_TRANSITION_CONTRACT_REJECTED')


@dataclass(frozen=True)
class PAClosedStep:
    """Original approved prefix/decision and optional typed entry archive."""
    frames:Mapping
    calendar:VerifiedCalendar
    known_at:object=None
    quote_context:PAContext|None=None
    quote_archive:object=None
    timed_cost:object=None


def replay_pa_closes(frames,asset,slot,context,historical,steps,*,path_id,
                     known_at=None,synthetic_fixture=False):
    """Rebuild the causal chain from original evidence, never trust a
    caller-rehashed alleged prior state. A complete trace requires one
    original approved prefix per next close and any original typed entry
    evidence. Missing or censored state stops all later evidence use.
    """
    result=birth_pa_paths(frames,asset,slot,context,historical,known_at=known_at,
                          synthetic_fixture=synthetic_fixture)
    if result.get('status')!='PARTIAL_TECHNICAL_PATH_BIRTHS':
        return result
    for step in steps:
        if not isinstance(step,PAClosedStep):return _safe('PA_TYPED_CLOSE_STEP_REQUIRED')
        result=_advance_pa_close(result,step.frames,asset,slot,context,historical,step.calendar,path_id=path_id,
              known_at=step.known_at,synthetic_fixture=synthetic_fixture,quote_context=step.quote_context,
              quote_archive=step.quote_archive,timed_cost=step.timed_cost)
        if result.get('status')!='TECHNICAL_TRANSITION_BOUND' or result['event']['status'] in TERMINAL|{'UNKNOWN','PATH_UNKNOWN'}:
            break
    return result
