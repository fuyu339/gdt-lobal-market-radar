"""Unit tests use fabricated bars and explicitly supplied causal zone snapshots."""
import unittest
from dataclasses import dataclass
import pandas as pd
from src.strategies import scan_signals

@dataclass(frozen=True)
class Zone:
    zone_id:str
    kind:str
    zone_lower:float
    zone_upper:float
    confirmed_idx:int=0
    confirmed_at:str="2020-01-01"
    created_idx:int=0
    created_at:str="2020-01-01"
    zone_version:int=1
    anchor_dates:tuple=("2019-12-10","2019-12-20")
    invalidated_idx:int|None=None
    test_count:int=2

def frame(rows, closed=None, atr=4.0):
    f=pd.DataFrame(rows,columns=["open","high","low","close"],
                   index=pd.date_range("2020-01-01",periods=len(rows),freq="D"))
    f["is_closed"]=closed if closed is not None else True
    i=pd.DataFrame({"atr20_prev":[atr]*len(rows)},index=f.index)
    return f,i

S=Zone("s","support",10,11)
R=Zone("r","resistance",25,26)
M=Zone("m","resistance",15,16)

def scan(rows,zones,*,strategies,closed=None,cost=0.0,zone_history=None,atr=4.0):
    f,i=frame(rows,closed,atr)
    return scan_signals(f,0.01,cost,cost,strategies=strategies,indicators=i,
                        zone_history=zone_history if zone_history is not None else [(zones)]*len(f))

