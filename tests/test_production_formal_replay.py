"""Synthetic isolated narrow-case approved replay proof, never live evidence."""
import tempfile,unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from src.production.data.quality import CHECKS
from src.production.structure.registry import ZoneRegistry
from src.production.structure.formal_replay import (
    ChronologyReview,MethodReview,ZoneReview,inspect_formal_prefix,
    build_verified_snapshot,build_historical_pa_evidence,build_g_zone_archive,build_g_obstacle_archive,
)

CUT=pd.Timestamp("2025-12-31T00:00Z")
VERIFIED=pd.Timestamp("2026-12-22T01:00Z")
SOURCE="SYNTHETIC_ISOLATED_APPROVAL_FIXTURE"

def fixture():
    def frame(tf,index,p):
        a=np.asarray(p)
        starts=[index[i-1] if i else index[0]-pd.Timedelta(days=1) for i in range(len(index))]
        return pd.DataFrame(dict(open=a,high=a+.2,low=a-.2,close=a,is_closed=True,
            bar_start=starts,bar_end=index,published_at=index,revision_published_at=index,
            instrument_id="TEST",timeframe=tf,source_id=SOURCE),index=index)
    mn=pd.date_range(end=CUT,periods=30,freq="ME")
    w=pd.date_range(end=CUT,periods=60,freq="W-FRI")
    d=pd.date_range(end=CUT,periods=100,freq="D")
    frames={"MN":frame("MN",mn,np.interp(np.arange(30),[0,24,29],[130,100,115])),
            "W1":frame("W1",w,np.linspace(110,120,60)),
            "D1":frame("D1",d,np.interp(np.arange(100),[0,70,80,90,99],[110,100,102,100,101.2]))}
    asset={"instrument_id":"TEST","synthetic_contract_transport_only":True,"asset_class":"FX","common_data_pass":True,"quality_grade":"A","checks_passed":5,
           "data_checks":dict.fromkeys(CHECKS,True),"periods":{tf:{"approved":True,"source_id":SOURCE} for tf in frames},
           "required_structure":["MN","W1","D1"],"required_execution":["D1"]}
    return frames,asset

def reviews(challenge):
    prefix=challenge["prefix_digests"]
    chronology=tuple(ChronologyReview(tf,d,"SYNTHETIC-INDEPENDENT-CHRONOLOGY",True,True,True,True,True) for tf,d in prefix.items())
    methods=tuple(MethodReview(tf,m,prefix[tf],d,"EXACT_HORIZONTAL_SET" if m=="horizontal" else "NO_VALID_OBSTACLES",
                              "SYNTHETIC-INDEPENDENT-METHOD-AUDIT",True) for (tf,m),d in challenge["method_set_digests"].items())
    zones=tuple(ZoneReview(z.zone_id,challenge["zone_digests"][z.zone_id],z.zone_stars,z.test_count,z.parent_zone_id,
                           True,True,"SYNTHETIC-INDEPENDENT-ZONE-REVIEW") for z in challenge["zones"])
    return dict(chronology_reviews=chronology,method_reviews=methods,zone_reviews=zones)

