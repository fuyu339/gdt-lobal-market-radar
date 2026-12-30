"""Actual fallback wiring and synthetic earlier-event accounting only."""
import unittest
from dataclasses import replace
from unittest.mock import patch
from tests.test_g_old_version_native_adapter import fixture
from src.production.integration.historical_inventory import _digest,_iso
from src.production.integration.current_event_candidate_v2 import _canonical
from src.production.integration.current_inventory_contexts import _audit_recomputed_actual_requirements,_row,_unknown
from src.production.integration.g_old_inventory_slot import _earlier_accounted,audit_old_fixed_slot
from src.production.integration.g_original_version_replay import rehearse_fixed_original_version

class OldGenesisWireTests(unittest.TestCase):
    def test_earlier_native_trigger_no_new_birth_requires_exact_previously_resolved_row(self):
        s,f,u,r,z=fixture();b=f['D1'].copy()
        b.iloc[41,b.columns.get_indexer(['open','high','low','close'])]=[99.6,101.3,99.4,100.5]
        proof=rehearse_fixed_original_version(s,b,z,r.obstacles.obstacles,symbol=r.frame.symbol,tick=.01)
        self.assertEqual(proof['reason'],'ORIGINAL_G_EARLIER_TRIGGER_EVENT_HISTORY_REQUIRED')
        old=replace(s,signal_idx=41,pattern_start_idx=41,cutoff=_iso(b.index[41]),prior_as_of=_iso(b.index[40]))
        old=replace(old,slot_id=_digest([old.method,old.instrument_id,old.snapshot_id,old.timeframe,old.cutoff,old.rules_hash,old.direction,old.rule,old.prior_as_of,old.zone_id,old.zone_version]))
        a={'symbol':r.frame.symbol};prior={old.slot_id:old}
        self.assertFalse(_earlier_accounted(s,proof,prior,{},a))
        self.assertFalse(_earlier_accounted(s,proof,prior,{old.slot_id:_unknown(old,'MISSING')},a))
        self.assertTrue(_earlier_accounted(s,proof,prior,{old.slot_id:_row(old,'TERMINAL','TEST',event_id=_canonical(old),last_bar=b.index[44])},a))
        self.assertFalse(_earlier_accounted(s,proof,prior,{old.slot_id:_row(old,'TERMINAL','TEST',event_id='wrong',last_bar=b.index[44])},a))
        print('SYNTHETIC EARLIER TRIGGER EXACT OLD CANONICAL ROW ACCOUNTING; ABSENT OR WRONG EVENT NOT RESOLVED')

    def test_actual_audit_dispatches_only_original_seed_guard_fallback_and_fails_closed(self):
        s,f,u,r,z=fixture();a={'symbol':r.frame.symbol}
        missing=audit_old_fixed_slot(s,f,a,r.cutoff,{},None,previous_slots={},previous_rows={})
        self.assertEqual(missing['kind'],'UNKNOWN')
        self.assertEqual(missing['reason'],'OLD_G_GENESIS_ORIGINAL_ROOT_MISSING')
        req={'slots':(s,),'scope':{},'cutoffs':[],'requirements_sha256':'fixture'}
        # Check exact dispatcher branch only: no fake source authority or
        # positive actual inventory, unchanged ordinary missing-source gate.
        old=_unknown(s,'G_ORIGINAL_PRIOR_ZONE_LIFECYCLE_SEED_UNPROVED')
        fallback=_unknown(s,'OLD_G_GENESIS_ORIGINAL_ROOT_MISSING')
        with patch('src.production.integration.current_inventory_contexts._actual_gr',return_value=old),patch('src.production.integration.g_old_inventory_slot.audit_old_fixed_slot',return_value=fallback)as call:
            got=_audit_recomputed_actual_requirements(req,f,a,r.cutoff,{},())
            call.assert_called_once();self.assertEqual(got['rows'],[fallback]);self.assertFalse(got['technical_slot_coverage_complete'])
        with patch('src.production.integration.current_inventory_contexts._actual_gr',return_value=_unknown(s,'UNRELATED_FAILURE')),patch('src.production.integration.g_old_inventory_slot.audit_old_fixed_slot')as call:
            got=_audit_recomputed_actual_requirements(req,f,a,r.cutoff,{},())
            call.assert_not_called();self.assertFalse(got['technical_slot_coverage_complete'])
        print('GENESIS EXACT ORIGINAL SEED FALLBACK WIRED; OTHER FAILURES AND MISSING ACTUAL OLD ROOT STAY UNKNOWN')
