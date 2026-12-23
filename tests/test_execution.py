"""Isolated synthetic OHLC tests; never write fixtures to actual history DB."""
import unittest
from dataclasses import replace
import pandas as pd
from src.execution import (
    CostModel, OrderPlan, MarketRules, simulate_order, load_cost_model, net_rr,
)

def bars(ohlc, dates=None, **extra):
    b = pd.DataFrame(ohlc, columns=["open", "high", "low", "close"],
                     index=pd.to_datetime(dates) if dates else pd.date_range("2020-01-01", periods=len(ohlc)))
    for k, v in extra.items():
        b[k] = v
    return b

def plan(**kw):
    return replace(OrderPlan("long", 0, "breakout", 100, 95, 115), **kw)

SIGNAL = [99, 101, 98, 100]

class TestExecution(unittest.TestCase):
    def test_never_enters_on_signal_bar(self):
        p = plan(expiry_bars=1)
        b = bars([[99, 119, 90, 100], [99, 99.9, 98, 99]])
        r = simulate_order(b, p, CostModel())
        self.assertEqual(r.status, "EXPIRED")
        self.assertIsNone(r.entry_index)

    def test_pending_breakout_expired(self):
        b = bars([SIGNAL] + [[98, 99, 97, 98]]*4)
        r = simulate_order(b, plan(), CostModel())
        self.assertEqual(r.status, "EXPIRED")
        self.assertIsNone(r.net_pnl)

    def test_limit_not_touched(self):
        b = bars([SIGNAL, [103, 110, 101, 105], [104, 111, 101, 110]])
        r = simulate_order(b, plan(entry_type="limit", expiry_bars=2), CostModel())
        self.assertEqual(r.status, "EXPIRED")

    def test_limit_one_tick_cross(self):
        b = bars([SIGNAL, [103,109,100,108], [104,110,99.99,109]])
        p = plan(entry_type="limit", limit_cross_ticks=1, tick_size=.01)
        r = simulate_order(b,p,CostModel())
        self.assertEqual(r.entry_index,2)
        self.assertAlmostEqual(r.entry_price,100)

    def test_target_before_next_open(self):
        b = bars([SIGNAL, [116, 117, 112, 115]])
        r = simulate_order(b, plan(entry_type="next_open"), CostModel())
        self.assertEqual(r.status, "MISSED")
        self.assertIsNone(r.net_pnl)

    def test_limit_target_and_entry_ambiguous(self):
        b = bars([SIGNAL, [104, 116, 99, 108]])
        p = plan(entry_type="limit")
        main = simulate_order(b,p,CostModel())
        best = simulate_order(b,p,CostModel(),path="optimistic")
        self.assertEqual(main.status, "MISSED")
        self.assertIn("PATH_UNKNOWN", main.flags)
        self.assertEqual(best.reason, "TARGET")
        self.assertIn("PATH_UNKNOWN", best.flags)

    def test_limit_entry_target_stop_worst_case(self):
        b = bars([SIGNAL,[104,116,94,108]])
        p = plan(entry_type="limit")
        main = simulate_order(b,p,CostModel())
        best = simulate_order(b,p,CostModel(),path="optimistic")
        self.assertEqual(main.reason,"STOP_PATH_UNKNOWN")
        self.assertEqual(best.reason,"TARGET_PATH_UNKNOWN")
        self.assertIn("PATH_UNKNOWN",main.flags)

    def test_breakout_close_beyond_stop_cannot_escape_in_optimistic_path(self):
        b = bars([SIGNAL,[99,110,94,94.5]])
        r = simulate_order(b,plan(),CostModel(),path="optimistic")
        self.assertEqual(r.status,"FILLED")
        self.assertEqual(r.exit_price,95)

    def test_limit_unfilled_then_target(self):
        b = bars([SIGNAL, [104,116,101,112]])
        r = simulate_order(b, plan(entry_type="limit"), CostModel())
        self.assertEqual(r.status, "MISSED")

    def test_confirmed_market_entry_next_bar_open(self):
        b = bars([SIGNAL, [101,116,100,115]])
        r = simulate_order(b,plan(entry_type="next_open"),CostModel(slippage=.1))
        self.assertEqual(r.status, "FILLED")
        self.assertEqual(r.entry_index,1)
        self.assertAlmostEqual(r.entry_price,101.1)
        self.assertAlmostEqual(r.exit_price,115)

    def test_breakout_gap_slippage(self):
        b = bars([SIGNAL, [102,113,101,110],[111,116,109,115]])
        r = simulate_order(b, plan(),CostModel(slippage=.1))
        self.assertEqual(r.status, "FILLED")
        self.assertAlmostEqual(r.entry_price,102.1)

    def test_stop_gap_losses_exceed_1R(self):
        b = bars([SIGNAL,[100,104,98,101],[90,92,88,89]])
        r = simulate_order(b,plan(),CostModel(value=.1,slippage=.2))
        self.assertEqual(r.reason,"STOP_GAP")
        self.assertAlmostEqual(r.exit_price,89.8)
        self.assertLess(r.result_r,-1.0)

    def test_both_stop_target_path_bounds(self):
        b = bars([SIGNAL,[100,116,94,106]])
        main = simulate_order(b,plan(),CostModel())
        best = simulate_order(b,plan(),CostModel(),path="optimistic")
        self.assertEqual((main.reason,best.reason),("STOP_PATH_UNKNOWN","TARGET_PATH_UNKNOWN"))
        self.assertIn("PATH_UNKNOWN",main.flags)
        self.assertLess(main.result_r,best.result_r)

    def test_intrabar_breakout_stop_ambiguity(self):
        b = bars([SIGNAL,[99,110,94,106],[110,116,109,115]])
        main = simulate_order(b,plan(),CostModel())
        best = simulate_order(b,plan(),CostModel(),path="optimistic")
        self.assertEqual(main.reason,"STOP_PATH_UNKNOWN")
        self.assertEqual(best.reason,"TARGET")
        self.assertIn("PATH_UNKNOWN",best.flags)

    def test_net_rr_rejects_gross_qualifying(self):
        c = CostModel(value=1)
        b = bars([SIGNAL,[100,110,98,106]])
        p = plan(target=108)
        self.assertGreater(8/5,1.5)
        self.assertLess(net_rr(100,95,108,c),1.5)
        self.assertEqual(simulate_order(b,p,c).status,"CANCELLED_RR")

    def test_actual_rr_rechecked_at_open(self):
        b = bars([SIGNAL,[107,112,106,110]])
        r = simulate_order(b,plan(entry_type="next_open"),CostModel())
        self.assertEqual(r.status,"CANCELLED_RR")
        self.assertEqual(r.reason,"ACTUAL_NET_RR_BELOW_THRESHOLD")
        self.assertIsNone(r.entry_index)

    def test_time_exit_at_following_open(self):
        b = bars([SIGNAL,[100,109,98,106],[106,111,104,110],[108,112,107,111]])
        r = simulate_order(b,plan(max_hold_bars=2),CostModel())
        self.assertEqual(r.reason,"TIME_EXIT")
        self.assertEqual(r.exit_index,3)
        self.assertEqual(r.exit_price,108)

    def test_provisional_end_data_unrealized(self):
        b = bars([SIGNAL,[100,109,98,106]])
        r = simulate_order(b,plan(),CostModel())
        self.assertEqual(r.status,"OPEN")
        self.assertIsNone(r.net_pnl)

    def test_short_symmetry(self):
        b = bars([[101,102,99,100],[100,102,95,98],[97,99,84,86]])
        p = plan(side="short",stop=105,target=85)
        r = simulate_order(b,p,CostModel(value=.2))
        self.assertEqual(r.reason,"TARGET")
        self.assertAlmostEqual(r.net_pnl,14.8)

    def test_cost_pressure_recalc_net_pnl(self):
        b = bars([SIGNAL,[100,116,99,112]])
        a = simulate_order(b, plan(),CostModel(value=.25,multiplier=1))
        b2 = simulate_order(b, plan(),CostModel(value=.25,multiplier=2))
        self.assertAlmostEqual(a.net_pnl-b2.net_pnl,.25)
        self.assertGreater(a.result_r,b2.result_r)

    def test_cost_models_all_ten(self):
        expected = {"EUR/USD":.0002, "GBP/USD":.0002, "USD/JPY":.02,
                    "AUD/USD":.0002, "EUR/GBP":.0004, "XAU/USD":.05,
                    "510300":.1, "159915":.1, "512480":.1, "513100":.1}
        for ticker, value in expected.items():
            with self.subTest(ticker=ticker):
                self.assertAlmostEqual(load_cost_model(ticker).round_trip(100),value)
        self.assertAlmostEqual(load_cost_model("EURUSD",3).round_trip(1.2),.0006)
        self.assertAlmostEqual(load_cost_model("510300.SS").round_trip(2),.002)

    def test_incomplete_bar_does_not_fill(self):
        b = bars([SIGNAL,[100,116,99,112]],is_closed=[True,False])
        r = simulate_order(b,plan(),CostModel())
        self.assertEqual(r.status,"PENDING")
        self.assertIsNone(r.entry_index)

    def test_numeric_closed_flags_survive_pandas_row_upcast(self):
        b = bars([[99.,101.,98.,100.],[100.,116.,99.,112.]],is_closed=[1,1])
        self.assertIsInstance(b.iloc[0]["is_closed"],float)
        r = simulate_order(b,plan(),CostModel())
        self.assertEqual(r.status,"FILLED")
        self.assertEqual(r.reason,"TARGET")

    def test_invalid_closed_flags_do_not_accept_signal(self):
        for flag in (0,0.0,2, float("nan"), pd.NA, "0", "False", "maybe"):
            with self.subTest(flag=flag):
                b = bars([SIGNAL,[100,116,99,112]],is_closed=[flag,1])
                r = simulate_order(b,plan(),CostModel())
                self.assertEqual(r.status,"BLOCKED")
                self.assertEqual(r.reason,"SIGNAL_BAR_NOT_VALID_COMPLETE")

    def test_explicit_string_closed_flags(self):
        b = bars([SIGNAL,[100,116,99,112]],is_closed=["True","1"])
        self.assertEqual(simulate_order(b,plan(),CostModel()).status,"FILLED")

    def test_etf_requires_explicit_market_rule_verification(self):
        b = bars([SIGNAL,[100,116,99,112]])
        self.assertEqual(simulate_order(b,plan(),load_cost_model("510300")).status,"BLOCKED")

    def test_etf_short_not_executable(self):
        b = bars([SIGNAL,[100,104,90,91]])
        p = plan(side="short",stop=105,target=85)
        self.assertEqual(simulate_order(b,p,load_cost_model("510300")).reason,"ETF_LONG_ONLY")

    def test_etf_tplus1_blocks_entry_day_stop_exit(self):
        b = bars([SIGNAL,[100,102,94,98],[93,94,90,92]],
                 dates=["2020-01-01","2020-01-02","2020-01-03"],
                 entry_allowed=[True]*3, exit_allowed=[True]*3)
        r = simulate_order(b,plan(),load_cost_model("510300"),
                           MarketRules(True,True,True,True,True))
        self.assertEqual(r.reason,"STOP_DEFERRED")
        self.assertEqual(r.exit_index,2)
        self.assertEqual(r.exit_price,93)
        self.assertIn("EXIT_DEFERRED", r.flags)

    def test_etf_tplus1_blocks_same_day_target(self):
        b = bars([SIGNAL,[100,116,99,112],[108,114,105,111]],
                 dates=["2020-01-01 10:00","2020-01-02 10:00","2020-01-02 14:00"],
                 entry_allowed=[True]*3, exit_allowed=[True]*3)
        r = simulate_order(b,plan(),load_cost_model("510300"),
                           MarketRules(True,True,True,True,True))
        self.assertEqual(r.status,"OPEN")
        self.assertIn("TARGET_EXIT_PROHIBITED",r.flags)

    def test_no_future_data_lookahead_after_exit(self):
        b = bars([SIGNAL,[100,116,99,112],[110,112,110,111]])
        a = simulate_order(b,plan(),CostModel())
        altered = b.copy()
        altered.iloc[2] = [1,1,1,1]
        self.assertEqual(a,simulate_order(altered,plan(),CostModel()))

if __name__ == "__main__":
    unittest.main()
