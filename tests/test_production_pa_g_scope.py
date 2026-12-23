"""C48(01–05) / ch32 synthetic runtime adapter binding, no market claims."""
import unittest
from test_production_pa_adapter import setup as pa_setup,run as pa_run
from test_production_g_adapter import make as g_setup
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.decisions import combine_asset

class RuntimeORScopeTests(unittest.TestCase):
    def test_real_adapter_plans_cannot_mix_assets_into_dual_label(self):
        inp=pa_setup(); pa=pa_run(inp)
        self.assertEqual(pa["status"],"RUN")
        g=run_g_adapter(g_setup())
        self.assertTrue(g.eligible)
        gp=decision_plan_from_g_event(g.events["G1"],evidence=g.evidence)
        self.assertEqual(gp["instrument_id"],"G11")
        self.assertTrue(all(x["instrument_id"]=="G04" for x in pa["plans"]))
        asset={**inp[1],"pa_status":"UNKNOWN","g_status":"UNKNOWN"}
        result=combine_asset(asset,[*pa["plans"],gp],allow_synthetic=True)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["method_label"],"裸K线交易法")
        self.assertFalse(result["g_pass"])
        rejected=next(x for x in result["plans"] if x["method"]=="G")
        self.assertIn("PLAN_ASSET_SCOPE_MISMATCH",rejected["reasons"])
        self.assertTrue(result["pa_pass"])
        market={**asset,"instrument_id":"G11","symbol":"XAU/USD","snapshot_id":"snapshot","asset_class":"GOLD"}
        reverse=combine_asset(market,[*pa["plans"],gp],allow_synthetic=True)
        self.assertEqual(reverse["method_label"],"老耿交易法")
        self.assertFalse(reverse["pa_pass"])

    def test_same_asset_shared_approved_bars_independent_100_scores_and_or(self):
        pa,g,asset=shared_fixture()
        self.assertEqual(pa["status"],"RUN",pa["reasons"])
        self.assertTrue(g.eligible,g.reject_reasons)
        self.assertEqual(pa["result"]["A_pass"],"TRUE")  # computed ATR, not injected
        self.assertEqual(pa["result"]["B_pass"],"TRUE")
        self.assertEqual(pa["result"]["PA_Stars"],2)
        self.assertEqual(pa["result"]["K"]["K3"],"TRUE")
        self.assertEqual(pa["result"]["K"]["K4"],"TRUE")
        self.assertAlmostEqual(pa["result"]["evidence"]["atr20_before_pattern"],4.025)
        gp=decision_plan_from_g_event(g.events["G1"],evidence=g.evidence)
        self.assertEqual(gp["snapshot_id"],"snapshot")
        self.assertEqual(gp["instrument_id"],"G04")
        asset={**asset,"snapshot_id":"snapshot","pa_status":"UNKNOWN","g_status":"UNKNOWN"}
        summary=combine_asset(asset,[*pa["plans"],gp],allow_synthetic=True)
        self.assertTrue(summary["eligible"])
        self.assertTrue(summary["pa_pass"]); self.assertTrue(summary["g_pass"])
        self.assertEqual(summary["method_label"],"老耿交易法＋裸K线交易法")
        self.assertEqual(sorted(x["score"] for x in summary["qualified_plans"]),[72,77])
        self.assertEqual(summary["rank_score"],77) # max, never 149/sum/bonus
        self.assertEqual(summary["display_plan"]["method"],"G")
        onlypa=combine_asset(asset,pa["plans"],allow_synthetic=True)
        onlyg=combine_asset(asset,[gp],allow_synthetic=True)
        self.assertEqual(onlypa["method_label"],"裸K线交易法")
        self.assertEqual(onlyg["method_label"],"老耿交易法")
        common_failed=combine_asset({**asset,"quality_grade":"C"},[*pa["plans"],gp],allow_synthetic=True)
        self.assertFalse(common_failed["eligible"])
        # Actual path remains unchanged when other method becomes unknown.
        self.assertEqual(onlypa["rank_score"],72)
        self.assertEqual(onlyg["rank_score"],77)

    def test_scope_bound_snapshot_does_not_reuse_other_evidence(self):
        inp=pa_setup();pa=pa_run(inp)
        asset={**inp[1],"snapshot_id":"other-approved-snapshot","pa_status":"UNKNOWN","g_status":"UNKNOWN"}
        result=combine_asset(asset,pa["plans"],allow_synthetic=True)
        self.assertNotEqual(result["eligible"],True)
        self.assertTrue(all("PLAN_ASSET_SCOPE_MISMATCH" in p["reasons"] for p in result["plans"]))


