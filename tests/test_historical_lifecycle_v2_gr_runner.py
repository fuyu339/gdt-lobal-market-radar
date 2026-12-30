"""Actual clock absence / exact requirement scope keeps runner proof incomplete."""
import unittest
from dataclasses import asdict
from unittest.mock import patch
from tests.test_historical_lifecycle_v2_gr import case
from src.production.integration.historical_inventory import (GRLifecycleComponentInput,audit_gr_lifecycle_components,_digest)
from src.production.integration.runner import VerifiedAssetContexts,RuntimeInventoryProof,_runtime_inventory_review

def fixture():
    s,b,z,obs=case('G1');scope={'instrument_id':s.instrument_id,'snapshot_id':s.snapshot_id,'cutoff':s.cutoff,'rules_hash':s.rules_hash}
    values={'scope':scope,'cutoffs':[],'slots':[asdict(s)]}
    req={'requirements_verified':True,'scope':scope,'cutoffs':[],'slots':[s],'requirements_sha256':_digest(values)}
    return s,b,req

class TestGRRunnerComponent(unittest.TestCase):
    def test_missing_real_clocks_and_wrong_inventory_component(self):
        s,b,req=fixture();e=GRLifecycleComponentInput(s.slot_id,None,None,{})
        out=audit_gr_lifecycle_components(req,{'D1':b},(e,))
        self.assertEqual(out['component_count'],1);self.assertEqual(out['verified_components'],0)
        self.assertFalse(out['formal_exhaustive']);self.assertFalse(out['live_inventory_ready'])
        self.assertEqual(audit_gr_lifecycle_components(dict(req,requirements_sha256='wrong'),{'D1':b},(e,))['reason'],'GR_LIFECYCLE_REQUIREMENT_DIGEST_MISMATCH')
        self.assertEqual(audit_gr_lifecycle_components(req,{'D1':b},(e,e))['reason'],'GR_LIFECYCLE_COMPONENT_SLOT_OUTSIDE_OR_DUPLICATED')

    def test_runner_calls_independent_component_without_unlocking(self):
        s,b,req=fixture();e=GRLifecycleComponentInput(s.slot_id,None,None,{})
        contexts=VerifiedAssetContexts(runtime_inventory_proof=RuntimeInventoryProof({}, {}, (), (e,)))
        # Fixture injects only requirement enumeration (not clocks, actual
        # replay results, component slots or flags); absent data stays UNKNOWN.
        path='src.production.integration.historical_inventory.enumerate_historical_requirements'
        with patch(path,return_value=req):
            result=_runtime_inventory_review(contexts,{'instrument_id':s.instrument_id},{'D1':b},s.snapshot_id,s.cutoff,s.rules_hash)
        self.assertEqual(result['status'],'BLOCKED')
        self.assertFalse(result['formal_replay_verified']);self.assertFalse(result['live_inventory_ready'])
        self.assertEqual(result['g_reverse_lifecycle_components']['verified_components'],0)
        print('RUNNER_GR_RECOMPUTE_ACTUAL_MISSING_CLOCKS_NO_FULL_INVENTORY')
