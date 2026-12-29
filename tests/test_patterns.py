"""Only synthetic fixtures; not a market-data test."""
import unittest
from src.patterns import pinbar, engulfing

def bar(o,h,l,c,closed=True):
    return dict(open=o,high=h,low=l,close=c,is_closed=closed)

class PatternTests(unittest.TestCase):
    def test_T06_pinbar_exact_two_thirds_rejected(self):
        self.assertFalse(pinbar(bar(12,13,10,12.5),"long"))
        self.assertFalse(pinbar(bar(10.5,13,10,11),"short"))

    def test_decimal_quote_boundary(self):
        self.assertFalse(pinbar(bar(1.1002,1.1003,1.1000,1.10025),"long"))
        self.assertTrue(pinbar(bar(1.10021,1.1003,1.1000,1.10025),"long"))

    def test_pinbar_valid_and_opposite_wick_boundary(self):
        self.assertTrue(pinbar(bar(17,20,10,18),"long"))
        self.assertTrue(pinbar(bar(12,20,10,13),"short"))
        self.assertFalse(pinbar(bar(17,20,10,17.5),"long"))
        self.assertFalse(pinbar(bar(17,20,10,18,False),"long"))
        self.assertFalse(pinbar(bar(10,10,10,10),"long"))

    def test_T07_engulfing_boundary(self):
        prev=bar(15,16,10,11)
        self.assertFalse(engulfing(prev,bar(11,16,10,15),"long"))
        self.assertTrue(engulfing(prev,bar(11,17,10,16),"long"))
        self.assertTrue(engulfing(prev,bar(10.5,16,10,15),"long"))
        self.assertFalse(engulfing(prev,bar(11.1,16,10,15),"long"))
        self.assertTrue(engulfing(bar(11,16,10,15),bar(15,16,9,10),"short"))
        self.assertFalse(engulfing(prev,bar(11,17,10,16,False),"long"))

if __name__=="__main__":
    unittest.main()
