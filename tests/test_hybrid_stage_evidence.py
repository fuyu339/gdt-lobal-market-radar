import unittest
import pandas as pd
from types import SimpleNamespace as NS
from src.research_simplified.hybrid_stage_evidence import build,prior_reaction_quality

def row():
    return {'candidate_id':'fixed','local_geometry':True,'independent_anchor':True,'direction':'long','quality_checks':{'K1':True,'K2':False,'K3':False}}
class StageEvidenceTest(unittest.TestCase):
    def test_pa_distinct_pattern_and_position_behavior(self):
        f=build(candidate_id='fixed',strategy='PA',row=row(),position_original_role=True)['facts']
        self.assertEqual(f['pa_shape_quality']['value'],.5)
        self.assertEqual(f['pa_position_behavior']['state'],'FALSE')
        self.assertEqual(f['pa_standard_shape']['state'],'TRUE')
        self.assertEqual(f['attention_incremental']['state'],'UNKNOWN')
    def test_g12_prior_reaction_no_current(self):
        frame=pd.DataFrame(index=pd.date_range('2024-01-01',periods=30,tz='UTC'))
        z=NS(kind='support',test_count=4,anchor_dates=(frame.index[2],frame.index[7]))
        a=NS(state='MATCH',expected_status='VALID',expected_role='support',original_kind='support',
             event_path=(('ORIGIN_CONFIRMED',10,'support',1),),
             retained_ledger=[(2,4,5,2.,'CONFIRMED',7),(7,9,10,3.,'CONFIRMED',12),(15,17,18,.8,'CONFIRMED',20),(25,27,28,2.,'CONFIRMED',29)])
        identity=('D1','z','1','support');e=NS(valid={identity:[('id',z,a)]},frame=frame)
        r=prior_reaction_quality(e,identity,{'attention_same_event':True})
        self.assertEqual(r,.6) # current 2ATR ignored
        f=build(candidate_id='fixed',strategy='G1',row=row(),position_original_role=True,proximity={'approach':True,'distance_pct':4.,'distance_atr':1.5},historical_reaction_quality=r)['facts']
        self.assertEqual(f['g12_proximity_quality']['value'],.5);self.assertEqual(f['g12_historical_reaction_quality']['value'],.6)
        self.assertNotIn('c_first_independent_retest',f);self.assertEqual(f['freshness']['state'],'UNKNOWN')
    def test_g_stage_split_no_future_credit(self):
        common=dict(candidate_id='fixed',row=row(),position_original_role=True,current_close=100.)
        early=build(strategy='G5',replay_state={'breakout_idx':3,'first_idx':None,'status':'OBSERVE','stop':98.},phase={'confirm':None},**common)['facts']
        self.assertNotIn('c_first_independent_retest',early);self.assertEqual(early['future_layout_geometry']['state'],'UNKNOWN');self.assertEqual(early['breakout_valid']['state'],'TRUE');self.assertEqual(early['protection_valid']['state'],'TRUE')
        closed=build(strategy='G3',replay_state={'breakout_idx':3,'first_idx':5,'status':'ACTIVE','stop':98.},phase={'confirm':True},**common)['facts']
        self.assertEqual(closed['c_first_independent_retest']['state'],'TRUE');self.assertNotIn('future_layout_geometry',closed)
        self.assertEqual(closed['target_rr_quality']['state'],'UNKNOWN')
if __name__=='__main__':unittest.main()
