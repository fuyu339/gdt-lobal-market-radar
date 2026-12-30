"""Original G-R birth bridge; strictly synthetic causal test."""
import unittest
from dataclasses import replace
from copy import deepcopy
from tests.test_production_g_adapter import make
from tests.test_production_g import gr_rows,mirror
from src.production.integration.historical_inventory import CandidateSlot,_digest,_iso
from src.production.integration.historical_lifecycle_v2 import rehearse_g_reversal,derive_actual_g_reversal,rehearse_gr_replay_mapping
from src.production.lifecycle import make_event

def case(path):
    q=make();b=q.frame.bars.copy();short=path=='G2'
    b.loc[:,['open','high','low','close']]=mirror(gr_rows()) if short else gr_rows()
    z=replace(q.zone.zone,lower=100 if short else 99.5,upper=100.5 if short else 100,role='resistance' if short else 'support')
    o=replace(q.obstacles.obstacles[0],lower=89.6 if short else 110,upper=90 if short else 110.4,
              role='support' if short else 'resistance')
    direction='short' if short else 'long';cut=_iso(b.index[45]);prior=_iso(b.index[44])
    payload=['G','G11','fixture','D1',cut,'rules-fixture',direction,path,prior,z.zone_id,z.version]
    s=CandidateSlot(_digest(payload),'G','G11','fixture','D1',cut,'rules-fixture',direction,path,45,45,prior,'fixture-prior',
                    'fixture-signal',{}, {},z.zone_id,z.version,'fixture-archive')
    return s,b,z,(o,)

