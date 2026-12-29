"""Synthetic acceptance tests for formal v4.2 rank/qualification (not market data)."""
import unittest
from src.production.decisions import COMMON_NAMES, assess_plan as strict_assess_plan, combine_asset as strict_combine_asset, rank_boards,score_independent

# Legacy chapter-level mathematical fixtures do not assert runtime source IDs.
# Opt out explicitly here, not in a production caller or a caller-supplied plan.
def assess_plan(a,p):
    return strict_assess_plan(a,p,require_scope=False,allow_synthetic=True)
def combine_asset(a,p):
    return strict_combine_asset(a,p,require_scope=False,allow_synthetic=True)

def asset(i="G17",pool="global",**kw):
    return {"instrument_id":i,"pool":pool,"asset_class":"ETF" if pool=="etf" else "FX",
            "symbol":"EXAMPLE","quality_grade":"A","checks_passed":5,"pa_status":"NO_SIGNAL","g_status":"NO_SIGNAL",**kw}
def plan(method="PA",score=90,direction="long",**kw):
    return {"method":method,"score":score,"score_verified":True,"direction":direction,"timeframe":"D1","status":"ELIGIBLE",
            "zone_id":"synthetic-z","event_id":method+direction,"zone_stars":4,"rr_net":2.1,"cost_verified":True,"quote_verified":True,
            "entry":100,"stop":95 if direction=="long" else 105,"target":110 if direction=="long" else 90,
            "confirmation_time":"2026-01-01T01:00:00+00:00","common":dict.fromkeys(COMMON_NAMES,True),
            "independent":{"signal":True,"entry_path_current":True,"specific_conditions":True,"adx_pass":True},**kw}
def qualified(i,score=90,pool="global",**kw):
    return combine_asset(asset(i,pool,**kw),[plan(score=score)])