class StrategyTests(unittest.TestCase):
    def test_pa0_entry_and_buffer(self):
        res=scan([(12,13,12,12.8),(12,12.2,10,12)],(S,R),strategies=("PA0",))
        self.assertEqual(len(res.candidates),1)
        c=res.candidates[0]
        self.assertEqual((c.signal_idx,c.entry_type,c.pattern,c.direction),(1,"breakout","pinbar","long"))
        self.assertAlmostEqual(c.intended_entry,12.21)
        self.assertAlmostEqual(c.stop,9.6)
        self.assertAlmostEqual(c.target,24.8)
        self.assertEqual(c.expiry_bars,3)
        self.assertEqual(c.zone_version,1)

    def test_T08_no_level_and_future_level_rejected(self):
        rows=[(12,13,12,12.8),(12,12.2,10,12)]
        a=scan(rows,(R,),strategies=("PA0",))
        self.assertFalse(a.candidates)
        b=scan(rows,(Zone("late","support",10,11,confirmed_idx=1),R),strategies=("PA0",))
        self.assertFalse(b.candidates)

    def test_T09_freezes_zone_before_signal(self):
        rows=[(12,13,12,12.8),(12,12.2,10,12),(12,12.5,11.9,12.2)]
        changed=Zone("s","support",9,10,zone_version=2,created_idx=1)
        res=scan(rows,(S,R),strategies=("PA0",),zone_history=[(S,R),(changed,R),(changed,R)])
        c=res.candidates[0]
        self.assertEqual(c.zone_version,1)
        self.assertEqual(c.zone_lower,10)

    def test_T10_cost_rejects_gross_qualified(self):
        # Reward ≈3.24, risk≈2.31, slightly change target to ensure gross 1.5+.
        far=Zone("far","resistance",16,17)
        rows=[(12,13,12,12.8),(12,12.2,10,12)]
        self.assertTrue(scan(rows,(S,far),strategies=("PA0",),atr=1.0).candidates)
        res=scan(rows,(S,far),strategies=("PA0",),cost=0.2,atr=1.0)
        self.assertFalse(res.candidates)
        self.assertTrue(any(e.reason=="NET_RR_BELOW_THRESHOLD" for e in res.events))

    def test_gr0_needs_no_pa_or_adx(self):
        res=scan([(12,12.5,11.5,12),(11,13,10.5,12.5)],(S,R),strategies=("GR0",))
        self.assertEqual(len(res.candidates),1)
        c=res.candidates[0]
        self.assertEqual((c.intended_entry,c.entry_type,c.pattern),(12.5,"next_open","guard"))
        self.assertEqual(c.expiry_bars,1)

    def test_T04_incomplete_and_continuity(self):
        rows=[(12,12.5,11.5,12),(11,13,10.5,12.5),(11,13,10.5,12.5)]
        res=scan(rows,(S,R),strategies=("GR0",),closed=[True,False,True])
        self.assertFalse(res.candidates)
        self.assertTrue(any(e.reason=="DATA_CONTINUITY_NOT_VERIFIED" for e in res.events))

    def test_gb0_next_open_retest_freeze(self):
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4),(16,17,15.8,16.9)]
        shifted=Zone("m","resistance",14.99,15.5,zone_version=2,created_idx=1)
        res=scan(rows,(M,R),strategies=("GB0",),zone_history=[(M,R),(shifted,R),(shifted,R)])
        self.assertEqual(len(res.candidates),1)
        c=res.candidates[0]
        self.assertEqual((c.signal_idx,c.breakout_idx,c.zone_version,c.zone_lower),(2,1,1,15))
        self.assertEqual(c.pattern,"retest")
        self.assertEqual(c.reference_target_zone_id,"r")

    def test_gb0_target_before_entry_missed(self):
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4),(16,25.1,15.8,16.9)]
        res=scan(rows,(M,R),strategies=("GB0",))
        self.assertFalse(res.candidates)
        self.assertTrue(any(e.reason=="TARGET_TOUCHED_BEFORE_ENTRY" for e in res.events))

    def test_T17_gb0_without_retest(self):
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4)]+[(17,18,17,17.8)]*6
        res=scan(rows,(M,R),strategies=("GB0",))
        self.assertFalse(res.candidates)
        self.assertTrue(any(e.reason=="RETEST_TIMEOUT" for e in res.events))

    def test_GB0_sixth_bar_retest_allowed(self):
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4)] + [(17,18,17,17.8)]*5 + [(16,17,15.8,16.9)]
        res=scan(rows,(M,R),strategies=("GB0",))
        self.assertEqual(len(res.candidates),1)
        self.assertEqual(res.candidates[0].signal_idx,7)

    def test_GB0_missing_bar_cancels_pending(self):
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4),(16,17,15.8,16.9)]
        res=scan(rows,(M,R),strategies=("GB0",),closed=[True,True,False])
        self.assertFalse(res.candidates)
        self.assertTrue(any(e.reason=="DECISIVE_DATA_MISSING" for e in res.events))

    def test_callable_costs_and_missing_target(self):
        rows=[(12,13,12,12.8),(12,12.2,10,12)]
        f,i=frame(rows)
        calls=[]
        def cost(entry):
            calls.append(entry)
            return .005*entry
        a=scan_signals(f,.01,cost,cost,strategies=("PA0",),indicators=i,zone_history=[(S,R)]*2)
        self.assertTrue(a.candidates)
        self.assertAlmostEqual(calls[0],12.21)
        b=scan(rows,(S,),strategies=("PA0",))
        self.assertTrue(any(e.reason=="NO_VERIFIABLE_TARGET" for e in b.events))
        self.assertFalse(b.candidates)

    def test_gb0_invalidation(self):
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4),(16,17,14,14.9)]
        res=scan(rows,(M,R),strategies=("GB0",))
        self.assertFalse(res.candidates)
        self.assertTrue(any(e.reason=="CLOSE_WRONG_SIDE" for e in res.events))

    def test_segment_reset_does_not_revive_prior_broken_zone(self):
        from src.structure import Zone as StateZone
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4),
              (16.4,16.5,15.8,16.05),(16.05,16.8,16.03,16.5),
              (16,17,15.8,16.9)]
        f,i=frame(rows)
        broken=StateZone("m","resistance",15,16,(0,0),("a","b"),0,"a",0,"a",state="BROKEN",breakout_phase="WAITING")
        kwargs=dict(strategies=("GB0",),indicators=i,zone_history=[(M,R)]+[(broken,R)]*4)
        full=scan_signals(f,.01,**kwargs)
        self.assertEqual([c.breakout_idx for c in full.candidates],[1])
        segment=scan_signals(f,.01,setup_start_idx=3,**kwargs)
        self.assertFalse(segment.candidates)
        self.assertTrue(all(e.bar_idx>=3 for e in segment.events))

    def test_segment_reset_boundary_validation(self):
        f,i=frame([(14,15,14,14.5),(15.5,16.8,15.4,16.4)])
        opts=dict(strategies=("GB0",),indicators=i,zone_history=[(M,R)]*len(f))
        with self.assertRaises(ValueError):
            scan_signals(f,.01,setup_start_idx=-1,**opts)
        result=scan_signals(f,.01,setup_start_idx=len(f),**opts)
        self.assertFalse(result.candidates)
        self.assertFalse(result.events)

    def test_no_causal_candidate_change_on_suffix(self):
        rows=[(14,15,14,14.5),(15.5,16.8,15.4,16.4),(16,17,15.8,16.9)]
        original=scan(rows,(M,R),strategies=("GB0",))
        extended=scan(rows+[(17,50,1,40)],(M,R),strategies=("GB0",))
        self.assertEqual(original.candidates,[c for c in extended.candidates if c.signal_idx<3])

    def test_actual_structure_pipeline_prefix_invariance(self):
        import numpy as np
        n=240
        prices=100+np.sin(np.arange(n)*.3)*10+np.arange(n)*.005
        rows=[(p,p+1,p-1,p+.1) for p in prices]
        full,_=frame(rows)
        a=scan_signals(full.iloc[:200],.01,.02,.02,strategies=("GR0",))
        b=scan_signals(full,.01,.02,.02,strategies=("GR0",))
        # 4 ATR restricts the old broad-wave fixture; equality remains the causal test.
        self.assertEqual(a.candidates,[c for c in b.candidates if c.signal_idx<200])

if __name__=="__main__":
    unittest.main()
