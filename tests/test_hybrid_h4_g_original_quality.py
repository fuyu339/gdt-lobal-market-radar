"""Fixed H4 prior fixture; original A role quality, never C or score authority."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pandas as pd
from tests import test_hybrid_current_kernel as fixture
from src.research_simplified import hybrid_owner_scan as scan, hybrid_phase_paired_report as report
from src.research_simplified.hybrid_stage_score_v12 import DEFINITION_SHA256

class OriginalH4Quality(unittest.TestCase):
    def test_actual_owner_report_original_role_quality(self):
        f=fixture.TestKernel().fixture()
        f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        cap='2024-03-01T00:00:00+00:00'
        with patch.object(scan,'_read',return_value=(f,cap,.01,1,None)) as reader:
            result=scan._run(Path('/unused-synthetic-reader'),'G18','H4',synthetic=True,return_private_details=True)
        reader.assert_called_once()
        self.assertNotIn('G3456',result['branch_errors'])
        g=result['branches']['G3456'];q=g['original_H4_dynamic_A_member_quality'];counts=q['counts']
        n=sum(v for k,v in counts.items()if k.endswith('|A_NEW_VERSION'))
        checked=sum(v for k,v in counts.items()if k.endswith('|T_PROVED'))
        intervals=sum(v for k,v in counts.items()if '|T_INTERVAL_'in k)
        self.assertEqual((n,checked,intervals),(24,24,24))
        self.assertEqual(g['current_model_phase_count'],0)
        self.assertEqual({k:v for k,v in counts.items() if '|T_INTERVAL_' in k},{
          'trendline|support|T_INTERVAL_36_76':5,'trendline|resistance|T_INTERVAL_36_76':5,
          'trendline|support|T_INTERVAL_32_72':1,'trendline|resistance|T_INTERVAL_32_72':1,
          'channel|support|T_INTERVAL_42_82':6,'channel|resistance|T_INTERVAL_42_82':6})
        self.assertFalse(q['score_authority']);self.assertIsNone(q['Attention'])
        with TemporaryDirectory() as tmp:
            p=Path(tmp).resolve()/'report'
            result_report=report.write_same_process([result],p,synthetic=True,model_definition_sha=DEFINITION_SHA256)
            text=(p/'paired-report.zh.html').read_text()
            self.assertIn('g3456_original_H4_A_member_quality',text)
            self.assertIn(q['scope'],text)
            self.assertIn('T_PROVED',text)
            import json
            j=json.loads((p/'paired-report.json').read_text())
            seen=[v['observation_inventory']['position_inventory']['g3456_original_H4_A_member_quality']
                  for v in j['coverage'] if v.get('observation_inventory') and v['period']=='H4']
            self.assertEqual(seen,[q]);self.assertEqual(len(j['boards']['new']['global']),0)
            print('H4_G3456_A_NEW_VERSION_QUALITY',n,checked,counts,'CURRENT',g['current_model_phase_count'],
                  'BOARD',len(j['boards']['new']['global']))
if __name__=='__main__':unittest.main()
