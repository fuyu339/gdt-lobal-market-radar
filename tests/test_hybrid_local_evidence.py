import unittest
from src.research_simplified.hybrid_math import _nearest
from src.research_simplified.hybrid_local_evidence import CurrentG12Evidence

class TestLocalEvidence(unittest.TestCase):
    def test_nearer_unknown_blocks_and_unique_local_barrier(self):
        # Pure geometry/role gate, not sourced price or target claim.
        known={'id':'known','geometry':True,'valid':True,'role':'resistance','lower':105.,'upper':106.}
        unknown={'id':'unknown','geometry':True,'valid':None,'role':'unknown','lower':103.,'upper':104.}
        x,why=_nearest([known,unknown],direction='long',entry=100.,atr=2.,excluded='origin')
        self.assertIsNone(x);self.assertEqual(why,'NEARER_OR_EQUAL_LOCAL_BARRIER_UNRESOLVED')
        x,why=_nearest([known],direction='long',entry=100.,atr=2.,excluded='origin')
        self.assertEqual(why,'LOCAL_UNIQUE_FIRST_BARRIER');self.assertEqual(x['lower'],105.)
    def test_unknown_event_does_not_award_attention(self):
        # No trusted root match; no attempt at price calculations or scoring.
        evidence=CurrentG12Evidence.__new__(CurrentG12Evidence);evidence.valid={}
        d=evidence.one(('unregistered',),'long')
        self.assertIsNone(d['attention_same_event'])
        self.assertIsNone(d['local_attention_interval'])
        self.assertIsNone(d['local_reference_target'])
        self.assertIsNone(d['reference_RR'])
if __name__=='__main__':unittest.main()
