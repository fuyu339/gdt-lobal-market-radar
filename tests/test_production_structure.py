import unittest
from dataclasses import FrozenInstanceError,replace
import numpy as np
import pandas as pd
from src.production.structure import (
    ProductionZone,Reaction,production_pivots,period_snapshot,build_market_snapshot,
    aggregate_completed_periods,position_C,position_T,_crossperiod,_process_role,direction_and_R,cluster_price_candidates,_reaction,record_cluster_versions
)

def frame(lows,freq="D"):
    lows=np.asarray(lows,float)
    return pd.DataFrame(dict(open=lows+.4,high=lows+1,low=lows,close=lows+.5,is_closed=True),
        index=pd.date_range("2020-01-01 22:00",periods=len(lows),freq=freq,tz="UTC"))

def z(tf,kind="support",lo=9.,hi=10.,stars=3.5,tests=2,dates=("2020-01-02","2020-02-03")):
    dates=tuple(pd.Timestamp(t,tz="UTC") for t in dates)
    rr=tuple(Reaction(d,d,d,j,j,j,1.6,"CONFIRMED") for j,d in enumerate(dates))
    return ProductionZone(tf+"z",tf,kind,lo,hi,dates,dates[0],dates[0],0,0,tests,1.6,stars,
                          reactions=rr,last_test_at=dates[-1])

