from unittest import TestCase
from tests import test_hybrid_current_kernel as tk
from tests import test_hybrid_g12_reference_target_core as gt
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory,diagnose,entry_corridors
from src.research_simplified.hybrid_neutral_density_obstacles import NEUTRAL_SCOPE,exact_neutral_density
from src.research_simplified.hybrid_known_seven_path_reference import calculate
from src.research_simplified.hybrid_higher_obstacles import _path_references
from src.research_simplified.hybrid_conditional_plan import build
from src.research_simplified.hybrid_obstacle_corridor import make_graph
from src.production.structure.calculation import METHODS

class TestV2NeutralDensityDaily(TestCase):
    def test_cached_exact_independent_density_no_replay(self):
        f=tk.TestKernel().fixture();h=_frame_digest(f)[1]
        cache=PrefixCache(f,Scope('SYNTHETIC_DENSITY_V2','SYNTHETIC_FIXTURE','D1','2024-12-01T00:00:00+00:00',h))
        _,roles=inventory_handoff(cache,synthetic=True,return_private_details=True)
        old=compile_inventory(cache,roles,synthetic=True);before=len(cache.cache)
        new=compile_inventory(cache,roles,synthetic=True,v2_neutral_density=True)
        self.assertEqual(len(cache.cache),before);self.assertTrue(all(r in new['known_geometry'] for r in old['known_geometry']))
        density=[q for q in new['known_geometry'] if q['method']=='density']
        self.assertEqual(len(density),2)
        self.assertTrue(all(q['role']=='both' and q['role_scope']==NEUTRAL_SCOPE and q['formal']is None for q in density))
        self.assertIsNone(new['effective_target']);self.assertFalse(new['actual_global_first_obstacle_verified'])
        root,oracle,_=cache.root(len(f)-1)
        raw=next(q for q in root[0] if q['method']=='density');ident=density[0]['identity']
        self.assertIsNone(exact_neutral_density(f,{**raw,'anchor':False},oracle[2]['density'],ident,h))
    def test_two_directions_daily_path_and_higher_replay(self):
        for s in ('G1','G2'):
            with self.subTest(strategy=s):
                d=gt.G12ReferenceTarget().unit(s);d['conditional_plan']=build(d)
                long=s=='G1';bounds=[103.,103.5]if long else[96.5,97.]
                raw={'method':'density','identity':'unit-density','bounds':bounds,'geometry':True,'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':'both'}
                known={'method':'density','identity':'unit-density','bounds':bounds,'role':'both','proof_id':'a'*64,'role_scope':NEUTRAL_SCOPE,'formal':None}
                cov={m:{'raw_geometry_count':1 if m=='density'else 0,'independent_geometry_anchor_count':1 if m=='density'else 0,'raw_geometry_universe_complete':True}for m in METHODS}
                inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':'D1','current_market_label':d['current_market_label'],'raw_geometry_in_memory':[raw],'known_geometry':[known],'source_frame_sha256':'fixed','current_previous_ATR20':2.,'per_method':cov,'conservative_graph_in_memory':make_graph('D1',2.,[raw],True)}
                r=calculate(d,inv);self.assertTrue(all(p['nearest_known_raw_method']=='density' and p['gross_scenario_RR']>0 for p in r['paths']));self.assertIsNone(r['global_first_obstacle']);self.assertIsNone(r['net_RR']);self.assertFalse(r['score_authority'])
                d['known_seven_path_reference']=r
                self.assertEqual(diagnose(d,inv)['known_local_method'],'density')
                self.assertTrue(all(x['net_RR'] is None and x['formal'] is None for x in entry_corridors(d,inv,r)))
                higher=_path_references(d,[],{'source_daily_frame_sha256':'d','source_receipts_sha256':'e','evaluation_last_daily':'2024-01-02'},'fixed')
                self.assertTrue(all(p['nearest_known_methods']==['density'] for p in higher['paths']))
                self.assertIsNone(higher['net_RR'])
                self.assertEqual(d['conditional_plan'],build(d))
                bad={**inv,'known_geometry':[dict(known,role='resistance')]}
                with self.assertRaisesRegex(ValueError,'KNOWN_SEVEN_PATH_ROLE_BINDING'):calculate(d,bad)
    def test_actual_daily_entry_enables_new_reference_inventory(self):
        from unittest.mock import patch
        from src.research_simplified import hybrid_personal_core as daily
        class StopAtInventory(RuntimeError):pass
        source={'asset':'G18','period':'D1','frame':tk.TestKernel().fixture(),'captured_at':'2024-12-01T00:00:00+00:00','price_texts':['1.0000']}
        with patch.object(daily,'_calculate_bound',return_value=({},[])),patch.object(daily,'_compute',return_value=({},[])),patch.object(daily,'inventory_handoff',return_value=({},{})),patch.object(daily,'compile_inventory',side_effect=StopAtInventory) as hook:
            with self.assertRaises(StopAtInventory):daily.scan_scope(source,None)
        self.assertEqual(hook.call_args.kwargs,{'synthetic':False,'v2_neutral_density':True,'v2_role_conversion':True})
    def test_density_overlap_and_tie_do_not_skip_to_farther(self):
        d=gt.G12ReferenceTarget().unit('G1');d['conditional_plan']=build(d)
        def inventory(bounds,dup):
            raw=[];known=[]
            for n,b in enumerate([bounds]+([bounds]if dup else[])+[[104.,104.]]):
                m='horizontal' if n==len([bounds]+([bounds]if dup else[])) else'density';role='resistance'if m=='horizontal'else'both';ident='unit-'+str(n)
                raw.append({'method':m,'identity':ident,'bounds':b,'geometry':True,'role_state':'EXACT_CURRENT_VALID_RAW_ROLE','proved_role':role})
                known.append({'method':m,'identity':ident,'bounds':b,'role':role,'proof_id':str(n+1)*64,'role_scope':'CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL'if m=='horizontal'else NEUTRAL_SCOPE,'formal':None})
            return {'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':'D1','current_market_label':d['current_market_label'],'raw_geometry_in_memory':raw,'known_geometry':known,'source_frame_sha256':'fixed'}
        for bounds,dup in (([103.,103.5],True),([99.,103.],False)):
            out=calculate(d,inventory(bounds,dup))
            self.assertTrue(all(p['gross_scenario_RR'] is None for p in out['paths']))
            self.assertIsNone(out['global_first_obstacle']);self.assertFalse(out['score_authority'])
