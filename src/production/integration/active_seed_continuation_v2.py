"""Additive nonempty V1 technical seed transaction rehearsal.

Recompute original prior replay against its exact supplied synthetic frame.
No caller seed/result JSON is accepted. No actual authority is created:
the existing actual exhaustive prior inventory producer cannot yet issue
a nonempty complete root. G phase V2 needs separate exact rederivation;
do not flatten it into this V1 transaction consumer.
"""
from copy import deepcopy
import pandas as pd
from src.production.lifecycle import ACTIVE,TERMINAL,_dt
from src.production.lifecycle.recovery import (_step_error,_transition_error,_birth_error,_frozen_event_digest,
       _method,recover_existing_event,_at)
from src.production.integration.runner import _replay_receipts
from src.production.integration.pa_adapter import historical_prefix_digests

def rehearse_nonempty_seed(prior_envelope,frames,new_steps,*,expected_bar_ends,cutoff):
    """Explicit synthetic-only seam, no external seed or authority flags.

    Per-root new event and transition application is atomic. All prior
    terminal IDs remain reserved; missing/extra or unknown event transitions
    freeze the old state at its last committed root. Reuses original
    recovery validation, not a second strategy implementation.
    """
    result={'schema':'GDT_SYNTHETIC_ACTIVE_SEED_CONTINUATION_V2','status':'NOT_RUN',
            'actual_source_verified':False,'formal_exhaustive':False,'live_inventory_ready':False,
            'formal_trade_eligible':None,'M5':'LOCKED','verified_new_bars':0,'events':[],
            'reason':'ACTUAL_PRIOR_NONEMPTY_AUTHORITATIVE_INVENTORY_UNAVAILABLE'}
    def block(reason):
        return {**result,'status':'PARTIAL' if result['verified_new_bars'] else 'NOT_RUN','reason':reason}
    try:
        prior=deepcopy(prior_envelope);steps=deepcopy(new_steps)
        if prior.get('instrument_id')!='SYNTHETIC':
            return block('SYNTHETIC_ONLY_ACTUAL_ADMISSION_NOT_IMPLEMENTED')
        tf=prior['timeframe'];rules=prior['rules_hash'];start=_dt(prior['cutoff']);end=_dt(cutoff)
        f=frames[tf];past=f.loc[f.index<=pd.Timestamp(start)]
        asset={'instrument_id':'SYNTHETIC','required_execution':[tf]}
        original=_replay_receipts(prior,asset,{tf:past},pd.Timestamp(start),rules)
        if original['status']!='COMPLETED':return block('PRIOR_ORIGINAL_REPLAY_OR_PREFIX_UNVERIFIED')
        old=original['period_receipts'][tf]
        events={e['event_id']:e for e in old['events']}
        if len(events)!=len(old['events']):return block('DUPLICATE_PRIOR_EVENT_ID')
        active={k:e for k,e in events.items() if e['status'] in ACTIVE}
        if set(events)!=set(active)|{k for k,e in events.items() if e['status'] in TERMINAL}:
            return block('PRIOR_EVENT_STATUS_UNKNOWN')
        result['events']=deepcopy(list(events.values()))
        if not active:return block('NONEMPTY_SEED_REQUIRED_FOR_THIS_REHEARSAL')
        # Legacy G single-age transitions cannot replace original two clocks.
        if any(e['strategy'].upper().startswith('G') for e in active.values()):
            return block('G_V2_PHASE_OR_GR_TYPED_REPLAY_REQUIRED')
        if any(e['status'] in {'UNKNOWN','PATH_UNKNOWN'} for e in active.values()):
            return block('UNRESOLVED_PRIOR_EVENT_STATE_CANNOT_BE_DROPPED')
        expected=[_dt(t) for t in expected_bar_ends]
        actual=[t.to_pydatetime() for t in f.index if pd.Timestamp(start)<t<=pd.Timestamp(end)]
        if not expected or expected!=actual or expected!=sorted(set(expected)) or not start<expected[0]<=expected[-1]<=end:
            return block('NEW_COMPLETE_CALENDAR_SCOPE_MISMATCH')
        by_end={_dt(s['as_of']):s for s in steps}
        if len(by_end)!=len(steps) or set(by_end)!=set(expected):
            return block('MISSING_OR_EXTRA_NEW_ROOT')
        warm=prior['warmup_evidence'];prefixes={_dt(warm['as_of']):{
              'prefix_sha256':warm['prefix_sha256'],'snapshot_id':warm['snapshot_id'],
              'data_evidence_id':warm['evidence_id'],'source_signature':warm['source_signature']}}
        paststeps=sorted(prior['steps'],key=lambda s:_dt(s['as_of']))
        for s in paststeps:
            prefixes[_dt(s['as_of'])]={k:s[k] for k in ('prefix_sha256','snapshot_id','data_evidence_id','source_signature')}
        sig=paststeps[-1]['source_signature']
        env={'instrument_id':'SYNTHETIC','timeframe':tf,'rules_hash':rules}
        previous=start
        for root in expected:
            s=by_end[root];err=_step_error(s,root,env)
            if err:return block(err)
            if s['source_signature']!=sig:return block('SOURCE_SIGNATURE_CHANGED_REVERIFY_PRIOR_HISTORY')
            if s['prefix_sha256']!=historical_prefix_digests({tf:f},root)[tf]:
                return block('NEW_ROOT_PREFIX_MISMATCH')
            row=f.loc[pd.Timestamp(root)]
            if row.get('is_closed') not in (True,1) or not all(float(row[k])==float(s['bar'][k]) for k in ('open','high','low','close')):
                return block('NEW_ROOT_BAR_MISMATCH')
            recs=s.get('active_event_transitions')
            if not isinstance(recs,list) or len(recs)!=len(active) or {r.get('event_id') for r in recs}!=set(active):
                return block('ACTIVE_EVENT_RECEIPTS_INCOMPLETE_OR_EXTRA')
            next_events=deepcopy(events)
            for receipt in recs:
                eid=receipt['event_id'];prior_event=active[eid]
                err=_transition_error(receipt,s,root,prior_event)
                if err:return block(err)
                # Recover one complete bar using original exact frozen state.
                calendar={'as_of':root.isoformat(),'verified':True,'latest_expected_complete_verified':True,
                    'calendar_id':prior['calendar_evidence']['calendar_id'],'source_id':prior['calendar_evidence']['source_id'],
                    'instrument_id':'SYNTHETIC','timeframe':tf,'from_exclusive':previous.isoformat(),
                    'expected_bar_ends':[root.isoformat()],'prior_source_signature':sig}
                recovered=recover_existing_event(prior_event,calendar,[s],rules_hash=rules)
                if recovered['status']!='COMPLETED' or recovered['processed_new_bars']!=1:
                    return block('ACTIVE_EVENT_TRANSITION_UNRESOLVED')
                next_events[eid]=recovered['event']
            if not isinstance(s.get('births'),list):return block('BIRTH_ENUMERATION_MISSING')
            born=[]
            for birth in s['births']:
                err=_birth_error(birth,s,env,root,prefixes)
                if err:return block(err)
                e=deepcopy(birth['event']);eid=e['event_id']
                if eid in next_events:return block('DUPLICATE_PRIOR_OR_CURRENT_EVENT_ID')
                if e['strategy'].upper().startswith('G'):return block('G_V2_PHASE_OR_GR_TYPED_REPLAY_REQUIRED')
                e['historical_freeze']={k:birth.get(k) for k in (
                    'zone_confirmed_at','zone_frozen_at','target_evidence_as_of','frozen_snapshot_id',
                    'frozen_evidence_id','frozen_snapshot_as_of','frozen_prefix_sha256','frozen_data_snapshot_id',
                    'frozen_data_evidence_id','event_snapshot_as_of','strategy_evidence_id','frozen_birth_binding_sha256')}
                e['historical_freeze']['original_event_frozen_sha256']=_frozen_event_digest(e)
                next_events[eid]=e;born.append(eid)
            for m in ('PA','G'):
                r=s['strategy_evaluations'][m];observed={k for k in born if _method(next_events[k]['strategy'])==m}
                if observed!=set(r['expected_birth_event_ids']):return block('BIRTH_INVENTORY_MISMATCH')
                if (r['outcome']=='SIGNAL' and not observed) or (r['outcome'] in ('NO_SIGNAL','INSUFFICIENT') and observed):
                    return block('METHOD_OUTCOME_BIRTH_MISMATCH')
                if (r['outcome'] in ('WAIT_CONFIRM','WAIT_RETEST','WAIT_ENTRY','ELIGIBLE','EVENTS_TRACKED')
                        and not observed and not any(_method(e['strategy'])==m for e in active.values())):
                    return block('METHOD_ACTIVE_OUTCOME_WITHOUT_EVENT')
            events=next_events;active={k:e for k,e in events.items() if e['status'] in ACTIVE}
            prefixes[root]={k:s[k] for k in ('prefix_sha256','snapshot_id','data_evidence_id','source_signature')}
            previous=root;result['events']=deepcopy(list(events.values()));result['verified_new_bars']+=1
        return {**result,'status':'SYNTHETIC_TRANSACTION_CONTINUED','reason':'ACTUAL_COMPLETE_PRIOR_INVENTORY_AND_G_PHASE_NOT_ADMITTED'}
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
        return block('MALFORMED_CONTINUATION_EVIDENCE')
