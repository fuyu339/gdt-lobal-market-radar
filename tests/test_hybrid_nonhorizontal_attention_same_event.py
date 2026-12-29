"""Existing fixed raw feature fixture; no invented market source or scores."""
import unittest
from copy import deepcopy
import pandas as pd
from tests import test_hybrid_current_kernel as prior_fixture
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_math import digest

class NonhorizontalAttention(unittest.TestCase):
    def test_fixed_source_and_current_prior_role_owned_attention(self):
        f=prior_fixture.TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1]
        agg,rows=_calculate_bound(f,'SYNTHETIC_H4_PA_UNIT','SYNTHETIC_H4_PA_UNIT','SYNTHETIC_FIXTURE',
            '2024-03-01T00:00:00+00:00',h,synthetic=True,period='H4',return_private_details=True,
            tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        nonh=[d for d in rows if d['position_type']!='horizontal']
        self.assertEqual(len(nonh),17);self.assertEqual(len(rows),24)
        for d in nonh:
            a=d['conditional_role_attention']
            self.assertEqual(a['attention_evidence_sha256'],digest({k:v for k,v in a.items()if k!='attention_evidence_sha256'}))
            self.assertEqual(a['source_frame_sha256'],h)
            self.assertEqual(a['physical_id'],d['physical_id'])
            self.assertEqual(a['current_role_proof_id'],d['current_role_proof_id'])
            self.assertEqual(a['prior_role_proof_id'],d['prior_role_proof_id'])
            self.assertEqual(a['signal_nominal'],d['B_nominal_observation'])
            self.assertIsNotNone(a['C'])
            self.assertIsNotNone(a['R_slope'])
            self.assertIsNone(a['T']);self.assertIsNone(a['Attention'])
            self.assertIsNone(a['R_retracement']);self.assertFalse(a['score_authority'])
            self.assertFalse(a['formal_eligible']);self.assertNotIn('attention_incremental',d['stage_proof_ownership']['atoms'])
        from src.research_simplified.hybrid_nonhorizontal_roles import verify_dynamic_raw_member_quality
        checked=[d['conditional_role_attention'] for d in nonh if 'raw_member_T_partial' in d['conditional_role_attention']]
        self.assertEqual(len(checked),11)
        for a in checked:
            q=a['raw_member_T_partial'];checked_value=verify_dynamic_raw_member_quality(a)
            self.assertIsNotNone(checked_value)
            self.assertIsNone(verify_dynamic_raw_member_quality({**a,'lane':'PRIVATE_CURRENT_PRODUCT'}))
            self.assertIsNone(q['T_atoms']['zone_age']);self.assertIsNone(q['T_atoms']['freshness'])
            self.assertFalse(q['score_authority']);self.assertIsNone(a['T'])
            self.assertGreaterEqual(a['raw_member_conditional_S_interval'][0],a['S_interval'][0])
            bad=deepcopy(a);b=bad['raw_member_T_partial'];b['T_atoms']['reaction']=999
            b['quality_sha256']=digest({k:v for k,v in b.items()if k!='quality_sha256'})
            self.assertIsNone(verify_dynamic_raw_member_quality(bad))
        print('RAW_MEMBER_T',len(checked),[(a['raw_member_T_partial']['T_atoms'],a['raw_member_conditional_S_interval'])for a in checked])
        self.assertEqual(agg['strategy_results']['PA']['at_least70'],0)
        from src.research_simplified import hybrid_phase_paired_report as report, hybrid_stage_score_v12 as scoring
        from tests.test_hybrid_phase_paired_report import scope, NOW
        from tempfile import TemporaryDirectory
        from pathlib import Path
        iid='SYNTHETIC_H4_PA_UNIT';asset={'instrument_id':iid,'symbol':iid,'pool':'global','name':'固定合成H4'}
        view=report._build([scope(asset,rows,period='H4')],synthetic=True,fixture_roster=[asset],now=NOW,model_definition_sha=scoring.DEFINITION_SHA256)
        with TemporaryDirectory() as t:
            out=Path(t).resolve()/'report';rec=report._write(view,out)['file_receipt']
            self.assertEqual((out/'paired-report.zh.html').read_text().count('独立动态原始成员T及条件S区间'),len(checked))
            self.assertEqual(len(view['boards']['new']['global']),0)
            print('RAW_MEMBER_T_REPORT',len(rec['file_sha256']),len(checked),len(view['boards']['new']['global']))
        print('NONH_ATTENTION_FIXED',len(nonh),{m:sum(d['position_type']==m for d in nonh)for m in set(d['position_type']for d in nonh)},
              [(d['conditional_role_attention']['C'],d['conditional_role_attention']['S_interval'])for d in nonh])
