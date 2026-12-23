import unittest

import numpy as np
import pandas as pd

from src.indicators import compute_indicators, true_range, wilder_smooth


def trend(n=40):
    close = np.arange(n, dtype=float) + 100
    return pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close})


class IndicatorTests(unittest.TestCase):
    def test_true_range_gap_and_first_bar(self):
        frame = pd.DataFrame({"open": [10, 15, 7], "high": [11, 16, 8], "low": [9, 14, 6], "close": [10, 15, 7]})
        np.testing.assert_allclose(true_range(frame), [2, 6, 9])

    def test_atr_sma_and_lagged_signal_threshold(self):
        frame = trend(25)
        frame.loc[20, "high"] += 20
        values = compute_indicators(frame)
        self.assertTrue(np.isnan(values.atr20.iloc[18]))
        self.assertEqual(values.atr20.iloc[19], 2.0)
        self.assertEqual(values.atr20_prev.iloc[20], 2.0)
        self.assertAlmostEqual(values.atr20.iloc[20], 3.0)
        self.assertTrue(np.isnan(values.atr14.iloc[12]))
        self.assertEqual(values.atr14.iloc[13], 2.0)
        self.assertEqual(values.atr14_prev.iloc[14], 2.0)

    def test_wilder_smoothing_seed_and_recursion(self):
        s = pd.Series([1., 2., 3., 6., 0.])
        actual = wilder_smooth(s, 3)
        self.assertTrue(actual.iloc[:2].isna().all())
        self.assertEqual(actual.iloc[2], 2.)
        self.assertAlmostEqual(actual.iloc[3], (2 * 2 + 6) / 3)
        self.assertAlmostEqual(actual.iloc[4], (2 * ((2 * 2 + 6) / 3)) / 3)

    def test_wilder_missing_resets_seed(self):
        actual = wilder_smooth(pd.Series([1., 2., np.nan, 3., 4.]), 2)
        self.assertAlmostEqual(actual.iloc[1], 1.5)
        self.assertTrue(actual.iloc[2:4].isna().all())
        self.assertEqual(actual.iloc[4], 3.5)

    def test_adx_monotone_trend_and_warmup(self):
        actual = compute_indicators(trend())
        self.assertTrue(actual.plus_di.iloc[:14].isna().all())
        self.assertEqual(actual.plus_di.iloc[14], 50)
        self.assertEqual(actual.minus_di.iloc[14], 0)
        self.assertEqual(actual.dx.iloc[14], 100)
        self.assertTrue(actual.adx.iloc[:27].isna().all())
        self.assertEqual(actual.adx.iloc[27], 100)

    def test_adx_downtrend(self):
        frame = trend()
        frame[["open", "high", "low", "close"]] = frame[["open", "high", "low", "close"]].iloc[::-1].to_numpy()
        actual = compute_indicators(frame)
        self.assertEqual(actual.plus_di.iloc[-1], 0)
        self.assertEqual(actual.minus_di.iloc[-1], 50)
        self.assertEqual(actual.adx.iloc[-1], 100)

    def test_adx_zero_denominator_is_not_calculable(self):
        frame = pd.DataFrame({k: [10.] * 40 for k in ("open", "high", "low", "close")})
        actual = compute_indicators(frame)
        self.assertTrue(actual.adx.isna().all())
        self.assertTrue(actual.plus_di.isna().all())

    def test_unclosed_or_duplicate_rejected(self):
        frame = trend(5)
        frame["is_closed"] = [True] * 4 + [False]
        with self.assertRaises(ValueError):
            compute_indicators(frame)
        frame = trend(5)
        frame.index = [0, 1, 2, 2, 3]
        with self.assertRaises(ValueError):
            compute_indicators(frame)

    def test_missing_gap_not_silently_bridged(self):
        frame = trend(25)
        frame.loc[19, "close"] = np.nan
        self.assertTrue(np.isnan(true_range(frame).iloc[20]))
        self.assertTrue(np.isnan(compute_indicators(frame).atr20.iloc[20]))


if __name__ == "__main__":
    unittest.main()
