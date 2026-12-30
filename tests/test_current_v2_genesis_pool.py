"""Real input-only V2 pool boundary and canonical state proof."""
import unittest
from src.production.integration.current_v2_genesis_contexts import (
    V2GenesisAssetInputs,V2CanonicalSlotState,evaluate_actual_v2_genesis_current_pool,_canonical_states)
from src.production.integration.current_inventory_contexts import rehearse_v2_slot_coverage
from src.production.integration.historical_inventory_v2 import rehearse_v2_requirements
from src.production.__main__ import rule_hash
from src.collectors.hybrid_personal_catalog import rows
from tests.test_v2_local_current_positive import fixture
from tests.test_formal_obstacle_v2 import H
from dataclasses import replace

class TestCurrentV2GenesisPool(unittest.TestCase):
    def test_actual_pool_refuses_detached_claim_and_missing_actual_source(self):
        f,asset,c,clocks,slot,request=fixture()
        a=next(x for x in rows() if x['instrument_id']=='G15')
        kw=dict(authorized_assets=('G15',),cutoff=c,rules_hash=rule_hash())
        fake={'status':'ACTUAL_V2_GENESIS_ASSET_EVALUATED','actual_current_inventory_complete':True}
        r=evaluate_actual_v2_genesis_current_pool((fake,),**kw)
        self.assertEqual(r['reason'],'V2_GENESIS_POOL_RAW_TYPED_INPUTS_REQUIRED');self.assertFalse(r['formal_A_board_complete'])
        self.assertIsNone(r['pools']['global']['entries'])
        e=V2GenesisAssetInputs(f,a,'fixture',None,None,None,clocks)
        r=evaluate_actual_v2_genesis_current_pool((e,),**kw)
        self.assertEqual(r['status'],'ACTUAL_V2_GENESIS_POOL_EVALUATED');self.assertFalse(r['actual_evaluations'])
        self.assertEqual(r['pools']['global']['status'],'NOT_RUN_EVIDENCE_INCOMPLETE')
        self.assertIsNone(r['pools']['global']['entries']);self.assertEqual(r['pools']['global']['missing_or_unresolved_assets'],1)
        self.assertFalse(r['formal_A_board_complete'])
        self.assertEqual(evaluate_actual_v2_genesis_current_pool((e,e),**kw)['reason'],'V2_GENESIS_POOL_ASSET_DUPLICATE_OR_SCOPE_MISMATCH')
        self.assertEqual(evaluate_actual_v2_genesis_current_pool((),**dict(kw,authorized_assets=('G30',)))['reason'],'V2_GENESIS_POOL_AUTHORIZED_SCOPE_INVALID')
        print('ACTUAL_POOL_DETACHED_SYNTHETIC_UNAPPROVED_DUPLICATE_ASSET_REJECTED; MISSING_ACTUAL_SOURCE_NO_CURRENT_A')

    def test_recomputed_original_positive_slot_state_membership_and_digest(self):
        f,a,c,clocks,slot,request=fixture()
        kw=dict(snapshot_id='fixture',cutoff=c,rules_hash=H,synthetic_snapshots=clocks)
        r=rehearse_v2_slot_coverage(f,a,**kw,synthetic_gr_requests={slot.slot_id:(request,)})
        req={'slots':r['required_slot_objects']};local=r['local_candidates']
        states=_canonical_states(req,r,local)
        self.assertTrue(all(type(s)is V2CanonicalSlotState for s in states))
        self.assertEqual(len(states),2)
        positive=next(s for s in states if s.kind=='CURRENT')
        self.assertIn(positive.canonical_event_id,local.active_event_ids)
        self.assertEqual(positive.slot_id,slot.slot_id)
        self.assertEqual(positive.prior_evidence_id,slot.prior_evidence_id)
        self.assertEqual(next(s for s in states if s.kind=='NO_BIRTH').canonical_event_id,None)
        with self.assertRaisesRegex(ValueError,'STATE_DIGEST_MISMATCH'):
            _canonical_states(req,r,replace(local,event_state_sha256='0'*64))
        with self.assertRaisesRegex(ValueError,'CANONICAL_MEMBERSHIP_MISMATCH'):
            _canonical_states(req,r,replace(local,active_event_ids=()))
        self.assertFalse(local.actual_current_inventory_complete)
        print('ORIGINAL_POSITIVE_CANONICAL_SLOT_STATE_EXACT; TAMPERED_DIGEST_OR_MEMBERSHIP_REJECTED; SYNTHETIC_NOT_ACTUAL')

    def test_pa_path_receipt_binding_is_exact_and_not_a_pass(self):
        from src.production.integration.current_v2_genesis_contexts import _original_pa_plans
        # A receipt is still independently checked by original assess_plan.
        # This test checks the exact transport rather than inventing validity.
        opaque={'path_id':'E1','gate':None}
        r={'plans':[{'path_id':'E1','status':'WAIT_ENTRY'}],'formal_path_rr_evidence':{'E1':opaque}}
        self.assertEqual(_original_pa_plans(r)[0]['formal_path_rr_evidence'],opaque)
        r['plans'][0]['formal_path_rr_evidence']={'path_id':'E2','gate':True}
        with self.assertRaisesRegex(ValueError,'PA_PATH_RECEIPT_MISMATCH'):_original_pa_plans(r)
        r['plans'][0].pop('formal_path_rr_evidence');r['formal_path_rr_evidence']={}
        with self.assertRaisesRegex(ValueError,'PA_PATH_RECEIPT_MISMATCH'):_original_pa_plans(r)
        print('ORIGINAL_PA_E1_PATH_RECEIPT_INDEX_BINDING_MISSING_OR_MISMATCH_REJECTED')

    def test_consumer_requires_actual_typed_lane_and_exact_current_clock(self):
        from src.production.integration.current_v2_genesis_contexts import (
            assess_verified_v2_genesis_evaluation,V2VerifiedGenesisCurrentContexts,V2VerifiedGenesisAssetEvaluation)
        from src.production.integration.runner import VerifiedAssetContexts
        from datetime import datetime,timezone,timedelta
        a=next(x for x in rows() if x['instrument_id']=='G15');c=datetime(2026,1,1,tzinfo=timezone.utc)
        p=V2VerifiedGenesisCurrentContexts('SYNTHETIC_ONLY',a['instrument_id'],'fixture',c.isoformat(),c.isoformat(),
            'synthetic-source',rule_hash(),H,H,H,H,H,VerifiedAssetContexts(),(),(),(),(),{}, {})
        e=V2VerifiedGenesisAssetEvaluation(p,{**a,'snapshot_id':'fixture'},{'pa_status':'NO_SIGNAL','g_status':'NO_SIGNAL'},(),{})
        with self.assertRaisesRegex(ValueError,'EXACT_TYPED_ACTUAL_EVALUATION_REQUIRED'):
            assess_verified_v2_genesis_evaluation({'proof':p},a,c)
        with self.assertRaisesRegex(ValueError,'ACTUAL_CURRENT_SCOPE_MISMATCH'):
            assess_verified_v2_genesis_evaluation(e,a,c)
        # Even a typed result claiming the actual lane cannot disguise an
        # earlier closed decision as current; its independently accepted
        # scope would still be missing.
        with self.assertRaisesRegex(ValueError,'ACTUAL_CURRENT_SCOPE_MISMATCH'):
            assess_verified_v2_genesis_evaluation(replace(e,proof=replace(p,source_lane='ACTUAL_REVIEW_ONLY')),a,c+timedelta(days=1))
        print('CURRENT_CONSUMER_NO_DETACHED_SYNTHETIC_OR_STALE_ACTUAL_CLAIM')

    def test_genesis_slot_source_requires_fixed_typed_group_not_callback(self):
        from src.production.integration.current_v2_genesis_contexts import _select_genesis_slot_inputs,V2GenesisSlotInputSource
        # The source is not a callable, detached coverage result or a dict.
        # Rejected before the optional production-only packet selector runs.
        kw=dict(snapshot_id='fixture',cutoff=None,rules_hash=H,genesis_request=None,freshness_evidence=None,catalog_clocks={})
        for bad in (lambda:(),{'requirements_verified':True},V2GenesisSlotInputSource({}, {}, '.', {}, None)):
            with self.assertRaisesRegex(ValueError,'TYPED_GROUP_REQUIRED'):
                _select_genesis_slot_inputs(bad,{}, {},{},**kw)
        print('GENESIS_SLOT_SOURCE_FIXED_TYPED_GROUP_ONLY_NO_CALLBACK_OR_DETACHED_RESULT')
