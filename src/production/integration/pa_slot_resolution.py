"""Exhaustive *one-slot technical* PA path coverage, never market/A authority.

Used only after original dual-clock/source/birth and per-close replay.
The original E1–E7 kernel defines eight paths (two E3 variants). E8/PA+
are labels, not extra opportunities. Unknown is never a negative.
"""
from .pa_historical_lifecycle import _hash,_valid_seal
from .pa_adapter import _utc
from .automatic_strategy import _quote_prefix
from src.production.lifecycle import make_event,DEFAULT_TTL,TERMINAL

PATHS=frozenset(('E1','E2','E3_BODY','E3_RANGE','E4','E5','E6','E7'))
NEGATIVES={'ZONE_STOP_DOES_NOT_PROTECT_SIGNAL_STRUCTURE','PRICE_ORDER_INVALID',
           'ORIGINAL_MIDPOINT_GEOMETRY_OUTSIDE_PROTECTION'}


def resolve_pa_slot(birth,replays,adapter,frame,asset,slot,archive,context,*,decision_at,cutoff,synthetic_fixture=False):
    """Resolve exact all-eight technical states, through the exact decision.

    No new actual qualification; caller must independently reconstruct the
    birth/replays from authenticated packets. Active final path also needs
    the same original current adapter and typed quote receipt. Waiting at
    the signal is only known if complete original tape proves no post-
    signal quote or no executable touch, and no later close has occurred.
    """
    out={'status':'PA_TECHNICAL_SLOT_INCOMPLETE','technical_slot_complete':False,
         'slot_id':slot.slot_id,'canonical_pa_signal_event_id':birth.get('canonical_pa_signal_event_id'),
         'formal_eligible':None,'formal_exhaustive':False,'live_inventory_ready':False,
         'lane':'SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_REVIEW_ONLY','paths':{}}
    states=out['paths']
    def unknown_all(reason):
        states.update({p:{'state':'UNKNOWN','reason':reason} for p in sorted(PATHS)})
        return out
    try:
        if not _valid_seal(birth) or birth.get('lane')!=out['lane'] or birth.get('slot_id')!=slot.slot_id:
            return unknown_all('ORIGINAL_BIRTH_PROOF_REQUIRED')
        sig=_utc(slot.cutoff);end=_utc(frame.index[-1]);at=_utc(decision_at)
        parent=make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,strategy='PA',
            direction=slot.direction,signal_time=sig.isoformat(),frozen={},ttl=DEFAULT_TTL['PA_WAIT_ENTRY'],status='SIGNAL')['event_id']
        if at is None or at!=_utc(cutoff) or not sig<=end<=at or birth.get('canonical_pa_signal_event_id')!=parent:
            return unknown_all('ORIGINAL_PARENT_OR_DECISION_SCOPE_MISMATCH')
        originals=birth.get('original_paths') or {}
        if set(originals)!=PATHS or set(replays)-PATHS:
            return unknown_all('ORIGINAL_ALL_EIGHT_PATHS_REQUIRED')
        children=birth.get('births') or [];mapped={e['frozen']['path_id']:e for e in children}
        if len(mapped)!=len(children) or set(mapped)-PATHS or 'E1' in mapped:
            return unknown_all('DUPLICATE_OR_FOREIGN_CHILD_SCOPE')
        p1=birth.get('pending_e1') or {};signal_known=_utc(p1.get('signal_known_at'))
        no_quote=False;quote_hash=None;signal_quote_suffix=None
        try:
            q=_quote_prefix(archive,asset,slot.timeframe,at,synthetic_fixture)
            if (end==sig and signal_known is not None and _utc(archive.complete_from)<=signal_known<=at
                and context.quote is not None and context.quote.source==archive.source
                and _utc(context.quote.observed_at)==q.index[-1]
                and (context.quote.sell,context.quote.buy)==(float(q.bid.iloc[-1]),float(q.ask.iloc[-1]))):
                signal_quote_suffix=q.loc[q.index>signal_known]
                no_quote=signal_quote_suffix.empty and not context.path_references
                quote_hash=_hash([(str(t),float(r.bid),float(r.ask))for t,r in q.iterrows()])
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
            pass
        data=adapter.get('result') or {};prov=adapter.get('provenance') or {}
        current={p['path_id']:p for p in data.get('paths',[])}
        current_verified=(data.get('PA_Signal')=='TRUE' and prov.get('typed_live_quote_path_source')=='RECONSTRUCTED_FROM_EXACT_QUOTE_ARCHIVE'
            and prov.get('synthetic_fixture') is synthetic_fixture and _utc(prov.get('analysis_cutoff'))==at
            and all(e['frozen']['signal_engine_event_id']==data.get('event_id') for e in children))
        def current_path(name,expected):
            p=current.get(name) or {};clock=(adapter.get('pa_execution_clock_evidence')or{}).get(name)or{}
            if not current_verified or p.get('status')!=expected:return False
            if expected=='WAIT_ENTRY':
                return p.get('trigger_idx') is None
            return (clock.get('lane')==('SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_SOURCE_ADAPTER_ONLY')
                and (synthetic_fixture or clock.get('actual_clock_verified') is True) and isinstance(clock.get('receipt_sha256'),str)
                and len(clock['receipt_sha256'])==64)
        for name in sorted(PATHS):
            states[name]={'state':'UNKNOWN','reason':'ORIGINAL_PATH_EVIDENCE_INCOMPLETE'}
            orig=originals[name]
            if orig.get('status')=='INVALID' and orig.get('definitive_negative') in NEGATIVES and name not in replays and name not in mapped:
                states[name]={'state':'INAPPLICABLE','reason':orig['definitive_negative'],'original_path_sha256':orig['path_result_sha256']};continue
            expected=make_event(instrument=slot.instrument_id,timeframe=slot.timeframe,zone_id=slot.zone_id,
                strategy='PA_'+name,direction=slot.direction,signal_time=sig.isoformat(),frozen={},
                ttl=DEFAULT_TTL['CONFIRMED'] if name=='E1' else DEFAULT_TTL['PA_WAIT_ENTRY'],status='SIGNAL')['event_id']
            if name=='E1':
                if p1.get('canonical_pa_signal_event_id')!=parent or p1.get('path_id')!=name:continue
            else:
                e=mapped.get(name)
                if not e or e.get('event_id')!=expected or e['frozen']['canonical_pa_signal_event_id']!=parent:continue
            r=replays.get(name)
            if r is None and no_quote:
                states[name]={'state':'WAIT_ENTRY','reason':'EXACT_COMPLETE_ARCHIVE_NO_POST_SIGNAL_QUOTE',
                    'event_id':None if name=='E1' else expected,'quote_archive_sha256':quote_hash};continue
            # E1 may be current in the same signal bucket while the
            # other original siblings are still waiting. Only a complete
            # quote archive proving neither entry nor either boundary
            # has been touched can establish this pre-first-close wait.
            if (r is None and name!='E1' and signal_quote_suffix is not None
                and not signal_quote_suffix.empty and current_path(name,'WAIT_ENTRY')
                and name not in context.path_references):
                fz=mapped[name]['frozen'];p=current[name];long=slot.direction=='long'
                side=signal_quote_suffix.ask if long else signal_quote_suffix.bid
                entry= fz['entry'];stop=fz['stop'];target=fz['target']
                untriggered=(side<entry).all() if (long==(fz['entry_style']=='breakout')) else (side>entry).all()
                # Conservative both-side boundary proof avoids claiming a
                # wait with ambiguous executable spread crossing.
                unbounded=((signal_quote_suffix.bid>stop)&(signal_quote_suffix.ask<target)).all() if long else (
                    (signal_quote_suffix.ask<stop)&(signal_quote_suffix.bid>target)).all()
                if (untriggered and unbounded and (p.get('intended_entry'),p.get('stop'),p.get('target'))==(entry,stop,target)):
                    states[name]={'state':'WAIT_ENTRY','reason':'EXACT_COMPLETE_POST_SIGNAL_ARCHIVE_NO_ENTRY_OR_BOUNDARY_TOUCH',
                        'event_id':expected,'quote_archive_sha256':quote_hash,'observed_at':at.isoformat()}
                    continue
            if not isinstance(r,dict):continue
            if name=='E1':
                obs=r.get('observations')or[]
                if (r.get('status')!='PARTIAL_E1_OBSERVATION_RECOMPUTED' or not obs
                    or r.get('canonical_pa_signal_event_id')!=parent or r.get('canonical_e1_child_id')!=expected
                    or r.get('birth_bridge_sha256')!=birth['bridge_sha256']
                    or r.get('component_sha256')!=_hash({k:v for k,v in r.items()if k!='component_sha256'})
                    or r.get('observed_quote_clock_verified') is not (not synthetic_fixture)):continue
                state=r.get('technical_state');last=_utc(obs[-1]['last_complete_bar']);d=_utc(obs[-1]['decision_at'])
                sha=r['component_sha256'];terminal=r.get('terminal_or_censored') is True
            else:
                if not _valid_seal(r) or r.get('status')!='TECHNICAL_TRANSITION_BOUND' or r.get('original_birth')!=birth:continue
                ev=r['event']
                if ev.get('event_id')!=expected or ev['frozen']!=mapped[name]['frozen'] or ev.get('version')!=1:continue
                state=ev.get('status');last=_utc(ev.get('last_bar_time'));d=_utc(r.get('decision_at'))
                sha=r['bridge_sha256'];terminal=bool(state in TERMINAL)
            if last is None or d is None or not sig<=last<=end or not last<=d<=at:continue
            if terminal and state in TERMINAL:
                states[name]={'state':state,'event_id':expected,'replay_sha256':sha,'terminal_at':d.isoformat()};continue
            # No later unverified intra-session quote may promote a path.
            if last==end and d==at and ((state=='WAIT_ENTRY' and current_path(name,'WAIT_ENTRY'))
                or (state in {'ELIGIBLE','CURRENT'} and current_path(name,'CURRENT'))):
                states[name]={'state':'WAIT_ENTRY' if state=='WAIT_ENTRY' else 'CURRENT',
                    'event_id':expected,'replay_sha256':sha,'observed_at':d.isoformat()}
        if set(states)==PATHS and all(v['state']!='UNKNOWN' for v in states.values()):
            out['status']='PA_TECHNICAL_SLOT_ALL_EIGHT_RESOLVED';out['technical_slot_complete']=True
        out['resolution_sha256']=_hash(out)
        return out
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
        return unknown_all('PA_TECHNICAL_SLOT_CONTRACT_REJECTED')
