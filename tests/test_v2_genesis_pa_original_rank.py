"""Original typed synthetic PA contexts -> shared genesis eligibility/rank.

The original V2 method universe, approved-prefix archive and exact two-sided
quote/cost fixture are exercised without actual inventory or market authority.
This tests the shared downstream evaluator, not the complete inception producer
(which still requires native actual PA slot packets).
"""
from dataclasses import replace
from unittest import TestCase
from tests.test_formal_v2_production_entry import pa
from tests.test_formal_obstacle_v2 import rows,H
from src.production.structure.formal_obstacle_v2 import _rows
from src.production.pa import ObstacleEvidence
from src.production.lifecycle import make_event,DEFAULT_TTL
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.runner import CandidateInventory,VerifiedAssetContexts,PACandidate
from src.production.integration.current_v2_genesis_contexts import _evaluate_original_complete_contexts
from src.production.decisions import rank_boards
from src.production.integration.pa_slot_resolution import PATHS


def inputs(*,barrier=None):
    u,f,a,i,c,h,cut,q,cost=pa(100.45)
    a={**a,'pool':'global'}
    if barrier is not None:
        # Valid first obstacle inside original 4-ATR bound even for deepest
        # retracement. No invented RR or candidate state: original adapter
        # recomputes all eight plans and recognizes known waiting siblings.
        u=rows(replace(u,members=tuple(replace(m,bounds=barrier)if m.stable_id=='target'else m for m in u.members)))
    h=replace(h,obstacles=tuple(ObstacleEvidence(j,*b,role,confirmed,created,True,True,s,
        'support_resistance'if k=='horizontal'else k)for j,b,role,s,k,confirmed,created in _rows(u)),
        obstacle_set_verified=True,evidence_reference=u.proof_digest)
    eid=make_event(instrument=a['instrument_id'],timeframe='D1',zone_id=h.zone.zone_id,strategy='PA',direction='long',
        signal_time=h.signal_as_of.isoformat(),frozen={},ttl=DEFAULT_TTL['PA_WAIT_ENTRY'],status='SIGNAL')['event_id']
    p=PACandidate(eid,i,'long',c,h,h.pattern_name,q,cost,None)
    def inv(method,ids):
        return CandidateInventory(method,a['instrument_id'],h.snapshot_id,cut,H,u.proof_digest,
            historical_prefix_digests(f,cut),('D1',),ids,False,False,False)
    ctx=VerifiedAssetContexts(inv('PA',(eid,)),inv('G',()),(p,),())
    return f,a,h.snapshot_id,cut,ctx


class V2OriginalPAContextRankingTests(TestCase):
    def test_original_pa_all_paths_rank_without_promoting_synthetic_evidence(self):
        f,a,s,c,ctx=inputs(barrier=(103.3,103.5))
        aa,m,plans,result=_evaluate_original_complete_contexts(f,a,s,c,ctx,(),synthetic=True)
        self.assertEqual(m,{'pa_status':'ELIGIBLE','g_status':'NO_SIGNAL'})
        self.assertEqual({p['path_id'] for p in plans},PATHS)
        self.assertEqual(len(plans),8)
        # Preserve every original path receipt, including absence of
        # qualification for non-current sibling alternatives.
        self.assertTrue(all(p['formal_path_rr_evidence']['formal_net_RR'] is None for p in plans))
        self.assertTrue(all(p['synthetic_fixture'] is True for p in plans))
        self.assertEqual(len({p['event_id'].rsplit('|',1)[0] for p in plans}),1)
        self.assertTrue(result['eligible'])
        self.assertEqual([p['path_id'] for p in result['plans'] if p['eligible']],['E1'])
        p=result['display_plan']
        self.assertEqual(p['path_id'],'E1');self.assertTrue(p['formal_path_rr_receipt_verified'])
        self.assertEqual(p['formal_path_rr_evidence']['synthetic_classification'],'QUALIFIED')
        self.assertGreaterEqual(p['formal_path_rr_evidence']['synthetic_net_RR'],1.5)
        self.assertGreaterEqual(p['score'],70)
        rank=rank_boards([result])
        self.assertEqual(rank['counts']['global_opportunities'],1)
        self.assertEqual(rank['counts']['etf_opportunities'],0)
        self.assertFalse(ctx.pa_inventory.exhaustive_verified);self.assertFalse(ctx.g_inventory.exhaustive_verified)
        with self.assertRaisesRegex(ValueError,'V2_GENESIS_ORIGINAL_CONTEXT_LANE_MISMATCH'):
            _evaluate_original_complete_contexts(f,a,s,c,ctx,(),synthetic=False)
        print('ORIGINAL_PA_ALL_EIGHT_CONTEXT_SYNTHETIC_RANK',len(plans),p['score'],
            p['formal_path_rr_evidence']['synthetic_net_RR'],rank['counts'])

    def test_far_barrier_sibling_evidence_unknown_blocks_complete_assessment(self):
        f,a,s,c,ctx=inputs()
        with self.assertRaisesRegex(ValueError,'V2_GENESIS_ORIGINAL_COMPLETE_ASSESSMENT_UNKNOWN'):
            _evaluate_original_complete_contexts(f,a,s,c,ctx,(),synthetic=True)
