"""Synthetic nested OHLC, with no hand-entered zone/reaction fields."""
import unittest
import numpy as np
import pandas as pd
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.event_identity import identify_event

def nested_synthetic_frames():
    idx=pd.date_range('2021-01-01','2025-01-01',freq='4h',tz='UTC')
    t=np.arange(len(idx))/6
    x=100+3*np.sin(t*2*np.pi/100)+.45*np.sin(t*2*np.pi/8)
    finest=pd.DataFrame(dict(open=x-.05,high=x+.15,low=x-.15,close=x+.05,is_closed=True),index=idx)
    frames={}
    for tf,freq in [('MN','ME'),('W1','W-SUN'),('D1','D')]:
        frames[tf]=finest.assign(end=finest.index).resample(freq).agg(
            dict(open='first',high='max',low='min',close='last',is_closed='all',end='last')
        ).iloc[1:-1].set_index('end')
    frames['D1']=frames['D1'].iloc[-350:]
    frames['H4']=finest.iloc[-350:]
    return frames,finest,frames['D1'].index[-1]

class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames,cls.finest,cls.cutoff=nested_synthetic_frames()
        cls.result=calculate_automatic_structure(cls.frames,cls.cutoff,event_frame=cls.finest)
    def test_positive_reactions_and_parent_and_attention(self):
        r=self.result
        self.assertGreater(r["reaction_identity"]["total_reactions"],0)
        view=r["strategy_candidate_view"]
        self.assertTrue(view["reaction_proven_parent_ids"])
        self.assertIsNotNone(view["reaction_proven_attention"])
        self.assertFalse(view["formal_eligible"])
        self.assertFalse(view["obstacles_verified"])
        self.assertFalse(view["method_complete"])
        self.assertEqual(r["reaction_identity"]["unmapped_reactions"],0)
        self.assertGreater(r["reaction_identity"]["crossperiod_upgrades"],0)
        ids=r["reaction_identity"]["event_ids"]
        m=set().union(*(set(ids[z.zone_id]) for z in r["zones"]["MN"]))
        w=set().union(*(set(ids[z.zone_id]) for z in r["zones"]["W1"]))
        self.assertGreater(len(m&w),0,"one underlying event maps to same ID across periods")
    def test_future_ohlc_cannot_change_identity_or_view(self):
        after=self.finest.copy()
        after.loc[after.index>self.cutoff,["open","high","low","close"]]*=10
        r=calculate_automatic_structure(self.frames,self.cutoff,event_frame=after)
        self.assertEqual(r["reaction_identity"],self.result["reaction_identity"])
        self.assertEqual(r["strategy_candidate_view"]["snapshot_digest"],
                         self.result["strategy_candidate_view"]["snapshot_digest"])
    def test_source_extremum_tampering_and_event_id(self):
        view=self.result['strategy_candidate_view']
        z=next(z for z in view['reaction_proven_zones']['MN'] if z.reactions)
        r=z.reactions[0];frame=self.frames['MN']
        self.assertIsNotNone(identify_event(frame,self.finest,z,r))
        altered=self.finest.copy()
        chosen=altered.loc[(altered.index>frame.index[r.anchor_idx-1])&(altered.index<=frame.index[r.anchor_idx])]
        i=chosen.low.idxmin() if z.kind=="support" else chosen.high.idxmax()
        altered.loc[i,"low" if z.kind=="support" else "high"]+=(-1 if z.kind=="support" else 1)
        self.assertIsNone(identify_event(frame,altered,z,r))
if __name__=="__main__":unittest.main()
