"""Explicitly disabled §30.7 current-window interpretation, never actual A."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import os,sqlite3,tempfile,unittest
from tests.test_formal_obstacle_v2 import H
from tests.test_v2_local_current_positive import fixture
from src.production.integration.first_run_current_window_v2 import (
    frozen_current_horizons,inspect_private_archive_state,inspect_actual_bounded_first_run_window,
    rehearse_bounded_current_window,FirstRunWindowReviewEvidence)

class TestFirstRunCurrentWindowV2(unittest.TestCase):
    def test_exact_native_horizon(self):
        h=frozen_current_horizons()
        self.assertEqual({k:h[k] for k in ('PA','G1','G2','G3','G4')},{'PA':6,'G1':9,'G2':9,'G3':12,'G4':12})
        self.assertEqual(h['GR_ROLE_FREEZE_TO_LAST_POSSIBLE_TRACKING_BOUND'],21)
        self.assertIn('UNBOUNDED',h['GB_ROLE_FREEZE_TO_BREAKOUT'])
        self.assertFalse(h['PA_PLUS_NEW_ELIGIBILITY_ORIGIN']);self.assertFalse(h['G5_G6_FORMAL_A_INDEPENDENT_ORIGIN'])

    def test_real_readonly_private_archive_missing_reference_not_global_absence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'daily-runs.sqlite';p.touch();p.chmod(0o600)
            with sqlite3.connect(p) as db:
                db.execute('CREATE TABLE formal_inventory_checkpoint_v1(lane,instrument_id)')
                db.execute('CREATE TABLE formal_inventory_observation_v1(lane,instrument_id,status)')
            original=p.read_bytes();r=inspect_private_archive_state(p,'G18')
            self.assertFalse(r['global_archive_absence_verified'])
            self.assertEqual(original,p.read_bytes())
            with sqlite3.connect(p) as db:
                db.execute("INSERT INTO formal_inventory_observation_v1 VALUES('PRIVATE_CURRENT_PRODUCT','G18','ALREADY_CHECKPOINTED')")
            with self.assertRaisesRegex(ValueError,'PRECEDING_ACTUAL_ARCHIVE_OR_SUCCESS_OBSERVATION_PRESENT'):
                inspect_private_archive_state(p,'G18')
            with sqlite3.connect(p) as db:
                db.execute("DELETE FROM formal_inventory_observation_v1")
                db.execute("INSERT INTO formal_inventory_checkpoint_v1 VALUES('PRIVATE_CURRENT_PRODUCT','G18')")
            with self.assertRaisesRegex(ValueError,'PRECEDING_ACTUAL_ARCHIVE_OR_SUCCESS_OBSERVATION_PRESENT'):
                inspect_private_archive_state(p,'G18')
            print('PRIVATE_STATE_READONLY_LOCAL_ABSENCE_NOT_GLOBAL_ARCHIVE_ABSENCE_PRIOR_HEAD_OR_SUCCESS_REJECTED')

    def test_actual_candidate_cannot_accept_self_asserted_or_missing_registration(self):
        for review in ({'historical_exhaustive':True},FirstRunWindowReviewEvidence(b'{}',sha256(b'{}').hexdigest())):
            r=inspect_actual_bounded_first_run_window({}, {'instrument_id':'G18'},snapshot_id='candidate',cutoff=None,
                rules_hash=H,source_request=None,freshness_evidence=None,review_evidence=review,catalog_clocks={},private_state_db='/nonexistent')
            self.assertEqual(r['status'],'BLOCKED');self.assertFalse(r['production_activation_allowed'])
            self.assertFalse(r['actual_current_inventory_complete']);self.assertIsNone(r['actual_ranking'])

    def test_full_synthetic_current_window_positive_original_rank_no_actual_claim(self):
        f,a,c,clocks,s,q=fixture()
        a={**a,'pool':'global','asset_class':'GOLD'}
        r=rehearse_bounded_current_window(f,a,snapshot_id='fixture',cutoff=c,rules_hash=H,synthetic_snapshots=clocks,
            synthetic_gr_requests={s.slot_id:(q,)})
        self.assertEqual(r['status'],'SYNTHETIC_BOUNDED_CURRENT_WINDOW_REVIEW_REHEARSED_ONLY',r)
        self.assertEqual(r['required_slots'],r['known_slots'])
        self.assertEqual(r['synthetic_ranking']['counts']['global_opportunities'],1)
        b=r['horizon_receipt']['execution_windows']['D1'];self.assertEqual(b['minimum_older_origin_age'],30)
        self.assertTrue(all(x['older_than_replayed_window_current_excluded_only'] for x in b['current_path_bounds'].values()))
        self.assertFalse(r['historical_exhaustive']);self.assertFalse(r['initial_active_seed_verified'])
        self.assertFalse(r['production_activation_allowed']);self.assertFalse(r['formal_A_board_complete'])
        self.assertIsNone(r['actual_ranking']);self.assertEqual(r['historical_state'],'OLDER_UNKNOWN_OR_ORIGINAL_PRESERVED')
        print('BOUNDED_CURRENT_SYNTHETIC_ORIGINAL_RANK_ONLY',r['required_slots'],r['known_slots'],r['synthetic_ranking']['counts'])

    def test_registered_archive_search_receipt_must_bind_actual_local_scope_and_all_external_searches(self):
        from src.production.integration.first_run_current_window_v2 import _archive_review,FirstRunArchiveSearchEvidence,ARCHIVE_SCHEMA,ARCHIVE_SCOPES
        import json
        c='2026-01-01T00:00:00+00:00'
        base={'schema':ARCHIVE_SCHEMA,'instrument_id':'G18','rules_hash':H,'reviewed_at':c,
            'local_archive_observation_sha256':H,'independent_review_reference':'test-review-reference',
            'searched_sources':{k:'test-record-reference' for k in ARCHIVE_SCOPES},'prior_archive_found':False,'unresolved_searches':[]}
        def go(d):
            b=json.dumps(d).encode();pin=sha256(b).hexdigest()
            review={'instrument_id':'G18','rules_hash':H,'independent_archive_search_evidence_sha256':pin,
                    'independent_archive_search_reference':base['independent_review_reference']}
            return _archive_review(FirstRunArchiveSearchEvidence(b,pin),review,{'instrument_id':'G18','receipt_sha256':H},c)
        # Parser test only: never actual source authority, never actual A.
        r=go(base);self.assertTrue(r['registered_review_reports_no_prior_archive']);self.assertFalse(r['global_archive_absence_verified'])
        for altered in ({**base,'prior_archive_found':True},{**base,'unresolved_searches':['missing archive']},
                        {**base,'searched_sources':{}},{**base,'local_archive_observation_sha256':'0'*64}):
            with self.assertRaises(ValueError):go(altered)
        print('REGISTERED_ARCHIVE_SEARCH_REVIEW_SCOPE_COMPLETE_BUT_NOT_GLOBAL_ABSENCE_AUTHORITY')
