import unittest
from math import sin,cos
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _frame_digest,_calculate_bound
from src.research_simplified.hybrid_math import digest
class SourceOwnershipTest(unittest.TestCase):
    def test_synthetic_g12_exact_owner_atoms(self):
        rows=[]
        for i in range(250):
            c=100+sin(i/5)*3+i/100;o=c+cos(i/3)*.1
            rows.append([o,max(c,o)+.5,min(c,o)-.5,c,True])
        f=pd.DataFrame(rows,index=pd.date_range('2024-01-01',periods=250,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f)
        _,details=_calculate_bound(f,'SYNTHETIC_OWNERSHIP','SYNTHETIC_OWNERSHIP','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',h,synthetic=True,return_private_details=True)
        self.assertEqual(len(details),10)
        for d in details:
            self.assertEqual(set(d['stage_score_evidence']),{'schema','candidate_id','facts'})
            q=d['stage_proof_ownership'];payload={k:v for k,v in q.items()if k!='ownership_sha256'}
            self.assertEqual(q['ownership_sha256'],digest(payload));self.assertEqual(q['candidate_id'],d['candidate_id'])
            for name in ('position_geometry','position_independent_anchor','position_original_role','position_timeframe_quality','g12_approach','g12_proximity_quality'):
                self.assertTrue(q['atoms'].get(name),name)
            for tokens in q['atoms'].values():
                for t in tokens:
                    self.assertEqual(t['subject'],digest(t['subject_material']))
                    self.assertEqual(t['observation'],digest(t['observation_material']))
            if 'g12_historical_reaction_quality' in q['atoms']:
                origin={t['subject']for t in q['atoms']['position_original_role']if t['kind']=='ORIGINAL_ROLE_REACTION'}
                extra={t['subject']for t in q['atoms']['g12_historical_reaction_quality']}
                self.assertTrue(origin);self.assertFalse(origin&extra)
            self.assertNotIn('attention_incremental',q['atoms'])
            self.assertNotIn('target_rr_quality',q['atoms'])
            self.assertEqual(d['conditional_plan']['candidate_id'],d['candidate_id']);self.assertIsNone(d['conditional_plan']['reference_RR']);self.assertFalse(d['conditional_plan']['score_authority'])
if __name__=='__main__':unittest.main()
