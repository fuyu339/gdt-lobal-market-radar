"""Only newly affected V2 state persistence, no actual source or API."""
import os,sqlite3,tempfile,unittest
from pathlib import Path
from contextlib import closing
from dataclasses import replace
from src.production.lifecycle.formal_v2_inventory_state import (
    _merge,_slots,_save,_head,DDL,SCHEMA,SYNTHETIC,ACTUAL,
    evaluate_and_checkpoint_v2,load_v2_seed_reference,rehearse_v2_checkpoint)
from src.production.lifecycle.formal_current_inventory_state import _connection,iso,digest
from src.production.integration.current_v2_genesis_contexts import V2CanonicalSlotState
from src.production.integration.historical_inventory import _digest
from tests.test_historical_genesis_inventory_v2 import fixture
from tests.test_formal_obstacle_v2 import H
from src.production.__main__ import rule_hash

class V2StateTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.p=Path(self.temp.name)/'daily-runs.sqlite'
        with closing(sqlite3.connect(self.p))as db:db.execute('CREATE TABLE daily_runs (day TEXT)');db.commit()
        os.chmod(self.p,0o600)

    def test_complete_synthetic_checkpoint_idempotent_failure_preserves_actual_seed_missing(self):
        f,a,start,market,clocks=fixture()
        kw=dict(snapshot_id='fixture',cutoff=market,rules_hash=H,official_inception_at=start,market_as_of=market,synthetic_snapshots=clocks)
        r=rehearse_v2_checkpoint(self.p,f,a,**kw);self.assertEqual(r['status'],'SYNTHETIC_V2_INVENTORY_CHECKPOINTED',r)
        r2=rehearse_v2_checkpoint(self.p,f,a,**kw);self.assertEqual(r2['status'],'ALREADY_V2_CHECKPOINTED',r2)
        kw['synthetic_snapshots']={}
        bad=rehearse_v2_checkpoint(self.p,f,a,**kw);self.assertEqual(bad['status'],'SYNTHETIC_V2_STATE_UNKNOWN_PRIOR_PRESERVED');self.assertEqual(bad['retained_head_sha256'],r['retained_head_sha256'])
        actual=evaluate_and_checkpoint_v2(self.p,f,a,snapshot_id='fixture',cutoff=market,rules_hash=rule_hash(),genesis_request=None,genesis_evidence=None,freshness_evidence=None,catalog_clocks=clocks)
        self.assertEqual(actual['status'],'BLOCKED');self.assertIsNone(actual['actual_evaluation']);self.assertFalse(actual['formal_A_board_complete'])
        seed=load_v2_seed_reference(self.p,a['instrument_id']);self.assertFalse(seed['current_verified']);self.assertIsNone(seed['payload'])
        print('V2 COMPLETE SYNTHETIC CHECKPOINT, IDEMPOTENT, PARTIAL PRESERVES; ACTUAL MISSING SOURCE BLOCKED')

    def test_semantic_slot_across_snapshot_and_terminal_no_reopen(self):
        # Explicit synthetic state-machine fixture, separate from actual evaluator.
        old=V2CanonicalSlotState('old-slot','G','D1','2022-01-02T00:00Z','2022-01-01T00:00Z','prior-review','signal-review','z',1,'PENDING','event','2022-01-02T00:00Z','G1','long','genesis-freeze')
        def payload(s,at):
            active=('event',)if s.kind in ('PENDING','CURRENT')else ();terminal=('event',)if s.kind=='TERMINAL'else ()
            return {'schema':SCHEMA,'lane':SYNTHETIC,'instrument_id':'SYNTHETIC_TEST','decision_at':iso(at),'rules_hash':H,'slots':_slots((s,),market=iso(at),event_digest=_digest([[s.slot_id,s.kind,s.canonical_event_id,s.last_closed_at]]),active=active,terminal=terminal),'prior_checkpoint_sha256':None}
        p1=payload(old,'2022-01-02T00:00Z')
        new=replace(old,slot_id='next-snapshot-slot',kind='TERMINAL',last_closed_at='2022-01-03T00:00Z')
        p2=payload(new,'2022-01-03T00:00Z')
        with _connection(self.p)as db:
            for stmt in DDL.split(';'):
                if stmt.strip():db.execute(stmt)
            first=_save(db,p1);later=_save(db,p2);self.assertNotEqual(first['retained_head_sha256'],later['retained_head_sha256'])
            reopened=payload(replace(new,kind='CURRENT',last_closed_at='2022-01-04T00:00Z'),'2022-01-04T00:00Z')
            with self.assertRaisesRegex(ValueError,'REOPENED_OR_REGRESSED'):_save(db,reopened)
            with self.assertRaisesRegex(ValueError,'ORIGINAL_SLOT_EVIDENCE_CHANGED'):_save(db,payload(replace(new,prior_evidence_id='new',last_closed_at='2022-01-04T00:00Z'),'2022-01-04T00:00Z'))
            missed={**p2,'decision_at':iso('2022-01-04T00:00Z'),'slots':{}}
            with self.assertRaisesRegex(ValueError,'PRIOR_SLOT_RECOMPUTATION_REQUIRED'):_save(db,missed)
            h,pin=_head(db,SYNTHETIC,'SYNTHETIC_TEST');self.assertEqual(pin,later['retained_head_sha256'])
            self.assertEqual(h['prior_checkpoint_sha256'],first['retained_head_sha256'])
        self.assertFalse(load_v2_seed_reference(self.p,'SYNTHETIC_TEST')['current_verified'])
        print('V2 SYNTHETIC CROSS-SNAPSHOT STABLE SEMANTIC SLOT; TERMINAL REOPEN, PIN CHANGE AND OMISSION BLOCKED')

    def test_actual_current_geometry_requires_independent_original_clock(self):
        from tests.test_v2_local_current_positive import fixture as positive
        from src.production.integration.current_inventory_contexts import rehearse_v2_slot_coverage
        from src.production.integration.current_v2_genesis_contexts import _original_contexts
        from src.production.lifecycle.formal_v2_inventory_state import _geometry,_actual_payload
        f,a,c,clocks,slot,req=positive()
        got=rehearse_v2_slot_coverage(f,a,snapshot_id='fixture',cutoff=c,rules_hash=H,synthetic_snapshots=clocks,synthetic_gr_requests={slot.slot_id:(req,)})
        self.assertTrue(got['technical_slot_coverage_complete'])
        l=got['local_candidates'];ctx=_original_contexts(l,a,f,c,l.event_state_sha256,synthetic=True)
        g=_geometry(ctx,synthetic=True);self.assertEqual(len(g),1)
        z=next(iter(g.values()));self.assertEqual(z['zone']['zone_id'],req.zone.zone.zone_id)
        self.assertEqual(z['zone_proof_id'],req.zone.proof_id);self.assertEqual(z['obstacle_proof_id'],req.obstacles.proof_id)
        with self.assertRaisesRegex(ValueError,'CURRENT_ORIGINAL_CLOCK_REQUIRED'):_geometry(ctx,synthetic=False)
        with self.assertRaisesRegex(ValueError,'TYPED_ACTUAL_EVALUATION_REQUIRED'):_actual_payload({'current_verified':True},a,iso(c))
        print('SYNTHETIC NONEMPTY ORIGINAL GEOMETRY RETAINED; UNREGISTERED CLOCK AND DETACHED RESULT REJECTED')
