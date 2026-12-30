"""Frozen PA+ and E8 labels on ONE original canonical PA parent.

The original adapter computes all checks and OCO chronology. Independent
causal path replay must support the observations; no label creates a new
event, score, entry, fill, A opportunity or retrospective state.
"""
from .pa_historical_lifecycle import _hash,_valid_seal
from .pa_adapter import _utc
from src.production.lifecycle import TERMINAL
from src.production.pa import TRUE,FALSE,UNKNOWN


def parent_observations(birth,replays,adapter,frame,slot,*,synthetic_fixture=False):
    out={'canonical_pa_signal_event_id':birth.get('canonical_pa_signal_event_id'),
         'PA_plus':UNKNOWN,'PA_plus_e':UNKNOWN,'PA_plus_confirmation_at':None,
         'E8':{f'E8_{x}':{'state':UNKNOWN,'reason':'ORIGINAL_SIBLING_ORDER_UNPROVED'} for x in ('E5','E6','E7')},
         'new_event_ids':[],'formal_eligible':None,'formal_net_RR':None,'actual_fill':None}
    lane='SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_REVIEW_ONLY'
    if not _valid_seal(birth) or birth.get('lane')!=lane or not out['canonical_pa_signal_event_id']:
        return out
    data=adapter.get('result') or {}
    paths={x['path_id']:x for x in data.get('paths',[])}
    prov=adapter.get('provenance') or {}
    if (data.get('PA_Signal')!=TRUE or prov.get('typed_live_quote_path_source')!='RECONSTRUCTED_FROM_EXACT_QUOTE_ARCHIVE'
        or prov.get('synthetic_fixture') is not synthetic_fixture):
        return out
    if any(e['frozen']['signal_engine_event_id']!=data.get('event_id') for e in birth['births']):
        return out
    latest=_utc(frame.index[-1])
    def support(name):
        r=replays.get(name) or {};p=paths.get(name) or {}
        if name=='E1':
            obs=r.get('observations') or []
            if (r.get('status')!='PARTIAL_E1_OBSERVATION_RECOMPUTED' or not obs
                or r.get('canonical_pa_signal_event_id')!=out['canonical_pa_signal_event_id']
                or r.get('birth_bridge_sha256')!=birth['bridge_sha256']
                or r.get('component_sha256')!=_hash({k:v for k,v in r.items() if k!='component_sha256'})
                or r.get('observed_quote_clock_verified') is not (not synthetic_fixture)):
                return None
            state=r.get('technical_state')
            if state!=p.get('status') or _utc(obs[-1]['last_complete_bar'])!=latest or state in {'UNKNOWN','PATH_UNKNOWN'}:return None
            return {'state':state,'trigger':None,'evidence':r['component_sha256']}
        if not _valid_seal(r) or r.get('status')!='TECHNICAL_TRANSITION_BOUND' or r.get('original_birth')!=birth:
            return None
        e=r['event'];state=e.get('status');history=e.get('history',[])
        if state in {'UNKNOWN','PATH_UNKNOWN'} or e['frozen']['path_id']!=name:return None
        if state not in TERMINAL and _utc(e['last_bar_time'])!=latest:return None
        if state!=p.get('status') and not (state=='ELIGIBLE' and p.get('status')=='CURRENT'):return None
        first=next((x for x in history if x.get('status')=='ELIGIBLE'),None)
        trigger=p.get('trigger_idx')
        # Original typed replay records when the technical entry is proved;
        # do not mistake an OHLC-only trigger for a known OCO cancellation.
        if (first is None)!=(trigger is None):return None
        if first is not None and _utc(first['bar_end'])!=_utc(frame.index[trigger]):return None
        return {'state':state,'trigger':trigger,'evidence':r['bridge_sha256']}
    # E8 is the original pairwise observation, not an alternative new path.
    for other in ('E5','E6','E7'):
        key='E8_'+other;a=support('E2');b=support(other);p=paths.get(key) or {}
        if not a or not b:continue
        if p.get('status')=='OCO_OBSERVATION' and p.get('reason') in {'E2_FIRST_CANCEL_OTHER',other+'_FIRST_CANCEL_OTHER'}:
            out['E8'][key]={'state':p['status'],'reason':p['reason'],'sibling_replay_sha256':[a['evidence'],b['evidence']]}
        elif p.get('status')=='PATH_UNKNOWN':
            out['E8'][key]={'state':'PATH_UNKNOWN','reason':p['reason'],'sibling_replay_sha256':[a['evidence'],b['evidence']]}
        elif p.get('status')=='WAIT_ENTRY' and a['trigger'] is None and b['trigger'] is None:
            out['E8'][key]={'state':'WAIT_ENTRY','reason':p['reason'],'sibling_replay_sha256':[a['evidence'],b['evidence']]}
    best=data.get('best_current_path');s=support(best) if best else None
    p=paths.get(best) or {};clock=(adapter.get('pa_execution_clock_evidence') or {}).get(best) or {}
    checks=data.get('PA_plus_checks') or {}
    if (s and s['state'] in {'ELIGIBLE','CURRENT'} and p.get('status')=='CURRENT'
        and clock.get('lane')==('SYNTHETIC_ONLY' if synthetic_fixture else 'ACTUAL_SOURCE_ADAPTER_ONLY')
        and (synthetic_fixture or clock.get('actual_clock_verified') is True)
        and isinstance(clock.get('receipt_sha256'),str) and set(checks)=={'a','b','c','d','e','f'}):
        out['PA_plus_e']=checks['e'];at=data.get('evidence',{}).get('PA_plus_e_confirmation_time')
        if checks['e']==TRUE:
            if _utc(at) not in list(frame.index[slot.signal_idx+1:slot.signal_idx+4]):return out
            out['PA_plus_confirmation_at']=at
        if data.get('PA_plus')==TRUE:
            if data.get('PA_Pass')==TRUE and checks['e']==TRUE and checks['f']==TRUE and p.get('rr_status')=='VERIFIED' and p.get('rr_net')>=2:
                out['PA_plus']=TRUE
        elif data.get('PA_plus')==FALSE:out['PA_plus']=FALSE
        out['PA_plus_original_path']=best
        out['PA_plus_path_replay_sha256']=s['evidence']
        out['PA_plus_clock_receipt_sha256']=clock['receipt_sha256']
    out['original_parent_observation_sha256']=_hash(out)
    return out
