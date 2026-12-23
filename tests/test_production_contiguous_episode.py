"""Exact contiguous toy source episodes, independent identity paths."""
import unittest
from types import SimpleNamespace
import pandas as pd
from src.production.structure.event_identity import identify_event
from src.production.structure.reviewer import _independent_nested_event_id

ID="SYNTHETIC_RAW_SCENARIO";SOURCE="SYNTHETIC_CONTINUOUS_4H"
def raw():
    idx=pd.date_range("2024-01-01","2024-02-04 20:00",freq="4h",tz="UTC")
    f=pd.DataFrame({"open":105.,"high":106.,"low":104.,"close":105.,"is_closed":True,"instrument_id":ID,"source_id":SOURCE,"published_at":idx},index=idx)
    return f
def aggregate(f,freq):
    a=f.assign(end=f.index).resample(freq).agg(open=("open","first"),high=("high","max"),low=("low","min"),close=("close","last"),end=("end","last"))
    a=a.set_index("end");a["is_closed"]=True;a["instrument_id"]=ID;a["source_id"]=SOURCE;a["published_at"]=a.index
    return a
def ids(f,period,when):
    i=next(i for i,t in enumerate(period.index) if t>=pd.Timestamp(when))
    available=i+1
    r=SimpleNamespace(anchor_idx=i,available_idx=available)
    z=SimpleNamespace(kind="support")
    return identify_event(period,f,z,r),_independent_nested_event_id(period,f,"support",i,available)
class ContiguousEpisodeTests(unittest.TestCase):
    def test_nested_two_bar_episode_and_distinct_dates(self):
        f=raw()
        for d in ("2024-01-09","2024-01-23"):
            for h in ("12:00","16:00"):f.loc[pd.Timestamp(f"{d} {h}",tz="UTC"),"low"]=99.
        day,week=aggregate(f,"D"),aggregate(f,"W-SUN")
        d1=ids(f,day,"2024-01-09T12:00Z");w1=ids(f,week,"2024-01-09T12:00Z")
        d2=ids(f,day,"2024-01-23T12:00Z");w2=ids(f,week,"2024-01-23T12:00Z")
        self.assertTrue(d1[0]);self.assertEqual(d1,w1);self.assertEqual(d1[0],d1[1])
        self.assertEqual(d2,w2);self.assertTrue(d2[0]);self.assertNotEqual(d1[0],d2[0])
    def test_noncontiguous_and_boundary_spanning_rejected(self):
        f=raw()
        for t in ("2024-01-09T08:00Z","2024-01-09T16:00Z"):f.loc[pd.Timestamp(t),"low"]=99.
        self.assertEqual(ids(f,aggregate(f,"D"),"2024-01-09T08:00Z"),(None,None))
        f=raw()
        for t in ("2024-01-09T20:00Z","2024-01-10T00:00Z"):f.loc[pd.Timestamp(t),"low"]=99.
        day=aggregate(f,"D")
        self.assertEqual(ids(f,day,"2024-01-09T20:00Z"),(None,None))
        self.assertEqual(ids(f,day,"2024-01-10T00:00Z"),(None,None))
        self.assertTrue(ids(f,aggregate(f,"W-SUN"),"2024-01-09T20:00Z")[0])
    def test_failed_scope_and_future_perturbation(self):
        f=raw();f.loc[pd.Timestamp("2024-01-09T12:00Z"),"low"]=99.;f.loc[pd.Timestamp("2024-01-09T16:00Z"),"low"]=99.
        day=aggregate(f,"D")
        baseline=ids(f,day,"2024-01-09T12:00Z")
        self.assertTrue(baseline[0])
        shifted=f.copy();shifted.loc[shifted.index>pd.Timestamp("2024-01-10T20:00Z"),"low"]=98.
        self.assertEqual(ids(shifted,day,"2024-01-09T12:00Z"),baseline)
        missing=f.drop(pd.Timestamp("2024-01-09T04:00Z"))
        self.assertEqual(ids(missing,day,"2024-01-09T12:00Z"),(None,None))
        wrong=f.assign(source_id="UNVERIFIED")
        self.assertEqual(ids(wrong,day,"2024-01-09T12:00Z"),(None,None))
        late=f.copy();late.loc[pd.Timestamp("2024-01-09T12:00Z"),"published_at"]=pd.Timestamp("2024-01-09T16:00Z")
        self.assertEqual(ids(late,day,"2024-01-09T12:00Z"),(None,None))
if __name__=="__main__":unittest.main()
