import unittest
from dataclasses import replace
import pandas as pd
from src.production.integration.synthetic_tariff_audit import audit_toy_tariff
from src.production.integration.synthetic_pipeline import synthetic_cost_basis,LANE
from src.production.costs import CostComponent

class SyntheticTariffAuditTest(unittest.TestCase):
    def setUp(self):
        self.q=pd.DataFrame({"bid":[100.,101.,102.],"ask":[100.02,101.02,102.02],"lane":LANE},index=pd.date_range("2025-01-01",periods=3,freq="h",tz="UTC"))
        self.iid="SYNTHETIC_UNIT"
    def audit(self,basis,q=None,direction="long",reference_at=None,current_at=None):
        return audit_toy_tariff(basis,self.q if q is None else q,self.iid,direction,
              self.q.index[0] if reference_at is None else reference_at,
              self.q.index[-1] if current_at is None else current_at)
    def test_both_sides_exact_tariff_no_extra_spread(self):
        for d in ("long","short"):
            b=synthetic_cost_basis(self.iid,d,self.q);r=self.audit(b,direction=d)
            self.assertTrue(r["verified"],r);self.assertFalse(r["production_entitlement"])
            self.assertEqual(r["win"],.01);self.assertEqual(r["loss"],.01)
            self.assertEqual(r["entry_side"],"ask" if d=="long" else "bid")
    def test_incorrect_tariff_omission_and_duplicate_spread_rejected(self):
        b=synthetic_cost_basis(self.iid,"long",self.q)
        c=dict(b.components);c.pop("financing")
        self.assertIn("TARIFF_COMPONENTS_INCOMPLETE",self.audit(replace(b,components=c))["reasons"])
        c=dict(b.components);c["commission"]=CostComponent(.001,.001,"APPLICABLE","different toy charge")
        self.assertIn("TARIFF_COMPONENT_MISMATCH:commission",self.audit(replace(b,components=c))["reasons"])
        c=dict(b.components);c["spread"]=CostComponent(.02,.02,"APPLICABLE","double charge")
        self.assertIn("TARIFF_COMPONENT_MISMATCH:spread",self.audit(replace(b,components=c))["reasons"])
        self.assertFalse(self.audit(replace(b,evidence_kind="ACTUAL"))["verified"])
    def test_endpoint_chronology_spread_and_causal_suffix(self):
        b=synthetic_cost_basis(self.iid,"long",self.q)
        self.assertFalse(self.audit(b,q=self.q.iloc[1:])["verified"])
        q=self.q.copy();q.iloc[0,q.columns.get_loc("ask")]=100.03
        self.assertIn("TARIFF_SPREAD_ENDPOINT_MISMATCH",self.audit(b,q=q)["reasons"])
        cur=self.q.index[1];first=self.audit(b,current_at=cur)
        self.assertTrue(first["verified"],first)
        self.assertEqual(first,self.audit(b,q=self.q.iloc[:2],current_at=cur))
        self.assertFalse(self.audit(b,reference_at=self.q.index[-1],current_at=cur)["verified"])
