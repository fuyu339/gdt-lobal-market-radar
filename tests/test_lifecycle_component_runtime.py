import unittest
from dataclasses import replace,asdict
from unittest.mock import patch
from tests.test_historical_lifecycle_v2_gr_runner import fixture
from src.production.integration.historical_inventory import _digest
from src.production.integration.lifecycle_component_runtime import (audit_lifecycle_components,PAComponentBinding,GBComponentBinding,GRConfirmedComponentBinding)
from src.production.integration.runner import RuntimeInventoryProof,VerifiedAssetContexts,_runtime_inventory_review

class TestCombinedLifecycleComponents(unittest.TestCase):
    def test_actual_missing_scope_and_clocks_remain_unverified(self):
        s,b,req=fixture();a={'instrument_id':s.instrument_id}
        def call(r,components):return audit_lifecycle_components(r,{'D1':b},a,{},components,cutoff=s.cutoff,rules_hash=s.rules_hash)
        e=GRConfirmedComponentBinding(s.slot_id,None,None,(),())
        self.assertEqual(call(req,(e,))['recomputed_components'],0)
        self.assertFalse(call(req,(e,))['formal_replay_verified'])
        self.assertEqual(call(req,(e,e))['reason'],'LIFECYCLE_COMPONENT_SLOT_OUTSIDE_OR_DUPLICATED')
        self.assertEqual(call(req,(GBComponentBinding(s.slot_id,{}),))['reason'],'LIFECYCLE_COMPONENT_METHOD_SLOT_MISMATCH')
        self.assertEqual(call(dict(req,requirements_sha256='forged'),(e,))['reason'],'LIFECYCLE_COMPONENT_REQUIREMENT_DIGEST_OR_SCOPE_MISMATCH')
    def test_actual_runner_calls_all_three_routes_and_keeps_global_blocked(self):
        s,b,req=fixture();a={'instrument_id':s.instrument_id}; gb=replace(s,slot_id='gb',rule='G3');pa=replace(s,slot_id='pa',method='PA',rule='PINBAR');slots=[s,gb,pa]
        req=dict(req,slots=slots,requirements_sha256=_digest({'scope':req['scope'],'cutoffs':req['cutoffs'],'slots':[asdict(v) for v in slots]}))
        cs=(GRConfirmedComponentBinding(s.slot_id,None,None,(),()),GBComponentBinding(gb.slot_id,{}),PAComponentBinding(pa.slot_id,None,{}))
        ctx=VerifiedAssetContexts(runtime_inventory_proof=RuntimeInventoryProof({}, {}, (), (), cs))
        with patch('src.production.integration.historical_inventory.enumerate_historical_requirements',return_value=req):
            result=_runtime_inventory_review(ctx,a,{'D1':b},s.snapshot_id,s.cutoff,s.rules_hash)
        self.assertEqual(result['status'],'BLOCKED');self.assertFalse(result['formal_replay_verified']);self.assertFalse(result['live_inventory_ready'])
        review=result['pa_g_lifecycle_components'];self.assertEqual(review['component_count'],3);self.assertEqual(review['recomputed_components'],0)
        self.assertEqual({x['kind'] for x in review['components']},{'PA','GB','GR_CONFIRMED'})
        self.assertFalse(review['formal_exhaustive'])
