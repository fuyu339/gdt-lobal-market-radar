import unittest

import numpy as np
import pandas as pd

from src.indicators import compute_indicators
from src.structure import build_zone_history, confirmed_pivots


def seeded_fixture(n=300):
    rng = np.random.default_rng(20261222)
    center = 100 + 2 * np.sin(np.arange(n) / 4) + rng.normal(size=n) * .3
    return pd.DataFrame({"open": center - .1, "high": center + .75, "low": center - .75, "close": center},
                        index=pd.date_range("2019-01-01", periods=n, freq="D"))


class LookaheadTests(unittest.TestCase):
    def test_prefix_invariance_indicator(self):
        full = seeded_fixture()
        full_result = compute_indicators(full)
        for length in (1, 5, 14, 20, 28, 100, len(full) - 1):
            pd.testing.assert_frame_equal(full_result.iloc[:length], compute_indicators(full.iloc[:length]))

    def test_prefix_invariance_pivot_events(self):
        frame = seeded_fixture()
        all_events = confirmed_pivots(frame)
        for length in (3, 5, 14, 40, 80, 135, 199, len(frame) - 1):
            expected = [p for p in all_events if p.confirmed_idx < length]
            self.assertEqual(expected, confirmed_pivots(frame.iloc[:length]))
        self.assertTrue(all(p.confirmed_idx >= p.anchor_idx + 2 for p in all_events))

    def test_prefix_invariance_zone_history(self):
        frame = seeded_fixture()
        full = build_zone_history(frame)
        for length in (1, 20, 28, 50, 80, 145, 200, len(frame) - 1):
            self.assertEqual(full[:length], build_zone_history(frame.iloc[:length]))
        self.assertTrue(any(full), "Fixture should exercise actual zones")
        self.assertTrue(all(z.created_idx <= t and z.confirmed_idx <= t and
                            (z.invalidated_idx is None or z.invalidated_idx <= t)
                            for t, zones in enumerate(full) for z in zones))
        self.assertTrue(all(z.anchor_indices[0] >= max(0, t - 119)
                            for t, zones in enumerate(full) for z in zones))

    def test_future_perturbation_cannot_change_past(self):
        frame = seeded_fixture()
        altered = frame.copy()
        altered.iloc[180:, :] *= 10
        pd.testing.assert_frame_equal(compute_indicators(frame).iloc[:180],
                                      compute_indicators(altered).iloc[:180])
        self.assertEqual(build_zone_history(frame)[:180], build_zone_history(altered)[:180])


if __name__ == "__main__":
    unittest.main()
