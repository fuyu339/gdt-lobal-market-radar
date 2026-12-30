"""Original bound request, canonical current candidate and no synthetic promotion."""
import unittest
from dataclasses import replace
from tests.test_g_old_version_native_adapter import fixture
from src.production.integration import g_original_version_replay as m
from src.production.integration.formal_v2_transport import PreparedRequest
from src.production.integration.current_event_candidate_v2 import _canonical
class OldCurrentMapTests(unittest.TestCase):
    def test_original_native_current_candidate_binding_synthetic_only(self):
        s,f,u,r,z=fixture()
        out=m.rehearse_fixed_original_version_adapter(s,f,u,r,original_zone=z)
        a={'instrument_id':s.instrument_id,'symbol':r.frame.symbol,'quality_grade':'A','checks_passed':5,'required_execution':['D1']}
        got=m._map_native_proved_event(s,out,asset=a,frame=f['D1'],synthetic=True)
        self.assertEqual(got['canonical_event_id'],_canonical(s));self.assertEqual(got['candidate'].request.zone.zone.frozen_idx,40)
        self.assertEqual(got['candidate'].request.obstacles.signal_index,45);self.assertEqual(got['confirmed_age_bars'],0)
        self.assertTrue(got['assessment_eligible']);self.assertTrue(got['candidate'].request.synthetic_fixture)
        with self.assertRaisesRegex(ValueError,'NATIVE_EXECUTION_UNVERIFIED'):
            m._map_native_proved_event(s,out,asset=a,frame=f['D1'])
        # Same native result cannot be relabeled as later-frozen original.
        wrong=replace(out['native_bound_request'],zone=replace(out['native_bound_request'].zone,zone=replace(z,frozen_idx=44)))
        with self.assertRaisesRegex(ValueError,'WRONG_ORIGIN_BINDING'):
            m._map_native_proved_event(s,{**out,'native_bound_request':wrong},asset=a,frame=f['D1'],synthetic=True)
        fake=PreparedRequest(u,f,a,'G',request=r,synthetic=True)
        inputs=m.OldFixedVersionReplayInput(s,f,{},f['D1'].index[40],r.cutoff,r,'unregistered')
        bad=m.map_actual_fixed_old_g_candidate(s,fake,inputs,None,frames=f,asset=a,cutoff=r.cutoff)
        self.assertEqual(bad['status'],'UNKNOWN');self.assertIsNone(bad['candidate']);self.assertFalse(bad['actual_current_event_verified'])
        print('OLD ORIGINAL G NATIVE ACTIVE CANDIDATE REUSES TRUE FROZEN INDEX; SYNTHETIC/REFREEZE REJECTED')
