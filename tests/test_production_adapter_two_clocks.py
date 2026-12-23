"""Clock-bound adapter intake tests; synthetic DB and no real execution."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import pandas as pd
from test_production_formal_replay import fixture,reviews,CUT
from test_production_pa_adapter import setup
from test_production_g_adapter import make
from src.production.structure.formal_replay import inspect_formal_prefix,build_verified_snapshot,build_g_obstacle_archive
from src.production.structure.registry import ZoneRegistry
from src.production.integration.pa_adapter import SnapshotClockEvidence,verify_snapshot_clock,evaluate_pa_adapter
from src.production.integration.g_adapter import _check_archive,ApprovedGFrame,run_g_adapter

class AdapterClockTest(unittest.TestCase):
    def test_resolve_actual_batch_and_recompute_availability_hash(self):
        f,a=fixture();pub=CUT+pd.Timedelta(seconds=30);deadline=CUT+pd.Timedelta(minutes=2)
        f['D1'].loc[CUT,'published_at']=pub
        f['D1'].loc[CUT,'revision_published_at']=pub
        c=inspect_formal_prefix(f,a,CUT,decision_at=deadline);opts=reviews(c)
        opts['chronology_reviews']=tuple(replace(r,decision_at=deadline,availability_sha256=c['availability_digests'][r.timeframe]) for r in opts['chronology_reviews'])
        with TemporaryDirectory() as d, ZoneRegistry(Path(d)/'fixture.sqlite') as registry:
            s=build_verified_snapshot(f,a,'CLOCK_TEST',CUT,'D1',registry=registry,verified_at=pd.Timestamp.now(tz='UTC'),decision_at=deadline,**opts)
            self.assertTrue(s.proof_bound())
            clock=SnapshotClockEvidence(s,registry,pd.Timestamp.now(tz='UTC'))
            kw=dict(snapshot_id='CLOCK_TEST',instrument_id='TEST',timeframe='D1',market_as_of=CUT,latest_decision_at=pd.Timestamp.now(tz='UTC'))
            self.assertIs(verify_snapshot_clock(clock,f,**kw),s)
            # Cannot assert actual archived knowledge in a past simulation.
            self.assertIsNone(verify_snapshot_clock(replace(clock,decision_at=deadline),f,**kw))
            f2={**f,'D1':f['D1'].copy()}
            f2['D1'].loc[CUT,'revision_published_at']=pub+pd.Timedelta(seconds=1)
            self.assertIsNone(verify_snapshot_clock(clock,f2,**kw))
            # G independently resolves the same actual archived batch and exact
            # obstacle payload, not just a caller's timestamp or boolean.
            arc=replace(build_g_obstacle_archive(s,f['D1']),provenance="archived",archived_at=s.registry_known_at,clock=clock)
            frame=ApprovedGFrame(f['D1'],'CLOCK_TEST','TEST','TEST','D1',a['periods']['D1']['source_id'],clock.decision_at,True,True,True,True,True)
            kwg=dict(event_index=len(f['D1'])-1,actual_deadline=clock.decision_at,structure_frames=f)
            self.assertIsNone(_check_archive(arc,frame,f['D1'],f['D1'].index,**kwg))
            self.assertIsNotNone(_check_archive(replace(arc,archived_at=deadline),frame,f['D1'],f['D1'].index,**kwg))
            self.assertIsNotNone(_check_archive(replace(arc,obstacles=()),frame,f['D1'],f['D1'].index,**kwg))
    def test_pa_explicit_late_without_actual_producer_remains_blocked(self):
        f,a,h,c,i,t=setup();signal=f['D1'].index[i]
        f['D1'].loc[signal,'published_at']=signal+pd.Timedelta(seconds=1)
        r=evaluate_pa_adapter(f,a,'synthetic_snapshot',i,'long',c,h,as_of=t,market_as_of=signal,synthetic_fixture=True)
        self.assertEqual(r['status'],'NOT_RUN')
        self.assertIn('ACTUAL_PRIOR_CLOCK_OR_PRE_TOUCH_TIME_UNVERIFIED',r['reasons'])
        self.assertIn('ACTUAL_SIGNAL_CLOCK_PROOF_UNVERIFIED',r['reasons'])
        self.assertEqual(r['plans'],[])
    def test_g_explicit_late_without_actual_producer_remains_blocked(self):
        q=make();f=q.frame.bars.copy();f['bar_start']=f.index-pd.Timedelta(days=1)
        f['published_at']=f.index+pd.Timedelta(seconds=1)
        r=run_g_adapter(replace(q,frame=replace(q.frame,bars=f),market_as_of=f.index[-1]))
        self.assertEqual(r.status,'BLOCKED')
        self.assertIn('ZONE_ACTUAL_CLOCK_ARCHIVE_PROOF_REQUIRED',r.reject_reasons)
        self.assertEqual(r.events,{})

    def test_legacy_fixture_cannot_be_relabelled_as_real_even_if_cost_kind_changed(self):
        f,a,h,c,i,t=setup()
        fake=replace(c,cost_basis=replace(c.cost_basis,evidence_kind="ACTUAL"))
        r=evaluate_pa_adapter(f,a,'synthetic_snapshot',i,'long',fake,h,as_of=t,synthetic_fixture=False)
        self.assertEqual(r['status'],'NOT_RUN')
        self.assertIn('ACTUAL_TWO_CLOCK_RECEIPT_REQUIRED_FOR_PRODUCTION',r['reasons'])
        q=make();quote=replace(q.quote.quote,cost_basis=replace(q.quote.quote.cost_basis,evidence_kind="ACTUAL"))
        r=run_g_adapter(replace(q,quote=replace(q.quote,quote=quote),synthetic_fixture=False))
        self.assertEqual(r.status,'BLOCKED')
        self.assertIn('ACTUAL_TWO_CLOCK_RECEIPT_REQUIRED_FOR_PRODUCTION',r.reject_reasons)
