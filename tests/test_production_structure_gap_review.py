import unittest
from types import SimpleNamespace
from src.production.structure.reviewer import _gap_lifecycle

class GapReviewTests(unittest.TestCase):
    def test_scope_required_and_gap_fill_states(self):
        z=SimpleNamespace(kind="support",zone_lower=10.,zone_upper=12.,confirmed_idx=1)
        a=([10.,13.,15.],[9.,12.,13.],[9.5,12.5,14.],[None]*3)
        self.assertEqual(_gap_lifecycle(z,a,False),("UNKNOWN",None))
        self.assertEqual(_gap_lifecycle(z,a,True),("GAP_UNTOUCHED",1))
        b=(a[0],[9.,12.,11.],a[2],a[3])
        self.assertEqual(_gap_lifecycle(z,b,True),("UNKNOWN_PARTIAL_FILL",None))
        c=(a[0],[9.,12.,10.],a[2],a[3])
        self.assertEqual(_gap_lifecycle(z,c,True),("GAP_FILLED",2))
        z=SimpleNamespace(kind="resistance",zone_lower=10.,zone_upper=12.,confirmed_idx=1)
        d=([13.,10.,9.],[12.,9.,8.],[12.5,9.5,8.5],[None]*3)
        self.assertEqual(_gap_lifecycle(z,d,True),("GAP_UNTOUCHED",1))
        self.assertEqual(_gap_lifecycle(z,([13.,10.,12.],*d[1:]),True),("GAP_FILLED",2))
if __name__=="__main__":unittest.main()
