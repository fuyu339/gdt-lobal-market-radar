"""Adapter evidence-contract tests with synthetic source records ONLY."""
import unittest
from dataclasses import replace
import pandas as pd
from src.production.integration.pa_adapter import HistoricalPAEvidence,evaluate_pa_adapter,historical_prefix_digests
from src.production.pa import ZoneEvidence,ObstacleEvidence,PAContext,QuoteEvidence,EntryEvidence
from src.production.decisions import combine_asset
from test_production_cost_basis import sample
from src.production.costs import CostComponent

def add_meta(rows,end,tf,source="synthetic_source"):
    idx=pd.date_range(end=end,periods=len(rows),freq={"MN":"30D","W1":"7D","D1":"D","H4":"4h"}[tf],tz="UTC")
    f=pd.DataFrame(rows,columns=["open","high","low","close"],index=idx)
    f["is_closed"]=True
    f["bar_end"]=idx
    f["bar_start"]=idx-pd.to_timedelta({"MN":"30D","W1":"7D","D1":"1D","H4":"4h"}[tf])
    f["published_at"]=idx
    f["instrument_id"]="G04";f["timeframe"]=tf;f["source_id"]=source
    f["price_unit"]="synthetic_test_only";f["timezone"]="UTC"
    return f

def setup():
    signal=pd.Timestamp("2020-12-22T00:00:00Z")
    rows=[(101.,101.2,100.8,101.)]*76+[(101.2,101.3,101,101.2),(101,101.15,100.8,100.9),
        (100.8,101.0,100,100.6),(100.1,100.5,99,100.4)]
    d1=add_meta(rows,signal,"D1")
    mn=add_meta([(101.,103.,99.,101.)]*30,signal-pd.Timedelta(days=2),"MN")
    w1=add_meta([(101.,103.,99.,101.)]*60,signal-pd.Timedelta(days=2),"W1")
    frames={"MN":mn,"W1":w1,"D1":d1}
    i=len(d1)-1;prior=d1.index[i-1]
    parent=ZoneEvidence("parent",99.4,100.1,"support",prior-pd.Timedelta(days=7),prior-pd.Timedelta(days=7),
                        True,4.5,True,None,"W1",1,("horizontal",),True)
    zone=ZoneEvidence("z",99.6,100,"support",prior,prior,True,3.0,True,4.5,"D1",1,("horizontal",),True)
    target=ObstacleEvidence("target",104.1,104.3,"resistance",prior,prior,True,True,4)
    historical=HistoricalPAEvidence("synthetic_snapshot","G04","D1","PINBAR",prior,signal,
        historical_prefix_digests(frames,prior),historical_prefix_digests(frames,signal),
        zone,parent,(target,),parent.zone_id,"REBUILT_FROM_APPROVED_PREFIX","synthetic_evidence_ref",True,True,True,True,
        {"MN":"up","W1":"up","D1":"up"},.5,True,True)
    asset={"instrument_id":"G04","symbol":"EUR/USD","snapshot_id":"synthetic_snapshot","asset_class":"FX","common_data_pass":True,"quality_grade":"A",
           "data_checks":{"identity":True,"freshness":True,"periods":True,"continuity":True,"special_fields":True},
           "checks_passed":5,"required_structure":["MN","W1","D1"],"required_execution":["D1"],
           "periods":{t:{"approved":True,"source_id":"synthetic_source"} for t in frames}}
    as_of=signal+pd.Timedelta(minutes=10)
    context=PAContext("EUR/USD","D1",tick=.01,tick_verified=True,
        quote=QuoteEvidence(100.45,100.43,as_of,"synthetic_source",True),quote_current=True,
        cost_win=.02,cost_loss=.02,costs_verified=True,cost_source="synthetic_cost",
        path_references={"E1":EntryEvidence(100.45,as_of,"synthetic_source",True,True)},
        data_quality="A",data_checks=(True,)*5,market_directions={"MN":"up","W1":"up","D1":"up"},
        higher_retracement=.5,higher_structure_verified=True,zone_set_verified=True,obstacles_verified=True,
        direction_allowed=True,liquidity_valuation_clear=True,path_conflict_clear=True,confirmation_boundary_clear=True,
        atr20_before=1,atr20_verified=True,analysis_cutoff=as_of,
        cost_basis=replace(sample(source='synthetic_cost'),components={**sample().components,'commission':CostComponent(0,0,'NOT_APPLICABLE','synthetic N/A')}))
    return frames,asset,historical,context,i,as_of

def run(setup_values=None,**mods):
    f,a,h,c,i,asof=setup_values or setup()
    return evaluate_pa_adapter(mods.get("frames",f),mods.get("asset",a),
       mods.get("snapshot_id","synthetic_snapshot"),mods.get("signal_idx",i),"long",
       mods.get("context",c),mods.get("historical",h),as_of=mods.get("as_of",asof),synthetic_fixture=mods.get("synthetic_fixture",True))

