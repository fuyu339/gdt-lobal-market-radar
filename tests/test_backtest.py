"""Synthetic fixture tests only; never produce research results from them."""
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
import pandas as pd

from src.backtest.runner import run_frame, temporal_splits
from src.execution import CostModel
from src.experiments import freeze_oos
from src.backtest.data_gate import load_approved

class Candidate:
    def __init__(self,idx,strategy="GR0",direction="long",breakout_idx=None):
        self.signal_idx=idx
        self.strategy=strategy
        self.direction=direction
        self.breakout_idx=breakout_idx
        self.signal_time=f"bar-{idx}"
        self.entry_type="next_open"
        self.intended_entry=100
        self.stop=95 if direction=="long" else 105
        self.target=110 if direction=="long" else 90
        self.expiry_bars=1
        self.max_hold_bars=20
        self.zone_id="z1"
        self.zone_version=1
    def to_dict(self):
        return vars(self).copy()

def fixture():
    # Pure synthetic bars, not genuine market data. First trade hits target
    # at index 3. Other bars are deliberately uneventful.
    return pd.DataFrame({"open":[100]*8,"high":[101,101,101,111,101,101,101,101],
                         "low":[99]*8,"close":[100]*8,"is_closed":[1]*8},
                        index=pd.date_range("2020-01-01",periods=8))

def scanner_for(candidates, observed=None):
    def scanner(frame,tick,**kwargs):
        if observed is not None:
            observed.append((len(frame),kwargs.get("setup_start_idx")))
        return SimpleNamespace(candidates=candidates,events=[])
    return scanner

