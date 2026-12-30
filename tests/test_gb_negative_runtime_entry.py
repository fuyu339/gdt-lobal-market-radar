from dataclasses import replace,asdict
from unittest import TestCase
from unittest.mock import patch
from tests.test_historical_lifecycle_v2_gr_runner import fixture
from src.production.integration.historical_inventory import _digest
from src.production.integration.lifecycle_component_runtime import GBComponentBinding,audit_lifecycle_components

class TestGBNegativeRuntime(TestCase):
    def test_independent_negative_distinct_from_unknown_not_full_scope(self):
        slot,b,req=fixture();s=replace(slot,rule='G3');req=dict(req,slots=[s],requirements_sha256=_digest({'scope':req['scope'],'cutoffs':req['cutoffs'],'slots':[asdict(s)]}))
        c=GBComponentBinding(s.slot_id,{})
        args=(req,{'D1':b},{'instrument_id':s.instrument_id},{},(c,))
        opts={'cutoff':s.cutoff,'rules_hash':s.rules_hash}
        # Exercise the consumer contract only; the actual source verifier is
        # covered independently and the fixture grants no actual authority.
        with patch('src.production.integration.gb_actual_phase_v2.project_actual_gb',return_value={'status':'NO_BIRTH_TECHNICALLY_VERIFIED','actual_clock_binding_verified':True,'technical_no_birth':True,'reason':'ORIGINAL_WATCH'}):
            r=audit_lifecycle_components(*args,**opts)
        self.assertEqual(r['recomputed_components'],1);self.assertTrue(r['components'][0]['technical_no_birth'])
        self.assertFalse(r['formal_exhaustive']);self.assertFalse(r['live_inventory_ready'])
        with patch('src.production.integration.gb_actual_phase_v2.project_actual_gb',return_value={'status':'UNKNOWN','actual_clock_binding_verified':False,'technical_no_birth':True,'reason':'MISSING_CLOCK'}):
            r=audit_lifecycle_components(*args,**opts)
        self.assertEqual(r['recomputed_components'],0);self.assertFalse(r['components'][0]['technical_no_birth'])
