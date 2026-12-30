"""Original all-eight PA and local canonical candidate assembly, no actual seed."""
import unittest
from copy import deepcopy
from dataclasses import replace
import pandas as pd
from tests import test_pa_slot_resolution as pa_fixture
from tests import test_current_inventory_contexts as inv_fixture
from src.production.integration.pa_slot_resolution import resolve_pa_slot
from src.production.integration.current_inventory_contexts import (
    _resolved_pa_slot,_assemble_local_candidate_scope,rehearse_v2_slot_coverage,
    assemble_actual_v2_candidate_scope)
from tests.test_formal_obstacle_v2 import H

class TestV2LocalCandidateAssembly(unittest.TestCase):
    def test_all_eight_actual_original_math_terminal_not_candidate(self):
        b,replays,frames,asset,slot,d=pa_fixture.PASlotResolutionTests().full()
        def resolve(r):return resolve_pa_slot(b,r,{},frames['D1'],asset,slot,d.quote_archive,d.context,
                    decision_at=d.known_at,cutoff=d.known_at,synthetic_fixture=True)
        coverage=resolve(replays)
        self.assertTrue(coverage['technical_slot_complete'])
        row=_resolved_pa_slot(slot,coverage,frames,asset,d.known_at,None,synthetic=True)
        self.assertEqual(row['kind'],'TERMINAL')
        self.assertIsNone(row['candidate'])
        no=dict(replays);no.pop('E5')
        self.assertEqual(_resolved_pa_slot(slot,resolve(no),frames,asset,d.known_at,None,synthetic=True)['kind'],'UNKNOWN')
        fake=deepcopy(coverage);fake['paths']['E1']['event_id']='wrong'
        self.assertEqual(_resolved_pa_slot(slot,fake,frames,asset,d.known_at,None,synthetic=True)['kind'],'UNKNOWN')
        self.assertEqual(_resolved_pa_slot(slot,coverage,frames,asset,d.known_at,None)['kind'],'UNKNOWN')
        print('ORIGINAL_ALL_EIGHT_PA_TERMINAL_RESOLUTION_NOT_CANDIDATE_AND_MISSING_PATH_REJECTED')

    def test_local_canonical_assembly_from_full_original_requirement_scope(self):
        frames,asset,cutoff,snaps=inv_fixture.fixture()
        r=rehearse_v2_slot_coverage(frames,asset,snapshot_id='fixture',cutoff=cutoff,rules_hash=H,synthetic_snapshots=snaps)
        loc=r['local_candidates']
        self.assertEqual(loc.source_lane,'SYNTHETIC_ONLY')
        self.assertEqual(len(loc.active_event_ids),1)
        self.assertEqual(loc.pa_candidates,());self.assertEqual(loc.g_candidates,())
        self.assertFalse(loc.initial_active_seed_verified);self.assertFalse(loc.actual_current_inventory_complete)
        # Deliberate mutations after independently executed original local
        # scope cannot pass the internal canonical assembly.
        missing={**r,'rows':r['rows'][:-1]}
        with self.assertRaisesRegex(ValueError,'MISSING_DUPLICATE_EXTRA_SLOT'):
            _assemble_local_candidate_scope(missing,frames,asset,cutoff,synthetic=True)
        stale=deepcopy(r);x=next(v for v in stale['rows'] if v['kind']=='PENDING')
        x['last_bar']=(cutoff-pd.Timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError,'UNKNOWN_OR_FUTURE_SLOT_STATE|ACTIVE_STATE_NOT_LATEST'):
            _assemble_local_candidate_scope(stale,frames,asset,cutoff,synthetic=True)
        extra=deepcopy(r);extra['rows'].append(extra['rows'][0])
        with self.assertRaisesRegex(ValueError,'MISSING_DUPLICATE_EXTRA_SLOT'):
            _assemble_local_candidate_scope(extra,frames,asset,cutoff,synthetic=True)
        with self.assertRaisesRegex(ValueError,'EXACT_RECOMPUTED_SLOT_COVERAGE_REQUIRED'):
            _assemble_local_candidate_scope(r,frames,asset,cutoff,synthetic=False)
        blocked=assemble_actual_v2_candidate_scope(frames,asset,snapshot_id='fixture',cutoff=cutoff,rules_hash=H,catalog_clocks=snaps)
        self.assertEqual(blocked['status'],'BLOCKED');self.assertIsNone(blocked['local_candidates'])
        self.assertFalse(blocked['actual_current_inventory_complete'])
        print('EXACT_NONEMPTY_LOCAL_SCOPE_CANONICAL_WAITING_NOT_CANDIDATE_DUPLICATE_STALE_REJECTED')
