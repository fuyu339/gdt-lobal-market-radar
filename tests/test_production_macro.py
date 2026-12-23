import unittest
import pandas as pd
from itertools import combinations
from src.production.macro import (CURRENCIES,currency_strength,historical_change,yield_curve_spread)
def frame(vals):
    return pd.DataFrame({"close":vals,"high":[v+0.5 for v in vals],"low":[v-.5 for v in vals],"is_closed":1},
      index=pd.date_range("2020-01-01",periods=len(vals)))
class MacroTests(unittest.TestCase):
    def test_all_28_currency_pairs(self):
        pairs={a+"/"+b:frame([1.,2.,3.,4.,5.,6.,7.,8.,9.,10.,11.,12.,13.,14.,15.,16.,17.,18.,19.,20.,21.]) for a,b in combinations(CURRENCIES,2)}
        r=currency_strength(pairs)
        for item in r.values():
            self.assertEqual(item["status"],"COMPUTED")
            self.assertEqual(item["comparable_pair_count"],28)
            self.assertEqual(sum(item["scores"].values()),0)
            self.assertTrue(all(x==7 for x in item["participation"].values()))
    def test_partial_not_ranked(self):
        r=currency_strength({"EUR/USD":frame([1,2,3]),"USD/JPY":frame([1,2])})
        self.assertEqual(r["1"]["status"],"PARTIAL");self.assertIsNone(r["1"]["ranking"])
        self.assertEqual(r["1"]["comparable_pair_count"],1)
        self.assertEqual(r["20"]["status"],"UNKNOWN")
    def test_duplicate_reverse_pair_conflict(self):
        r=currency_strength({"EUR/USD":frame([1,2]),"USD/EUR":frame([2,1])})["1"]
        self.assertEqual(r["status"],"UNKNOWN");self.assertEqual(r["comparable_pair_count"],0)
    def test_history_periods(self):
        x=historical_change(frame(list(range(1,122))))
        self.assertEqual(x["120"]["value"],12000.)
        self.assertEqual(x["20"]["base_close"],101.)
        self.assertEqual(x["20"]["high"],121.5)
        self.assertEqual(x["20"]["low"],101.5)
    def test_zero_negative_and_yield_bp(self):
        x=historical_change(frame(list(range(-20,1))))["20"]
        self.assertEqual(x["unit"],"absolute");self.assertEqual(x["value"],20.)
        y=historical_change(frame([1.] *20+[1.25]),yield_percent=True)["20"]
        self.assertEqual(y["value"],25.)
    def test_same_date_yields(self):
        a=frame([1.]*21);b=frame([2.]*20+[2.25])
        r=yield_curve_spread(a,b)
        self.assertEqual(r["value_bp"],125.)
        self.assertEqual(r["changes_bp"]["20"],25.)
        self.assertEqual(yield_curve_spread(a,b.iloc[:-1])["status"],"UNKNOWN")
