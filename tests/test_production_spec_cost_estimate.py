import json
from pathlib import Path
import unittest
from src.production.research.spec_cost_estimate import estimate_round_trip

class SpecCostEstimateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets={x["instrument_id"]:x for x in json.loads(Path("config/production_instruments.json").read_text())["instruments"]}
    def estimate(self,a,p=100,**kwargs):
        return estimate_round_trip(a,p,price_basis="SINGLE_PRICE_RESEARCH_PROXY",**kwargs)
    def test_all_69_configured_rows_literal_classification(self):
        counts={}
        for a in self.assets.values():
            kwargs={"pip_size":.01 if a["symbol"].endswith("/JPY") else .0001} if a["asset_class"]=="FX" else {}
            r=self.estimate(a,**kwargs)
            self.assertFalse(r["formal_eligible"]);self.assertIsNone(r["actual_rr_net"]);self.assertFalse(r["actual_cost_verified"])
            if a["allowed_direction"]=="STRUCTURE_ONLY":
                self.assertEqual(r["status"],"NOT_RUN");continue
            self.assertEqual(r["status"],"RESEARCH_ESTIMATE",r)
            k=r["asset_cost_class"];counts[k]=counts.get(k,0)+1
            expected={"FX_DIRECT":2*kwargs.get("pip_size",0),"FX_CROSS":4*kwargs.get("pip_size",0),
                      "PRECIOUS_METAL":.05,"COMMODITY":.1,"CRYPTO":.2,"ETF":.1,"RESERVE":.1}[k]
            self.assertAlmostEqual(r["round_trip_price_per_unit"],expected)
            self.assertIsNone(r["actual_cost_basis"])
        self.assertEqual(counts,{"FX_DIRECT":7,"FX_CROSS":21,"PRECIOUS_METAL":2,"COMMODITY":2,"CRYPTO":2,"ETF":24,"RESERVE":3})
    def test_missing_pip_invalid_price_embedded_cost_rejected(self):
        a=self.assets["G04"]
        self.assertEqual(self.estimate(a)["status"],"NOT_RUN")
        self.assertEqual(self.estimate(a,p=float("nan"),pip_size=.0001)["status"],"NOT_RUN")
        self.assertEqual(estimate_round_trip(a,1.1,pip_size=.0001,price_basis="EXECUTABLE_BID_ASK_EMBEDDED_SPREAD")["status"],"NOT_RUN")
        self.assertEqual(self.estimate(a,pip_size=.0001)["round_trip_price_per_unit"],.0002)