class AdapterTests(unittest.TestCase):
    def test_verified_synthetic_candidate_and_canonical_decisions(self):
        inp=setup();r=run(inp)
        self.assertEqual(r["status"],"RUN",r["reasons"])
        self.assertTrue(r["candidate_evaluated"]);self.assertFalse(r["asset_analysis_completed"])
        self.assertEqual(r["historical_enumerator_status"],"NOT_RUN")
        self.assertEqual(r["result"]["eligible"],"TRUE")
        summary=combine_asset({**inp[1],"pa_status":"UNKNOWN","g_status":"NOT_RUN"},r["plans"],allow_synthetic=True)
        self.assertTrue(summary["eligible"])
        self.assertEqual(summary["method_label"],"裸K线交易法")
        self.assertEqual(summary["display_plan"]["path_id"],"E1")

    def test_typed_cost_basis_required_and_synthetic_lane_explicit(self):
        f,a,h,c,i,t=setup()
        self.assertIn("TYPED_ACTUAL_COST_BASIS_UNVERIFIED",run((f,a,h,c,i,t),synthetic_fixture=False)["reasons"])
        self.assertIn("TYPED_ACTUAL_COST_BASIS_UNVERIFIED",run((f,a,h,replace(c,cost_basis=None),i,t))["reasons"])
        wrong=replace(c.cost_basis,direction="short")
        self.assertIn("COST_DIRECTION_MISMATCH",run((f,a,h,replace(c,cost_basis=wrong),i,t))["reasons"])

    def test_missing_approved_quality(self):
        f,a,h,c,i,t=setup()
        a["quality_grade"]="C"
        r=run((f,a,h,c,i,t))
        self.assertEqual(r["status"],"NOT_RUN")
        self.assertIn("APPROVED_DATA_QUALITY_OR_5_OF_5_MISSING",r["reasons"])
        self.assertFalse(r["candidate_evaluated"])

    def test_missing_historical_no_current_replay(self):
        r=run(historical=None)
        self.assertEqual(r["status"],"NOT_RUN")
        self.assertIn("FROZEN_HISTORICAL_ZONE_OBSTACLE_EVIDENCE_MISSING",r["reasons"])

    def test_historical_asof_cannot_be_current(self):
        f,a,h,c,i,t=setup()
        r=run((f,a,h,c,i,t),historical=replace(h,prior_as_of=t))
        self.assertIn("HISTORICAL_AS_OF_NOT_EXACT_CAUSAL_CUTOFF",r["reasons"])

    def test_historical_digest_mismatch(self):
        f,a,h,c,i,t=setup()
        f["D1"].loc[f["D1"].index[0],"high"]+=.1
        r=run((f,a,h,c,i,t))
        self.assertIn("HISTORICAL_PREFIX_DATA_DIGEST_MISMATCH",r["reasons"])
        self.assertFalse(r["candidate_evaluated"])

    def test_future_zone_or_obstacle_rejected(self):
        f,a,h,c,i,t=setup()
        r=run((f,a,h,c,i,t),historical=replace(h,zone=replace(h.zone,created_at=h.signal_as_of)))
        self.assertIn("PRE_SIGNAL_FROZEN_ZONE_NOT_VERIFIED",r["reasons"])
        r=run((f,a,h,c,i,t),historical=replace(h,obstacles=(replace(h.obstacles[0],confirmed_at=t),)))
        self.assertIn("SIGNAL_TIME_OBSTACLE_EVIDENCE_UNVERIFIED_OR_FUTURE",r["reasons"])

    def test_parent_and_revision_evidence_required(self):
        f,a,h,c,i,t=setup()
        r=run((f,a,h,c,i,t),historical=replace(h,parent_link_verified=None,point_in_time_revisions_verified=None))
        self.assertIn("PRE_SIGNAL_MONTH_WEEK_PARENT_LINK_NOT_VERIFIED",r["reasons"])
        self.assertIn("POINT_IN_TIME_SOURCE_REVISION_EVIDENCE_MISSING",r["reasons"])

    def test_missing_real_quote_cost_and_paths(self):
        f,a,h,c,i,t=setup()
        c.quote_current=False;c.costs_verified=None;c.path_references={}
        r=run((f,a,h,c,i,t))
        self.assertIn("CURRENT_EXECUTABLE_QUOTE_UNVERIFIED",r["reasons"])
        self.assertIn("ACTUAL_COSTS_UNVERIFIED",r["reasons"])
        self.assertIn("ACTUAL_PATH_REFERENCE_EVIDENCE_UNVERIFIED",r["reasons"])
        self.assertEqual(r["plans"],[])

    def test_unapproved_period_and_future_unclosed(self):
        f,a,h,c,i,t=setup()
        a["periods"]["W1"]["approved"]=False
        f["D1"].loc[f["D1"].index[-1],"is_closed"]=False
        r=run((f,a,h,c,i,t))
        self.assertIn("W1_APPROVED_SOURCE_MISSING",r["reasons"])
        self.assertIn("D1_BAR_INCOMPLETE_OR_OHLC_INVALID",r["reasons"])

    def test_delayed_publication_cannot_replay_at_close(self):
        f,a,h,c,i,t=setup()
        f["D1"].loc[f["D1"].index[3],"published_at"]=f["D1"].index[3]+pd.Timedelta(minutes=1)
        r=run((f,a,h,c,i,t))
        self.assertIn("D1_DELAYED_PUBLICATION_MAPPING_NOT_RUN",r["reasons"])

    def test_current_partial_structure_not_certified(self):
        f,a,h,c,i,t=setup()
        r=run((f,a,h,c,i,t),historical=replace(h,prior_verified=False,obstacle_set_verified=False))
        self.assertIn("HISTORICAL_STRUCTURE_OR_OBSTACLE_SET_NOT_VERIFIED",r["reasons"])

    def test_07_exact_engulfing_middle_range_adapter_no_bracket(self):
        f,a,h,c,i,t=setup()
        d1=f["D1"];cols=["open","high","low","close"]
        d1.loc[d1.index[i-4],cols]=[101.5,101.7,101.4,101.5]
        d1.loc[d1.index[i],cols]=[100.5,101.0,100.4,100.9]
        # Engulfing starts i-1, so historical support snapshot is i-2,
        # never today's position or the first candle's close.
        prior=d1.index[i-2]
        zone=replace(h.zone,zone_lower=95.,zone_upper=95.4,confirmed_at=prior,created_at=prior)
        parent=replace(h.parent_zone,zone_lower=94.9,zone_upper=95.5)
        resistance=replace(h.obstacles[0],lower=105.,upper=105.4)
        h=replace(h,pattern_name="ENGULFING",prior_as_of=prior,
            prior_prefix_digests=historical_prefix_digests(f,prior),
            signal_prefix_digests=historical_prefix_digests(f,h.signal_as_of),
            zone=zone,parent_zone=parent,obstacles=(resistance,))
        r=run((f,a,h,c,i,t))
        self.assertEqual(r["status"],"RUN",r["reasons"])
        self.assertTrue(r["candidate_evaluated"])
        self.assertEqual(r["result"]["pattern"],"ENGULFING")
        self.assertEqual(r["result"]["B_pass"],"TRUE")
        self.assertEqual(r["result"]["A_pass"],"FALSE")
        self.assertEqual(r["result"]["eligible"],"FALSE")
        self.assertEqual(r["plans"],[])

    def test_28_exact_current_near_rr_1_2_far_3_roundtrip_no_formal_rank(self):
        f,a,h,c,i,t=setup()
        c.atr20_before=2
        near=replace(h.obstacles[0],obstacle_id="near",lower=102.574,upper=102.774)
        far=replace(h.obstacles[0],obstacle_id="far",lower=105.58,upper=105.78)
        actual=run((f,a,replace(h,obstacles=(far,near)),c,i,t))
        counterfactual=run((f,a,replace(h,obstacles=(far,)),c,i,t))
        self.assertTrue(actual["candidate_evaluated"],actual["reasons"])
        self.assertEqual(actual["result"]["PA_Signal"],"TRUE")
        self.assertEqual(actual["result"]["evidence"]["path_obstacles"]["E1"]["obstacle_id"],"near")
        p=next(x for x in actual["observed_plans"] if x["path_id"]=="E1")
        q=next(x for x in counterfactual["plans"] if x["path_id"]=="E1")
        self.assertAlmostEqual(p["rr_net"],1.2,places=8)
        self.assertAlmostEqual(q["rr_net"],3.0,places=8)
        self.assertEqual(p["adapter_path_reason"],"NET_RR_BELOW_THRESHOLD")
        actual_summary=combine_asset({**a,"pa_status":"UNKNOWN","g_status":"NOT_RUN"},actual["plans"],allow_synthetic=True)
        counter_summary=combine_asset({**a,"pa_status":"UNKNOWN","g_status":"NOT_RUN"},counterfactual["plans"],allow_synthetic=True)
        self.assertIsNot(actual_summary["eligible"],True)
        self.assertEqual(actual_summary["qualified_plans"],[])
        self.assertTrue(counter_summary["eligible"])

    def test_unresolved_paths_not_flattened_to_false(self):
        f,a,h,c,i,t=setup()
        # Actual cost+quote produce >8RR and no independent high-RR audit.
        c.quote=replace(c.quote,buy=99.05,sell=99.03)
        c.path_references["E1"]=replace(c.path_references["E1"],price=99.05)
        h=replace(h,obstacles=(replace(h.obstacles[0],lower=102.5,upper=102.7),))
        r=run((f,a,h,c,i,t))
        self.assertEqual(r["status"],"UNKNOWN")
        self.assertEqual(r["plans"],[])
        self.assertTrue(r["observed_plans"])
        self.assertEqual(combine_asset({**a,"pa_status":"UNKNOWN","g_status":"NOT_RUN"},r["plans"],allow_synthetic=True)["pa_pass"],None)

if __name__=="__main__":unittest.main()
