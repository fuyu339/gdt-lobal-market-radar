import unittest
import tempfile,json
from pathlib import Path
from dataclasses import FrozenInstanceError,replace
import numpy as np
import pandas as pd
from src.production.structure.historical import DiagnosticEvidence,enumerate_diagnostic_structure,summarize_diagnostic_structure,LABEL,load_private_candidate


def fixture(n=220):
    rng=np.random.default_rng(20261222)
    center=100+3*np.sin(np.arange(n)/3)+.03*rng.normal(size=n)
    return pd.DataFrame({"open":center-.1,"high":center+.8,"low":center-.8,"close":center+.1,"is_closed":True},
                        index=pd.date_range("2020-01-01",periods=n,tz="UTC"))
def evidence(**kw):
    return DiagnosticEvidence(**dict({"instrument_id":"TEST","source_id":"SYNTHETIC","evidence_grade":"CANDIDATE_UNGRADED",
        "diagnostic_allowed":True,"calendar_verified":False,"entitlement_verified":False,"checks_passed":0,
        "provenance_id":"synthetic-fixture-not-market","acquired_at":"2026-12-22T01:00Z"},**kw))

class HistoricalDiagnosticTests(unittest.TestCase):
    def test_prefix_hash_and_membership_invariance(self):
        f=fixture()
        full=list(enumerate_diagnostic_structure(f,evidence()))
        for n in (22,40,80,110,150,200):
            part=list(enumerate_diagnostic_structure(f.iloc[:n],evidence(provenance_id="different-archive-provenance")))
            self.assertEqual(part[-1].prefix_hash,full[n-1].prefix_hash)
            self.assertEqual(part[-1].zone_membership_hash,full[n-1].zone_membership_hash)
            self.assertEqual(part[-1].zones,full[n-1].zones)
        self.assertTrue(any(p.zones for p in full))
        self.assertTrue(all(not p.formal_eligible and p.diagnostic_only for p in full))

    def test_future_suffix_perturbation_no_past_change(self):
        f=fixture();other=f.copy()
        other.iloc[150:,:4]*=10
        a=list(enumerate_diagnostic_structure(f,evidence()))
        b=list(enumerate_diagnostic_structure(other,evidence()))
        self.assertEqual([(p.prefix_hash,p.zone_membership_hash) for p in a[:150]],[(p.prefix_hash,p.zone_membership_hash) for p in b[:150]])

    def test_confirmed_reactions_and_frozen_zone_before_signal(self):
        points=list(enumerate_diagnostic_structure(fixture(),evidence()))
        created=0
        for i,p in enumerate(points):
            for anchor,confirm,kind,state in p.confirmed_pivot_events:
                if state=="CONFIRMED_NOW":
                    self.assertGreaterEqual(confirm,anchor+2);self.assertEqual(confirm,p.bar_idx)
            self.assertEqual(p.prior_zones,points[i-1].zones if i else ())
            for z in p.zones:
                self.assertLessEqual(z.confirmed_idx,p.bar_idx)
                self.assertTrue(all(r.available_idx<=p.bar_idx for r in z.reactions))
                self.assertTrue(all(r.state=="CONFIRMED" for r in z.reactions))
                self.assertLessEqual(z.zone_stars,2.)
                self.assertFalse(z.associated_mn_w1)
            created+=sum(e[-1]=="REACTION_QUALIFIED_ZONE_CREATED" for e in p.zone_events)
        self.assertGreater(created,0)
        z=next(z for p in points for z in p.zones)
        with self.assertRaises(FrozenInstanceError):z.zone_lower=0

    def test_explicit_continuity_break_resets(self):
        f=fixture();f["continuity_break_before"]=False;f.iloc[100,f.columns.get_loc("continuity_break_before")]=True
        points=list(enumerate_diagnostic_structure(f,evidence()))
        reset=points[100]
        self.assertEqual(reset.segment_start_idx,100);self.assertFalse(reset.zones);self.assertFalse(reset.prior_zones)
        self.assertIsNone(reset.atr20_prev)
        self.assertIsNone(points[119].atr20_prev);self.assertIsNotNone(points[120].atr20_prev)

    def test_candidate_guard_rejects_invalid(self):
        f=fixture(30)
        with self.assertRaises(ValueError):evidence(diagnostic_allowed=False)
        other=f.copy();other.iloc[10,other.columns.get_loc("is_closed")]=False
        with self.assertRaisesRegex(ValueError,"unclosed"):
            list(enumerate_diagnostic_structure(other,evidence()))
        bad=f.copy();bad.iloc[5,bad.columns.get_loc("high")]=1
        with self.assertRaisesRegex(ValueError,"envelope"):
            list(enumerate_diagnostic_structure(bad,evidence()))
        with self.assertRaisesRegex(ValueError,"acquisition"):
            list(enumerate_diagnostic_structure(f,evidence(acquired_at="2020-01-05T00:00Z")))

    def test_private_adapter_explicit_flags_and_gap_breaks(self):
        starts=["2025-01-02T17:00:00-05:00","2025-01-05T17:00:00-05:00","2025-01-07T17:00:00-05:00"]
        rows=[]
        for s in starts:
            r=dict(open=10.,high=11.,low=9.,close=10.,is_closed=1,
                bar_start=s,bar_end=(pd.Timestamp(s)+pd.Timedelta(days=1)).isoformat(),
                retrieved_at="2026-12-22T01:00Z",instrument_id="G04",source_id="histdata_ny17_bid_m1_diagnostic",
                source_sha256="a"*64,timeframe="D1",diagnostic_only=True,calendar_complete="UNVERIFIED",timezone="America/New_York")
            rows.append(r)
        manifest=dict(bars=rows,diagnostic_only=True,formal_eligible=False,private_usage_only=True,
                      instrument_id="G04",source_id=rows[0]["source_id"],source_sha256="a"*64,symbol="EURUSD",timeframe="D1")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"fixture.json";p.write_text(json.dumps(manifest))
            f,e,meta=load_private_candidate(p)
            self.assertEqual(f.continuity_break_before.tolist(),[False,False,True])
            self.assertFalse(e.calendar_verified)
            self.assertEqual(meta["conservative_gap_resets"],1)
            p.write_text(json.dumps(dict(manifest,formal_eligible=True)))
            with self.assertRaises(ValueError):load_private_candidate(p)
    def test_private_aggregate_not_formal_and_empty_distinct(self):
        summary=summarize_diagnostic_structure(fixture(),evidence())
        self.assertEqual(summary["label"],LABEL)
        self.assertFalse(summary["formal_eligible"])
        self.assertEqual(summary["observed_bars"],220)
        self.assertTrue(summary["prefix_hash_check"])
        self.assertNotIn("zones",summary);self.assertNotIn("close",summary)
        self.assertEqual(summarize_diagnostic_structure(fixture(0),evidence())["status"],"NOT_RUN")

if __name__=="__main__":unittest.main()
