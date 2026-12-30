import unittest
from copy import deepcopy
import pandas as pd
from test_production_lifecycle_recovery import envelope,STAMP
from src.production.lifecycle import make_event
from src.production.lifecycle.recovery import frozen_birth_binding
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.active_seed_continuation_v2 import rehearse_nonempty_seed

def fixture():
    p=envelope(True);f=pd.DataFrame([dict(open=100,high=101,low=99,close=100,is_closed=True)]*33,
                                  index=pd.DatetimeIndex([STAMP(i) for i in range(33)]))
    def digest(t):return historical_prefix_digests({'D1':f},t)['D1']
    warm=p['warmup_evidence'];warm['prefix_sha256']=digest(STAMP(0))
    for s in p['steps']:s['prefix_sha256']=digest(s['as_of'])
    first=p['steps'][0];b=first['births'][0];b['frozen_prefix_sha256']=warm['prefix_sha256'];b['frozen_birth_binding_sha256']=frozen_birth_binding(b,first)
    for s in p['steps'][1:5]:s['active_event_transitions'][0]['frozen_birth_binding_sha256']=b['frozen_birth_binding_sha256']
    def birth(prev,step,z):
        event=make_event(instrument='SYNTHETIC',timeframe='D1',zone_id=z,strategy='PA',direction='long',
            signal_time=step['as_of'],frozen={'stop':90,'target':120,'entry':110,'entry_style':'breakout'},ttl=3,status='WAIT_ENTRY')
        b=deepcopy(first['births'][0]);b.update(event=event,zone_confirmed_at=prev['as_of'],zone_frozen_at=prev['as_of'],
          target_evidence_as_of=step['as_of'],event_snapshot_as_of=step['as_of'],frozen_snapshot_as_of=prev['as_of'],
          frozen_prefix_sha256=prev['prefix_sha256'],frozen_data_snapshot_id=prev['snapshot_id'],
          frozen_data_evidence_id=prev['data_evidence_id'],strategy_evidence_id=step['strategy_evaluations']['PA']['evidence_id'])
        step['births']=[b];step['strategy_evaluations']['PA'].update(outcome='SIGNAL',expected_birth_event_ids=[event['event_id']])
        b['frozen_birth_binding_sha256']=frozen_birth_binding(b,step)
        return b
    old=birth(p['steps'][-2],p['steps'][-1],'Z2')
    def step(n):
        s=deepcopy(p['steps'][-2]);t=STAMP(n);s.update(as_of=t,snapshot_id=f'fixture-{n}',data_evidence_id=f'data-{n}',prefix_sha256=digest(t),active_event_transitions=[],births=[])
        s['bar']['bar_end']=t
        for m,r in s['strategy_evaluations'].items():r.update(as_of=t,snapshot_id=s['snapshot_id'],evidence_id=f'{m}-{n}',outcome='NO_SIGNAL',expected_birth_event_ids=[])
        return s
    def rec(step,b):
        return dict(event_id=b['event']['event_id'],version=1,verified=True,as_of=step['as_of'],snapshot_id=step['snapshot_id'],
                    evidence_id='fixture-transition',frozen_birth_binding_sha256=b['frozen_birth_binding_sha256'],verified_flags={'entry_touch':False})
    a,n=step(31),step(32);new=birth(p['steps'][-1],a,'Z3')
    a['active_event_transitions']=[rec(a,old)]
    n['active_event_transitions']=[rec(n,old),rec(n,new)]
    n['strategy_evaluations']['PA']['outcome']='EVENTS_TRACKED'
    return p,{'D1':f},[a,n]

def run(p,f,s):return rehearse_nonempty_seed(p,f,s,expected_bar_ends=[STAMP(31),STAMP(32)],cutoff=STAMP(32))
class TestNonemptySeed(unittest.TestCase):
    def test_recomputed_seed_and_new_birth(self):
        p,f,s=fixture();r=run(p,f,s)
        self.assertEqual(r['status'],'SYNTHETIC_TRANSACTION_CONTINUED',r['reason'])
        self.assertEqual(r['verified_new_bars'],2);self.assertFalse(r['actual_source_verified'])
        self.assertEqual({e['zone_id']:(e['status'],e['age']) for e in r['events']},{'Z':('EXPIRED',4),'Z2':('WAIT_ENTRY',2),'Z3':('WAIT_ENTRY',1)})
        self.assertIsNone(r['formal_trade_eligible'])
    def test_reject_missing_transition_and_atomic(self):
        p,f,s=fixture();s[1]['active_event_transitions'].pop()
        r=run(p,f,s);self.assertEqual(r['status'],'PARTIAL');self.assertEqual(r['verified_new_bars'],1)
        self.assertEqual({e['zone_id']:e['age'] for e in r['events']},{'Z':4,'Z2':1,'Z3':0})
        p,f,s=fixture();s[0]['active_event_transitions'][0]['version']=2
        r=run(p,f,s);self.assertEqual(r['reason'],'TRANSITION_EVENT_VERSION_MISMATCH');self.assertEqual(r['verified_new_bars'],0)
    def test_reject_forged_prior_new_prefix_and_actual_alias(self):
        p,f,s=fixture();p['steps'][-1]['prefix_sha256']='a'*64
        self.assertEqual(run(p,f,s)['reason'],'PRIOR_ORIGINAL_REPLAY_OR_PREFIX_UNVERIFIED')
        p,f,s=fixture();s[0]['prefix_sha256']='a'*64
        self.assertEqual(run(p,f,s)['reason'],'NEW_ROOT_PREFIX_MISMATCH')
        p,f,s=fixture();p['instrument_id']='REAL'
        self.assertEqual(run(p,f,s)['reason'],'SYNTHETIC_ONLY_ACTUAL_ADMISSION_NOT_IMPLEMENTED')
