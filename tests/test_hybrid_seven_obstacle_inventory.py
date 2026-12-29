import unittest
from types import SimpleNamespace as NS
from dataclasses import asdict
from src.research_simplified.hybrid_math import digest
from src.research_simplified.hybrid_nonhorizontal_roles import _proof
from math import sin,cos
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory,diagnose
from src.production.structure.calculation import METHODS
class SevenObstacleTest(unittest.TestCase):
    def test_exact_d1_owner_role_inventory_no_seven_role_claim(self):
        f=pd.DataFrame([[100+sin(i/5)*3+.1*cos(i/3),100+sin(i/5)*3+.6,100+sin(i/5)*3-.6,100+sin(i/5)*3,True]for i in range(250)],index=pd.date_range('2024-01-01',periods=250,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f);cache=PrefixCache(f,Scope('SYNTHETIC_SEVEN','SYNTHETIC_FIXTURE','D1','2024-12-01T00:00:00+00:00',h))
        _,roles=inventory_handoff(cache,synthetic=True,return_private_details=True)
        before=len(cache.cache);inv=compile_inventory(cache,roles,synthetic=True);self.assertEqual(len(cache.cache),before)
        self.assertEqual(set(inv['per_method']),set(METHODS));self.assertTrue(inv['known_geometry']);self.assertTrue(all(x['method']=='horizontal'for x in inv['known_geometry']))
        self.assertEqual(inv['per_method']['gap']['known_valid_raw_role_count'],0);self.assertIsNone(inv['effective_target'])
        changed={**roles,'source_frame_sha256':'tamper'}
        with self.assertRaises(ValueError):compile_inventory(cache,changed,synthetic=True)
    def test_dynamic_exact_projection_and_tampered_version(self):
        f=pd.DataFrame([[100.,101.,99.,100.,True]]*24,index=pd.date_range('2024-01-01',periods=24,freq='4h',tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f);scope=Scope('SYNTHETIC_DYNAMIC','SYNTHETIC_FIXTURE','H4','2024-01-06T00:00:00+00:00',h)
        z=NS(zone_id='z',zone_version=1,anchor_dates=(f.index[1],f.index[5],f.index[9]),zone_lower=103.,zone_upper=103.,kind='resistance')
        model={'base_idx':0,'base_price':103.,'slope':0.,'offset':0.,'recognition_idx':10}
        q=_proof(scope,f,z,'trendline','resistance',f.index[10],['reaction'],model)
        raw=[dict(method='trendline',zone=z,geometry=True,anchor=True)]
        cache=NS(frame=f,scope=scope,root=lambda i:((raw,{m:{'detector_oracle_full_multiset_equal':True}for m in METHODS},None),(None,None,None),{}))
        def hand(p):
            import json
            rows=json.loads(json.dumps([asdict(p)]))
            return {'schema':'GDT_PRIVATE_CURRENT_ROLE_PROOF_HANDOFF_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','source_frame_sha256':h,'proofs':rows,'proofs_sha256':digest(rows),'proof_count':1}
        ok=compile_inventory(cache,hand(q),synthetic=True);self.assertEqual(len(ok['known_geometry']),1)
        from dataclasses import replace
        bad=compile_inventory(cache,hand(replace(q,proof_id='tampered')),synthetic=True);self.assertFalse(bad['known_geometry'])
    def test_candidate_geometry_ratio_not_rr(self):
        inv={'snapshot_id':'s','instrument_id':'I','period':'H4','current_market_label':'2024-01-01','per_method':{},'current_previous_ATR20':2.,
             'known_geometry':[{'method':'trendline','role':'resistance','bounds':[103.,103.]}]}
        d={'candidate_id':'c','snapshot_id':'s','instrument_id':'I','execution_period':'H4','current_market_label':'2024-01-01','reference_current_close':100.,'conditional_model_protection':98.,'direction':'long'}
        x=diagnose(d,inv);self.assertEqual(x['local_geometric_space_to_risk'],1.5);self.assertEqual(x['known_local_method'],'trendline');self.assertIsNone(x['reference_RR']);self.assertTrue(x['unknown_nearer_possible'])
        with self.assertRaises(ValueError):diagnose({**d,'snapshot_id':'other'},inv)
if __name__=='__main__':unittest.main()
