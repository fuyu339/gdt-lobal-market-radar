"""Production v4.2 G rule tests; independent synthetic inputs, no market claim."""
import unittest
from unittest import mock
from dataclasses import replace
import pandas as pd
from src.production.g import (
    FrozenZone, Obstacle, QuoteEvidence, CommonEvidence, replay_g, adx_filter,
    buffers, and3,
)
from src.production.decisions import combine_asset as _combine_asset,rank_boards

# Direct G-core mathematical fixtures do not carry verified adapter provenance.
def combine_asset(asset,plans):
    return _combine_asset(asset,plans,require_scope=False,allow_synthetic=True)
from src.production.integration.g_adapter import decision_plan_from_g_event
from src.indicators import compute_indicators

def base(n=45):
    rows=[]
    for i in range(n):
        cl=102 + (i%6-3)*.20
        op=cl+(.05 if i%2 else -.05)
        rows.append([op,cl+2,cl-2,cl])
    return rows

def toframe(rows):
    return pd.DataFrame(rows, columns=["open","high","low","close"],
                        index=pd.date_range("2020-01-01",periods=len(rows)))

def mirror(rows):
    return [[200-o,200-l,200-h,200-c] for o,h,l,c in rows]

COMMON=CommonEvidence("S",(True,)*5,True,True,True,True)
ENV={"MN":"up","W1":"up","D1":"up"}
def make_quote(ref,current=None,idx=47,**kwargs):
    return replace(QuoteEvidence(ref,idx,current if current is not None else ref,idx,
                       .05,.05,True,True,True,True,"fixture quote","fixture cost",True),**kwargs)

def gr_rows():
    rows=base()
    rows[-3:]=[[104,106,102,103],[103,105,101,102],[102.5,104,100.5,101]]
    rows += [[99.6,101.3,99.4,100.5],[100.8,103.2,100.3,102.5]]
    return rows

def gb_rows():
    return base()+[[99.8,101.3,99.7,100.8],[100.0,102.1,99.6,101.4]]

