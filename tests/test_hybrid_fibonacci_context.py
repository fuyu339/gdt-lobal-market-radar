"""Explicit synthetic mock oracle/role context controls, not market evidence."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS
from collections import namedtuple
import pandas as pd
from src.research_simplified.hybrid_fibonacci_context import audit
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import Scope
class FibContextTest(unittest.TestCase):
    def fixture(self,terminal=True):
        f=pd.DataFrame([[105.,106.,104.,105.,True]]*250,index=pd.date_range('2024-01-01',periods=250,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f);scope=Scope('SYNTHETIC_FIB_CONTEXT','SYNTHETIC_FIXTURE','D1','2024-12-01T00:00:00+00:00',h)
        # Independent scalar oracle and original role evaluator are mock
        # contracts; no generated market superiority or source permission.
        Zone=namedtuple('Zone','kind zone_lower zone_upper anchor_dates active role_status')
        z=Zone('resistance',104.9,105.1,(f.index[5],f.index[15]),not terminal,'INVALID'if terminal else'VALID')
        a=NS(original_kind='resistance',state='MATCH',expected_status=z.role_status)
        raw=[{'method':'horizontal','zone':z,'geometry':True,'anchor':True}]
        stats={'horizontal':{'detector_oracle_full_multiset_equal':True},'fibonacci':{'detector_oracle_full_multiset_equal':False,'detected':0}}
        points=[(10,'support',100.,12),(20,'resistance',110.,22)]
        exact={'horizontal':[('resistance',104.9,105.1,(5,15))],'fibonacci':[('unknown',105.,105.,(10,20))]}
        pivots=[NS(anchor_idx=i,kind=k,price=v,confirmed_idx=c)for i,k,v,c in points]
        return NS(frame=f,scope=scope),((raw,stats,None),(None,points,exact),{z:a}),pivots
    def test_absent_only_all_exact_terminal_parents(self):
        cache,bundle,pivots=self.fixture()
        with patch('src.research_simplified.hybrid_fibonacci_context.production_pivots',return_value=pivots):
            r=audit(cache,bundle)
        self.assertEqual(r['status'],'PROVED_ABSENT_FIB_CONTEXT_INELIGIBLE_ONLY')
        self.assertEqual(r['proved_context_ineligible_absent_count'],1);self.assertFalse(r['legacy_geometry_complete']);self.assertIsNone(r['formal'])
    def test_active_parent_missing_or_wave_changed_blocks(self):
        cache,bundle,pivots=self.fixture(False)
        with patch('src.research_simplified.hybrid_fibonacci_context.production_pivots',return_value=pivots):
            r=audit(cache,bundle)
        self.assertFalse(r['eligible_context_geometry_complete']);self.assertEqual(r['classification_counts']['BLOCK_MISSING_ACTIVE_CONTEXT'],1)
        pivots[1].confirmed_idx=23
        with patch('src.research_simplified.hybrid_fibonacci_context.production_pivots',return_value=pivots):
            r=audit(cache,bundle)
        self.assertEqual(r['status'],'INDEPENDENT_LAST_WAVE_OR_CAUSAL_CONFIRMATION_MISMATCH')
if __name__=='__main__':unittest.main()
