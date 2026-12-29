"""Synthetic formal PA fixtures only; never market evidence."""
import unittest
from dataclasses import replace
import pandas as pd
from src.production.pa import (ZoneEvidence,ObstacleEvidence,QuoteEvidence,EntryEvidence,
                               PAContext,evaluate_pa,TRUE,FALSE,UNKNOWN)
from src.patterns import pinbar, engulfing

def fixture():
    rows=[(101.0,101.2,100.8,101.0)]*20 + [
        (101.2,101.3,101,101.2),(101,101.15,100.8,100.9),(100.8,101.0,100,100.6),
        (100.1,100.5,99,100.4)]
    f=pd.DataFrame(rows,columns=["open","high","low","close"],
                   index=pd.date_range("2020-01-01",periods=len(rows),freq="D"))
    f["is_closed"]=True
    i=len(f)-1
    z=ZoneEvidence("s",99.6,100,"support",f.index[10],f.index[10],True,3.0,True,4.5,"D1",1,("horizontal",),True)
    t=ObstacleEvidence("r",104.1,104.3,"resistance",f.index[10],f.index[10],True,True,4)
    quote=f.index[i]+pd.Timedelta(minutes=10)
    ctx=PAContext("EUR/USD","D1",tick=.01,tick_verified=True,
                  quote=QuoteEvidence(100.45,100.43,quote,"synthetic_source",True),quote_current=True,
                  cost_win=.02,cost_loss=.02,costs_verified=True,cost_source="test_cost",
                  path_references={"E1":EntryEvidence(100.45,quote,"synthetic_source",True,True)},
                  data_quality="A",data_checks=(True,)*5,
                  market_directions={"MN":"up","W1":"up","D1":"up"},
                  higher_retracement=.5,higher_structure_verified=True,
                  zone_set_verified=True,obstacles_verified=True,direction_allowed=True,
                  liquidity_valuation_clear=True,path_conflict_clear=True,
                  confirmation_boundary_clear=True,atr20_before=1,atr20_verified=True,
                  analysis_cutoff=quote)
    return f,i,z,[t],ctx

def run(changes=None, zone=None, obs=None, append_rows=(), direction="long", **kwargs):
    f,i,z,o,ctx=fixture()
    if changes:
        for k,v in changes.items():setattr(ctx,k,v)
    if append_rows:
        extra=pd.DataFrame(append_rows,columns=["open","high","low","close"],
                           index=pd.date_range(f.index[-1]+pd.Timedelta(days=1),periods=len(append_rows),freq="D"))
        extra["is_closed"]=True
        f=pd.concat([f,extra])
        if changes is None or "analysis_cutoff" not in changes:ctx.analysis_cutoff=f.index[-1]
    return evaluate_pa(f,direction,i,z if zone is None else zone,o if obs is None else obs,ctx,**kwargs)

def path(r,k):return next(p for p in r.paths if p.path_id==k)

