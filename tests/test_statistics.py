import unittest
from src.statistics import trade_metrics, moving_block_ci

class StatisticsTests(unittest.TestCase):
    def test_break_even_gap_and_drawdown(self):
        results=[{"result_r":r,"entry_index":i*3,"exit_index":i*3+1,"holding_bars":2}
                 for i,r in enumerate([2,0,-1.5,-1,1])]
        m=trade_metrics(results,signals=10,eligible=8,orders=6,observation_bars=20)
        self.assertEqual(m["closed_trade_count"],5)
        self.assertEqual(m["breakeven_count"],1)
        self.assertAlmostEqual(m["cumulative_r"],.5)
        self.assertAlmostEqual(m["expectancy_r"],.1)
        self.assertAlmostEqual(m["profit_factor"],1.2)
        self.assertAlmostEqual(m["max_realized_drawdown_r"],2.5)
        self.assertEqual(m["max_consecutive_losses"],2)
        self.assertAlmostEqual(m["closed_trade_bar_exposure_ratio"],.5)
    def test_no_loss_pf_and_zero_trades(self):
        self.assertIsNone(trade_metrics([{"result_r":1}])["profit_factor"])
        m=trade_metrics([],signals=0,orders=0)
        self.assertIsNone(m["win_rate"])
        self.assertIsNone(m["expectancy_r"])
        self.assertEqual(m["closed_trade_count"],0)
    def test_bootstrap_determinism_and_small_sample(self):
        self.assertIsNone(moving_block_ci([1.]*19))
        a=moving_block_ci([.1]*30)
        self.assertEqual(a,moving_block_ci([.1]*30))
        self.assertAlmostEqual(a["lower"],.1)
    def test_missing_r_rejected(self):
        with self.assertRaises(ValueError):
            trade_metrics([{"result_r":None}])

if __name__=="__main__":
    unittest.main()
