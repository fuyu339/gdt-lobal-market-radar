"""Actual existing strict density proof; separately mocked G state inputs."""
from unittest.mock import patch
import unittest
from tests.test_hybrid_public_density_roles import TestDensityRole
from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
from src.research_simplified.hybrid_nonhorizontal_candidates import density_g_records_at
from src.research_simplified.hybrid_g3456_kernel import _compute

class DensityGConnection(unittest.TestCase):
    def test_existing_exact_density_role_prefix_dispatch(self):
        for sign,role in ((1,'support'),(-1,'resistance')):
            cache=TestDensityRole().cache(sign)
            before,_=density_g_records_at(cache,28,synthetic=True)
            self.assertFalse(before)
            after,counts=density_g_records_at(cache,29,synthetic=True)
            self.assertTrue(after,counts)
            latest,_=density_g_records_at(cache,33,synthetic=True)
            shared=set(k for k,_ in after)&set(k for k,_ in latest)
            self.assertTrue(shared)
            self.assertTrue(all(r['role']==role and r['method']=='density' and r['idx']==29 and 'projection_model' not in r for _,r in after))
            print('STRICT_DENSITY_A',role,len(after),len(latest),len(shared))

    def test_shared_g_static_replay_mock_a(self):
        cache,proof=TestDynamicState().fixture()
        from dataclasses import replace
        from src.research_simplified.hybrid_math import digest
        from src.research_simplified.hybrid_nonhorizontal_candidates import role_key
        def source(c,j,*,synthetic):
            if j not in (60,61):return [],{}
            # Explicit mocked A in the same producer identity format.
            p=replace(proof(j),method='density',zone_id='stable-density',projection_model=None,anchor_label_clock='DERIVED_NOMINAL_END')
            lineage=digest([c.scope.instrument_id,c.scope.source_id,c.scope.timeframe,'density','stable-density',p.anchor_labels,'resistance'])
            key=(lineage,p.zone_version,role_key(p))
            return [(key,dict(method='density',role='resistance',lineage=lineage,idx=j,bounds=(100.,100.),
                owner_anchor_labels=p.anchor_labels,role_proof_id='MOCK_A_ONLY',owner_original_reaction_ids=('MOCK_ROLE_REACTION',)))],{}
        empty=(([],{},None),({},[],{'horizontal':[]}),{})
        with patch.object(cache,'root',return_value=empty),patch('src.research_simplified.hybrid_nonhorizontal_candidates.dynamic_g_records_at',return_value=([],{})),patch('src.research_simplified.hybrid_nonhorizontal_candidates.density_g_records_at',side_effect=source):
            out,rows=_compute(cache,.01,synthetic=True,return_private_details=True)
        self.assertEqual(len(rows),1)
        event=rows[0]
        self.assertEqual((event['strategy'],event['position_type']),('G5','density'))
        self.assertIsNone(event['current_role_verified'])
        self.assertIsNone(event['C_nominal_observation'])
        self.assertEqual(event['display_threshold'],60)
        self.assertEqual(event['conditional_plan']['reference_entry_paths'][0]['reference_price'],100.)
        self.assertIsNone(event['conditional_plan']['effective_target'])
        self.assertIsNone(event['reference_RR'])
        self.assertFalse(event['conditional_plan']['score_authority'])
        self.assertGreater(out['strategy_counts']['G5']['A_LOCAL_ORIGINAL_DENSITY_ROLE_PROVED'],0)
        print('MOCK_STATIC_DENSITY_G',event['strategy'],len(event['conditional_plan']['reference_entry_paths']))

if __name__=='__main__':unittest.main()