def shared_fixture():
    import pandas as pd
    from dataclasses import replace
    from test_production_pa_adapter import add_meta
    from src.production.integration.pa_adapter import HistoricalPAEvidence,historical_prefix_digests,evaluate_pa_adapter
    from src.production.pa import PAContext,ZoneEvidence,ObstacleEvidence,QuoteEvidence as PQ,EntryEvidence
    from src.production.integration.g_adapter import prefix_digest
    from test_production_cost_basis import sample
    req=g_setup()
    old=req.frame.bars
    rows=[[102,104,100,102]]*40+old[["open","high","low","close"]].values.tolist()
    rows[-6:]=[[105,106,102,104],[104,106,102,103],[103,105,100.5,102],[102.5,104,100.5,101],
                [101,103,99.0,102.7],[102.1,103.2,100.3,102.5]]
    f=add_meta(rows,pd.Timestamp("2020-12-22T00:00Z"),"D1")
    idx=f.index;n=len(f);cut=idx[-1]+pd.Timedelta(hours=2);signal=n-2;freeze=n-3;prior=n-4
    base=pa_setup();assets=base[1];frames={"D1":f,"MN":base[0]["MN"],"W1":base[0]["W1"]}
    z=ZoneEvidence("zone",99.5,100.,"support",idx[prior],idx[prior],True,3.,True,4.5,"D1",1,("horizontal",),True)
    parent=replace(z,zone_id="parent",zone_stars=4.5,parent_stars=None,timeframe="W1")
    barrier=ObstacleEvidence("target",110,110.4,"resistance",idx[prior],idx[prior],True,True,4)
    h=HistoricalPAEvidence("snapshot","G04","D1","ENGULFING",idx[prior],idx[signal],
       historical_prefix_digests(frames,idx[prior]),historical_prefix_digests(frames,idx[signal]),
       z,parent,(barrier,),parent.zone_id,"REBUILT_FROM_APPROVED_PREFIX","proof",True,True,True,True,
       {"MN":"up","W1":"up","D1":"up"},.5,True,True)
    c=PAContext("EUR/USD","D1",tick=.01,tick_verified=True,quote=PQ(102.6,102.58,cut,"fixture",True),quote_current=True,
       cost_win=.05,cost_loss=.05,costs_verified=True,cost_source="fixture",cost_basis=sample(),
       path_references={"E1":EntryEvidence(102.7,idx[signal]+pd.Timedelta(minutes=1),"fixture",True,True)},data_quality="A",
       data_checks=(True,)*5,market_directions={"MN":"up","W1":"up","D1":"up"},higher_retracement=.5,
       higher_structure_verified=True,zone_set_verified=True,obstacles_verified=True,direction_allowed=True,
       liquidity_valuation_clear=True,path_conflict_clear=True,confirmation_boundary_clear=True,analysis_cutoff=cut)
    pa=evaluate_pa_adapter(frames,assets,"snapshot",signal,"long",c,h,as_of=cut,synthetic_fixture=True)
    gf=replace(req.frame,bars=f,instrument_id="G04",symbol="EUR/USD",source_id="synthetic_source",approved_as_of=cut)
    gz=replace(req.zone,zone=replace(req.zone.zone,frozen_idx=freeze),instrument_id="G04",as_of=idx[freeze],
               max_input_bar_end=idx[freeze],archived_at=idx[freeze],prefix_sha256=prefix_digest(f,freeze))
    go=replace(req.obstacles,instrument_id="G04",signal_index=signal,as_of=idx[signal],max_input_bar_end=idx[signal],
               prefix_sha256=prefix_digest(f,signal),obstacles=(replace(req.obstacles.obstacles[0],available_idx=prior),))
    gq=replace(req.quote,instrument_id="G04",reference_at=idx[-1]+pd.Timedelta(minutes=1),current_at=cut,
      verified_at=cut,cost_verified_at=cut,cost_effective_at=idx[0],cost_valid_through=cut,
      quote=replace(req.quote.quote,reference_idx=n,current_idx=n,cost_basis=sample(source="fixture verified costs")))
    g=run_g_adapter(replace(req,frame=gf,zone=gz,obstacles=go,quote=gq,common=replace(req.common,quality="A"),cutoff=cut))
    return pa,g,assets
