import unittest
from math import sin,cos
import pandas as pd
from src.research_simplified.hybrid_higher_obstacles import evaluate
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_math import digest
class HigherObstacleTest(unittest.TestCase):
    def fixture(self):
        ix=pd.date_range('2024-01-01',periods=409,tz='UTC')
        rows=[]
        for i in range(len(ix)):
            c=100+sin(i/5)*3+i/100;o=c+cos(i/3)*.1
            rows.append([o,max(c,o)+.5,min(c,o)-.5,c,True])
        f=pd.DataFrame(rows,index=ix,columns=['open','high','low','close','is_closed'])
        end=ix[-1]+pd.Timedelta(days=1);cap=(end+pd.Timedelta(hours=10)).isoformat()
        ex=pd.DataFrame([[100.,101.,99.,100.,True]]*250,index=pd.date_range(end=end,periods=250,freq='4h'),columns=f.columns)
        _,h=_frame_digest(f);_,eh=_frame_digest(ex)
        daily={'asset':'G_TEST','period':'D1','frame':f,'frame_sha256':h,'captured_at':cap,'receipt_sha256s':['a'*64],
               'scope_start':ix[0].date().isoformat(),'scope_upper':ix[-1].date().isoformat(),'invalid_labels':[]}
        sid=digest(['SYNTHETIC_HIGHER','SYNTHETIC_FIXTURE','H4',cap,eh])
        details=[dict(candidate_id='fixed'+d,snapshot_id=sid,instrument_id='SYNTHETIC_HIGHER',execution_period='H4',current_market_label=end.isoformat(),
            reference_current_close=100.,direction=d,conditional_model_protection=98. if d=='long'else 102.)for d in ('long','short')]
        kw=dict(asset='G_TEST',instrument='SYNTHETIC_HIGHER',source='SYNTHETIC_FIXTURE',execution_period='H4',execution_frame=ex,execution_frame_sha=eh,
                execution_capture_at=cap,analysis_at=cap,details=details,synthetic=True)
        return daily,kw
    def test_complete_D1_W1_only_once_and_MN_unknown(self):
        daily,kw=self.fixture();summary,rows=evaluate(daily,**kw)
        self.assertEqual(summary['higher_snapshots'],2);self.assertGreater(summary['periods']['D1']['known_valid_raw_horizontal'],0)
        self.assertIsNone(summary['periods']['MN']['per_method']);self.assertEqual(summary['periods']['MN']['status'],'INSUFFICIENT_WARMUP_OR_EXPECTED_GROUP_UNPROVED')
        self.assertTrue(any(x['nearest_known_higher_edge']is not None for x in rows.values()));self.assertTrue(any(x['nearest_known_combined_edge']is not None for x in rows.values()));self.assertTrue(all(x['reference_RR']is None and x['global_first_obstacle']is None and x['score_authority']is False for x in rows.values()))
    def test_tampered_snapshot_and_daily_missing_fail_closed(self):
        daily,kw=self.fixture();kw['details'][0]['snapshot_id']='wrong'
        with self.assertRaisesRegex(ValueError,'SNAPSHOT'):evaluate(daily,**kw)
        daily,kw=self.fixture();f=daily['frame'].iloc[:-1].copy();daily.update(frame=f,frame_sha256=_frame_digest(f)[1])
        summary,rows=evaluate(daily,**kw)
        self.assertEqual(summary['periods']['D1']['status'],'INSUFFICIENT_WARMUP_OR_EXPECTED_GROUP_UNPROVED')
        self.assertTrue(all(x['global_first_obstacle']is None for x in rows.values()))
if __name__=='__main__':unittest.main()
