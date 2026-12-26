"""Fixed synthetic arithmetic controls; no real source or ranking replay."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from collections import Counter
import pandas as pd
from src.research_simplified.hybrid_current_reference import CurrentReference
from src.research_simplified.hybrid_local_evidence import CurrentG12Evidence
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_math import identity,digest

class CurrentReferenceTests(unittest.TestCase):
    def setup_case(self,direction,tick=.01,period='D1'):
        f=pd.DataFrame({'open':[100.]*250,'high':[101.]*250,'low':[99.]*250,'close':[100.]*250,'is_closed':True},index=pd.date_range('2024-01-01',periods=250,tz='UTC'))
        role='support'if direction=='long'else'resistance'
        z=SimpleNamespace(zone_id='fixed',zone_version=1,anchor_dates=(f.index[3],f.index[8]),zone_lower=99.5,zone_upper=100.5)
        ident=identity(z,period,role);e=CurrentG12Evidence.__new__(CurrentG12Evidence);e.frame=f;e.period=period;e.valid={ident:[('row',z,None)]};e.ids=Counter({'row':1})
        ev=dict(attention_same_event=True,local_first_obstacle_edge=None,local_potential_space=None,potential_obstacle_status='RAW_SEVEN_METHOD_SCOPE_INCOMPLETE')
        e.one=lambda *a:ev;e.one_pa=lambda *a:ev
        labels,h=_frame_digest(f);cap='2024-12-01T00:00:00+00:00'
        w=CurrentReference(f,instrument='SYNTHETIC_FIXED',source='SYNTHETIC_ONLY',period=period,captured_at=cap,frame_sha=h,evidence=e,tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK'if tick else None)
        return f,e,ident,w,labels
    def pa(self,direction,tick=.01,**changes):
        f,e,ident,w,l=self.setup_case(direction,tick)
        args=dict(candidate_id=digest([w.sid,'PA',ident,direction,'PINBAR',l[-1]]),structure_identity=ident,strategy='PA',direction=direction,pattern='PINBAR',prior_idx=248,signal_idx=249)
        args.update(changes)
        with patch('src.research_simplified.hybrid_current_reference.pattern_facts',return_value={'signal':{'low':99.,'high':101.}}):
            return w.calculate(**args)
    def test_paid_or_real_no_authority(self):
        for direction,stop in [('long',98.8),('short',101.2)]:
            v=self.pa(direction)
            self.assertAlmostEqual(v['conditional_model_protection'],stop)
            self.assertAlmostEqual(v['nominal_risk_distance'],1.2)
            self.assertIsNone(v['target']);self.assertIsNone(v['reference_RR']);self.assertFalse(v['score_authority'])
    def test_missing_tick_and_exact_clock(self):
        self.assertIsNone(self.pa('long',None)['conditional_model_protection'])
        for x in ({'candidate_id':'wrong'},{'prior_idx':247},{'signal_idx':248}):
            self.assertIsNone(self.pa('long',**x)['layout_bounds'])
    def test_approach_never_trigger_stop(self):
        for d,p in [('long','G1'),('short','G2')]:
            f,e,ident,w,_=self.setup_case(d)
            v=w.calculate(candidate_id=digest([w.sid,p,ident,d]),structure_identity=ident,strategy=p,direction=d)
            self.assertEqual(v['layout_bounds'],[99.5,100.5]);self.assertIsNone(v['conditional_model_protection']);self.assertIsNone(v['reference_RR']);self.assertIsNotNone(v['prospective_layout']['provisional_buffered_boundary']);self.assertFalse(v['prospective_layout']['score_authority'])
    def test_owner_mutation_and_unknown(self):
        f,e,ident,w,_=self.setup_case('long')
        args=dict(candidate_id=digest([w.sid,'G1',ident,'long']),structure_identity=ident,strategy='G1',direction='long')
        e.one=lambda *a:dict(attention_same_event=None)
        self.assertIsNone(w.calculate(**args)['layout_bounds'])
        f.iloc[-1,f.columns.get_loc('close')]=100.1
        self.assertIsNone(w.calculate(**args)['layout_bounds'])
if __name__=='__main__':unittest.main()
