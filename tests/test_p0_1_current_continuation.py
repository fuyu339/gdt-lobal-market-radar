"""Full synthetic *replay* of a real old slot plus strict prior checks.
No fixture is passed as actual independently registered source evidence.
"""
import copy,unittest
import pandas as pd
from tests.test_v2_genesis_rank_rehearsal import fixture,H
from src.production.integration.current_v2_genesis_contexts import rehearse_v2_genesis_context_scope,rehearse_v2_genesis_rank,evaluate_actual_v2_genesis_asset
from src.production.lifecycle.formal_v2_inventory_state import _slots,_check_recomputed_reference,SCHEMA
from src.production.lifecycle.formal_current_inventory_state import digest,iso
from src.production.lifecycle import formal_v2_inventory_state as state
from unittest.mock import patch

class P01Continuation(unittest.TestCase):
    def test_recomputed_pending_old_slot_becomes_current_and_negative_stays(self):
        f,a,start,m,c,clocks,s,q=fixture()
        p=pd.Timestamp(s.cutoff)
        ff={k:v.loc[v.index<=p] for k,v in f.items()}
        old=rehearse_v2_genesis_context_scope(ff,a,snapshot_id='fixture',cutoff=p,rules_hash=H,
            official_inception_at=start,market_as_of=p,synthetic_snapshots={k:v for k,v in clocks.items() if pd.Timestamp(k[1])<=p})
        self.assertEqual(old['status'],'SYNTHETIC_FULL_GENESIS_CONTEXT_SCOPE_REHEARSED_ONLY')
        l=old['local_candidates'];states=old['synthetic_canonical_slot_states']
        slots=_slots(states,market=iso(p),event_digest=l.event_state_sha256,active=l.active_event_ids,terminal=l.terminal_event_ids)
        self.assertEqual({v['kind'] for v in slots.values()},{'PENDING','NO_BIRTH'})
        payload={'schema':SCHEMA,'lane':'SYNTHETIC_ONLY','instrument_id':a['instrument_id'],'decision_at':p.isoformat(),'rules_hash':H,'slots':slots}
        def ref(data):return {'status':'V2_STATE_PRIOR_CHECKPOINT_NEEDS_COMPLETE_INDEPENDENT_RECOMPUTATION','current_verified':False,'payload':data,'payload_sha256':digest(data)}
        args=dict(snapshot_id='fixture',cutoff=c,rules_hash=H,official_inception_at=start,market_as_of=m,synthetic_snapshots=clocks,synthetic_gr_requests={s.slot_id:(q,)})
        # Observe (never replace) the exact typed post-replay gate that the
        # real current contexts builder also invokes. The complete synthetic
        # proof remains synthetic through the original adapter and rank.
        with patch.object(state,'verify_recomputed_slot_continuity',wraps=state.verify_recomputed_slot_continuity) as gate:
            out=rehearse_v2_genesis_rank(f,a,**args,prior_synthetic_reference=ref(payload))
            gate.assert_called_once()
            self.assertEqual(gate.call_args.kwargs['lane'],'SYNTHETIC_ONLY')

        self.assertEqual(out['status'],'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY',out.get('reason'))
        self.assertEqual(out['synthetic_ranking']['counts']['global_opportunities'],1)
        self.assertFalse(out['actual_current_inventory_complete']);self.assertIsNone(out['actual_ranking'])
        cur=out['synthetic_canonical_slot_states'];self.assertTrue(any(v.kind=='CURRENT' and v.canonical_event_id in l.active_event_ids for v in cur))
        print('INDEPENDENT_FULL_SYNTHETIC_OLD_PENDING_REPLAY_TO_CURRENT_AND_ORIGINAL_RANK_OK')
        corrupt=copy.deepcopy(payload);next(iter(corrupt['slots'].values()))['prior_evidence_id']='wrong'
        bad=rehearse_v2_genesis_rank(f,a,**args,prior_synthetic_reference=ref(corrupt))
        self.assertEqual(bad['reason'],'V2_STATE_ORIGINAL_SLOT_EVIDENCE_CHANGED')
        # An independently recomputed new inventory must never silently omit
        # any previous semantic slot. Corrupt old membership remains blocking.
        old_extra=copy.deepcopy(payload);old_extra['slots']['unexpected-old']=copy.deepcopy(next(iter(slots.values())))
        fresh=out['local_candidates'];new_slots=_slots(cur,market=iso(m),event_digest=fresh.event_state_sha256,active=fresh.active_event_ids,terminal=fresh.terminal_event_ids)
        with self.assertRaisesRegex(ValueError,'PRIOR_SLOT_RECOMPUTATION_REQUIRED'):
            _check_recomputed_reference(ref(old_extra),lane='SYNTHETIC_ONLY',asset=a['instrument_id'],rules=H,decision=c,slots=new_slots)
        omitted_negative={k:v for k,v in new_slots.items() if v['kind']!='NO_BIRTH'}
        with self.assertRaisesRegex(ValueError,'PRIOR_SLOT_RECOMPUTATION_REQUIRED'):
            _check_recomputed_reference(ref(payload),lane='SYNTHETIC_ONLY',asset=a['instrument_id'],rules=H,decision=c,slots=omitted_negative)
        negative_rewritten=copy.deepcopy(new_slots)
        next(v for v in negative_rewritten.values() if v['kind']=='NO_BIRTH')['last_closed_at']=iso(m)
        with self.assertRaisesRegex(ValueError,'TERMINAL_OR_NEGATIVE_CLOCK_REWRITTEN'):
            _check_recomputed_reference(ref(payload),lane='SYNTHETIC_ONLY',asset=a['instrument_id'],rules=H,decision=c,slots=negative_rewritten)
        current=next(v for v in new_slots.values() if v['kind']=='CURRENT')
        old_terminal=copy.deepcopy(payload)
        for v in old_terminal['slots'].values():
            if v['canonical_event_id']==current['canonical_event_id']:v['kind']='TERMINAL'
        with self.assertRaisesRegex(ValueError,'REOPENED_OR_REGRESSED'):
            _check_recomputed_reference(ref(old_terminal),lane='SYNTHETIC_ONLY',asset=a['instrument_id'],rules=H,decision=c,slots=new_slots)
        with self.assertRaisesRegex(ValueError,'SCOPE_OR_HASH_INVALID'):
            _check_recomputed_reference(ref(payload),lane='ACTUAL_REVIEW_ONLY',asset=a['instrument_id'],rules=H,decision=c,slots=new_slots)
        print('OLD_IDENTITY_MISMATCH_OMISSION_TERMINAL_REOPEN_SYNTHETIC_PROMOTION_REJECTED')

    def test_actual_complete_source_entry_does_not_promote_synthetic_replay(self):
        from src.production.__main__ import rule_hash
        f,a,start,m,c,clocks,s,q=fixture()
        with patch.object(state,'verify_recomputed_slot_continuity',wraps=state.verify_recomputed_slot_continuity) as gate:
            bad=evaluate_actual_v2_genesis_asset(f,a,snapshot_id='fixture',cutoff=c,rules_hash=rule_hash(),
                genesis_request=None,genesis_evidence=None,freshness_evidence=None,catalog_clocks=clocks)
            gate.assert_not_called()
        self.assertEqual(bad['status'],'BLOCKED')
        self.assertIsNone(bad['actual_evaluation'])
        self.assertFalse(bad['formal_A_board_complete'])
        print('ACTUAL_SHARED_PRODUCTION_ENTRY_BLOCKS_UNREGISTERED_SYNTHETIC_SOURCE_BEFORE_CONTINUITY')
