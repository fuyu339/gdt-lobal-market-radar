import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch
import pandas as pd
from src.production.integration.gb_actual_phase_v2 import _new_original_version,project_actual_gb
from test_gb_actual_phase_v2 import ActualGBTests,P

class TestGBActualFirstAdmission(unittest.TestCase):
    def test_exact_own_first_admission_only(self):
        slot,_,_,_,_,_=ActualGBTests().setup_case()
        prior=pd.Timestamp(slot.prior_as_of);decision=prior+pd.Timedelta(minutes=2)
        member=dict(stable_id='z',version=1,active=True,conversion=None,role='resistance',known_at=prior)
        self.assertTrue(_new_original_version(slot,NS(**member),decision))
        self.assertTrue(_new_original_version(slot,NS(**{**member,'known_at':decision}),decision))
        negatives=[{'known_at':prior-pd.Timedelta(days=1)}, {'known_at':decision+pd.Timedelta(seconds=1)},
                   {'version':2},{'conversion':NS()},{'active':False},{'active':None},{'stable_id':'other'},
                   {'role':'support'},{'known_at':prior.tz_localize(None)},{'version':True}]
        for bad in negatives:
            with self.subTest(bad=bad):self.assertFalse(_new_original_version(slot,NS(**{**member,**bad}),decision))
        self.assertFalse(_new_original_version(replace(slot,zone_version=2),NS(**{**member,'version':2}),decision))
        self.assertFalse(_new_original_version(slot,None,decision))

    def test_entry_rejects_old_role_without_new_birth(self):
        slot,f,c,s,o,latest=ActualGBTests().setup_case()
        s[0].universe.members[0].known_at=pd.Timestamp(slot.prior_as_of)-pd.Timedelta(days=1)
        with patch(P+'verify_actual_clock',side_effect=s),patch(P+'replay_phase_v2') as replay:
            r=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertEqual(r['reason'],'ACTUAL_GB_ORIGINAL_LIFECYCLE_SEED_UNPROVED')
        self.assertEqual(r['status'],'UNKNOWN');self.assertIsNone(r['phase_projection']);replay.assert_not_called()
