from dataclasses import replace,asdict
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tests.test_historical_lifecycle_v2_gr_runner import fixture
from src.production.integration.historical_inventory import _digest
from src.production.integration.lifecycle_component_runtime import PAComponentBinding,audit_lifecycle_components
from src.production.integration.pa_inventory_v2_component import PAInventoryV2ComponentInput

class TestV2PANegativeRuntime(TestCase):
    def test_verified_exact_v2_negative_or_partial_distinct_from_unknown(self):
        s,b,req=fixture();s=replace(s,method='PA',rule='PINBAR');req=dict(req,slots=[s],requirements_sha256=_digest({'scope':req['scope'],'cutoffs':req['cutoffs'],'slots':[asdict(s)]}))
        component=PAComponentBinding(s.slot_id,PAInventoryV2ComponentInput(Path('/not-real-fixture'),'fixture.json'),{})
        def consume(verdict):
            with patch('src.production.integration.pa_inventory_component.recompute_pa_inventory_component',return_value=verdict):
                return audit_lifecycle_components(req,{'D1':b},{'instrument_id':s.instrument_id},{},(component,),cutoff=s.cutoff,rules_hash=s.rules_hash)
        # Only exercise consumer binding; actual review/source math remain
        # the independent producer's gates, never granted by this fixture.
        neg={'slot_id':s.slot_id,'status':'V2_PA_TECHNICAL_NEGATIVE_SLOT_RECOMPUTED','signal_state':'FALSE','canonical_pa_signal_event_id':None,'technical_paths':{}}
        neg['component_sha256']=_digest(neg);r=consume(neg)
        self.assertEqual(r['recomputed_components'],1);self.assertTrue(r['components'][0]['technical_no_birth']);self.assertFalse(r['formal_exhaustive'])
        changed=dict(neg,signal_state='UNKNOWN');r=consume(changed)
        self.assertEqual(r['recomputed_components'],0);self.assertFalse(r['components'][0]['technical_no_birth']);self.assertFalse(r['live_inventory_ready'])
        part={'slot_id':s.slot_id,'status':'PARTIAL_V2_PA_COMPONENT_RECOMPUTED'};part['component_sha256']=_digest(part);r=consume(part)
        self.assertEqual(r['recomputed_components'],1);self.assertFalse(r['components'][0]['technical_no_birth']);self.assertFalse(r['formal_replay_verified'])
        complete={'slot_id':s.slot_id,'status':'V2_PA_TECHNICAL_SLOT_ALL_EIGHT_RESOLVED','technical_slot_resolution':{'technical_slot_complete':True}};complete['component_sha256']=_digest(complete);r=consume(complete)
        self.assertEqual(r['recomputed_components'],1);self.assertFalse(r['formal_exhaustive']);self.assertFalse(r['live_inventory_ready'])
