"""Narrow historical inventory consumer refuses missing original clocks
and synthetic promotion. Existing authentic clock verifier is reused."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from tests.test_pa_historical_lifecycle_bridge import fixture
from src.production.integration.pa_inventory_component import (
    PAInventoryComponentInput,recompute_pa_inventory_component,
)

class PAInventoryComponentTests(TestCase):
    def test_synthetic_source_cannot_enter_actual_component(self):
        f,a,h,c,s=fixture()
        with patch('src.production.integration.pa_inventory_component.birth_pa_paths') as born:
            out=recompute_pa_inventory_component(f,a,s,{}, {},PAInventoryComponentInput(c),cutoff=s.cutoff,rules_hash=s.rules_hash)
            self.assertEqual(out['reason'],'PA_COMPONENT_SYNTHETIC_SOURCE_FORBIDDEN')
            born.assert_not_called()
        self.assertFalse(out['formal_replay_verified']);self.assertFalse(out['live_inventory_ready'])
        self.assertIsNone(out['formal_eligible'])

    def test_missing_original_catalogs_fail_before_any_birth(self):
        f,a,h,c,s=fixture()
        # This is only a missing-root contract test, never a legal market
        # or synthetic positive. No source data is accepted or used.
        a={**a,'periods':{tf:{**meta,'source_id':'missing-original-source-fixture'}
                        for tf,meta in a['periods'].items()}}
        with patch('src.production.integration.pa_inventory_component.birth_pa_paths') as born:
            out=recompute_pa_inventory_component(f,a,s,{}, {},PAInventoryComponentInput(c),cutoff=s.cutoff,rules_hash=s.rules_hash)
            self.assertEqual(out['reason'],'PA_COMPONENT_ORIGINAL_CATALOG_CLOCKS_MISSING')
            born.assert_not_called()
        self.assertIsNone(out['formal_net_RR']);self.assertFalse(out['formal_exhaustive'])
        bad=recompute_pa_inventory_component(f,a,replace(s,rules_hash='forged'),{}, {},PAInventoryComponentInput(c),cutoff=s.cutoff,rules_hash=s.rules_hash)
        self.assertEqual(bad['reason'],'PA_COMPONENT_SCOPE_TYPE_OR_RULESET_UNVERIFIED')
        self.assertEqual(bad['M5'],'LOCKED')
