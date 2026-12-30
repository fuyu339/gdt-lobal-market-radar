from unittest import TestCase
from copy import deepcopy
import json
from tests.test_hybrid_nonhorizontal_roles import impulse_fixture,scope
from tests.test_hybrid_conditional_plan import fixture
from src.research_simplified.hybrid_g3456_kernel import PrefixCache
from src.research_simplified.hybrid_nonhorizontal_candidates import impulse_g_records_at
from src.research_simplified.hybrid_impulse_origin_v2 import attach_origin_A,describe_origin_A
from src.research_simplified.hybrid_math import digest,_stamp
from tests import test_hybrid_higher_obstacles as higher
from src.research_simplified.hybrid_higher_obstacles import evaluate

class TestV2ImpulseOriginAndHigherDensity(TestCase):
    def test_same_prefix_A_origin_only_and_display(self):
        f=impulse_fixture();cache=PrefixCache(f,scope(f));cache.v2_impulse_origin_receipts={}
        records,_=impulse_g_records_at(cache,248,synthetic=True)
        self.assertEqual(len(records),1);r=records[0][1];source=cache.v2_impulse_origin_receipts[r['role_proof_id']]
        self.assertFalse(source['target_obstacle_eligible']);self.assertEqual(len(set(source['typed_impulse_origin']['two_test_ids'])),2)
        d=fixture('G5');d.update(position_type='impulse_origin',execution_period='H4',origin_period='H4',instrument_id=cache.scope.instrument_id,original_role=r['role'],actual_capture_at=None,A_nominal_observation=_stamp(f.index[248]),layout_geometry_bounds=list(r['bounds']))
        o=d['stage_proof_ownership'];a=o['atoms']['position_original_role'][0];a['observation_material']['evidence']={'role':r['role'],'proof_id':r['role_proof_id'],'original_reaction_ids':list(r['owner_original_reaction_ids'])};a['observation']=digest(a['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
        self.assertIsNone(describe_origin_A(d))
        x=attach_origin_A(d,cache.v2_impulse_origin_receipts);self.assertEqual(x['status'],'STRICT_PRIVATE_NOMINAL_A_RECEIPT_BOUND',x['reason']);self.assertIsNone(x['formal_trade_eligible']);self.assertFalse(x['target_obstacle_eligible']);self.assertEqual(describe_origin_A(d)['测试引用数'],2)
        self.assertEqual(describe_origin_A(json.loads(json.dumps(d)))['测试引用数'],2)
        bad=deepcopy(d);bad['v2_impulse_origin_A']['original_A']['typed_impulse_origin']['two_test_ids']=['dup','dup'];self.assertEqual(describe_origin_A(bad)['A角色证据'],'UNKNOWN（未证）')
    def test_higher_cached_conditional_neutral_and_no_formal(self):
        daily,kw=higher.HigherObstacleTest().fixture();out,rows=evaluate(daily,**kw,retain_inventory=True,v2_neutral_density=True)
        self.assertEqual(out['higher_snapshots'],2)
        neutral=[v for v in out['private_path_inventory_receipt']['known']if v['method']=='density']
        self.assertTrue(neutral,'new higher neutral inventory not exercised')
        self.assertTrue(all(v['role']=='both' and v['period']in ('D1','W1','MN') and v['role_scope']=='CURRENT_CONDITIONAL_NEUTRAL_DENSITY_BOTH'for v in neutral))
        self.assertEqual(len(neutral),sum(v.get('known_neutral_density_obstacles',0)for v in out['periods'].values()))
        self.assertTrue(all(v['global_first_obstacle']is None and v['net_RR'] is None and v['score_authority']is False for v in rows.values()))
