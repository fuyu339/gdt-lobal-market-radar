"""The public package must run synthetic G candidates without private D01 evidence."""
import unittest
from unittest.mock import patch
import builtins
from src.research_simplified.hybrid_g_phase_attention import verify_report_attention
class PublicOptionalD01(unittest.TestCase):
    def test_missing_private_adapter_is_explicit_not_score_authority(self):
        from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
        original=builtins.__import__
        def unavailable(name,globals=None,locals=None,fromlist=(),level=0):
            if name=='hybrid_d01_event_diagnostic' and level==1:
                raise ModuleNotFoundError(name='src.research_simplified.hybrid_d01_event_diagnostic')
            return original(name,globals,locals,fromlist,level)
        with patch('builtins.__import__',side_effect=unavailable):
            _,rows=TestDynamicState().run_unit()
        self.assertEqual(len(rows),1)
        d=rows[0];q=d['conditional_g_phase_attention']
        self.assertEqual(q['synthetic_d01_research_status'],'NOT_RUN_PRIVATE_RESEARCH_ADAPTER_ABSENT')
        self.assertNotIn('synthetic_d01_R_interval',q)
        self.assertIsNone(q['R_retracement']);self.assertIsNone(q['Attention'])
        self.assertFalse(q['score_authority']);self.assertTrue(verify_report_attention(d))
        self.assertEqual((d['score_lower'],d['score_upper']),(41.,94.))
