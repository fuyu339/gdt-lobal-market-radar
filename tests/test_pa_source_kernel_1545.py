"""Independent invented OHLC/source-receipt fixtures; no real prices or authority."""
import copy
from types import SimpleNamespace
import unittest
import pandas as pd
from src.production.integration.pa_source_kernel import (
    _independent_pattern,_role_pool,_local_geometry,compare_pa_archives,
)


def synthetic_frame():
    closes=[100.]*23+[99.5,99.,98.5]
    rows=[(v,v+1.,v-1.,v) for v in closes]
    rows.append((98.8,101.,96.5,100.))
    return pd.DataFrame(rows,columns=["open","high","low","close"],
        index=pd.date_range("2021-03-01",periods=len(rows),tz="UTC"))

def toy_archive():
    proof={"index":26,"as_of":"2021-03-27T00:00:00Z","prefix_digest":"toy-prefix",
           "snapshot_digest":"toy-snapshot","candidate_universe_sha256":"toy-candidate-scope"}
    slot={"slot_id":"toy-pa-slot","method":"PA","rule":"PINBAR","signal_index":26,
          "freeze_index":25,"freeze_prefix_sha256":"toy-freeze","technical":{"state":"UNKNOWN"},
          "formal_event_eligibility":"UNKNOWN"}
    event={"event_id":"toy-pa-birth","frozen_sha256":"toy-frozen",
           "observed_trail":[{"state":"UNKNOWN","frozen_sha256":"toy-frozen"}],"formal_eligible":False}
    fresh={"roots":[26],"proofs":{26:proof},"slots":[slot],"events":[event]}
    report={"proofs":[proof],"slots":[slot]}
    birth={"events":[event]}
    return copy.deepcopy(fresh),copy.deepcopy(report),copy.deepcopy(birth)

class GenericPASourceKernel(unittest.TestCase):
    def test_strict_pinbar_and_two_opposing_body_edges(self):
        edge={"open":3.,"high":4.,"low":1.,"close":3.5,"is_closed":True}
        self.assertFalse(_independent_pattern(edge,edge,"PINBAR","long"))
        plus=dict(edge,open=3.0001,close=3.7)
        self.assertTrue(_independent_pattern(edge,plus,"PINBAR","long"))
        self.assertFalse(_independent_pattern(edge,dict(plus,is_closed=False),"PINBAR","long"))
        p={"open":3.,"close":2.,"high":3.1,"low":1.9,"is_closed":True}
        q={"open":2.,"close":3.,"high":3.1,"low":1.9,"is_closed":True}
        self.assertFalse(_independent_pattern(p,q,"ENGULFING","long"))
        self.assertTrue(_independent_pattern(p,dict(q,close=3.05),"ENGULFING","long"))

    def test_local_geometry_mirror_and_causal_prefix_never_formal_signal(self):
        f=synthetic_frame();i=len(f)-1
        z=SimpleNamespace(zone_id="toy-support",zone_lower=98.,zone_upper=99.)
        a=_local_geometry(f,i,i,z,"long","PINBAR",f.index[i-1])
        self.assertIsNotNone(a)
        self.assertTrue(a["local_A_geometry"]);self.assertTrue(a["B_strict"])
        self.assertTrue(a["K1"]);self.assertTrue(a["K2"])
        self.assertTrue(a["observed_2plus2_components"])
        self.assertIsNone(a["K4"]);self.assertIsNone(a["K5"])
        self.assertIsNone(a["formal_A"]);self.assertIsNone(a["PA_Signal"])
        self.assertIsNone(a["PA_Pass"]);self.assertFalse(a["formal_eligible"])
        m=f.copy();m.loc[:,["open","close"]]=200.-f[["open","close"]]
        m["high"]=200.-f.low;m["low"]=200.-f.high
        mz=SimpleNamespace(zone_id="toy-resistance",zone_lower=101.,zone_upper=102.)
        b=_local_geometry(m,i,i,mz,"short","PINBAR",m.index[i-1])
        for k in ("local_A_geometry","B_strict","K1","K2","K3","observed_2plus2_components"):
            self.assertEqual(a[k],b[k])
        suffix=pd.DataFrame([[101.,150.,98.,140.]],columns=f.columns,
            index=[f.index[-1]+pd.Timedelta(days=1)])
        self.assertEqual(a,_local_geometry(pd.concat([f,suffix]),i,i,z,"long","PINBAR",f.index[i-1]))
        distant=SimpleNamespace(zone_id="toy-far",zone_lower=50.,zone_upper=51.)
        self.assertIsNone(_local_geometry(f,i,i,distant,"long","PINBAR",f.index[i-1]))

    def test_candidate_pool_requires_active_parent_and_unique_identity(self):
        mk=lambda z,active,parent:SimpleNamespace(zone_id=z,active=active,associated_mn_w1=parent)
        pool=[mk("b",True,True),mk("a",True,True),mk("inactive",False,True),mk("orphan",True,False)]
        views={1:{"strategy_candidate_view":{"reaction_proven_zones":{"D1":pool}}}}
        self.assertEqual([q.zone_id for q in _role_pool(views,1)],["a","b"])
        pool.append(mk("b",True,True))
        with self.assertRaisesRegex(ValueError,"DUPLICATE"):
            _role_pool(views,1)

    def test_exact_fresh_comparison_and_stale_prefix_block(self):
        fresh,report,birth=toy_archive()
        ok=compare_pa_archives(fresh,report,birth)
        self.assertEqual(ok["status"],"SOURCE_BOUND_PA_ARCHIVES_EXACT")
        self.assertEqual((ok["source_slot_count"],ok["source_event_count"]),(1,1))
        self.assertFalse(ok["formal_eligible"])
        report["proofs"][0]["prefix_digest"]="stale-toy-prefix"
        self.assertEqual(compare_pa_archives(fresh,report,birth)["reason"],"ARCHIVED_PA_SOURCE_PREFIX_MISMATCH")

    def test_changed_technical_slot_event_or_duplicate_blocks(self):
        fresh,report,birth=toy_archive()
        report["slots"][0]["technical"]["state"]="NO_SIGNAL"
        self.assertEqual(compare_pa_archives(fresh,report,birth)["reason"],"ARCHIVED_PA_SLOT_OR_TECHNICAL_OUTCOME_MISMATCH")
        fresh,report,birth=toy_archive();report["slots"].append(copy.deepcopy(report["slots"][0]))
        self.assertEqual(compare_pa_archives(fresh,report,birth)["status"],"BLOCKED")
        fresh,report,birth=toy_archive();birth["events"][0]["observed_trail"][0]["state"]="EXPIRED"
        self.assertEqual(compare_pa_archives(fresh,report,birth)["reason"],"ARCHIVED_PA_BIRTH_OR_FROZEN_UNKNOWN_TRAIL_MISMATCH")
        fresh,report,birth=toy_archive();birth["events"].append(copy.deepcopy(birth["events"][0]))
        self.assertEqual(compare_pa_archives(fresh,report,birth)["status"],"BLOCKED")
