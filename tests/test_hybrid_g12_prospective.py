import unittest
from src.research_simplified.hybrid_g12_prospective import prospective_layout
class ProspectiveTest(unittest.TestCase):
    def test_symmetric_boundaries_no_stop_authority(self):
        for direction,boundary in [('long',98.8),('short',101.2)]:
            x=prospective_layout(instrument='SYNTHETIC',period='D1',direction=direction,lower=99.,upper=101.,current_close=100.,atr_prior=2.,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
            self.assertAlmostEqual(x['provisional_buffered_boundary'],boundary);self.assertAlmostEqual(x['provisional_distance_from_current_close'],1.2)
            self.assertIsNone(x['actual_trigger_protection']);self.assertFalse(x['score_authority']);self.assertIsNone(x['reference_RR'])
    def test_unknown_quantum_and_adverse(self):
        q=dict(instrument='SYNTHETIC',period='D1',direction='long',lower=99.,upper=101.,current_close=100.,atr_prior=2.,tick_size=None,tick_basis=None)
        x=prospective_layout(**q);self.assertEqual(x['conditional_layout'],[99.,101.]);self.assertIsNone(x['provisional_buffered_boundary'])
        q['current_close']=98.;self.assertIsNone(prospective_layout(**q)['conditional_layout'])
if __name__=='__main__':unittest.main()
