"""Native FX fixture calendar to original rank; explicitly synthetic only."""
import unittest
from tests.test_v2_genesis_rank_rehearsal import fixture,H,rehearse_v2_genesis_rank
class NativeFXGenesisEndToEnd(unittest.TestCase):
    def test_native_complete_original_rank_and_missing_bar_refusal(self):
        f,a,start,market,c,clocks,s,q,schedule=fixture('G1',native=True)
        def run(fs):
            return rehearse_v2_genesis_rank(fs,a,snapshot_id='fixture',cutoff=c,rules_hash=H,official_inception_at=start,
                market_as_of=market,synthetic_snapshots=clocks,synthetic_gr_requests={s.slot_id:(q,)},synthetic_native_schedule=schedule)
        r=run(f)
        self.assertEqual(r['status'],'SYNTHETIC_GENESIS_ORIGINAL_ADAPTER_COMBINE_RANK_REHEARSED_ONLY',r)
        self.assertEqual(r['known_slots'],r['required_slots'])
        self.assertEqual(r['synthetic_ranking']['counts']['global_opportunities'],1)
        self.assertFalse(r['formal_A_board_complete']);self.assertIsNone(r['actual_ranking'])
        plan=r['synthetic_asset_decision']['display_plan']
        self.assertIsNone(plan['formal_path_rr_evidence']['formal_net_RR'])
        bad=run({**f,'H4':f['H4'].iloc[1:]})
        self.assertNotEqual(bad['status'],r['status'])
        self.assertFalse(bad.get('formal_A_board_complete',False))
        print('NATIVE_FX_SYNTHETIC_RANK_ONLY',r['known_slots'],plan['score'],plan['formal_path_rr_evidence']['synthetic_net_RR'])
