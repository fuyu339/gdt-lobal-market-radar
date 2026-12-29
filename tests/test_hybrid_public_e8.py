"""Synthetic public projection only; no real source or order authority."""
import unittest
from copy import deepcopy
import pandas as pd
from tests.test_hybrid_current_kernel import TestKernel
from tests.test_hybrid_phase_paired_report import E, scope, NOW
from src.research_simplified import hybrid_current_kernel as k
from src.research_simplified import hybrid_phase_paired_report as report
from src.research_simplified import hybrid_stage_score_v12 as v12


class PublicE8Test(unittest.TestCase):
    def test_fixed_h4_raw_pa_e8_and_private_report(self):
        f=TestKernel().fixture()
        f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        asset='SYNTHETIC_H4_PA_UNIT'
        _,h=k._frame_digest(f)
        a,rows=k._calculate_bound(f,asset,asset,'SYNTHETIC_FIXTURE',
            '2024-03-01T00:00:00+00:00',h,synthetic=True,period='H4',
            return_private_details=True,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        self.assertEqual(a['lane'],'SYNTHETIC_ONLY')
        self.assertEqual(a['M5'],'LOCKED')
        self.assertEqual(len(rows),24)
        self.assertEqual(sum(d['position_type']!='horizontal' for d in rows),17)
        self.assertEqual(sum(len(d['conditional_plan']['reference_entry_paths']) for d in rows),96)
        self.assertEqual(sum(len(d['conditional_plan']['conditional_pa_oco_observations']) for d in rows),72)
        self.assertTrue(all(o['first_trigger'] is None and o['actual_fill'] is None
            and o['actual_order'] is False and o['score_authority'] is False and o['net_RR'] is None
            and o['formal_trade_eligible'] is None
            for d in rows for o in d['conditional_plan']['conditional_pa_oco_observations']))
        self.assertTrue(all(d['reference_RR'] is None and d['target'] is None
            and d['formal_trade_eligible'] is None for d in rows))
        self.assertEqual(a['strategy_results']['PA']['at_least70'],0)
        aa={'instrument_id':asset,'symbol':asset,'pool':'global','name':'固定合成'}
        ss=[scope(aa,rows,'H4')]
        d=report._build(ss,synthetic=True,fixture_roster=[aa,E],now=NOW,
                        model_definition_sha=v12.DEFINITION_SHA256)
        html=report._render(d).decode()
        self.assertEqual(html.count('PA E8互斥组合观察'),24)
        self.assertEqual(d['publication'],'BLOCKED_PRIVATE_ONLY')
        self.assertEqual(d['boards']['new']['global'],[])
        self.assertEqual(d['pool_coverage']['etf']['coverage'],'NOT_RUN')
        tampered=deepcopy(d)
        tampered['pair_rows'][0]['detail']['conditional_plan']['conditional_pa_oco_observations'][0]['actual_order']=True
        self.assertEqual(report._render(tampered).decode().count('PA E8互斥组合观察'),23)
        # E8 cannot increase rank or alter frozen scoring, even if missing.
        without=deepcopy(ss)
        for item in without[0]['candidates']:
            item['conditional_plan'].pop('conditional_pa_oco_observations')
        other=report._build(without,synthetic=True,fixture_roster=[aa,E],now=NOW,
                            model_definition_sha=v12.DEFINITION_SHA256)
        self.assertEqual(d['boards'],other['boards'])
        self.assertEqual([r['new'] for r in d['pair_rows']],[r['new'] for r in other['pair_rows']])
        self.assertNotIn('conditional_pa_oco_observations',str(d['safe_summary']))
        print('PUBLIC_E8_SYNTHETIC_ONLY',{'PA':24,'nonhorizontal':17,'paths':96,'exclusive_pairs':72,
            'global_displayed':0,'etf':'NOT_RUN','real_market':False,'M5':'LOCKED'})


if __name__=='__main__':
    unittest.main()