class FormalReplayTests(unittest.TestCase):
    def setUp(self):
        self.frames,self.asset=fixture();self.tmp=tempfile.TemporaryDirectory()
        self.registry=ZoneRegistry(Path(self.tmp.name)/"fixture.sqlite")
    def tearDown(self):
        self.registry.__exit__(None,None,None);self.tmp.cleanup()
    def audit(self,cut=CUT,**overrides):
        challenge=inspect_formal_prefix(self.frames,self.asset,cut)
        opts=reviews(challenge)|overrides
        return build_verified_snapshot(self.frames,self.asset,"TEST-SNAPSHOT",cut,"D1",
            registry=self.registry,verified_at=VERIFIED,**opts)
    def test_audit_required_no_inferred_negative_or_gate(self):
        unsigned=inspect_formal_prefix(self.frames,self.asset,CUT)
        self.assertEqual(unsigned["status"],"AUDIT_REQUIRED")
        blocked=build_verified_snapshot(self.frames,self.asset,"TEST",CUT,"D1")
        self.assertFalse(blocked.structure_verified);self.assertFalse(blocked.screen_eligible)
        opts=reviews(unsigned)
        opts["method_reviews"]=tuple(x for x in opts["method_reviews"] if x.method!="gap")
        b=self.audit(**opts)
        self.assertFalse(b.screen_eligible)
        self.assertTrue(any("gap" in x for x in b.reasons))
    def test_manual_negative_cannot_bypass_unapproved_impulse_completion(self):
        # Same fictional OHLC, but remove the exact synthetic transport
        # declaration; merely asserted complete negative is not sufficient.
        c=inspect_formal_prefix(self.frames,self.asset,CUT)
        self.assertTrue(any("impulse_origin" in z.evidence_types for zs in c["market"]["zones"].values() for z in zs))
        a={**self.asset,"synthetic_contract_transport_only":False}
        s=build_verified_snapshot(self.frames,a,"TEST",CUT,"D1",registry=self.registry,verified_at=VERIFIED,**reviews(c))
        self.assertFalse(s.structure_verified)
        self.assertTrue(any("IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED" in x for x in s.reasons))
        # Even a caller-supplied fixture flag cannot admit nonfixture source IDs.
        f={tf:x.assign(source_id="NONFIXTURE_SOURCE") for tf,x in self.frames.items()}
        a={**self.asset,"periods":{tf:{**p,"source_id":"NONFIXTURE_SOURCE"} for tf,p in self.asset["periods"].items()}}
        c=inspect_formal_prefix(f,a,CUT)
        s=build_verified_snapshot(f,a,"TEST",CUT,"D1",registry=self.registry,verified_at=VERIFIED,**reviews(c))
        self.assertFalse(s.structure_verified)
        self.assertTrue(any("IMPULSE_COMPLETION_AND_POSITION_PROOF_UNVERIFIED" in x for x in s.reasons))
    def test_narrow_verified_parent_and_real_registry_time(self):
        s=self.audit()
        self.assertEqual(s.status,"VERIFIED_HORIZONTAL_CASE")
        self.assertTrue(s.structure_verified);self.assertTrue(s.obstacle_set_verified);self.assertTrue(s.screen_eligible)
        self.assertTrue(s.proof_bound())
        self.assertFalse(replace(s,screen_eligible=False).proof_bound())
        self.assertFalse(replace(s,structure_verified=False).proof_bound())
        self.assertFalse(replace(s,obstacle_set_verified=False).proof_bound())
        self.assertFalse(replace(s,higher_structure_verified=True,higher_retracement=.2).proof_bound())
        self.assertFalse(replace(s,status="VERIFIED_ALL_METHOD_CASE").proof_bound())
        self.assertFalse(replace(s,zones=s.zones+(s.zones[0],)).proof_bound())
        self.assertFalse(replace(s,direction_by_tf={"D1":"DOWN"}).proof_bound())
        child=next(z for z in s.zones if z.timeframe=="D1")
        parent=next(z for z in s.zones if z.zone_id==child.parent_zone_id)
        self.assertEqual(parent.zone_stars,3.5)
        scope="formal-reviewed-prefix:TEST:TEST-SNAPSHOT:"+CUT.isoformat()
        self.assertIsNone(self.registry.as_of(scope,CUT))
        self.assertIsNone(self.registry.as_of(scope,VERIFIED))
        self.assertGreaterEqual(s.registry_known_at,VERIFIED)
        saved=self.registry.as_of(scope,s.registry_known_at)
        self.assertEqual(saved["batch_id"],s.registry_batch_id)
        self.assertFalse(saved["formal_eligible"]) # storage alone never authorizes
        zz=next(x for x in saved["zones"] if x["constituent_ids"]==[child.zone_id])
        self.assertIsNotNone(zz["parent_zone_id"])
        self.assertTrue(any(x["zone_id"]==zz["parent_zone_id"] and x["constituent_ids"]==[parent.zone_id] for x in saved["zones"]))
        repeated=self.audit()
        self.assertNotEqual(repeated.registry_batch_id,s.registry_batch_id)
        self.assertGreaterEqual(repeated.registry_known_at,s.registry_known_at)
        repeated_saved=self.registry.as_of(scope,repeated.registry_known_at)
        self.assertEqual({x["zone_id"]:x["zone_version"] for x in repeated_saved["zones"]},
                         {x["zone_id"]:x["zone_version"] for x in saved["zones"]})
        self.assertEqual(self.registry.as_of(scope,s.registry_known_at)["batch_id"],s.registry_batch_id)
    def test_historical_pa_freezes_prior_and_signal_obstacles(self):
        prior=self.audit(CUT-pd.Timedelta(days=1));signal=self.audit()
        child=next(z for z in prior.zones if z.timeframe=="D1")
        h=build_historical_pa_evidence(prior,signal,child.zone_id,"PINBAR")
        self.assertEqual(h.zone.zone_id,child.zone_id)
        self.assertEqual(h.linked_parent_id,child.parent_zone_id)
        self.assertEqual(h.prior_prefix_digests,prior.prefix_digests)
        self.assertEqual(h.signal_prefix_digests,signal.prefix_digests)
        self.assertTrue(h.obstacle_set_verified);self.assertTrue(h.point_in_time_revisions_verified)
        self.assertIsNone(h.higher_retracement)
        with self.assertRaises(ValueError):
            build_historical_pa_evidence(prior,signal,"FUTURE_UNKNOWN","PINBAR")
    def test_g_exact_execution_index_and_proof(self):
        prior=self.audit(CUT-pd.Timedelta(days=1));signal=self.audit()
        bars=self.frames["D1"];child=next(z for z in prior.zones if z.timeframe=="D1")
        freeze=build_g_zone_archive(prior,bars,child.zone_id)
        obstacles=build_g_obstacle_archive(signal,bars)
        self.assertEqual(freeze.zone.frozen_idx,len(bars)-2)
        self.assertEqual(freeze.proof_id,prior.zone_proof_id(child.zone_id))
        self.assertEqual(obstacles.signal_index,len(bars)-1)
        self.assertTrue(obstacles.complete)
        self.assertEqual(obstacles.proof_id,signal.obstacle_set_proof_id)
        self.assertTrue(all(x.available_idx<=obstacles.signal_index for x in obstacles.obstacles))
        changed=bars.copy();changed.iloc[0,changed.columns.get_loc("close")]+=.01
        with self.assertRaisesRegex(ValueError,"prefix"):
            build_g_zone_archive(prior,changed,child.zone_id)
    def test_changed_prefix_or_unverified_chronology_block(self):
        c=inspect_formal_prefix(self.frames,self.asset,CUT)
        opts=reviews(c)
        bad=replace(opts["chronology_reviews"][0],point_in_time_revisions_verified=False)
        blocked=self.audit(chronology_reviews=(bad,)+opts["chronology_reviews"][1:])
        self.assertFalse(blocked.structure_verified)
        old=self.frames["D1"].iloc[-1].copy()
        self.frames["D1"].iloc[-1,self.frames["D1"].columns.get_loc("close")]=old.close+.1
        changed=self.audit(**opts)
        self.assertFalse(changed.structure_verified)
        self.assertTrue(any("PROOF_MISSING" in x for x in changed.reasons))
    def test_approval_and_revision_available_at_close_not_optional(self):
        self.asset["common_data_pass"]=False
        s=inspect_formal_prefix(self.frames,self.asset,CUT)
        self.assertEqual(s["status"],"BLOCKED")
        self.asset["common_data_pass"]=True
        self.frames["D1"].loc[CUT,"revision_published_at"]=CUT+pd.Timedelta(days=1)
        self.assertEqual(inspect_formal_prefix(self.frames,self.asset,CUT)["status"],"BLOCKED")
    def test_even_independent_reviews_do_not_unlock_unmerged_case(self):
        f=self.frames["W1"]
        a=np.interp(np.arange(len(f)),[0,36,42,48,59],[115,100,102,100,104])
        f[["open","high","low","close"]]=np.stack([a,a+.2,a-.2,a],axis=1)
        challenge=inspect_formal_prefix(self.frames,self.asset,CUT)
        self.assertTrue(any(z.timeframe=="W1" and z.test_count>=2 for z in challenge["zones"]))
        result=self.audit(**reviews(challenge))
        self.assertFalse(result.structure_verified)
        self.assertTrue(any("MERGED_ZONE_REPLAY_NOT_VERIFIED" in x for x in result.reasons))
    def test_future_suffix_cannot_change_prior_challenge(self):
        prior=CUT-pd.Timedelta(days=2)
        a=inspect_formal_prefix(self.frames,self.asset,prior)
        f=self.frames["D1"]
        f.loc[f.index>prior,["open","high","low","close"]]*=10
        b=inspect_formal_prefix(self.frames,self.asset,prior)
        self.assertEqual(a["prefix_digests"],b["prefix_digests"])
        self.assertEqual(a["zone_digests"],b["zone_digests"])

if __name__=="__main__":unittest.main()