class DecisionsTests(unittest.TestCase):
    def test_01_pa_independent(self):
        x=combine_asset(asset(),[plan("PA",92)])
        self.assertTrue(x["eligible"]);self.assertEqual(x["method_label"],"裸K线交易法")
    def test_02_g_independent(self):
        x=combine_asset(asset(),[plan("G",95)])
        self.assertTrue(x["eligible"]);self.assertEqual(x["method_label"],"老耿交易法")
    def test_03_dual_no_bonus(self):
        x=combine_asset(asset(),[plan("PA",90),plan("G",85)])
        self.assertEqual(x["rank_score"],90)
        self.assertEqual(x["method_label"],"老耿交易法＋裸K线交易法")
        self.assertEqual(x["display_plan"]["entry"],100)
    def test_04_unknown_other_strategy(self):
        g=plan("G",80);g["independent"]["adx_pass"]=None
        x=combine_asset(asset(),[g,plan("PA",91)])
        self.assertIsNone(x["g_pass"]);self.assertTrue(x["eligible"])
    def test_partial_method_false_candidate_does_not_prove_false_method(self):
        for status,completed in (("UNKNOWN",False),("NOT_RUN",False),("PARTIAL",False),
                                 ("RUN",False),("INSUFFICIENT",False),("RUN",None),(None,None)):
            with self.subTest(status=status,completed=completed):
                a=asset(pa_status=status,pa_analysis_completed=completed,g_status="NO_SIGNAL",
                        g_analysis_completed=True)
                p=plan("PA",status="MISSED")
                result=combine_asset(a,[p])
                self.assertIs(result["plans"][0]["eligible"],False)
                self.assertIsNone(result["pa_pass"])
                self.assertIs(result["g_pass"],False)
                self.assertIsNone(result["eligible"])
                self.assertEqual(result["formal_status"],"UNKNOWN")
                # TRUE OR UNKNOWN still qualifies the independently passed path.
                result=combine_asset(a,[p,plan("PA",score=91,event_id="other")])
                self.assertIs(result["pa_pass"],True)
                self.assertIs(result["eligible"],True)
                self.assertEqual(result["rank_score"],91)

    def test_complete_method_known_failure_stays_false(self):
        a=asset(pa_status="INSUFFICIENT",pa_analysis_completed=True,g_status="NO_SIGNAL",
                g_analysis_completed=True)
        result=combine_asset(a,[plan("PA",status="MISSED")])
        self.assertIs(result["pa_pass"],False)
        self.assertIs(result["g_pass"],False)
        self.assertIs(result["eligible"],False)

    def test_decisive_unknown_candidate_remains_unknown_not_inactive(self):
        a=asset(pa_status="RUN",pa_analysis_completed=True,g_status="NO_SIGNAL",g_analysis_completed=True)
        p=plan(status="UNKNOWN")
        p["common"]["active_lifecycle"]=None
        z=combine_asset(a,[p])
        self.assertIsNone(z["plans"][0]["eligible"])
        self.assertIsNone(z["eligible"])
        self.assertEqual(rank_boards([z])["counts"]["global_opportunities"],0)
        failed={**p,"common":{**p["common"],"tool_direction_allowed":False}}
        self.assertIs(combine_asset(a,[failed])["eligible"],False)
        for status in ("WAIT_ENTRY","WAIT_CONFIRM","MISSED","INVALID","EXPIRED","PATH_UNKNOWN"):
            with self.subTest(status=status):
                q=combine_asset(a,[{**p,"status":status}])
                self.assertIs(q["eligible"],False)

    def test_sixth_completed_close_cannot_qualify_stale_active_plan(self):
        a=asset()
        for age,expected in ((5,True),(6,False),(7,False)):
            p=plan(confirmed_age_bars=age)
            x=combine_asset(a,[p])
            self.assertIs(x["eligible"],expected)
            self.assertEqual(rank_boards([x])["counts"]["global_opportunities"],int(expected))
        stale=plan(confirmed_age_bars=5,sixth_close_history_freshness=1)
        self.assertFalse(combine_asset(a,[stale])["eligible"])
        # This method's stale plan does not suppress independently qualified G.
        x=combine_asset(a,[stale,plan("G",confirmed_age_bars=5)])
        self.assertTrue(x["eligible"])
        self.assertEqual(x["method_label"],"老耿交易法")
        score=score_independent("G",direction="long",periods=dict.fromkeys(("MN","W1","D1"),"UP"),
            zone_stars=5,zone_touched=True,reaction_atr=1,g_checks=[True]*5,rr_net=3,
            entry_state="ELIGIBLE",confirmed_age_bars=6)
        self.assertEqual(score["execution"],0)
        self.assertEqual(score["sixth_close_history_freshness"],1)
        self.assertEqual(score["score"],90)

    def test_05_direction_conflict(self):
        x=combine_asset(asset(),[plan("PA",90),plan("G",95,"short")])
        self.assertEqual(x["formal_status"],"CONFLICT")
        self.assertIsNone(x["formal_direction"]);self.assertFalse(x["eligible"])
        self.assertEqual(len(x["qualified_plans"]),2)
    def test_09_theoretical_rr_not_current(self):
        self.assertFalse(assess_plan(asset(),plan(rr_net=.9,rr_best=5))["eligible"])
    def test_10_net_cost_threshold(self):
        self.assertFalse(assess_plan(asset(),plan(rr_net=1.4,rr_gross=1.6))["eligible"])
    def test_11_unknown_cost(self):
        self.assertIsNone(assess_plan(asset(),plan(cost_verified=None))["eligible"])
    def test_16_adx_only_g(self):
        g=plan("G");g["independent"]["adx_pass"]=False
        self.assertTrue(combine_asset(asset(),[g,plan()])["eligible"])
        self.assertFalse(assess_plan(asset(),g)["eligible"])
    def etf(self,**kw):
        return asset("A21","etf",avg_turnover_20_cny=60_000_000,tradable_scale_verified=True,
            historical_rules_verified=True,availability_verified=True,cross_border_checks_passed=True,
            comparable_valuation_verified=kw.pop("comparable_valuation_verified",True),**kw)
    def test_19_etf_no_comparable_valuation(self):
        """C48-T19 full two-board case: hypothetical complete ETF price structure,
        absent comparable valuation -> structure watch survives, no formal trade."""
        a=self.etf(comparable_valuation_verified=None,premium_pct=None,
                   structure_qualified=True,zone_valid=True,attention=75,structure_state="WATCH")
        p=plan(stop_distance_d1_atr=2)
        assessment=assess_plan(a,p)
        self.assertIsNone(assessment["eligible"])
        x=combine_asset(a,[p]);b=rank_boards([x])
        self.assertEqual(b["counts"]["etf_attention"],1)
        self.assertEqual(b["boards"]["etf_attention"][0]["instrument_id"],"A21")
        self.assertEqual(b["counts"]["etf_opportunities"],0)
        self.assertNotEqual(x["formal_status"],"ELIGIBLE")
    def test_20_etf_12pct_premium_and_15pct_attention(self):
        self.assertFalse(assess_plan(self.etf(premium_pct=12),plan(stop_distance_d1_atr=2))["eligible"])
        a=self.etf(premium_pct=15,structure_qualified=True,zone_valid=True,structure_state="WATCH",attention=100)
        self.assertEqual(rank_boards([a])["counts"]["etf_attention"],0)
    def test_21_and_22_partial_boards_core_priority(self):
        rows=[qualified(i) for i in ("G17","G19","G25","G26")]
        # indices have mapped trade tools as mandatory; reserve commodity has specific contract.
        r1=combine_asset(asset("R01","reserve",asset_class="INDEX"),[plan(score=100,mapped_trade_tool_verified=True)])
        r2=combine_asset(asset("R06","reserve",asset_class="FUTURE"),[plan(score=100,specific_contract_verified=True)])
        self.assertEqual(rank_boards(rows)["counts"]["global_opportunities"],4)
        board=rank_boards(rows+[r1,r2])["boards"]["global_opportunities"]
        self.assertEqual(len(board),6);self.assertEqual([b["pool"] for b in board],["global"]*4+["reserve"]*2)
    def test_25_data_missing_unknown(self):
        x=combine_asset(asset(quality_grade=None,checks_passed=None,pa_status="NOT_RUN",g_status="NOT_RUN"),[])
        self.assertEqual(x["formal_status"],"UNKNOWN");self.assertIsNone(x["eligible"])
    def test_26_g_full_score(self):
        score=score_independent("G",direction="long",periods=dict.fromkeys(("MN","W1","D1"),"UP"),
                  zone_stars=5,zone_touched=True,reaction_atr=1,g_checks=[True]*5,rr_net=3,entry_state="ELIGIBLE",confirmed_age_bars=0)
        self.assertEqual(score["score"],100)
    def test_unknown_not_oscillation_points(self):
        score=score_independent("PA",direction="long",periods=dict.fromkeys(("MN","W1","D1"),"UNKNOWN"),
                  zone_stars=None,zone_touched=None,reaction_atr=None,pa_stars=None,rr_net=None)
        self.assertEqual(score["score"],0)
    def test_27_same_asset_one_place(self):
        a=combine_asset(asset(),[plan(score=90),plan("G",95,timeframe="H4")])
        self.assertEqual(len(a["qualified_plans"]),2)
        self.assertEqual(rank_boards([a])["counts"]["global_opportunities"],1)
    def test_global_correlation(self):
        rows=[qualified(i) for i in ("G04","G05","G06","G07")]
        self.assertEqual(rank_boards(rows)["counts"]["global_opportunities"],3)
    def test_etf_theme_and_category(self):
        common={"avg_turnover_20_cny":60_000_000,"tradable_scale_verified":True,
                "historical_rules_verified":True,"availability_verified":True}
        rows=[combine_asset(asset(i,"etf",**common),[plan(score=90,stop_distance_d1_atr=2)]) for i in ("A04","A09","A01","A02","A03","A06")]
        b=rank_boards(rows)["boards"]["etf_opportunities"]
        self.assertLessEqual(sum(r["instrument_id"] in {"A04","A09"} for r in b),1)
        self.assertLessEqual(sum(r["instrument_id"] in {"A01","A02","A03","A04","A05","A06"} for r in b),3)
    def test_rr_over8_unreviewed(self):
        self.assertIsNone(assess_plan(asset(),plan(rr_net=9))["eligible"])
    def test_wait_exact_not_formal(self):
        x=combine_asset(asset(),[plan(status="WAIT_CONFIRM")]);self.assertEqual(x["formal_status"],"WAIT_CONFIRM")
        self.assertFalse(x["eligible"])
    def test_runtime_scope_mandatory_and_independent_or(self):
        a=asset(snapshot_id="isolated-scope")
        p=plan(instrument_id=a["instrument_id"],symbol=a["symbol"],snapshot_id=a["snapshot_id"])
        self.assertTrue(strict_assess_plan(a,p,allow_synthetic=True)["eligible"])
        # Scope fields and a caller-declared numeric score alone cannot
        # substitute for an actual adapter score/RR binding.
        strict=strict_assess_plan(a,p)
        self.assertIsNone(strict["eligible"])
        self.assertIn("INDEPENDENT_SCORE_RECEIPT_MISSING",strict["reasons"])
        for key in ("instrument_id","symbol","snapshot_id"):
            for side in ("asset","plan"):
                aa,pp=dict(a),dict(p)
                (aa if side=="asset" else pp).pop(key)
                with self.subTest(key=key,side=side):
                    checked=strict_assess_plan(aa,pp,allow_synthetic=True)
                    self.assertIsNone(checked["eligible"])
                    self.assertIn("PLAN_ASSET_SCOPE_UNVERIFIED",checked["reasons"])
        g={**p,"method":"G","independent":{**p["independent"],"adx_pass":True}}
        g.pop("snapshot_id")
        result=strict_combine_asset(a,[p,g],allow_synthetic=True)
        self.assertTrue(result["pa_pass"])
        self.assertIsNone(result["g_pass"])
        self.assertTrue(result["eligible"])
        self.assertEqual(result["method_label"],"裸K线交易法")
        self.assertFalse(strict_assess_plan(a,{**p,"snapshot_id":"other"},allow_synthetic=True)["eligible"])
    def test_synthetic_intent_is_not_production_permission(self):
        a=asset(snapshot_id="isolated-scope")
        p=plan(instrument_id=a["instrument_id"],symbol=a["symbol"],snapshot_id=a["snapshot_id"],synthetic_fixture=True)
        self.assertFalse(strict_assess_plan(a,p)["eligible"])
        self.assertTrue(strict_assess_plan(a,p,allow_synthetic=True)["eligible"])
    def test_unknown_hard_gate_no_score_override(self):
        p=plan(score=100);p['common']['target_verified']=None
        self.assertIsNone(assess_plan(asset(),p)['eligible'])

if __name__=="__main__":unittest.main()
