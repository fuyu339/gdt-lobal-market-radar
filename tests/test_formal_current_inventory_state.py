"""Actual original lifecycle replay used only in an explicitly synthetic state lane."""
import json,os,sqlite3,tempfile,unittest
from copy import deepcopy
from pathlib import Path
from src.production.lifecycle import make_event
from src.production.lifecycle.recovery import replay_initial_30,frozen_birth_binding
from src.production.lifecycle import formal_current_inventory_state as m
from tests.test_production_lifecycle_recovery import envelope,STAMP,DIGEST

def born(at=26):
    e=envelope();ss=e['steps'];first=ss[at-1];prior=ss[at-2];signal=first['as_of']
    event=make_event(instrument='SYNTHETIC',timeframe='D1',zone_id='Z',strategy='PA',direction='long',signal_time=signal,
        frozen={'stop':90,'target':120,'entry':110,'entry_style':'breakout','zone_version':1},ttl=4,status='WAIT_ENTRY')
    b={'event':event,'frozen_evidence_verified':True,'zone_confirmed_at':prior['as_of'],'zone_frozen_at':prior['as_of'],
       'target_evidence_as_of':signal,'event_snapshot_as_of':signal,'frozen_snapshot_id':'frozen-example','frozen_evidence_id':'original-zone-review',
       'frozen_snapshot_as_of':prior['as_of'],'frozen_prefix_sha256':prior['prefix_sha256'],'frozen_data_snapshot_id':prior['snapshot_id'],'frozen_data_evidence_id':prior['data_evidence_id'],'strategy_evidence_id':first['strategy_evaluations']['PA']['evidence_id']}
    first['births']=[b];first['strategy_evaluations']['PA'].update(outcome='SIGNAL',expected_birth_event_ids=[event['event_id']]);b['frozen_birth_binding_sha256']=frozen_birth_binding(b,first)
    for step in ss[at:min(at+4,len(ss))]:
        step['active_event_transitions']=[{'event_id':event['event_id'],'version':1,'verified':True,'as_of':step['as_of'],'snapshot_id':step['snapshot_id'],'evidence_id':'advance-'+step['as_of'],'frozen_birth_binding_sha256':b['frozen_birth_binding_sha256'],'verified_flags':{'entry_touch':False,'invalidated':False}}]
    return e

def next_day(old=None):
    e=deepcopy(old or envelope());first=e['steps'].pop(0);last=deepcopy(envelope()['steps'][-1]);new=STAMP(31);last.update(as_of=new,snapshot_id='verified-prefix-31',data_evidence_id='data-id-31');last['bar']['bar_end']=new
    for k,r in last['strategy_evaluations'].items():r.update(as_of=new,snapshot_id=last['snapshot_id'],evidence_id=f'{k}-31')
    e['steps'].append(last);e['cutoff']=new;e['calendar_evidence'].update(as_of=new,expected_bar_ends=[s['as_of']for s in e['steps']]);e['warmup_evidence'].update(as_of=first['as_of'],last_bar_end=first['as_of'],snapshot_id=first['snapshot_id'],evidence_id=first['data_evidence_id'],prefix_sha256=first['prefix_sha256'])
    return e

class FormalEventStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir='/tmp');self.root=Path(self.tmp.name);self.db=self.root/'daily-runs.sqlite'
        conn=sqlite3.connect(self.db);conn.execute('CREATE TABLE runs(day TEXT PRIMARY KEY,status TEXT NOT NULL)');conn.execute('INSERT INTO runs VALUES(?,?)',('2026-01-31','READY_WITH_REPORT'));conn.commit();conn.close();self.db.chmod(0o600)
    def tearDown(self):self.tmp.cleanup()
    def save(self,e):return m.rehearse_checkpoint(self.db,{'D1':e},asset='SYNTHETIC',snapshot='checkpoint-source-'+e['cutoff'],decision=e['cutoff'],market=e['cutoff'])
    def head(self):
        with sqlite3.connect(self.db)as conn:
            rows=conn.execute('SELECT payload,payload_sha256 FROM formal_inventory_checkpoint_v1 ORDER BY decision_at').fetchall()
        return json.loads(rows[-1][0]),rows[-1][1],len(rows)
    def test_terminal_state_complete_then_partial_then_new_empty_preserves_original(self):
        e=born();r=replay_initial_30(e);self.assertEqual(r['status'],'COMPLETED');event=r['events'][0];self.assertEqual(event['status'],'EXPIRED')
        self.assertEqual(self.save(e)['status'],'SYNTHETIC_EVENT_STATE_CHECKPOINTED');p,pin,n=self.head();self.assertEqual(n,1);self.assertEqual(p['events'][event['event_id']],event)
        self.assertEqual(self.save(e)['status'],'ALREADY_CHECKPOINTED');self.assertEqual(self.head()[1:],(pin,1))
        broken=next_day();del broken['steps'][10]
        self.assertEqual(self.save(broken)['status'],'SYNTHETIC_STATE_UNKNOWN_PRIOR_PRESERVED');self.assertEqual(self.head()[1:],(pin,1))
        self.assertEqual(self.save(next_day())['status'],'SYNTHETIC_EVENT_STATE_CHECKPOINTED')
        p2,pin2,n2=self.head();self.assertEqual(n2,2);self.assertEqual(p2['prior_checkpoint_sha256'],pin);self.assertEqual(p2['events'][event['event_id']],event)
        self.assertEqual(m.load_seed_reference(self.db,'SYNTHETIC')['status'],'FORMAL_STATE_SEED_MISSING')
        with sqlite3.connect(self.db)as conn:self.assertEqual(conn.execute('SELECT status FROM runs').fetchone()[0],'READY_WITH_REPORT')
    def test_old_active_cannot_be_silently_cleared_or_replayed_out_of_order(self):
        e=born(30);r=replay_initial_30(e);self.assertEqual(r['status'],'COMPLETED');self.assertEqual(r['events'][0]['status'],'WAIT_ENTRY')
        self.save(e);_,pin,n=self.head();r=self.save(next_day())
        self.assertEqual(r['reason'],'FORMAL_STATE_OLDER_ACTIVE_EVENT_REPLAY_REQUIRED');self.assertEqual(self.head()[1:],(pin,n))
        # Prior complete state with an independently reconstructed next event
        # transition can advance exact original history; cannot create new seed
        # from detached payload/current results alone.
        next_e=next_day(e);last=next_e['steps'][-1];birth=next_e['steps'][-2]['births'][0];last['active_event_transitions']=[{'event_id':birth['event']['event_id'],'version':1,'verified':True,'as_of':last['as_of'],'snapshot_id':last['snapshot_id'],'evidence_id':'verified-later-example','frozen_birth_binding_sha256':birth['frozen_birth_binding_sha256'],'verified_flags':{'entry_touch':False,'invalidated':False}}]
        self.assertEqual(self.save(next_e)['status'],'SYNTHETIC_EVENT_STATE_CHECKPOINTED');p2,pin2,n2=self.head();self.assertEqual(n2,2)
        self.assertEqual(next(iter(p2['events'].values()))['age'],1);r=self.save(e);self.assertEqual(r['reason'],'FORMAL_STATE_PRIOR_DECISION_REPLAY_FORBIDDEN');self.assertEqual(self.head()[1:],(pin2,n2))
    def test_terminal_event_revised_history_cannot_replace_expiry(self):
        e=born();self.save(e);_,pin,n=self.head()
        next_e=next_day(e);step=next(s for s in next_e['steps'] if s['as_of']==STAMP(27));step['bar']['low']=89
        for s in next_e['steps']:
            if s['as_of']>STAMP(27):s['active_event_transitions']=[]
        r=replay_initial_30(next_e);self.assertEqual(r['status'],'COMPLETED');self.assertEqual(r['events'][0]['status'],'INVALID')
        out=self.save(next_e);self.assertEqual(out['status'],'SYNTHETIC_STATE_UNKNOWN_PRIOR_PRESERVED');self.assertEqual(self.head()[1:],(pin,n))
    def test_detached_hashed_json_is_only_unverified_prior_seed_and_synthetic_isolated(self):
        self.assertFalse(m.load_seed_reference(self.db,'G18')['current_verified'])
        with self.assertRaisesRegex(ValueError,'FORMAL_STATE_SYNTHETIC_ASSET_SCOPE'):
            m.rehearse_checkpoint(self.db,{'D1':envelope()},asset='G18',snapshot='x',decision=STAMP(30),market=STAMP(30))
        self.save(envelope());p,_,_=self.head()
        # Model an arbitrary local JSON record with a recomputed digest; read
        # API can expose historical reference only and never grants current.
        p.update(instrument_id='G18',lane=m.ACTUAL);raw=m.canonical(p).decode();pin=m.digest(p)
        with sqlite3.connect(self.db)as db:db.execute('INSERT INTO formal_inventory_checkpoint_v1 VALUES(?,?,?,?,?)',(m.ACTUAL,'G18',p['decision_at'],raw,pin));db.commit()
        got=m.load_seed_reference(self.db,'G18');self.assertEqual(got['status'],'FORMAL_STATE_PRIOR_CHECKPOINT_NEEDS_INDEPENDENT_REPLAY');self.assertFalse(got['current_verified'])
        with self.assertRaises(TypeError):
            m.produce_and_checkpoint(self.db,self.root,assets=('G18',),analysis_at=STAMP(30),result=p)
