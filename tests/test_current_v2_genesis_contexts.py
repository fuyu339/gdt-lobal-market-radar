"""Separate V2 inception-root context construction and actual refusal."""
import unittest
from tests import test_historical_genesis_inventory_v2 as genesis_fixture
from tests import test_v2_local_current_positive as current_fixture
from src.production.integration.current_v2_genesis_contexts import (
    rehearse_v2_genesis_context_scope,build_verified_v2_genesis_contexts,evaluate_actual_v2_genesis_asset,_original_contexts)
from src.production.integration.current_inventory_contexts import rehearse_v2_slot_coverage
from src.production.integration.runner import VerifiedAssetContexts,CandidateInventory,GCandidate
from tests.test_formal_obstacle_v2 import H

class TestCurrentV2GenesisContexts(unittest.TestCase):
    def test_full_genesis_original_no_zone_negative_and_context_construction_synthetic_only(self):
        f,a,start,market,clocks=genesis_fixture.fixture()
        r=rehearse_v2_genesis_context_scope(f,a,snapshot_id='fixture',cutoff=market,rules_hash=H,
            official_inception_at=start,market_as_of=market,synthetic_snapshots=clocks)
        self.assertEqual(r['status'],'SYNTHETIC_FULL_GENESIS_CONTEXT_SCOPE_REHEARSED_ONLY',r)
        self.assertEqual(r['required_cutoffs'],2);self.assertEqual(r['required_slots'],1);self.assertEqual(r['known_slots'],1)
        ctx=r['synthetic_contexts'];self.assertIs(type(ctx),VerifiedAssetContexts)
        for inv in (ctx.pa_inventory,ctx.g_inventory):
            self.assertIs(type(inv),CandidateInventory);self.assertFalse(inv.exhaustive_verified)
            self.assertFalse(inv.all_candidates_enumerated);self.assertFalse(inv.point_in_time_revisions_verified)
            self.assertFalse(inv.candidate_ids)
        self.assertIsNone(r['verified_contexts']);self.assertFalse(r['actual_current_inventory_complete'])
        self.assertFalse(r['initial_active_seed_verified']);self.assertFalse(r['formal_A_board_complete'])
        print('GENESIS_ORIGINAL_COMPLETE_NEGATIVE_SCOPE_CONSTRUCTS_ONLY_EXPLICIT_SYNTHETIC_CONTEXTS')

    def test_original_current_typed_candidate_preserved_context_without_synthetic_authority(self):
        frames,asset,cutoff,snaps,slot,req=current_fixture.fixture()
        got=rehearse_v2_slot_coverage(frames,asset,snapshot_id='fixture',cutoff=cutoff,rules_hash=H,synthetic_snapshots=snaps,
            synthetic_gr_requests={slot.slot_id:(req,)})
        self.assertTrue(got['technical_slot_coverage_complete'])
        local=got['local_candidates'];ctx=_original_contexts(local,asset,frames,cutoff,local.event_state_sha256,synthetic=True)
        self.assertEqual(len(ctx.g_candidates),1);self.assertIs(type(ctx.g_candidates[0]),GCandidate)
        self.assertIs(ctx.g_candidates[0].request,req)
        self.assertEqual(ctx.g_inventory.candidate_ids,(local.g_candidates[0].candidate_id,))
        self.assertFalse(ctx.g_inventory.exhaustive_verified);self.assertIsNone(ctx.first_run_replay)
        with self.assertRaisesRegex(ValueError,'CONSTRUCTOR_LANE_MISMATCH'):
            _original_contexts(local,asset,frames,cutoff,local.event_state_sha256,synthetic=False)
        print('ORIGINAL_TYPED_G_CURRENT_CANDIDATE_CONTEXT_AND_EXACT_ID_NOT_SYNTHETIC_FORMAL_A')

    def test_actual_missing_official_root_no_context_or_original_evaluator(self):
        f,a,start,market,clocks=genesis_fixture.fixture()
        from src.production.__main__ import rule_hash
        kw=dict(snapshot_id='fixture',cutoff=market,rules_hash=rule_hash(),genesis_request=None,genesis_evidence=None,
                freshness_evidence=None,catalog_clocks=clocks)
        for fn in (build_verified_v2_genesis_contexts,evaluate_actual_v2_genesis_asset):
            r=fn(f,a,**kw);self.assertEqual(r['status'],'BLOCKED')
            self.assertIsNone(r['verified_contexts']);self.assertFalse(r['initial_active_seed_verified'])
            self.assertFalse(r['actual_current_inventory_complete']);self.assertFalse(r['formal_A_board_complete'])
        print('MISSING_ACTUAL_OFFICIAL_ROOT_BLOCKS_ACTUAL_CONTEXT_AND_EVALUATOR')
