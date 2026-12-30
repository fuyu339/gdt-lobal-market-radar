"""E1 original next-quote technical observation and six-close replay.

The signal freezes §21.1 protection and first barrier, but has no E1 entry
price. We do not synthesize a new generic intrabar transition rule. The
existing PA adapter/kernel observes the first typed legal quote, then its
own original lifecycle at independent successive decisions. Actual V2
transport supplies operator-pinned source/clock/quote/tariff packets; this
module never obtains authority or asserts a formal A qualification.
"""
from dataclasses import dataclass,replace
from typing import Mapping
from math import isfinite

import pandas as pd

from .pa_historical_lifecycle import birth_pa_paths,_hash
from .pa_adapter import evaluate_pa_adapter,historical_prefix_digests,pa_reference_in_execution_bucket,_utc
from .automatic_strategy import _quote_prefix,_first_after,_cost
from .pa_execution_clock import prepare
from .historical_inventory import VerifiedCalendar
from src.production.lifecycle import make_event,DEFAULT_TTL,TERMINAL
from src.production.pa import PAContext,EntryEvidence

SCHEMA='GDT_PA_E1_ORIGINAL_FIRST_QUOTE_LIFECYCLE_V1'

@dataclass(frozen=True)
class PAE1Decision:
    frames:Mapping
    known_at:object
    context:PAContext
    quote_archive:object
    timed_cost:object
    calendar:VerifiedCalendar|None=None


def _out(reason,**extra):
    return {'schema':SCHEMA,'status':'NOT_RUN','reason':reason,'formal_net_RR':None,
         'formal_eligible':None,'formal_exhaustive':False,'live_inventory_ready':False,
         'formal_replay_verified':False,'actual_fill':None,'actual_pnl':None,'M5':'LOCKED',**extra}


def _quote_rows(q):
    return [(str(t),float(r.bid),float(r.ask)) for t,r in q.iterrows()]