class TestGRHistoricalLifecycleV2(unittest.TestCase):
    def test_nonempty_gr_birth_then_original_first_confirmation(self):
        for path in ('G1','G2'):
            s,b,z,obs=case(path)
            birth=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01)
            self.assertEqual(birth['status'],'TECHNICAL_BIRTH_DERIVED',birth)
            self.assertEqual(birth['event']['status'],'WAIT_CONFIRM')
            self.assertEqual(birth['event']['last_bar_time'],s.cutoff)
            self.assertIsNone(birth['event']['frozen']['entry']);self.assertEqual(birth['event']['ttl'],3)
            e=birth['event']
            exact=make_event(instrument='G11',timeframe='D1',zone_id=z.zone_id,strategy=path,direction=s.direction,
               signal_time=s.cutoff,frozen=e['frozen'],ttl=3,status='WAIT_CONFIRM')
            self.assertEqual(e,exact)
            self.assertFalse(birth['actual_source_verified']);self.assertIsNone(birth['formal_trade_eligible'])
            after=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01,first_transition=True)
            self.assertEqual(after['status'],'TECHNICAL_FIRST_TRANSITION_VERIFIED',after)
            self.assertEqual(after['event']['status'],'CONFIRMED')
            self.assertEqual(after['event']['confirmed_age'],0)
            self.assertEqual(after['event']['frozen'],e['frozen']);self.assertEqual(after['event']['event_id'],e['event_id'])
            self.assertFalse(after['historical_exhaustive']);self.assertFalse(after['live_inventory_ready'])
            self.assertIsNone(after['formal_net_RR'])
        print('G1_G2_BIRTH_AT_SIGNAL_FIRST_LATER_TECHNICAL_CONFIRMATION_SYNTHETIC_ONLY')

    def test_nonempty_negative_and_wrong_identity_or_future_archive(self):
        s,b,z,obs=case('G1')
        b.iloc[45,b.columns.get_indexer(['open','high','low','close'])]=[103.,104.,102.,103.]
        empty=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01)
        self.assertEqual(empty['status'],'NO_BIRTH_TECHNICALLY_VERIFIED',empty);self.assertIsNone(empty['event'])
        s,b,z,obs=case('G1')
        for changed,archive in [(replace(s,slot_id='forged'),obs),(s,(replace(obs[0],available_idx=46),))]:
            rejected=rehearse_g_reversal(changed,b,z,archive,symbol='XAU/USD',tick_size=.01)
            self.assertEqual(rejected['status'],'UNKNOWN');self.assertIsNone(rejected['event'])
        self.assertEqual(derive_actual_g_reversal(s,{'D1':b},None,None)['status'],'UNKNOWN')
        print('NONEMPTY_NEGATIVE_AND_WRONG_OR_FUTURE_EVIDENCE_REJECTED')

    def test_original_frozen_birth_and_transition_binding(self):
        from src.production.lifecycle.recovery import frozen_birth_binding
        s,b,z,obs=case('G1');s=replace(s,prior_prefix_digests={'D1':'a'*64})
        birth=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01)
        later=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01,first_transition=True);e=birth['event']
        step={'instrument_id':s.instrument_id,'timeframe':s.timeframe,'as_of':s.cutoff,'rules_hash':s.rules_hash,
             'snapshot_id':'fixture-signal-data','strategy_evaluations':{'G':{'evidence_id':'fixture-method','expected_birth_event_ids':[e['event_id']]}}}
        rec={'event':e,'event_snapshot_as_of':s.cutoff,'frozen_snapshot_as_of':s.prior_as_of,'zone_frozen_at':s.prior_as_of,
             'target_evidence_as_of':s.cutoff,'frozen_evidence_id':s.prior_evidence_id,'frozen_snapshot_id':s.snapshot_id,
             'frozen_prefix_sha256':'a'*64,'frozen_evidence_verified':True,'strategy_evidence_id':'fixture-method'}
        rec['frozen_birth_binding_sha256']=frozen_birth_binding(rec,step);step['births']=[rec]
        tr={'event_id':e['event_id'],'version':1,'verified':True,'as_of':later['transition_at'],'snapshot_id':'fixture-next-data',
            'frozen_birth_binding_sha256':rec['frozen_birth_binding_sha256'],'verified_flags':later['verified_flags']}
        ns={'instrument_id':s.instrument_id,'timeframe':s.timeframe,'as_of':later['transition_at'],'rules_hash':s.rules_hash,
            'snapshot_id':'fixture-next-data','active_event_transitions':[tr]}
        bound=rehearse_gr_replay_mapping(s,b,z,obs,symbol='XAU/USD',tick_size=.01,step=step,next_step=ns)
        self.assertEqual(bound['replay_mapping_status'],'EXACT_ORIGINAL_BIRTH_AND_FIRST_TRANSITION_BOUND')
        self.assertFalse(bound['actual_source_verified']);self.assertFalse(bound['historical_exhaustive'])
        bad=deepcopy(step);bad['births'][0]['event']['frozen']['stop']-=.01
        bad['births'][0]['frozen_birth_binding_sha256']=frozen_birth_binding(bad['births'][0],bad)
        self.assertEqual(rehearse_gr_replay_mapping(s,b,z,obs,symbol='XAU/USD',tick_size=.01,step=bad)['status'],'UNKNOWN')
        bad=deepcopy(ns);bad['active_event_transitions'][0]['verified_flags']={'strategy_confirmation_verified':False}
        self.assertEqual(rehearse_gr_replay_mapping(s,b,z,obs,symbol='XAU/USD',tick_size=.01,step=step,next_step=bad)['status'],'UNKNOWN')
        print('ORIGINAL_REPLAY_BIRTH_AND_TRANSITION_EXACT_BINDING_REJECTS_RESEALED_TAMPER')

    def test_no_refreeze_of_prior_existing_or_revised_version(self):
        from types import SimpleNamespace
        from src.production.integration.historical_lifecycle_v2 import _require_new_prior_version
        s,b,z,obs=case('G1');m=SimpleNamespace(stable_id=s.zone_id,version=1,conversion=None,known_at=s.prior_as_of)
        _require_new_prior_version(s,m,s.prior_as_of)
        for changed in (SimpleNamespace(**{**vars(m),'known_at':str(b.index[43])}),
                        SimpleNamespace(**{**vars(m),'version':2}),SimpleNamespace(**{**vars(m),'conversion':'earlier-role'})):
            with self.assertRaisesRegex(ValueError,'G_ORIGINAL_PRIOR_ZONE_LIFECYCLE_SEED_UNPROVED'):
                _require_new_prior_version(s,changed,s.prior_as_of)
        print('OLDER_OR_REVISED_OR_CONVERTED_ZONE_CANNOT_BE_REFROZEN_AS_NEW')

    def test_ambiguous_terminal_order_not_resolved(self):
        s,b,z,obs=case('G1')
        b.iloc[46,b.columns.get_indexer(['open','high','low','close'])]=[101.,120.,80.,101.]
        rejected=rehearse_g_reversal(s,b,z,obs,symbol='XAU/USD',tick_size=.01,first_transition=True)
        self.assertEqual(rejected['status'],'UNKNOWN')
        self.assertIn('AMBIGUOUS',rejected['reason'])
        print('SIMULTANEOUS_BOUNDARY_UNRESOLVED')