class ProductionPATests(unittest.TestCase):
    def test_06_pinbar_boundary(self):
        self.assertFalse(pinbar(dict(open=12,high=13,low=10,close=12.5),"long"))

    def test_07_position_missing(self):
        f,i,z,o,c=fixture()
        r=evaluate_pa(f,"long",i,None,o,c)
        self.assertEqual(r.A_pass,FALSE);self.assertEqual(r.PA_Pass,FALSE)
        c.zone_set_verified=None
        r=evaluate_pa(f,"long",i,None,o,c)
        self.assertEqual(r.A_pass,UNKNOWN)

    def test_07_exact_standard_engulfing_middle_of_range_rejects_a(self):
        f,i,z,obs,c=fixture()
        # Range support 95.0–95.4 / resistance 105.0–105.4.
        # Prior arrival is strictly downward; two bars at range middle:
        # 100.8->100.6 (bear), then 100.5->100.9 (bull engulfing).
        cols=["open","high","low","close"]
        f.loc[f.index[i-4],cols]=[101.5,101.7,101.4,101.5]
        f.loc[f.index[i],cols]=[100.5,101.0,100.4,100.9]
        z=replace(z,zone_lower=95.0,zone_upper=95.4)
        obs=[replace(obs[0],lower=105.0,upper=105.4)]
        self.assertTrue(engulfing(f.iloc[i-1],f.iloc[i],"long"))
        r=evaluate_pa(f,"long",i,z,obs,c,pattern_name="ENGULFING")
        self.assertEqual(r.pattern,"ENGULFING")
        self.assertEqual(r.B_pass,TRUE)
        self.assertGreater(r.evidence["signal_zone_distance_atr"],.25)
        self.assertEqual(r.A_pass,FALSE)
        self.assertEqual(r.PA_Signal,FALSE)
        self.assertEqual(r.eligible,FALSE)
        self.assertEqual(r.paths,[])

    def test_08_future_zone_forbidden(self):
        f,i,z,o,c=fixture()
        r=evaluate_pa(f,"long",i,replace(z,confirmed_at=f.index[i]),o,c)
        self.assertEqual(r.A_pass,FALSE)
        self.assertNotEqual(r.eligible,TRUE)

    def test_all_gates_current_E1(self):
        r=run()
        self.assertEqual(r.PA_Signal,TRUE)
        self.assertEqual(r.PA_Stars,5)
        self.assertEqual(r.A_pass,TRUE);self.assertEqual(r.B_pass,TRUE)
        self.assertEqual(r.Common_Pass,TRUE)
        self.assertEqual(r.eligible,TRUE)
        self.assertEqual(r.best_current_path,"E1")
        self.assertGreaterEqual(r.PA_Score,70)
        self.assertEqual(path(r,"E2").status,"WAIT_ENTRY")
        self.assertEqual(path(r,"E8_E5").eligible,FALSE)
        self.assertLessEqual(r.PA_Score,100)
        self.assertNotEqual(r.PA_plus,TRUE)

    def test_09_theoretical_best_does_not_override_current(self):
        f,i,z,o,c=fixture()
        c.quote=replace(c.quote,buy=103.45)
        r=evaluate_pa(f,"long",i,z,o,c)
        self.assertGreater(r.RR_best,1.5)
        self.assertLess(path(r,"E1").rr_current,1.5)
        self.assertNotEqual(r.eligible,TRUE)

    def test_10_gross_pass_net_fail(self):
        f,i,z,o,c=fixture()
        c.cost_win=.8;c.cost_loss=.8
        o[0]=replace(o[0],lower=103.2,upper=103.4)
        r=evaluate_pa(f,"long",i,z,o,c)
        p=path(r,"E1")
        self.assertGreater(p.rr_current,1.5)
        self.assertLess(p.rr_net,1.5)
        self.assertEqual(p.status,"INVALID")
        self.assertNotEqual(r.eligible,TRUE)

    def test_stale_or_unverified_current_quote_never_eligible(self):
        for flag in (None,False):
            r=run({"quote_current":flag})
            self.assertNotEqual(r.eligible,TRUE)

    def test_11_estimated_cost_never_formal(self):
        r=run({"costs_verified":False})
        p=path(r,"E1")
        self.assertEqual(p.rr_status,"ESTIMATED")
        self.assertEqual(p.status,"UNKNOWN")
        self.assertNotEqual(r.eligible,TRUE)

    def test_12_target_before_retrace_missed(self):
        _,_,_,obs,_=fixture()
        obs=[replace(obs[0],lower=103.7,upper=104)]
        r=run({"path_references":{},"quote":None},obs=obs,append_rows=[(100.6,104.2,100.55,103.9)])
        self.assertEqual(path(r,"E5").status,"MISSED")

    def test_13_entry_stop_same_bar_unknown(self):
        _,_,_,obs,_=fixture()
        obs=[replace(obs[0],lower=103.7,upper=104)]
        r=run({"path_references":{},"quote":None},obs=obs,append_rows=[(100.4,101.1,98.8,99.7)])
        self.assertEqual(path(r,"E2").status,"PATH_UNKNOWN")
        self.assertEqual(path(r,"E8_E5").status,"PATH_UNKNOWN")
        self.assertNotEqual(r.eligible,TRUE)

    def test_16_adx_not_required_PA(self):
        # No ADX field exists in the PA context. Formal qualification independent.
        self.assertEqual(run().eligible,TRUE)

    def test_wrong_direction_or_location_far(self):
        f,i,z,o,c=fixture()
        r=evaluate_pa(f,"long",i,replace(z,kind="resistance"),o,c)
        self.assertEqual(r.A_pass,FALSE)
        r=evaluate_pa(f,"long",i,replace(z,zone_lower=94,zone_upper=95),o,c)
        self.assertEqual(r.A_pass,FALSE)

    def test_strict_arrival_rejects_nonstrict(self):
        f,i,z,o,c=fixture()
        f.loc[f.index[i-2],"close"]=101.2
        f.loc[f.index[i-2],"high"]=101.3
        r=evaluate_pa(f,"long",i,z,o,c)
        self.assertEqual(r.B_pass,FALSE)

    def test_common_incomplete_does_not_pass(self):
        r=run({"data_checks":(True,True,None,True,True)})
        self.assertEqual(r.PA_Pass,TRUE)
        self.assertEqual(r.eligible,UNKNOWN)
        self.assertEqual(run({"data_quality":"C"}).eligible,FALSE)
        self.assertNotEqual(run({"liquidity_valuation_clear":None}).eligible,TRUE)

    def test_no_fabricated_retrace_or_score_from_unknown(self):
        r=run({"higher_retracement":None,"higher_structure_verified":None,
               "market_directions":{"MN":"UNKNOWN","W1":"UNKNOWN","D1":"UNKNOWN"}})
        self.assertEqual(r.K["K4"],UNKNOWN)
        self.assertEqual(path(r,"E1").score_detail["environment"],0)

    def test_e3_midpoint_illegal_and_e4_unprotected(self):
        r=run()
        self.assertEqual(path(r,"E3_BODY").status,"INVALID")
        self.assertEqual(path(r,"E4").status,"INVALID")

    def test_path_nearest_barrier_does_not_skip(self):
        f,i,z,o,c=fixture()
        o.append(replace(o[0],obstacle_id="near",lower=101.2,upper=101.4))
        r=evaluate_pa(f,"long",i,z,o,c)
        self.assertEqual(r.evidence["path_obstacles"]["E1"]["obstacle_id"],"near")
        self.assertNotEqual(path(r,"E1").eligible,TRUE)

    def test_28_exact_near_net_rr_1_2_far_3_rejects_the_same_path(self):
        f,i,z,obs,c=fixture()
        # ATR=2 => stop100? No: min(99,99.6)-.20 = 98.8.
        # Verified E1 BUY=100.45; net risk=1.65+.02=1.67.
        # Near TP=102.474 => (2.024-.02)/1.67=1.2.
        # Far TP=105.48 => (5.03-.02)/1.67=3.0.
        # Buffered barrier near edges +.10; both within 4ATR of actual entry.
        c.atr20_before=2
        near=replace(obs[0],obstacle_id="near",lower=102.574,upper=102.774)
        far=replace(obs[0],obstacle_id="far",lower=105.58,upper=105.78)
        both=evaluate_pa(f,"long",i,z,[far,near],c)
        far_control=evaluate_pa(f,"long",i,z,[far],c)
        p=path(both,"E1");q=path(far_control,"E1")
        self.assertEqual(both.PA_Signal,TRUE)
        self.assertEqual(both.evidence["path_obstacles"]["E1"]["obstacle_id"],"near")
        self.assertEqual(far_control.evidence["path_obstacles"]["E1"]["obstacle_id"],"far")
        self.assertAlmostEqual(p.stop,98.8,places=8)
        self.assertAlmostEqual(p.target,102.474,places=8)
        self.assertAlmostEqual(p.rr_net,1.2,places=8)
        self.assertAlmostEqual(q.rr_net,3.0,places=8)
        self.assertEqual(p.reason,"NET_RR_BELOW_THRESHOLD")
        self.assertEqual(p.eligible,FALSE)
        self.assertNotEqual(both.eligible,TRUE)
        self.assertEqual(far_control.eligible,TRUE)
        # Order of obstacle input must not matter.
        reversed_order=evaluate_pa(f,"long",i,z,[near,far],c)
        self.assertEqual(reversed_order.to_dict(),both.to_dict())

    def test_unknown_closer_barrier_not_skipped(self):
        f,i,z,o,c=fixture()
        o.append(replace(o[0],obstacle_id="near",lower=101.2,upper=101.4,evidence_verified=None))
        r=evaluate_pa(f,"long",i,z,o,c)
        self.assertEqual(r.evidence["path_obstacles"]["E1"]["status"],UNKNOWN)
        self.assertNotEqual(r.eligible,TRUE)

    def test_signal_unclosed_frozen(self):
        f,i,z,o,c=fixture()
        f.loc[f.index[i],"is_closed"]=False
        r=evaluate_pa(f,"long",i,z,o,c)
        self.assertEqual(r.eligible,UNKNOWN)
        self.assertIn("OHLC_OR_CLOSED_EVIDENCE_MISSING",r.reasons)

    def test_short_direction_symmetry(self):
        f,i,z,o,c=fixture()
        pivot=200
        f2=f.copy()
        f2["open"]=pivot-f.open; f2["close"]=pivot-f.close
        f2["high"]=pivot-f.low; f2["low"]=pivot-f.high
        z=replace(z,kind="resistance",zone_lower=pivot-z.zone_upper,zone_upper=pivot-z.zone_lower)
        o=[replace(x,kind="support",lower=pivot-x.upper,upper=pivot-x.lower) for x in o]
        c.quote=replace(c.quote,buy=pivot-c.quote.sell,sell=pivot-c.quote.buy)
        c.path_references={"E1":replace(c.path_references["E1"],price=pivot-c.path_references["E1"].price)}
        c.market_directions={"MN":"down","W1":"down","D1":"down"}
        r=evaluate_pa(f2,"short",i,z,o,c)
        self.assertEqual(r.eligible,TRUE)
        self.assertEqual(r.PA_Stars,5)

    def test_to_dict_is_json_serializable(self):
        import json
        json.dumps(run().to_dict(),allow_nan=False)

    def test_live_boundary_before_entry(self):
        f,i,z,o,c=fixture()
        o=[replace(o[0],lower=103.65,upper=104)]
        c.quote=replace(c.quote,buy=103.9)
        r=evaluate_pa(f,"long",i,z,o,c)
        self.assertEqual(path(r,"E5").status,"MISSED")
        self.assertNotEqual(r.eligible,TRUE)

    def test_triggered_path_current_quote_stop_cannot_be_hidden_by_rr_reference(self):
        f,i,z,o,c=fixture()
        extra=pd.DataFrame([(100.45,100.7,100.3,100.6)],columns=["open","high","low","close"],
                           index=[f.index[-1]+pd.Timedelta(days=1)])
        extra["is_closed"]=True
        full=pd.concat([f,extra])
        c.analysis_cutoff=full.index[-1]+pd.Timedelta(minutes=10)
        c.quote=replace(c.quote,buy=98.8,sell=98.78,observed_at=c.analysis_cutoff)
        r=evaluate_pa(full,"long",i,z,o,c)
        self.assertEqual(path(r,"E1").trigger_idx,i+1)
        self.assertEqual(path(r,"E1").status,"INVALID")
        self.assertEqual(path(r,"E1").reason,"CURRENT_STOP_TOUCHED")
        self.assertEqual(path(r,"E1").eligible,FALSE)
        self.assertNotEqual(r.eligible,TRUE)

    def test_pa_plus_cannot_use_future_confirmation(self):
        f,i,z,o,c=fixture()
        r=evaluate_pa(f,"long",i,z,o,c)
        self.assertNotEqual(r.PA_plus_checks["e"],TRUE)
        # append two completed directional closes; do not leak when cutoff fixed.
        extra=pd.DataFrame([(100.4,100.9,100.3,100.7),(100.7,101,100.6,100.8)],
                           columns=["open","high","low","close"],
                           index=pd.date_range(f.index[-1]+pd.Timedelta(days=1),periods=2))
        extra["is_closed"]=True
        full=pd.concat([f,extra])
        r2=evaluate_pa(full,"long",i,z,o,c,cutoff_idx=i)
        self.assertEqual(r.to_dict(),r2.to_dict())
        c.analysis_cutoff=full.index[-1]+pd.Timedelta(minutes=10)
        c.quote=replace(c.quote,buy=100.5,sell=100.48,observed_at=c.analysis_cutoff)
        r3=evaluate_pa(full,"long",i,z,o,c)
        self.assertEqual(r3.PA_plus_checks["e"],TRUE)
        self.assertEqual(r3.PA_plus,TRUE)

if __name__=="__main__":unittest.main()