class ProductionGTests(unittest.TestCase):
    def replay(self,rows=None,zone=None,obs=None,quote=None,common=COMMON,
               env=ENV,obstacles_complete=True,history_complete=True,**kw):
        rows=gr_rows() if rows is None else rows
        zone=zone or FrozenZone("z",99.5,100.0,"support",3,44,"D1",4.5,True)
        obs=obs if obs is not None else [Obstacle("first",110,110.4,"resistance",4,"horizontal",True,40,True)]
        quote=quote or make_quote(102.6,idx=len(rows))
        return replay_g(toframe(rows), zone, obs, instrument="XAU/USD",timeframe="D1",tick_size=.01,
                        quote=quote,common=common,environment=env,obstacles_complete=obstacles_complete,
                        history_complete=history_complete,**kw)

    def test_g1_uses_separate_confirm_and_frozen_p_s_first_obstacle(self):
        r=self.replay()["G1"]
        self.assertEqual(r.p_idx,44)
        self.assertEqual(r.signal_idx,45)
        self.assertEqual(r.confirmation_idx,46)
        self.assertAlmostEqual(r.midpoint,101.75)
        self.assertEqual(r.target_obstacle,"first")
        self.assertTrue(r.eligible, (r.status,r.gates,r.notes,r.score))
        self.assertEqual(r.status,"ELIGIBLE")
        self.assertGreaterEqual(r.score,70)
        self.assertEqual(r.score_breakdown["environment"],20)
        self.assertTrue(r.confirmation_price>r.confirmation_boundary)
        self.assertTrue(r.rr_net>=1.5)

    def test_g2_mirror_independent(self):
        rows=mirror(gr_rows())
        z=FrozenZone("z",100,100.5,"resistance",3,44,"D1",4.5,True)
        o=[Obstacle("first",89.6,90,"support",4,"horizontal",True,40,True)]
        r=self.replay(rows,z,o,make_quote(97.4,idx=len(rows)),env={"MN":"down","W1":"down","D1":"down"})["G2"]
        self.assertTrue(r.eligible,(r.gates,r.notes,r.score))
        self.assertEqual(r.direction,"short")
        self.assertEqual(r.confirmation_idx,46)

    def test_g3_closed_breakout_then_standard_retest(self):
        rows=gb_rows()
        z=FrozenZone("z",99.5,100,"resistance",3,44,"D1",4.5,True)
        r=self.replay(rows,z,quote=make_quote(101.5,idx=len(rows)))["G3"]
        self.assertEqual(r.breakout_idx,45)
        self.assertEqual(r.confirmation_idx,46)
        self.assertEqual(r.retest_observations[0]["type"],"STANDARD")
        self.assertTrue(r.eligible,(r.gates,r.notes,r.score))
        self.assertAlmostEqual(r.pre_stop,r.stop)

    def test_g4_mirror_standard_retest(self):
        rows=mirror(gb_rows())
        z=FrozenZone("z",100,100.5,"support",3,44,"D1",4.5,True)
        o=[Obstacle("first",89.6,90,"support",4,"horizontal",True,40,True)]
        r=self.replay(rows,z,o,make_quote(98.5,idx=len(rows)),env={"MN":"down","W1":"down","D1":"down"})["G4"]
        self.assertEqual(r.confirmation_idx,46)
        self.assertTrue(r.eligible,(r.gates,r.notes,r.score))

    def test_s_crosses_m_still_wait_independent_close(self):
        rows=gr_rows()[:46]
        rows[-1]=[99.6,103,99.4,102.5]
        r=self.replay(rows,quote=make_quote(102.6,idx=len(rows)))["G1"]
        self.assertEqual(r.status,"WAIT_CONFIRM")
        self.assertIsNone(r.confirmation_idx)
        self.assertIsNot(r.eligible,True)

    def test_first_touch_invalid_not_replace_by_later_touch(self):
        rows=gr_rows()
        rows[45]=[100.5,100.8,99.8,100.1] # bearish S
        rows += [[99.6,101.3,99.4,100.5],[100.8,103.2,100.3,102.5]]
        r=self.replay(rows)["G1"]
        self.assertEqual(r.status,"INVALID")
        self.assertEqual(r.signal_idx,45)
        self.assertIsNone(r.confirmation_idx)

    def test_three_strict_closes_required(self):
        rows=gr_rows()
        rows[43][3]=103 # tie prior close
        r=self.replay(rows)["G1"]
        self.assertEqual(r.status,"INVALID")
        self.assertFalse(r.gates["approach"])

    def test_p_body_prior_ten_mean(self):
        rows=gr_rows()
        rows[44][0]=101.01 # smaller than prior ten
        r=self.replay(rows)["G1"]
        self.assertFalse(r.gates["p_body"])
        self.assertEqual(r.status,"INVALID")

    def test_touch_12th_allowed_13th_expired(self):
        rows=base()+[[102,103,101,102]]*11
        # latest three approach before first 12th touch; ensure P body valid
        rows[-3:]=[[104,105,102,103],[103,104,101,102],[103,104,100.5,101]]
        rows += gr_rows()[45:]
        self.assertEqual(self.replay(rows)["G1"].signal_idx,56)
        rows.insert(56,[101.5,102.5,100.6,101.2])
        r=self.replay(rows)["G1"]
        self.assertEqual(r.status,"EXPIRED")
        self.assertIsNone(r.signal_idx)

    def test_confirmation_third_allowed_fourth_not(self):
        rows=gr_rows()[:46]+[[100.4,101.1,100.2,100.8]]*2+gr_rows()[46:]
        r=self.replay(rows,quote=make_quote(102.6,idx=len(rows)))["G1"]
        self.assertEqual(r.confirmation_idx,48)
        rows.insert(48,[100.4,101.1,100.2,100.8])
        r=self.replay(rows)["G1"]
        self.assertEqual(r.status,"EXPIRED")

    def test_stop_during_confirmation_wait_invalid(self):
        rows=gr_rows()
        rows[46]=[100.8,103.2,98,102.5]
        r=self.replay(rows)["G1"]
        self.assertEqual(r.status,"INVALID")
        self.assertIsNone(r.confirmation_idx)

    def test_target_before_confirmation_missed(self):
        rows=gr_rows()
        rows[46]=[100.8,111,100.3,102.5]
        r=self.replay(rows)["G1"]
        self.assertEqual(r.status,"MISSED")
        self.assertIsNone(r.confirmation_idx)

    def test_breakout_wick_not_closed_breakout(self):
        rows=gb_rows()[:46]
        rows[-1]=[99.8,102,99.7,99.9]
        z=FrozenZone("z",99.5,100,"resistance",3,44,"D1",4.5,True)
        r=self.replay(rows,z)["G3"]
        self.assertIsNone(r.breakout_idx)

    def test_sixth_standard_retest_allowed_seventh_expired(self):
        z=FrozenZone("z",99.5,100,"resistance",3,44,"D1",4.5,True)
        rows=gb_rows()[:46]+[[101,102,100.1,101.3]]*5+gb_rows()[46:]
        self.assertEqual(self.replay(rows,z)["G3"].confirmation_idx,51)
        rows.insert(51,[101,102,100.1,101.3])
        self.assertEqual(self.replay(rows,z)["G3"].status,"EXPIRED")

    def test_deep_and_shallow_not_formal_retest(self):
        z=FrozenZone("z",99.5,100,"resistance",3,44,"D1",4.5,True)
        rows=gb_rows()[:46]+[[100.2,101.5,100.1,101],[100,102,99.4,101.2]]
        r=self.replay(rows,z)["G3"]
        self.assertEqual(r.status,"WAIT_RETEST")
        self.assertIsNone(r.confirmation_idx)
        self.assertIn("DEEP_EXPERIMENT_ONLY",[o["type"] for o in r.retest_observations])
        self.assertIn("SHALLOW_EXPERIMENT_ONLY",[o["type"] for o in r.retest_observations])

    def test_adx_exact_filter_direction(self):
        self.assertTrue(adx_filter(25,24,21,10,"long"))
        self.assertFalse(adx_filter(25,24,10,21,"long"))
        self.assertFalse(adx_filter(25,24,10,10,"long"))
        self.assertTrue(adx_filter(25,25,10,21,"long"))
        self.assertTrue(adx_filter(24.9,20,10,21,"long"))
        self.assertIsNone(adx_filter(None,20,10,21,"long"))

    def test_buffers_eur_h4_fixed_and_others_atr(self):
        self.assertEqual(buffers("EUR/USD","H4",.00001,.03)[:2],(.0005,.0005))
        self.assertAlmostEqual(buffers("EUR/USD","D1",.00001,.03)[0],.003)
        self.assertAlmostEqual(buffers("USD/JPY","H4",.001,.7)[0],.07)
        self.assertIsNone(buffers("XAU/USD","D1",0,1))

    def test_nearest_obstacle_not_farther_better_rr(self):
        obs=[Obstacle("near",104,104.4,"resistance",3,"horizontal",True,40,True),
             Obstacle("far",110,110.4,"resistance",4,"horizontal",True,40,True)]
        r=self.replay(obs=obs)["G1"]
        self.assertEqual(r.target_obstacle,"near")
        self.assertFalse(r.eligible)

    def test_nearer_unverified_obstacle_blocks_formal(self):
        obs=[Obstacle("near",104,104.4,"resistance",3,"horizontal",None,40,None),
             Obstacle("far",110,110.4,"resistance",4,"horizontal",True,40,True)]
        r=self.replay(obs=obs)["G1"]
        self.assertIsNot(r.eligible,True)
        self.assertIsNone(r.gates["target"])
        self.assertIn("NEARER_OBSTACLE_UNVERIFIED",r.notes)

    def test_future_obstacle_not_used(self):
        obs=[Obstacle("future",104,104.4,"resistance",3,"horizontal",True,50,True),
             Obstacle("first",110,110.4,"resistance",4,"horizontal",True,40,True)]
        r=self.replay(obs=obs)["G1"]
        self.assertEqual(r.target_obstacle,"first")

    def test_estimate_costs_or_unverified_quote_never_formal(self):
        for q in (make_quote(102.6,costs_verified=False),make_quote(102.6,quote_verified=None),QuoteEvidence()):
            with self.subTest(q=q):
                r=self.replay(quote=q)["G1"]
                self.assertIsNot(r.eligible,True)
                self.assertNotEqual(r.status,"ELIGIBLE")

    def test_current_quote_conservative_max_and_retreat(self):
        q=make_quote(102.6,current=101.2)
        r=self.replay(quote=q)["G1"]
        self.assertEqual(r.effective_entry,102.6)
        self.assertFalse(r.gates["confirmation_boundary"])
        self.assertIsNot(r.eligible,True)

    def test_reference_same_confirmation_bar_invalid(self):
        q=make_quote(102.6,idx=46)
        r=self.replay(quote=q)["G1"]
        self.assertFalse(r.gates["quote"])
        self.assertIsNot(r.eligible,True)

    def test_current_data_and_history_hard_requirements(self):
        for kw in ({"common":replace(COMMON,necessary_checks=(True,True,True,True,None))},
                   {"common":replace(COMMON,quality="C")},{"history_complete":False},{"obstacles_complete":False}):
            with self.subTest(kw=kw):
                self.assertIsNot(self.replay(**kw)["G1"].eligible,True)

    def test_both_post_confirm_stop_target_path_unknown(self):
        rows=gr_rows()+[[102.6,111,98,103]]
        r=self.replay(rows,quote=make_quote(102.6,idx=47))["G1"]
        self.assertEqual(r.status,"UNKNOWN")
        self.assertIn("PATH_UNKNOWN",r.flags)
        self.assertIsNot(r.eligible,True)

    def test_first_quote_gapped_target_is_missed(self):
        r=self.replay(quote=make_quote(111,idx=47))["G1"]
        self.assertEqual(r.status,"MISSED")

    def test_current_verified_quote_through_stop_invalid(self):
        r=self.replay(quote=make_quote(102.6,current=97.0))["G1"]
        self.assertEqual(r.status,"INVALID")
        self.assertFalse(r.eligible)

    def test_rr_gt8_requires_explicit_review(self):
        rows=[[x*.01 for x in row] for row in base()]
        rows += [[1.0005,1.002,1.0002,1.0016],[1.0007,1.002,1.0001,1.0017]]
        zone=FrozenZone("z",1.0,1.001,"resistance",3,44,"H4",4.5,True)
        obstacles=[Obstacle("first",1.06,1.061,"resistance",4,"horizontal",True,40,True)]
        q=make_quote(1.0018,idx=len(rows),c_win=.0002,c_loss=.0002,rr_gt8_reviewed=False)
        r=replay_g(toframe(rows),zone,obstacles,instrument="EUR/USD",timeframe="H4",
                   tick_size=.00001,quote=q,common=COMMON,environment=ENV,
                   obstacles_complete=True,history_complete=True)["G3"]
        self.assertGreater(r.rr_net,8)
        self.assertFalse(r.gates["rr_gt8"])
        self.assertEqual(r.score_breakdown["net_rr"],0)
        self.assertIsNot(r.eligible,True)

    def test_C48_T14_formed_s_following_closes_not_crossing_m_still_wait_confirm(self):
        # S forms at 45. Two later completed bars stay ABOVE Uz but do not
        # cross M; last close equals M exactly, which must not confirm.
        rows=gr_rows()[:46]+[[100.5,101.6,100.2,101.5],[101.1,102,101,101.75]]
        event=self.replay(rows,quote=make_quote(101.7,idx=len(rows)))["G1"]
        self.assertTrue(event.gates["trigger"])
        self.assertEqual(event.midpoint,101.75)
        self.assertEqual(event.status,"WAIT_CONFIRM")
        self.assertIsNone(event.confirmation_idx)
        self.assertEqual(event.transitions[-1]["state"],"WAIT_CONFIRM")
        summary=combine_asset({"instrument_id":"G11","pool":"global","asset_class":"GOLD",
            "quality_grade":"S","checks_passed":5,"pa_status":"NO_SIGNAL","g_status":"WAIT_CONFIRM"},
            [decision_plan_from_g_event(event)])
        self.assertEqual(summary["formal_status"],"WAIT_CONFIRM")
        self.assertFalse(summary["eligible"])
        self.assertEqual(rank_boards([summary])["counts"]["global_opportunities"],0)

    def test_C48_T15_closed_breakout_directly_rises_no_standard_retest(self):
        z=FrozenZone("z",99.5,100,"resistance",3,44,"D1",4.5,True)
        # All six bars are strictly above Uz, prices directly rise, and
        # target is not reached. Even if shallow observations appear, there
        # is no actual area intersection and no G-B standard retest.
        follow=[[101+.6*i,102+.6*i,100.3+.6*i,101.5+.6*i] for i in range(6)]
        early=gb_rows()[:46]+follow[:3]
        event=self.replay(early,z,quote=make_quote(103,idx=len(early)))["G3"]
        self.assertEqual(event.breakout_idx,45)
        self.assertEqual(event.status,"WAIT_RETEST")
        self.assertIsNone(event.confirmation_idx)
        self.assertNotIn("STANDARD",[r["type"] for r in event.retest_observations])
        row={"instrument_id":"G11","pool":"global","asset_class":"GOLD","quality_grade":"S",
             "checks_passed":5,"pa_status":"NO_SIGNAL","g_status":"WAIT_RETEST"}
        result=combine_asset(row,[decision_plan_from_g_event(event)])
        self.assertEqual(result["formal_status"],"WAIT_RETEST")
        self.assertFalse(result["eligible"])
        self.assertEqual(rank_boards([result])["counts"]["global_opportunities"],0)
        final=self.replay(gb_rows()[:46]+follow,z)["G3"]
        self.assertEqual(final.status,"EXPIRED")
        self.assertIsNone(final.confirmation_idx)
        self.assertFalse(final.eligible)

    def test_C48_T16_adx_exact_30_rising_reversal_short_observation_pa_unaffected(self):
        # Both strategy modules evaluated independently; use actual PA adapter
        # fixture with same instrument/timeframe/cutoff. All inputs are fictional.
        from test_production_pa_adapter import setup as pa_setup, run as pa_run
        pa_inputs=pa_setup()
        pa=pa_run(pa_inputs)
        self.assertEqual(pa["result"]["eligible"],"TRUE")
        asset={**pa_inputs[1],"pool":"global","pa_status":"UNKNOWN","g_status":"UNKNOWN"}
        g_rows=[[x+3 for x in row] for row in mirror(gr_rows())]
        g_bars=toframe(g_rows)
        g_bars.index=pd.date_range(end=pa_inputs[-1].floor("D"),periods=len(g_bars),tz="UTC")
        zone=FrozenZone("g-zone",103,103.5,"resistance",3,44,"D1",4.5,True)
        obs=[Obstacle("g-first",92.6,93,"support",4,"horizontal",True,40,True)]
        quote=make_quote(100.40,current=100.43,idx=len(g_bars))
        kwargs=dict(instrument="EUR/USD",timeframe="D1",tick_size=.01,quote=quote,
                    common=COMMON,environment={"MN":"down","W1":"down","D1":"down"},
                    obstacles_complete=True,history_complete=True)
        baseline=replay_g(g_bars,zone,obs,**kwargs)["G2"]
        self.assertTrue(baseline.eligible,(baseline.notes,baseline.gates))
        indicators=compute_indicators(g_bars)
        # Inject exact acceptance-case indicator observations, not claims
        # about live data or re-implementing Wilder with artificial numbers.
        indicators.loc[g_bars.index[-2],"adx"]=29.0
        indicators.loc[g_bars.index[-1],["adx","plus_di","minus_di"]]=[30.0,25.0,10.0]
        with mock.patch("src.production.g.compute_indicators",return_value=indicators):
            denied=replay_g(g_bars,zone,obs,**kwargs)["G2"]
        self.assertEqual(denied.confirmation_idx,46)
        self.assertFalse(denied.adx_pass)
        self.assertFalse(denied.eligible)
        self.assertIn("ADX_OBSERVATION_ONLY",denied.flags)
        g_plan=decision_plan_from_g_event(denied)
        self.assertTrue(g_plan["observation_only"])
        self.assertFalse(g_plan["independent"]["adx_pass"])
        summary=combine_asset(asset,pa["plans"]+[g_plan])
        self.assertTrue(summary["eligible"])
        self.assertTrue(summary["pa_pass"])
        self.assertFalse(summary["g_pass"])
        self.assertEqual(summary["method_label"],"裸K线交易法")
        self.assertTrue(all(x["method"]=="PA" for x in summary["qualified_plans"]))
        self.assertEqual(rank_boards([summary])["counts"]["global_opportunities"],1)

    def test_C48_T28_exact_net_rr_near_1_2_far_3_no_near_target_skip(self):
        rows=gr_rows()
        atr=float(compute_indicators(toframe(rows)).atr20_prev.iloc[45])
        _,sb,tb=buffers("XAU/USD","D1",.01,atr)
        stop=min(99.5,rows[45][2])-sb
        entry=102.6
        cost=.05
        def obstacle(name,rr):
            # Solve chapter 29 exact target with actual quote, stop, both costs.
            target=entry+rr*(entry-stop+cost)+cost
            lower=target+tb
            return Obstacle(name,lower,lower+.4,"resistance",4,"horizontal",True,40,True)
        near=obstacle("near",1.2)
        far=obstacle("far",3.0)
        actual=self.replay(rows,obs=[far,near])["G1"]
        alternative=self.replay(rows,obs=[far])["G1"]
        self.assertEqual(actual.target_obstacle,"near")
        self.assertEqual(alternative.target_obstacle,"far")
        self.assertAlmostEqual(actual.rr_net,1.2,places=8)
        self.assertAlmostEqual(alternative.rr_net,3.0,places=8)
        self.assertFalse(actual.eligible)
        self.assertTrue(alternative.eligible,(alternative.gates,alternative.notes))
        base_row={"instrument_id":"G11","pool":"global","asset_class":"GOLD",
                  "quality_grade":"S","checks_passed":5,"pa_status":"NO_SIGNAL","g_status":"UNKNOWN"}
        # Bare replay shows the economic near/far arithmetic but cannot
        # authorize a board after the independent source/4ATR binding gate.
        bare=combine_asset(base_row,[decision_plan_from_g_event(alternative)])
        self.assertIsNone(bare["eligible"])
        self.assertEqual(rank_boards([bare])["counts"]["global_opportunities"],0)
        # Reproduce the same frozen near/far obstacles via the existing
        # actual synthetic adapter fixture. Never synthesize a detached
        # formal receipt or relax the actual-source requirement.
        from dataclasses import replace
        from test_production_g_adapter import make
        from src.production.integration.g_adapter import run_g_adapter
        from src.production.data.quality import CHECKS
        req=make()
        def adapted(obstacles):
            r=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=tuple(obstacles))))
            self.assertEqual(r.status,"COMPLETE")
            plan=decision_plan_from_g_event(r.events["G1"],evidence=r.evidence)
            self.assertEqual(plan["formal_path_rr_evidence"]["classification"],"UNKNOWN")
            return plan
        actual_plan=adapted([far,near])
        alternative_plan=adapted([far])
        self.assertEqual(actual_plan["first_obstacle_id"],"near")
        self.assertEqual(alternative_plan["first_obstacle_id"],"far")
        self.assertEqual(actual_plan["formal_path_rr_evidence"]["synthetic_classification"],"PROVED_NEGATIVE")
        self.assertEqual(alternative_plan["formal_path_rr_evidence"]["synthetic_classification"],"QUALIFIED")
        self.assertAlmostEqual(actual_plan["rr_net"],1.2,places=8)
        self.assertAlmostEqual(alternative_plan["rr_net"],3.0,places=8)
        scoped_asset={**base_row,"symbol":req.frame.symbol,"asset_class":"METAL_SPOT",
                      "snapshot_id":req.frame.snapshot_id,"common_data_pass":True,
                      "data_checks":dict.fromkeys(CHECKS,True),"required_structure":[],
                      "required_execution":["D1"],"periods":{"D1":{"approved":True,"source_id":req.frame.source_id}}}
        self.assertIsNot(_combine_asset(scoped_asset,[alternative_plan])["eligible"],True)
        actual_summary=_combine_asset(scoped_asset,[actual_plan],allow_synthetic=True)
        hypothetical=_combine_asset(scoped_asset,[alternative_plan],allow_synthetic=True)
        self.assertEqual(actual_summary["qualified_plans"],[])
        self.assertFalse(actual_summary["eligible"])
        self.assertTrue(hypothetical["eligible"])
        self.assertEqual(rank_boards([actual_summary])["counts"]["global_opportunities"],0)
        self.assertEqual(rank_boards([hypothetical])["counts"]["global_opportunities"],1)

    def test_and3(self):
        self.assertIsNone(and3(True,None))
        self.assertFalse(and3(False,None))

if __name__=="__main__":
    unittest.main()
