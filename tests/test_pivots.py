import unittest
from dataclasses import FrozenInstanceError, replace

import numpy as np
import pandas as pd

from src.structure import Zone, build_zone_history, confirmed_pivots, select_zone


def bars(lows):
    lows = np.array(lows, dtype=float)
    return pd.DataFrame({"open": lows + .5, "high": lows + 1., "low": lows, "close": lows + .5},
                        index=pd.date_range("2020-01-01", periods=len(lows), freq="D"))


def atrs(frame, atr=2.):
    return pd.DataFrame({"atr20": atr, "atr20_prev": atr}, index=frame.index)


def pair(history, i, anchors=(2, 8)):
    return next((z for z in history[i] if z.kind == "support" and z.anchor_indices == anchors), None)


class PivotTests(unittest.TestCase):
    def test_strict_confirmation_right_two(self):
        frame = bars([12, 11, 9, 10, 11])
        self.assertEqual(len(confirmed_pivots(frame.iloc[:4])), 0)
        p = confirmed_pivots(frame)[0]
        self.assertEqual((p.kind, p.anchor_idx, p.confirmed_idx), ("support", 2, 4))
        self.assertEqual(p.confirmed_at, frame.index[4])
        self.assertEqual(p.anchor_date, frame.index[2])

    def test_plateau_anchor_last_bar(self):
        frame = bars([12, 11, 9, 9, 9, 10, 11])
        self.assertFalse(confirmed_pivots(frame.iloc[:6]))
        p = confirmed_pivots(frame)[0]
        self.assertEqual((p.anchor_idx, p.confirmed_idx), (4, 6))

    def test_nonconsecutive_equality_fails_strict_rule(self):
        frame = bars([12, 11, 9, 10, 9, 10, 11])
        self.assertFalse(any(p.kind == "support" for p in confirmed_pivots(frame)))

    def test_nan_neighbor_does_not_confirm_pivot(self):
        frame = bars([12, 11, 9, np.nan, 11])
        self.assertFalse(confirmed_pivots(frame))

    def test_zone_is_available_only_after_second_pivot_confirmation(self):
        frame = bars([12, 11, 9, 10, 11, 12, 11, 10, 9.25, 10, 11, 12])
        history = build_zone_history(frame, atrs(frame))
        self.assertIsNone(pair(history, 9))
        z = pair(history, 10)
        self.assertIsNotNone(z)
        self.assertEqual(z.created_idx, 10)
        self.assertEqual(z.confirmed_idx, 10)
        self.assertAlmostEqual(z.zone_lower, 8.8)
        self.assertAlmostEqual(z.zone_upper, 9.45)
        self.assertEqual(z.test_count, 2)
        self.assertEqual(z.zone_version, 1)
        self.assertTrue(z.active)

    def test_zone_freeze_and_invalidation_prior_atr(self):
        frame = bars([12, 11, 9, 10, 11, 12, 11, 10, 9.25, 10, 11, 12, 6.5, 12])
        ai = atrs(frame)
        ai.loc[frame.index[11]:, "atr20"] = 10.
        history = build_zone_history(frame, ai)
        frozen = pair(history, 10)
        self.assertIsNotNone(frozen)
        with self.assertRaises(FrozenInstanceError):
            frozen.zone_lower = 0
        invalidated = pair(history, 12)
        self.assertTrue(frozen.active)
        self.assertFalse(invalidated.active)
        self.assertEqual(invalidated.invalidated_idx, 12)
        self.assertEqual(frozen.zone_id, invalidated.zone_id)
        self.assertEqual(frozen.zone_version, invalidated.zone_version)
        self.assertEqual((frozen.zone_lower, frozen.zone_upper), (invalidated.zone_lower, invalidated.zone_upper))
        self.assertFalse(pair(history, 13).active)

    def test_zone_window_expires_older_anchor(self):
        frame = bars([12, 11, 9, 10, 11, 12, 11, 10, 9.25, 10, 11, 12])
        history = build_zone_history(frame, atrs(frame), window=9)
        self.assertIsNotNone(pair(history, 10))
        self.assertIsNone(pair(history, 11))

    def test_pair_minimum_gap_and_atr_width_threshold(self):
        close_pivots = bars([12, 11, 9, 10, 11, 10, 9.25, 10, 11])
        history = build_zone_history(close_pivots, atrs(close_pivots))
        self.assertIsNone(pair(history, 8, (2, 6)))
        wide = bars([12, 11, 9, 10, 11, 12, 11, 10, 7.75, 10, 11, 12])
        history = build_zone_history(wide, atrs(wide))
        self.assertIsNone(pair(history, 10))

    def test_zone_selection_deterministic(self):
        common = Zone(1, "support", 9., 10., (1, 7), (1, 7), 9, 9, 9, 9)
        tested = replace(common, zone_id=2, test_count=3)
        recent = replace(tested, zone_id=3, confirmed_idx=10)
        narrow = replace(recent, zone_id=4, zone_lower=9.5)
        tie = replace(narrow, zone_id=5)
        invalid = replace(narrow, zone_id=6, test_count=10, invalidated_idx=11)
        zones = (tie, common, recent, narrow, tested, invalid)
        self.assertEqual(select_zone(zones, 11, "support").zone_id, 4)
        self.assertEqual(select_zone(zones, 11, "support", active_only=False).zone_id, 6)
        self.assertIsNone(select_zone(zones, 9.75, "support"))
        self.assertEqual(select_zone(zones, 9.75, "support", include_containing=True).zone_id, 4)

    def test_zone_touch_inclusive(self):
        z = Zone(1, "support", 9., 10., (1, 7), (1, 7), 9, 9, 9, 9)
        self.assertTrue(z.touches(10, 11))
        self.assertTrue(z.touches(8, 9))
        self.assertFalse(z.touches(10.01, 11))
        self.assertFalse(z.touches(np.nan, 11))


if __name__ == "__main__":
    unittest.main()
