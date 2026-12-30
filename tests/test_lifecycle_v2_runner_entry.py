import unittest
from unittest.mock import patch
from src.production.integration.runner import RuntimeInventoryProof, VerifiedAssetContexts, _runtime_inventory_review
from tests.test_historical_lifecycle_v2_gr_runner import fixture

class TestActualV2RunnerEntry(unittest.TestCase):
    def test_explicit_missing_v2_clocks_never_uses_v1_or_unlocks(self):
        s,b,req=fixture();ctx=VerifiedAssetContexts(runtime_inventory_proof=RuntimeInventoryProof({}, {}, (), v2_catalog_clocks={}))
        with patch('src.production.integration.historical_inventory.enumerate_historical_requirements',side_effect=AssertionError('V1 fallback forbidden')):
            r=_runtime_inventory_review(ctx,{'instrument_id':s.instrument_id},{'D1':b},s.snapshot_id,s.cutoff,s.rules_hash)
        self.assertEqual(r['status'],'NOT_RUN');self.assertEqual(r['reason'],'RAW_HISTORICAL_SCOPE_RECONSTRUCTION_BLOCKED')
        self.assertFalse(r['formal_replay_verified']);self.assertFalse(r['live_inventory_ready'])
    def test_V2_exact_requirements_do_not_establish_full_inventory(self):
        s,b,req=fixture();ctx=VerifiedAssetContexts(runtime_inventory_proof=RuntimeInventoryProof({}, {}, (), v2_catalog_clocks={}))
        # Inject only independent requirements, not a completed candidate or
        # lifecycle proof. The original full runtime gate must still block.
        with patch('src.production.integration.historical_inventory_v2.enumerate_actual_v2_requirements',return_value=req) as call:
            r=_runtime_inventory_review(ctx,{'instrument_id':s.instrument_id},{'D1':b},s.snapshot_id,s.cutoff,s.rules_hash)
        self.assertEqual(call.call_args.kwargs['catalog_clocks'],{})
        self.assertEqual(r['status'],'BLOCKED');self.assertFalse(r['formal_replay_verified']);self.assertFalse(r['live_inventory_ready'])
        self.assertEqual(r['historical_slot_count'],1)