class BacktestTests(unittest.TestCase):
    def run_case(self,candidates,*,strategies=("PA0","GR0","GB0"),start=1,end=7,observed=None,costs=None):
        return run_frame(fixture(),tick=.01,costs=costs or CostModel(),strategies=strategies,
                         start=start,end=end,scanner=scanner_for(candidates,observed))
    def test_prefix_and_zero_signals(self):
        observed=[]
        result=self.run_case([],end=5,observed=observed)
        self.assertEqual(observed,[(5,1)])
        self.assertEqual(result["status"],"COMPLETED")
        self.assertEqual(result["metrics"]["closed_trade_count"],0)
        self.assertEqual(result["metrics"]["eligible_signals"],0)
    def test_or_independent_and_duplicate(self):
        pa=self.run_case([Candidate(1,"PA0")])
        gr=self.run_case([Candidate(1,"GR0")])
        self.assertEqual(len(pa["trades"]),1)
        self.assertEqual(len(gr["trades"]),1)
        combo=self.run_case([Candidate(1,"GR0"),Candidate(1,"PA0")])
        self.assertEqual(len(combo["trades"]),1)
        self.assertEqual(combo["trades"][0]["strategy"],"PA0")
        self.assertIn("DUPLICATE_OR_OVERLAPPING_SIGNAL",[s["portfolio_disposition"] for s in combo["signals"]])
    def test_pending_or_open_exclusion(self):
        result=self.run_case([Candidate(1),Candidate(2),Candidate(3)],end=6)
        self.assertEqual(len(result["trades"]),1)
        status={s["signal_idx"]:s["portfolio_disposition"] for s in result["signals"]}
        self.assertEqual(status[2],"ACTIVE_ORDER_OR_POSITION")
        self.assertEqual(status[3],"ORDER_SUBMITTED")
        self.assertEqual(result["metrics"]["segment_open_or_pending_orders"],1)
    def test_conflicting_direction(self):
        result=self.run_case([Candidate(1,"GR0"),Candidate(1,"PA0","short")])
        self.assertEqual(result["orders"],[])
        self.assertEqual({s["portfolio_disposition"] for s in result["signals"]},{"DIRECTION_CONFLICT"})
    def test_cross_boundary_setup(self):
        result=self.run_case([Candidate(3,"GB0",breakout_idx=2)],start=3,end=7)
        self.assertEqual(result["orders"],[])
        self.assertEqual(result["signals"][0]["portfolio_disposition"],"CROSS_BOUNDARY_SETUP_EXCLUDED")
    def test_cutoff_does_not_use_later_profit(self):
        result=self.run_case([Candidate(1)],end=3)
        self.assertEqual(len(result["trades"]),0)
        self.assertEqual(result["orders"][0]["status"],"OPEN")
    def test_etf_market_gate(self):
        result=self.run_case([Candidate(1)],costs=CostModel(asset_class="etf"))
        self.assertEqual(result["status"],"BLOCKED")
        self.assertIsNone(result["metrics"])
    def test_reproducible_same_config(self):
        self.assertEqual(self.run_case([Candidate(1)]),self.run_case([Candidate(1)]))
    def test_chronological_partitions(self):
        self.assertEqual(temporal_splits(350),{"TRAIN":(250,310),"VALIDATION":(310,330),"OOS":(330,350)})
        with self.assertRaises(ValueError):
            temporal_splits(253)
    def test_oos_freeze_pollution(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"freeze.json"
            with self.assertRaises(ValueError):
                freeze_oos(p,config_hash="a",snapshot_identity={"data":"1"},acknowledgment="b")
            self.assertFalse(p.exists())
            first=freeze_oos(p,config_hash="a",snapshot_identity={"data":"1"},acknowledgment="a")
            self.assertEqual(first,freeze_oos(p,config_hash="a",snapshot_identity={"data":"1"},acknowledgment="a"))
            with self.assertRaises(ValueError):
                freeze_oos(p,config_hash="b",snapshot_identity={"data":"1"},acknowledgment="b")
    def test_real_scanner_execution_pipeline_synthetic_prefix(self):
        import numpy as np
        n=280
        x=np.arange(n)
        c=100+2*np.sin(x/6)+.5*np.sin(x/3)
        f=pd.DataFrame({"open":c+np.sin(x)*.3,"high":c+1.2,"low":c-1.2,"close":c,"is_closed":1},
                       index=pd.date_range("2020-01-01",periods=n))
        kwargs=dict(tick=.01,costs=CostModel(value=.01),strategies=("PA0","GR0","GB0"),start=250,end=270)
        first=run_frame(f,**kwargs)
        self.assertEqual(first["status"],"COMPLETED")
        self.assertGreater(len(first["signals"]),0)
        self.assertGreater(len(first["orders"]),0)
        # A dramatic future change must have no effect on pre-cutoff research.
        modified=f.copy()
        modified.loc[modified.index[270:],["open","high","low","close"]]*=9
        self.assertEqual(first,run_frame(modified,**kwargs))
    def test_missing_db_all_blocked(self):
        q,frames,gates=load_approved("/nonexistent/no.sqlite","/nonexistent/no.json",[{"instrument_id":"V01"}])
        self.assertEqual(frames,{})
        self.assertEqual(gates["V01"]["status"],"BLOCKED")
    def test_manifest_and_database_joint_gate(self):
        import sqlite3,json
        from contextlib import closing
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); db=root/"synthetic.sqlite"; manifest=root/"manifest.json"
            days=pd.bdate_range("2015-01-01","2022-01-03")
            rows=pd.DataFrame({"snapshot_id":"test-only","instrument_id":"V01","source_id":"synthetic-fixture",
              "timeframe":"D1","bar_end":[t.isoformat()+"Z" for t in days],
              "trade_date":[t.date().isoformat() for t in days],
              "timezone":"UTC","open":1.0,"high":1.1,"low":.9,"close":1.0,
              "bid_ask_type":"bid","tick_size":.00001,"adjustment_type":"NONE","is_closed":1})
            q={"snapshot_id":"test-only","instrument_id":"V01","source_id":"synthetic-fixture","timeframe":"D1",
               "research_eligible":True,"grade":"A","coverage":1.0,"valid_count":len(rows),
               "first_date":rows.trade_date.iloc[0],"last_date":rows.trade_date.iloc[-1]}
            with closing(sqlite3.connect(db)) as con, con:
                rows.to_sql("clean_bars",con,index=False)
                pd.DataFrame([q]).to_sql("data_quality",con,index=False)
            m={"snapshot_id":"test-only","status":"COMPLETED","formal_approved_rows":len(rows),
               "instruments":[{**q,"calendar_verified":True,"cutoff_verified":True}]}
            manifest.write_text(json.dumps(m))
            cfg=[{"instrument_id":"V01","tick_size":.00001,"asset_class":"FX"}]
            _,frames,gates=load_approved(db,manifest,cfg)
            self.assertEqual(gates["V01"]["status"],"READY")
            self.assertEqual(len(frames["V01"]["frame"]),len(rows))
            # Single-source database approval alone is insufficient.
            m["instruments"][0]["calendar_verified"]=False
            manifest.write_text(json.dumps(m))
            _,frames,gates=load_approved(db,manifest,cfg)
            self.assertFalse(frames)
            self.assertEqual(gates["V01"]["status"],"BLOCKED")
    def test_incomplete_bar_rejected(self):
        frame=fixture(); frame.iloc[3,frame.columns.get_loc("is_closed")]=0
        with self.assertRaises(ValueError):
            run_frame(frame,tick=.01,costs=CostModel(),start=1,end=5,scanner=scanner_for([]))

if __name__=="__main__":
    unittest.main()
