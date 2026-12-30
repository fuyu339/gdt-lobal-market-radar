"""Actual V2 component guard tests: no real trust grant or market data."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from tests.test_pa_historical_lifecycle_bridge import fixture
from tests.test_formal_v2_production_entry import pa
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence
from src.production.integration.formal_v2_transport import PreparedRequest
from src.production.integration.pa_inventory_v2_component import PAInventoryV2ComponentInput,_paired,recompute_pa_v2_inventory_component
from src.production.integration.pa_inventory_component import recompute_pa_inventory_component
from src.production.integration.pa_historical_lifecycle import birth_pa_paths


class PAInventoryV2ComponentTests(TestCase):
    def test_private_trust_absent_never_runs_birth_or_falls_back_v1(self):
        f,a,h,c,s=fixture()
        with TemporaryDirectory() as temp:
            comp=PAInventoryV2ComponentInput(Path(temp),'request.json')
            with patch('src.production.integration.pa_inventory_v2_component.birth_pa_paths') as birth:
                got=recompute_pa_inventory_component(f,a,s,{}, {},comp,cutoff=s.cutoff,rules_hash=s.rules_hash)
                self.assertEqual(got['schema'],'GDT_PA_V2_NATIVE_HISTORICAL_COMPONENT_V1')
                self.assertEqual(got['status'],'NOT_RUN')
                self.assertIsNone(got['formal_eligible'])
                self.assertIsNone(got['formal_net_RR'])
                self.assertFalse(got['formal_replay_verified'])
                birth.assert_not_called()
            self.assertNotIn(temp,str(got))

    def test_prepared_synthetic_packet_has_no_original_actual_clock_authority(self):
        f,a,h,c,s=fixture()
        u,ff,aa,i,cc,hh,cut,q,cost=pa(100.45)
        prepared=PreparedRequest(u,ff,aa,'PA',i,'long',cc,hh,quote_archive=q,timed_cost=cost,as_of=cut,synthetic=True)
        with self.assertRaisesRegex(ValueError,'V2_PA_COMPONENT_ORIGINAL_TYPED_CLOCKS_REQUIRED'):
            _paired(prepared,s,hh.signal_as_of)
        # Explicit V2 clock types without admitted original native source/
        # registry must fail at the existing independently verified clock.
        clock=V2SnapshotClockEvidence(u,None,None,'synthetic-test',s.cutoff,b'{}','0'*64)
        h=replace(h,prior_clock=clock,signal_clock=clock)
        got=birth_pa_paths(f,a,s,c,h,known_at=s.cutoff,synthetic_fixture=True)
        self.assertEqual(got['reason'],'PA_V2_ORIGINAL_ZONE_CLOCK_UNVERIFIED')
        self.assertIsNone(got['formal_eligible'])

    def test_v2_component_cannot_accept_unauthenticated_or_wrong_rules_slot(self):
        f,a,h,c,s=fixture()
        comp=PAInventoryV2ComponentInput(Path('/nonexistent-private-proof'),'request.json')
        with patch('src.production.integration.pa_inventory_v2_component.load_actual_evidence') as load:
            got=recompute_pa_v2_inventory_component(f,a,replace(s,rules_hash='forged'),comp,cutoff=s.cutoff,rules_hash=s.rules_hash)
            self.assertEqual(got['reason'],'V2_PA_COMPONENT_SCOPE_TYPE_OR_RULESET_UNVERIFIED')
            load.assert_not_called()
