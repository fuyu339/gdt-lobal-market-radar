from datetime import date
import unittest
from src.execution import OrderPlan
from src.backtest.etf_raw_execution_v12 import simulate_etf_order, Dividend

class TestRawETFExecution(unittest.TestCase):
    def setUp(self):
        self.bars = [dict(trade_date=f"2020-01-0{i+1}",open=o,high=h,low=l,close=c,
                          entry_allowed=True,exit_allowed=True,limit_up=9,limit_down=1,is_closed=True)
                     for i,(o,h,l,c) in enumerate([(3,3.1,2.9,3),(3,3.1,2.95,3.05),(3.3,3.5,3.2,3.4)])]
        self.p = OrderPlan("long",0,"next_open",3,2.9,3.3,tick_size=.001)
        self.fx = {r["trade_date"]: 7 for r in self.bars}
    def run_case(self,**kw):
        return simulate_etf_order(self.bars,self.p,fx_asof=self.fx,equity_usd=100000,cash_usd=100000,
                                  verified_market_rules=True,corporate_actions=kw.pop("corporate_actions",()),**kw)
    def test_cost_risk_and_target(self):
        r=self.run_case()
        self.assertEqual((r.status,r.quantity%100,r.exit_index,r.exit_price),("FILLED",0,2,3.3))
        self.assertLessEqual(r.initial_risk,500)
        self.assertGreaterEqual(r.net_rr,1.5)
        self.assertGreater(r.round_trip_cost,0)
        self.assertAlmostEqual(r.net_pnl,r.gross_pnl-r.round_trip_cost)
        self.assertEqual(self.run_case(scenario="C0").round_trip_cost,0)
    def test_fixed_control_reanchors_at_actual_open_without_changing_native(self):
        self.bars[1].update(open=3.04,low=3.0,high=3.1,close=3.05)
        r=self.run_case(scenario="C0",fixed_risk_distance=.10,fixed_reward_multiple=2.)
        self.assertEqual(r.status,"FILLED")
        self.assertAlmostEqual(r.entry_price,3.04)
        self.assertAlmostEqual(r.exit_price,3.24)
        self.assertIn("PRECOMMITTED_FIXED_RISK_CONTROL",r.flags)
        native=self.run_case(scenario="C0")
        self.assertNotIn("PRECOMMITTED_FIXED_RISK_CONTROL",native.flags)
    def test_tplus1(self):
        self.bars[1]["low"]=2.8
        self.bars[1]["high"]=3.4
        r=self.run_case()
        self.assertEqual((r.exit_index,r.reason), (2,"DEFERRED_TPLUS1_STOP"))
        self.assertIn("TPLUS1_TARGET_NOT_EXECUTABLE",r.flags)
    def test_tplus0_same_day_paths(self):
        self.bars[1].update(low=2.8,high=3.4)
        adverse=self.run_case(t_plus_one=False)
        optimistic=self.run_case(t_plus_one=False,path="optimistic")
        self.assertEqual((adverse.exit_index,adverse.reason),(1,"STOP"))
        self.assertEqual((optimistic.exit_index,optimistic.reason),(1,"TARGET_LIMIT"))
        self.assertEqual(self.run_case(t_plus_one=False,path="censor").status,"UNKNOWN")
        self.assertEqual(self.run_case(t_plus_one=True).exit_index,2)
    def test_intrabar_entry_target_unknown(self):
        self.p=OrderPlan("long",0,"breakout",3.02,2.9,3.3,tick_size=.001)
        self.bars[1]["high"]=3.4
        for path in ("conservative","optimistic","censor"):
            r=self.run_case(path=path)
            self.assertEqual(r.reason,"INTRABAR_ENTRY_TARGET_EXECUTION_ORDER_UNKNOWN")
            self.assertIn("PATH_UNKNOWN",r.flags)
    def test_unknown_session_and_bool(self):
        self.bars[1]["entry_allowed"]="False"
        self.assertEqual(self.run_case().status,"UNKNOWN")
        del self.bars[1]["is_closed"]
        self.assertEqual(self.run_case().status,"BLOCKED")
    def test_limit_queue_unknown(self):
        self.bars[1]["limit_up"]=3
        self.assertEqual(self.run_case().status,"UNKNOWN")
    def test_intrabar_ambiguity_paths(self):
        self.p = OrderPlan("long",0,"breakout",3.02,2.9,3.4,tick_size=.001)
        self.bars[1]["low"]=2.8
        self.assertIn("TPLUS1_STOP_DEFERRED",self.run_case().flags)
        self.assertNotIn("TPLUS1_STOP_DEFERRED",self.run_case(path="optimistic").flags)
        self.assertEqual(self.run_case(path="censor").status,"UNKNOWN")
    def test_pending_ex_date(self):
        a=Dividend(date(2020,1,2),date(2020,1,1),date(2020,1,3),.05)
        self.assertEqual(self.run_case(corporate_actions=(a,)).reason,"PENDING_ORDER_CROSSES_EX_DATE")
    def test_held_ex_date(self):
        a=Dividend(date(2020,1,3),date(2020,1,2),date(2020,1,3),.05)
        self.assertEqual(self.run_case(corporate_actions=(a,)).reason,"HELD_PROTECTION_MAPPING_UNVERIFIED")
        a=Dividend(date(2020,1,3),date(2020,1,2),date(2020,1,3),.05,.985)
        r=self.run_case(corporate_actions=(a,))
        self.assertEqual(r.status,"FILLED")
        self.assertAlmostEqual(r.dividend_usd,.05*r.quantity/7)

if __name__ == "__main__":
    unittest.main()

