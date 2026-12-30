from dataclasses import replace,asdict
from unittest import TestCase
from unittest.mock import patch
from tests.test_historical_lifecycle_v2_gr_runner import fixture
from src.production.integration.historical_inventory import _digest
from src.production.integration.lifecycle_component_runtime import GBComponentBinding,audit_lifecycle_components

class TestGBConfirmedRuntime(TestCase):
    def test_explicit_quote_window_missing_never_falls_back_to_technical(self):
        slot,b,req=fixture();s=replace(slot,rule='G3');req=dict(req,slots=[s],requirements_sha256=_digest({'scope':req['scope'],'cutoffs':req['cutoffs'],'slots':[asdict(s)]}))
        c=GBComponentBinding(s.slot_id,{},())
        with patch('src.production.integration.gb_actual_phase_v2.project_actual_gb',side_effect=AssertionError('fallback forbidden')):
            r=audit_lifecycle_components(req,{'D1':b},{'instrument_id':s.instrument_id},{},(c,),cutoff=s.cutoff,rules_hash=s.rules_hash)
        self.assertEqual(r['component_count'],1);self.assertEqual(r['components'][0]['kind'],'GB_CONFIRMED');self.assertEqual(r['recomputed_components'],0)
        self.assertFalse(r['formal_exhaustive']);self.assertFalse(r['live_inventory_ready'])
