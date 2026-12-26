import unittest
from copy import deepcopy
import numpy as np
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_daily_candidate_context import evaluate_daily_candidates
from src.research_simplified import hybrid_stage_score as baseline,hybrid_stage_score_v11 as v11
from tests.test_hybrid_stage_score import detail

class TestD1CandidateContext(unittest.TestCase):
    def inputs(self):
        t=pd.date_range('2024-01-01','2026-12-24',tz='UTC')
        c=100+np.arange(len(t))*.1+np.sin(np.arange(len(t))/8)
        f=pd.DataFrame(dict(open=c,high=c+.6,low=c-.6,close=c+.1,is_closed=True),index=t)
        d=detail('G3');d.update(instrument_id='SYNTHETIC_CONTEXT',roster_asset_id='SYNTHETIC_CONTEXT_ASSET',execution_period='D1',
            current_market_label=t[-1].isoformat(),B_nominal_observation='2026-12-19T00:00:00Z',
            C_nominal_observation='2026-12-20T00:00:00Z',actual_capture_at=None)
        cap='2026-12-26T12:00:00Z'
        daily=dict(frame=f,frame_sha256=_frame_digest(f)[1],asset='SYNTHETIC_CONTEXT_ASSET',period='D1',
                captured_at=cap,scope_start='2024-01-01',scope_upper='2026-12-25',invalid_labels=[],
                receipt_sha256s=['a'*64],cutoff_diagnostic={'latest_market_verified':False})
        return daily,d,cap
    def evaluate(self,daily,d,cap):
        x=daily['frame'].iloc[-250:]
        return evaluate_daily_candidates(daily,asset='SYNTHETIC_CONTEXT_ASSET',instrument='SYNTHETIC_CONTEXT',execution_frame=x,
             execution_frame_sha=_frame_digest(x)[1],execution_capture_at=cap,analysis_at=cap,details=[d],synthetic=True)

    def test_event_causal_groups_and_stale_clock(self):
        daily,d,cap=self.inputs();agg,events=self.evaluate(daily,d,cap);r=events[d['candidate_id']]
        self.assertEqual(r['candidate_phase_anchor'],'C')
        self.assertEqual(r['candidate_nominal_end'],'2026-12-21T00:00:00+00:00')
        self.assertEqual(r['evidence']['W1']['latest_nominal_completed_group'],'2026-12-20')
        self.assertEqual(r['evidence']['MN']['latest_nominal_completed_group'],'2026-11-30')
        self.assertTrue(r['as_of_latest_not_proved'])
        self.assertIsNone(r['historical_actual_known_at'])
        old=deepcopy(r['evidence']);f=daily['frame'].copy();f.loc['2026-12-21':,['open','high','low','close']]*=2
        daily['frame']=f;daily['frame_sha256']=_frame_digest(f)[1]
        _,events2=self.evaluate(daily,d,cap);self.assertEqual(events2[d['candidate_id']]['evidence'],old)

    def test_v11_only_background_and_reject_tamper(self):
        daily,d,cap=self.inputs();_,events=self.evaluate(daily,d,cap);d['candidate_higher_context']=events[d['candidate_id']]
        old=baseline.assess_detail(d);new=v11.assess_detail(d)
        self.assertEqual(new['v1_0_score_lower'],old['score_lower'])
        self.assertEqual(new['v1_0_score_upper'],old['score_upper'])
        self.assertEqual(new['components']['position'],old['components']['position'])
        self.assertEqual(sum(x['weight'] for x in new['components'].values()),100)
        self.assertEqual(new['components']['background_attention']['atoms']['background_W1']['weight'],2.5)
        self.assertEqual(new['components']['background_attention']['atoms']['background_MN']['weight'],2.5)
        self.assertEqual(new['components']['background_attention']['atoms']['attention_incremental'],old['components']['background_attention']['atoms']['attention_incremental'])
        tampered=deepcopy(d);tampered['candidate_higher_context']['candidate_nominal_end']='2026-12-25T00:00:00+00:00'
        with self.assertRaises(ValueError):v11.assess_detail(tampered)

    def test_h4_independent_daily_capture_and_event_cutoff(self):
        daily,d,cap=self.inputs()
        f=daily['frame'].iloc[-250:].copy()
        f.index=pd.date_range(end='2026-12-26T08:00:00Z',periods=250,freq='4h')
        # Original daily source has no Dec25 label. H4 candidate Dec26
        # 08:00 must not acquire D1 latest or fabricate Dec25 direction.
        hcap='2026-12-26T12:02:00Z'
        d.update(strategy='G5',phase='EARLY_AB',display_threshold=60,execution_period='H4',
                 current_market_label=f.index[-1].isoformat(),B_nominal_observation=f.index[-1].isoformat(),
                 C_nominal_observation=None,actual_capture_at=None)
        _,events=evaluate_daily_candidates(daily,asset='SYNTHETIC_CONTEXT_ASSET',instrument='SYNTHETIC_CONTEXT',execution_frame=f,
             execution_frame_sha=_frame_digest(f)[1],execution_capture_at=hcap,analysis_at=hcap,
             details=[d],synthetic=True,execution_period='H4')
        d['candidate_higher_context']=events[d['candidate_id']]
        r=events[d['candidate_id']];self.assertEqual(r['candidate_nominal_end'],'2026-12-26T12:00:00+00:00')
        self.assertIsNone(r['evidence']['D1']['direction'])
        self.assertEqual(r['evidence']['D1']['reason'],'EXPECTED_COMPLETED_HIGHER_GROUP_UNPROVED')
        score=v11.assess_detail(d)
        self.assertEqual(score['components']['background_attention']['atoms']['background_D1']['lower'],0)
        self.assertEqual(score['components']['background_attention']['atoms']['background_D1']['upper'],2)
