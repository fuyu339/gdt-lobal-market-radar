"""Fixed exact nested D1/H4 synthetic input -> shared G state, no real provider."""
import unittest
from tests.test_hybrid_nested_d1_dynamic import inputs
from src.research_simplified.hybrid_nested_d1_dynamic import Context
from src.research_simplified.hybrid_g3456_kernel import _compute,_nested_dynamic_records,PrefixCache,run_synthetic_nested

class TestNestedG(unittest.TestCase):
    def test_exact_provider_binding_and_receipt(self):
        f,h,k=inputs()
        c=Context(f,h,**k)
        with self.assertRaises(PermissionError):
            _compute(c.cache,.01,synthetic=False,nested_context=c)
        with self.assertRaises(PermissionError):
            _compute(PrefixCache(f,k['scope']),.01,synthetic=True,nested_context=c)
        with self.assertRaises(PermissionError):
            _compute(c.cache,.01,synthetic=True,nested_context=object())
        rows,_=_nested_dynamic_records(c.cache,248,c)
        self.assertGreater(len(rows),0)
        proofs,_=c.at(248)
        # A checksum/recognition mismatch cannot reach shared replay.
        p,r=proofs[0];r['effective_end']='2024-01-01T00:00:00+00:00'
        filtered,_=_nested_dynamic_records(c.cache,248,c)
        self.assertNotIn(p.proof_id,[v['role_proof_id']for _,v in filtered])
        self.assertEqual(len(filtered),len(rows)-1)

    def test_fixed_exact_nested_shared_state(self):
        f,h,k=inputs()
        a,d=run_synthetic_nested(f,h,fixture_id=k['scope'].instrument_id,captured_at=k['captured_at'],assumed_tick=.01,return_private_details=True)
        self.assertEqual(a['dynamic_role_scope'],'D1_SYNTHETIC_EXACT_NESTED_H4_TREND_CHANNEL')
        self.assertEqual(a['cache']['unique_prefixes'],31)
        self.assertEqual(sum(v.get('A_LOCAL_ORIGINAL_DYNAMIC_ROLE_PROVED',0)for v in a['strategy_counts'].values()),663)
        self.assertEqual(a['dynamic_role_diagnostics']['trendline|NESTED_ROLE_PROVED'],335)
        self.assertEqual(a['dynamic_role_diagnostics']['channel|NESTED_ROLE_PROVED'],328)
        self.assertEqual(a['current_model_phase_count'],0)
        self.assertEqual(a['current_model_phase_count'],len(d))
        self.assertEqual(a['M5'],'LOCKED')
        self.assertIsNone(a['formal']);self.assertIsNone(a['reference_RR'])
        self.assertFalse(a['whole_market_scan'])
        for v in d:
            self.assertIsNone(v['reference_RR']);self.assertIsNone(v['formal_trade_eligible'])
            if v['position_type'] in ('trendline','channel'):
                self.assertIsNone(v['current_role_proof_id'])
                self.assertEqual(v['nested_d1_role_receipt']['score_authority'],False)
                self.assertEqual(v['nested_d1_role_receipt']['actual_provider_verified'],False)
        print('FIXED_NESTED_D1_G3456',a['dynamic_role_diagnostics'],a['counts'],a['strategy_counts'],a['current_model_phase_count'])