def replay_pa_e1(frames,asset,slot,birth_context,historical,decisions,*,known_at=None,synthetic_fixture=False):
    """Recompute from immutable signal evidence and original typed decisions.

    Caller actual lane must have independently owner-pinned packet provenance
    from formal_v2_transport (the V2 inventory wrapper obtains it); original
    adapter/source clock and quote/cost checks are repeated here. Missing
    decisive first quote, quote revision, bar gap, or ambiguity stops replay.
    """
    try:
        b=birth_pa_paths(frames,asset,slot,birth_context,historical,known_at=known_at,synthetic_fixture=synthetic_fixture)
        pending=b.get('pending_e1')
        if not isinstance(pending,dict):
            return _out('E1_ORIGINAL_SIGNAL_FROZEN_GEOMETRY_UNPROVED',birth_reason=b.get('reason'))
        sig=_utc(slot.cutoff);sk=_utc(pending['signal_known_at'])
        lane='SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_REVIEW_ONLY'
        base={'lane':lane,'canonical_pa_signal_event_id':pending['canonical_pa_signal_event_id'],
              'signal_identity_time':sig.isoformat(),'original_signal_known_at':sk.isoformat(),
              'birth_bridge_sha256':b['bridge_sha256'],'frozen_e1_geometry':pending}
        if not isinstance(decisions,tuple) or not all(isinstance(x,PAE1Decision) for x in decisions):
            return _out('E1_TYPED_ORIGINAL_DECISIONS_REQUIRED',**base)
        if not decisions:
            return _out('E1_NEXT_ACTUAL_QUOTE_NOT_OBSERVED',**base,technical_state='UNKNOWN')
        prior_end=sig;prior_k=sk;prior_prefix=dict(historical.signal_prefix_digests)
        prior_quotes=None;reference=None;observations=[];child_id=None
        result=None
        for step in decisions:
            f=step.frames[slot.timeframe];end=_utc(f.index[-1]);k=_utc(step.known_at)
            if (end is None or k is None or not prior_end<=end<=k or not prior_k<k
                or not synthetic_fixture and k>pd.Timestamp.now(tz='UTC')
                or set(step.frames)!=set(frames) or end not in f.index or sig not in f.index):
                return _out('E1_DECISION_OR_CLOSE_CLOCK_INVALID',**base,observations=observations)
            if historical_prefix_digests(step.frames,prior_end)!=prior_prefix:
                return _out('E1_PRIOR_APPROVED_PREFIX_REVISED_NO_REPLAY',**base,observations=observations)
            age=len(f)-1-slot.signal_idx
            if age>6:
                return _out('E1_MISSING_ORIGINAL_SIXTH_CLOSE_NO_LATER_RECOVERY',**base,observations=observations)
            if end>prior_end:
                cal=step.calendar
                if (not isinstance(cal,VerifiedCalendar) or
                    (cal.instrument_id,cal.timeframe,_utc(cal.cutoff))!=(slot.instrument_id,slot.timeframe,end)
                    or cal.verified is not True or cal.continuity_verified is not True or cal.latest_expected_complete_verified is not True
                    or not cal.evidence_id or not cal.source_id):
                    return _out('E1_NEXT_COMPLETE_BAR_CALENDAR_UNPROVED',**base,observations=observations)
                ends=[_utc(t) for t in cal.expected_bar_ends]
                if (None in ends or ends!=sorted(set(ends)) or ends[-1:]!=[end] or prior_end not in ends
                    or ends[ends.index(prior_end)+1:]!=[end] or list(f.loc[f.index>prior_end].index)!=[end]):
                    return _out('E1_GAP_OR_MORE_THAN_ONE_COMPLETE_BAR',**base,observations=observations)
                bar_start=_utc(f.iloc[-1]['bar_start'])
                # First E1 quote may occur inside the first completed bar.
                # That entire bar must be after the signal decision, not
                # necessarily after the first quote (original PA kernel
                # handles same-bar ambiguity). Later bars cannot include
                # time preceding the prior original decision.
                lower=sk if age==1 else prior_k
                if bar_start is None or bar_start<lower:
                    return _out('E1_BAR_BEGAN_BEFORE_REQUIRED_DECISION_NO_INTRABAR_BACKFILL',**base,observations=observations)
            elif reference is None and end!=sig:
                return _out('E1_FIRST_QUOTE_DECISION_SCOPE_UNPROVED',**base,observations=observations)
            # Enforce original raw typed quote archive, exact first quote
            # strictly after signal-known clock, and original verified costs.
            # Atr and midpoint overrides cannot rewrite signal geometry.
            c=step.context
            if not isinstance(c,PAContext) or _utc(c.analysis_cutoff)!=k:
                return _out('E1_ORIGINAL_CONTEXT_DECISION_MISMATCH',**base,observations=observations)
            c=replace(c,atr20_before=None,atr20_verified=None,midpoint_structure_proven=None)
            q=_quote_prefix(step.quote_archive,asset,slot.timeframe,k,synthetic_fixture)
            at=_first_after(q,step.quote_archive,sk)
            side='ask' if slot.direction=='long' else 'bid'
            price=float(q.loc[at,side]);ref=c.path_references.get('E1')
            if (not isinstance(ref,EntryEvidence) or ref.verified is not True or ref.first_available is not True
                or ref.source!=step.quote_archive.source or _utc(ref.observed_at)!=at or ref.price!=price
                or not sk<at<=k or not pa_reference_in_execution_bucket(f,at)):
                return _out('E1_FIRST_TYPED_QUOTE_OR_SESSION_UNPROVED',**base,observations=observations)
            if not 0<price or not isfinite(price):
                return _out('E1_FIRST_QUOTE_INVALID',**base,observations=observations)
            if reference is not None and (reference['observed_at']!=at.isoformat() or reference['price']!=price
               or reference['source']!=ref.source or _quote_rows(q.loc[q.index<=prior_k])!=prior_quotes):
                return _out('E1_ORIGINAL_FIRST_QUOTE_OR_PREFIX_REVISED',**base,observations=observations)
            if reference is None and (age>1 or age==1 and at>end):
                return _out('E1_FIRST_QUOTE_NOT_IN_ORIGINAL_FIRST_BAR',**base,observations=observations)
            # Original source/cost and full typed tape preparation. Even
            # a terminal path with no current RR receipt must have a legal
            # first reference and typed archive before being observed.
            win,loss=_cost(step.timed_cost,step.quote_archive,q,at,k,slot.instrument_id,slot.direction,synthetic_fixture)
            if (win,loss)!=(c.cost_win,c.cost_loss):
                return _out('E1_ORIGINAL_COST_TOTAL_MISMATCH',**base,observations=observations)
            prepare(f,asset,c,historical,slot.signal_idx,k,step.quote_archive,step.timed_cost,
                    synthetic=synthetic_fixture,explicit=not synthetic_fixture)
            r=evaluate_pa_adapter(step.frames,asset,slot.snapshot_id,slot.signal_idx,slot.direction,c,historical,
                    as_of=k,pattern_name=slot.rule,synthetic_fixture=synthetic_fixture,
                    market_as_of=None if synthetic_fixture else end,
                    quote_archive=step.quote_archive,timed_cost=step.timed_cost)
            data=r.get('result') or {}
            p=next((x for x in data.get('paths',[]) if x['path_id']=='E1'),None)
            if (not p or data.get('PA_Signal')!='TRUE' or data.get('event_id')!=pending['signal_engine_event_id']
                or p.get('entry_type')!='next_quote' or p.get('intended_entry')!=price
                or (p.get('stop'),p.get('target'))!=(pending['stop'],pending['target'])
                or data.get('evidence',{}).get('path_obstacles',{}).get('E1')!=pending['first_obstacle']
                or (r.get('provenance') or {}).get('typed_live_quote_path_source')!='RECONSTRUCTED_FROM_EXACT_QUOTE_ARCHIVE'):
                return _out('E1_ORIGINAL_ADAPTER_OR_FROZEN_GEOMETRY_UNPROVED',**base,observations=observations)
            clock=r.get('pa_execution_clock_evidence',{}).get('E1') or {}
            if p['status']=='CURRENT' and (clock.get('clock_times',{}).get('reference_at')!=at.isoformat()
                or clock.get('lane')!=('SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_SOURCE_ADAPTER_ONLY')
                or not isinstance(clock.get('receipt_sha256'),str)
                or not synthetic_fixture and clock.get('actual_clock_verified') is not True):
                return _out('E1_CURRENT_TYPED_EXECUTION_CLOCK_UNPROVED',**base,observations=observations)
            if reference is None:
                # Only now bind a child observation. Its canonical identity
                # uses original signal scope; no generic event is inserted
                # at signal or assigned a fabricated entry at that time.
                e=make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,
                          strategy='PA_E1',direction=slot.direction,signal_time=sig.isoformat(),
                          frozen={'entry':None,'stop':pending['stop'],'target':pending['target']},
                          ttl=DEFAULT_TTL['CONFIRMED'],status='SIGNAL')
                child_id=e['event_id']
                reference={'observed_at':at.isoformat(),'known_at':k.isoformat(),'price':price,
                           'side':side,'source':ref.source,'actual_fill':None}
            state=p['status']
            obs={'decision_at':k.isoformat(),'last_complete_bar':end.isoformat(),'signal_age_completed_bars':age,
                 'adapter_path_event_id':data['event_id']+'|E1','technical_state':state,
                 'adapter_reason':p.get('reason'),'quote_prefix_sha256':_hash(_quote_rows(q)),
                 'entry_clock_receipt_sha256':clock.get('receipt_sha256'),
                 'first_reference':reference,'original_path_result_sha256':_hash(p),
                 'history_freshness':1 if any(x.get('history_freshness')==1 for x in p.get('life',[])) else None}
            observations.append(obs)
            result={**_out('E1_ORIGINAL_TECHNICAL_OBSERVATION_ONLY',**base,observations=observations),
                'status':'PARTIAL_E1_OBSERVATION_RECOMPUTED','technical_state':state,'canonical_e1_child_id':child_id,
                'first_reference':reference,'actual_entry_execution_claimed':False,
                'terminal_or_censored':state in TERMINAL|{'UNKNOWN','PATH_UNKNOWN'},
                'original_sixth_bar_processed':age==6,'observed_quote_clock_verified':not synthetic_fixture}
            result['component_sha256']=_hash(result)
            if state in TERMINAL|{'UNKNOWN','PATH_UNKNOWN'}:return result
            if age==6:
                # The frozen PA engine must have treated the sixth complete
                # bar as terminal/unknown; never make a seventh live path.
                return _out('E1_SIXTH_CLOSE_NONTERMINAL_ADAPTER_CONFLICT',**base,observations=observations)
            prior_end=end;prior_k=k;prior_prefix=historical_prefix_digests(step.frames,end);prior_quotes=_quote_rows(q)
        return result if result is not None else _out('E1_NEXT_ACTUAL_QUOTE_NOT_OBSERVED',**base)
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
        return _out('E1_ORIGINAL_TYPED_QUOTE_COST_OR_CONTRACT_UNPROVED')
