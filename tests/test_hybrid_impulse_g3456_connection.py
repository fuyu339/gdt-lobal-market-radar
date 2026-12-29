"""Fixed raw synthetic strict impulse A; distinct mocked state replay."""
from unittest.mock import patch
import unittest
from tests.test_hybrid_nonhorizontal_roles import impulse_fixture,scope
from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
from src.research_simplified.hybrid_nonhorizontal_candidates import impulse_g_records_at
from src.research_simplified.hybrid_g3456_kernel import _compute,PrefixCache

class ImpulseGConnection(unittest.TestCase):
    def test_existing_exact_impulse_role_prefix_dispatch(self):
        for sign,role in ((1,'support'),(-1,'resistance')):
            f=impulse_fixture()
            if sign<0:
                o,h,l,c=(f[k].copy() for k in ('open','high','low','close'))
                f['open']=200-o;f['high']=200-l;f['low']=200-h;f['close']=200-c
            cache=PrefixCache(f,scope(f))
            before,_=impulse_g_records_at(cache,247,synthetic=True)
            self.assertFalse(before)
            after,counts=impulse_g_records_at(cache,248,synthetic=True)
            latest,_=impulse_g_records_at(cache,249,synthetic=True)
            self.assertEqual(len(after),1,counts)
            self.assertEqual(len(latest),1)
            self.assertEqual(after[0][0],latest[0][0])
            r=after[0][1];self.assertEqual((r['role'],r['method'],r['idx']),(role,'impulse_origin',248))
            self.assertEqual(len(set(r['owner_original_reaction_ids'])),2)
            self.assertNotIn('projection_model',r)
            print('STRICT_IMPULSE_A',role,len(after),len(latest))
    def test_public_synthetic_only(self):
        f=impulse_fixture();cache=PrefixCache(f,scope(f))
        with self.assertRaisesRegex(ValueError,'IMPULSE_PUBLIC_SYNTHETIC_ONLY'):
            impulse_g_records_at(cache,248,synthetic=False)
    def test_real_synthetic_full_shared_replay(self):
        f=impulse_fixture();cache=PrefixCache(f,scope(f))
        out,rows=_compute(cache,.01,synthetic=True,return_private_details=True)
        self.assertEqual(out['impulse_G3456'],'H4_STRICT_CURRENT_PREFIX_TWO_TEST_A')
        self.assertEqual(out['strategy_counts']['G6']['A_LOCAL_ORIGINAL_IMPULSE_ROLE_PROVED'],2)
        self.assertEqual(out['M5'],'LOCKED');self.assertIsNone(out['formal'])
        print('UNMOCKED_FULL_IMPULSE_G',out['strategy_counts']['G6']['A_LOCAL_ORIGINAL_IMPULSE_ROLE_PROVED'],
              sum(r['position_type']=='impulse_origin' for r in rows))
    def test_shared_g_static_replay_mock_a(self):
        cache,proof=TestDynamicState().fixture()
        from dataclasses import replace
        from src.research_simplified.hybrid_math import digest
        from src.research_simplified.hybrid_nonhorizontal_candidates import role_key
        def source(c,j,*,synthetic):
            if j not in (60,61):return [],{}
            # Explicit mocked A in the same producer identity format.
            p=replace(proof(j),method='impulse_origin',zone_id='stable-impulse',projection_model=None,anchor_label_clock='DERIVED_NOMINAL_END')
            lineage=digest([c.scope.instrument_id,c.scope.source_id,c.scope.timeframe,'impulse_origin','stable-impulse',p.anchor_labels,'resistance'])
            key=(lineage,p.zone_version,role_key(p))
            return [(key,dict(method='impulse_origin',role='resistance',lineage=lineage,idx=j,bounds=(100.,100.),
                owner_anchor_labels=p.anchor_labels,role_proof_id='MOCK_A_ONLY',owner_original_reaction_ids=('MOCK_ROLE_REACTION1','MOCK_ROLE_REACTION2')))],{}
        empty=(([],{},None),({},[],{'horizontal':[]}),{})
        with patch.object(cache,'root',return_value=empty),patch('src.research_simplified.hybrid_nonhorizontal_candidates.dynamic_g_records_at',return_value=([],{})),patch('src.research_simplified.hybrid_nonhorizontal_candidates.density_g_records_at',return_value=([],{})),patch('src.research_simplified.hybrid_nonhorizontal_candidates.impulse_g_records_at',side_effect=source):
            out,rows=_compute(cache,.01,synthetic=True,return_private_details=True)
            self.assertEqual(len(rows),1)
            event=rows[0]
            self.assertEqual((event['strategy'],event['position_type']),('G5','impulse_origin'))
            self.assertIsNone(event['current_role_verified'])
            self.assertIsNone(event['C_nominal_observation'])
            self.assertEqual(event['display_threshold'],60)
            self.assertEqual(event['conditional_plan']['reference_entry_paths'][0]['reference_price'],100.)
            self.assertIsNone(event['conditional_plan']['effective_target'])
            self.assertIsNone(event['reference_RR'])
            self.assertFalse(event['conditional_plan']['score_authority'])
            self.assertGreater(out['strategy_counts']['G5']['A_LOCAL_ORIGINAL_IMPULSE_ROLE_PROVED'],0)
            print('MOCK_STATIC_IMPULSE_G',event['strategy'],len(event['conditional_plan']['reference_entry_paths']))

if __name__=='__main__':unittest.main()
