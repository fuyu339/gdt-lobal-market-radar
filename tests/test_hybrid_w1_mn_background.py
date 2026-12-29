import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pandas as pd
from tests.test_hybrid_current_kernel import TestKernel
from tests.test_hybrid_weekly_independent_pa import inputs
from src.research_simplified.hybrid_weekly_independent_pa import _monthly_at_signal,verify_monthly_candidate_context,_monthly_candidate_context
from src.research_simplified.hybrid_math import digest
from src.research_simplified.hybrid_current_kernel import _frame_digest

class W1MonthlyBackground(unittest.TestCase):
    def test_existing_fixed_week_owner_and_exact_monthly_prefix(self):
        from src.research_simplified import hybrid_owner_scan as scan,hybrid_phase_paired_report as report
        from src.research_simplified.hybrid_stage_score_v12 import DEFINITION_SHA256,assess_detail
        from src.research_simplified.hybrid_private_report import _scope_from_owner
        from src.collectors import hybrid_twelve_owner as owner
        f=TestKernel().fixture();f.iloc[-1]=[100.,100.3,97.,100.1,True]
        rows=[]
        for v in f.itertuples():
            rows.append((v.open,v.high,v.low,v.close,True));rows.extend([(v.close,v.close,v.close,v.close,True)]*6)
        d,_=inputs(pd.DataFrame(rows,index=pd.date_range('2020-01-06',periods=len(rows),tz='UTC'),columns=f.columns));d['asset']='G18'
        with patch.object(scan,'_read',return_value=(d['frame'].iloc[-250:],d['captured_at'],.01,1,None,d))as reader:
            result=scan.run_synthetic_weekly_owner(Path('/unused'),'G18')
        reader.assert_called_once()
        ds=result['candidate_details']['candidates'];common=result['weekly_independent']['monthly_background'];e=common['evidence']
        self.assertEqual(len(ds),15);self.assertEqual({assess_detail(x)['score_lower']for x in ds},{66.4})
        self.assertTrue(all(verify_monthly_candidate_context(x,common) for x in ds))
        self.assertGreaterEqual(e['trailing_contiguous_groups'],24)
        self.assertTrue(all(x['weekly_monthly_context']['score_authority'] is False and x['formal_trade_eligible'] is None for x in ds))
        print('W1_MN_BACKGROUND',len(ds),e['trailing_contiguous_groups'],e['trailing_end'],e['direction'],e['reason'],Counter(x['weekly_monthly_context']['alignment']for x in ds))
        # Prefix invariance: existing completed W1 plus explicit later D1
        # adverse control in unfinished W1. It cannot alter prior monthly evidence.
        later=d['frame'].copy();later.loc[later.index[-1]+pd.Timedelta(days=1)]=[90.,90.,90.,90.,True]
        post={**d,'frame':later,'frame_sha256':_frame_digest(later)[1],
            'scope_upper':later.index[-1].date().isoformat(),'captured_at':(later.index[-1]+pd.Timedelta(days=1,minutes=5)).isoformat()}
        later_common=_monthly_at_signal(post,later,common['nominal_week_close'],post['captured_at'])
        self.assertEqual(later_common['source_daily_prefix_sha256'],common['source_daily_prefix_sha256'])
        self.assertEqual(later_common['evidence'],e)
        with patch('src.research_simplified.hybrid_higher_context._calculate_bound',side_effect=ValueError('fixed auxiliary failure')):
            failed=_monthly_at_signal(d,d['frame'],common['nominal_week_close'],d['captured_at'])
        self.assertIsNone(failed['evidence']['direction'])
        self.assertEqual(failed['evidence']['reason'],'MONTHLY_CONTEXT_CALCULATION_UNPROVED')
        self.assertTrue(verify_monthly_candidate_context({**ds[0],'weekly_monthly_context':_monthly_candidate_context(ds[0],failed)},failed))
        forged=deepcopy(result);record=forged['candidate_details']['candidates'][0];bad=deepcopy(common)
        bad['evidence']['direction']='short'if e['direction']!='short'else'long';bad['evidence_sha256']=digest({k:v for k,v in bad.items()if k!='evidence_sha256'})
        record['weekly_monthly_context']=_monthly_candidate_context(record,bad)
        forged['candidate_details']['candidate_details_sha256']=owner._digest(forged['candidate_details']['candidates'])
        with self.assertRaisesRegex(ValueError,'REPORT_WEEKLY_MONTHLY_BACKGROUND'):_scope_from_owner(forged,synthetic=True)
        with TemporaryDirectory()as t:
            out=Path(t)/'report';rec=report.write_same_process([result],out,synthetic=True,model_definition_sha=DEFINITION_SHA256)['file_receipt']
            html=(out/'paired-report.zh.html').read_text();self.assertEqual(html.count('W1信号时点已完成月线方向背景'),15)
            print('W1_MN_REPORT',len(rec['file_sha256']),15,'prefix_invariant',True)
            import json
            from hashlib import sha256
            pin=json.loads((out.with_name(out.name+'.receipt-pin.json')).read_text())
            self.assertEqual(pin['receipt_sha256'],sha256((out/'receipt.json').read_bytes()).hexdigest())
            view=json.loads((out/'paired-report.json').read_text());view['lane']='PRIVATE_CURRENT_PRODUCT'
            self.assertNotIn('W1信号时点已完成月线方向背景',report._render(view).decode())
            view=json.loads((out/'paired-report.json').read_text())
            for r in view['pair_rows']:r['detail']['lane']='PRIVATE_CURRENT_PRODUCT'
            self.assertNotIn('W1信号时点已完成月线方向背景',report._render(view).decode())
        from src.research_simplified.hybrid_higher_context import _calculate_bound,CALENDAR
        with self.assertRaisesRegex(ValueError,'HIGHER_SELECTED_PERIOD_SCOPE'):
            _calculate_bound(d['frame'],d['scope_start'],d['scope_upper'],[],d['captured_at'],d['frame_sha256'],synthetic=False,calendar=CALENDAR,_periods=('MN',))