class ProductionStructureTests(unittest.TestCase):
    def test_timeframe_confirmation(self):
        f=frame([11,9,11,12,13])
        self.assertTrue(any(x.anchor_idx==1 and x.confirmed_idx==2 for x in production_pivots(f.iloc[:3],"MN")))
        self.assertFalse(any(x.anchor_idx==1 for x in production_pivots(f,"W1")))
        self.assertFalse(production_pivots(f.iloc[:2],"MN"))
    def test_same_kind_nearby_extreme_retained(self):
        f=frame([12,9,10,8,11])
        lows=[p for p in production_pivots(f,"MN") if p.kind=="support"]
        self.assertEqual([p.anchor_idx for p in lows],[3])
        old=[p for p in production_pivots(f.iloc[:3],"MN") if p.kind=="support"]
        self.assertEqual([p.anchor_idx for p in old],[1])
    def test_missing_expected_session_excludes_aggregate(self):
        f=frame([9,10,11,12,13]); f.index=pd.date_range("2020-01-06 22:00",periods=5,freq="D",tz="UTC")
        cal=pd.date_range("2020-01-06",periods=5,freq="D")
        result=aggregate_completed_periods(f,cal,"2020-01-13T00:00Z","W1")
        self.assertEqual(len(result),1); self.assertEqual(result.high.iloc[0],14)
        self.assertTrue(aggregate_completed_periods(f.drop(f.index[2]),cal,"2020-01-13T00:00Z","W1").empty)
        self.assertTrue(aggregate_completed_periods(f,cal,"2020-01-09T00:00Z","W1").empty)
    def test_data_qualification_fails_closed(self):
        f=frame([9]*30)
        r=build_market_snapshot({"D1":f},f.index[-1])
        self.assertFalse(r["screen_eligible"])
        self.assertEqual(r["status"],"BLOCKED")
        self.assertIsNone(r["attention"]["score"])
    def test_asof_prefix_invariance(self):
        n=90
        f=frame(100+2*np.sin(np.arange(n)*.4))
        asof=f.index[60]
        a=build_market_snapshot({"D1":f},asof)
        b=build_market_snapshot({"D1":f.iloc[:61]},asof)
        self.assertEqual(a["zones"],b["zones"])
        self.assertEqual(a["periods"]["D1"]["pivots"],b["periods"]["D1"]["pivots"])
        self.assertTrue(all(x.confirmed_at<=asof for x in a["zones"]["D1"]))
    def test_frozen_region(self):
        q=z("W1")
        with self.assertRaises(FrozenInstanceError): q.zone_lower=1
    def test_crossperiod_independence_no_double_count(self):
        a=z("MN",dates=("2020-01-01",)); b=z("W1",dates=("2020-01-05","2020-02-12"))
        out=_crossperiod({"MN":(a,),"W1":(b,),"D1":(z("D1",stars=3),),"H4":()},1.,pd.Timestamp("2020-03-01",tz="UTC"))
        self.assertEqual(out["MN"][0].zone_stars,4.5)
        self.assertEqual(out["D1"][0].zone_stars,3)
        self.assertTrue(out["D1"][0].associated_mn_w1)
        b=replace(b,reactions= b.reactions+(Reaction(pd.Timestamp("2020-03-01",tz="UTC"),pd.Timestamp("2020-03-01",tz="UTC"),pd.Timestamp("2020-03-01",tz="UTC"),2,2,2,1.6,"CONFIRMED"),))
        out=_crossperiod({"MN":(a,),"W1":(b,)},1.,pd.Timestamp("2020-04-01",tz="UTC"))
        self.assertEqual(out["MN"][0].zone_stars,5.)
    def test_role_conversion_needs_retest_and_later_invalidates(self):
        f=frame([8.6,10.2,10.4,9.7,8.5,8.1])
        f.iloc[3,f.columns.get_loc("close")]=10.4
        q=z("W1",kind="resistance")
        ind=pd.DataFrame({"atr20_prev":1.},index=f.index)
        initial=_process_role(f.iloc[:3],ind.iloc[:3],q)
        self.assertFalse(initial.active)
        self.assertEqual(initial.role_status,"CONVERSION_PENDING")
        converted=_process_role(f.iloc[:4],ind.iloc[:4],q)
        self.assertTrue(converted.active)
        self.assertEqual(converted.kind,"support")
        final=_process_role(f,ind,q)
        self.assertFalse(final.active)
    def test_C_distance_boundaries_yields(self):
        a=z("W1")
        self.assertEqual(position_C(a,10.5,1)["C"],100)
        self.assertEqual(position_C(a,11,1)["C"],85)
        self.assertEqual(position_C(a,12,1)["C"],70)
        self.assertEqual(position_C(None,12,1)["C"],0)
        bp=position_C(a,10.5,1,is_yield=True)
        self.assertEqual(bp["distance_bp"],50)
        self.assertIsNone(bp["distance_pct"])
    def test_cluster_largest_gap_lower_tie_and_tf_separate(self):
        points=[replace(z("D1"),zone_id=str(i),zone_lower=p,zone_upper=p) for i,p in enumerate([9.,9.5,10.,10.5])]
        out=cluster_price_candidates(points,1.)
        self.assertEqual(tuple(tuple(x.zone_id for x in seq) for seq in out["clusters"]),(("0",),("1","2","3")))
        other=replace(points[2],timeframe="W1",zone_id="w")
        result=cluster_price_candidates(points+[other],1.)
        self.assertEqual(len(result["clusters"]),3)
    def test_cluster_version_frozen_and_future_rejected(self):
        a=z("D1",lo=9,hi=9.6)
        b=replace(a,zone_id="other",zone_lower=9.3,zone_upper=9.8,evidence_types=("density",))
        c=cluster_price_candidates([a,b],1.)
        current=pd.Timestamp("2020-03-01",tz="UTC")
        v=record_cluster_versions(c,current)
        before=next(iter(v.values()))
        self.assertEqual(before.zone_version,1)
        self.assertEqual(before.status,"CANDIDATE_ONLY")
        self.assertEqual(len(before.method_candidates),2)
        self.assertEqual(before.independent_test_lower_bound,1) # anchor gap <5
        same=record_cluster_versions(c,current+pd.Timedelta(days=1),v)
        self.assertEqual(next(iter(same.values())).zone_version,1)
        widened=cluster_price_candidates([a,replace(b,zone_upper=9.9)],1.)
        updated=record_cluster_versions(widened,current+pd.Timedelta(days=1),v)
        after=next(iter(updated.values()))
        self.assertEqual((before.zone_id,after.zone_id),(before.zone_id,before.zone_id))
        self.assertEqual(after.zone_version,2)
        self.assertEqual(before.zone_upper,9.8)
        self.assertEqual(after.zone_upper,9.9)
        self.assertEqual(before.first_recognized_at,after.first_recognized_at)
        with self.assertRaises(ValueError):
            record_cluster_versions(c,current-pd.Timedelta(days=1),v)
        future=replace(b,confirmed_at=current+pd.Timedelta(days=1))
        with self.assertRaises(ValueError):
            record_cluster_versions(cluster_price_candidates([a,future],1.),current)
    def test_cluster_rejects_single_too_wide(self):
        a=z("D1",lo=9,hi=11)
        self.assertEqual(cluster_price_candidates([a],1.)["rejected"],(a,))
    def test_reaction_only_future_after_anchor_and_no_premature_confirm(self):
        f=frame([12]*20+[9,9.2,9.3,10,12,13])
        pp=production_pivots(f,"D1")
        pivot=next(x for x in pp if x.kind=="support" and x.anchor_idx==20)
        ind=pd.DataFrame({"atr20_prev":2.},index=f.index)
        r=_reaction(f,ind,pivot)
        self.assertEqual(r.state,"CONFIRMED")
        self.assertGreaterEqual(r.available_idx,pivot.confirmed_idx)
        # Explicitly use a larger prior ATR to make this pair remain TESTING.
        ind["atr20_prev"]=10.
        pending=_reaction(f.iloc[:23],ind.iloc[:23],pivot)
        self.assertEqual(pending.state,"TESTING")
        ended=_reaction(f,ind,pivot)
        self.assertEqual(ended.state,"CONFIRMED") # high 14 at final bar reaches 5 ATR-units of price distance
    def test_direction_strength_symmetry(self):
        f=frame([100+np.sin(i)*2+i*.1 for i in range(100)])
        g=f.copy()
        g["high"]=200-f.low;g["low"]=200-f.high;g["open"]=200-f.open;g["close"]=200-f.close
        p=period_snapshot(f,"D1");q=period_snapshot(g,"D1")
        self.assertIsNotNone(p["R_structure"])
        self.assertEqual(p["R_structure"],q["R_structure"])
        self.assertAlmostEqual(p["R_slope"],q["R_slope"])

if __name__=="__main__":unittest.main()
