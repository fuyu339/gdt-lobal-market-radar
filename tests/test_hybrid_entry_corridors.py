"""Synthetic exact entry-specific obstacle envelopes; no protected data."""
import unittest
from tests import test_hybrid_g12_entry_priority as prior
from src.research_simplified.hybrid_seven_obstacle_inventory import entry_corridors
from src.research_simplified.hybrid_known_seven_path_reference import calculate
from src.research_simplified.hybrid_obstacle_corridor import make_graph
from src.production.structure.calculation import METHODS
from src.research_simplified.hybrid_math import digest

class EntryCorridorTest(unittest.TestCase):
    def test_each_mirrored_entry_exact_singleton_vs_unknown_continuation(self):
        for strategy in ('G1','G2'):
            d=prior.G12EntryPriority().example(strategy);sign=1 if strategy=='G1' else -1
            role='resistance' if sign==1 else 'support'
            # Every known role row is independently bound in the synthetic
            # inventory control. No source admission or formal role grant.
            target=100.+4*sign
            raw=[dict(identity='far',method='horizontal',bounds=[target,target],geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=role)]
            known=[dict(identity='far',method='horizontal',bounds=[target,target],role=role,proof_id='a'*64,
                        role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None)]
            def inventory(raw,complete=True):
                cov={m:dict(raw_geometry_universe_complete=complete or m!='gap',
                    raw_geometry_count=sum(r['method']==m for r in raw),
                    independent_geometry_anchor_count=sum(r['method']==m for r in raw))for m in METHODS}
                return {'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
                    'score_authority':False,'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],
                    'instrument_id':d['instrument_id'],'period':'D1','current_market_label':d['current_market_label'],
                    'source_frame_sha256':'fixed','current_previous_ATR20':2.,'raw_geometry_in_memory':raw,
                    'known_geometry':known,'per_method':cov,'conservative_graph_in_memory':make_graph('D1',2.,raw,complete)}
            iv=inventory(raw);r=calculate(d,iv);rows=entry_corridors(d,iv,r)
            self.assertEqual(len(rows),2)
            for x,p in zip(rows,r['paths'],strict=True):
                self.assertTrue(x['corridor']['local_corridor_closed'])
                self.assertAlmostEqual(x['local_conditional_gross_RR_floor'],p['gross_scenario_RR'])
                self.assertEqual(x['singleton_local_reference_target'],p['known_subset_buffered_target'])
                self.assertEqual(x['singleton_local_reference_gross_RR'],p['gross_scenario_RR'])
                self.assertIsNone(x['effective_target']);self.assertIsNone(x['net_RR']);self.assertFalse(x['score_authority'])
            # Unknown geometry connecting current known edge to another
            # earlier role component leaves singleton target UNKNOWN.
            # Exact geometry remains sufficient for a conservative floor.
            early=100.+2.5*sign
            raw2=raw+[dict(identity='possible',method='gap',bounds=[early,early],geometry=True,
                           role_state='NO_INDEPENDENT_CURRENT_ROLE_PROOF',proved_role=None)]
            v=inventory(raw2);rr=calculate(d,v);unknown=entry_corridors(d,v,rr)
            self.assertTrue(all(not x['corridor']['local_corridor_closed'] for x in unknown))
            self.assertTrue(all(x['singleton_local_reference_target']is None for x in unknown))
            self.assertTrue(all(x['local_conditional_gross_RR_floor']<y['local_conditional_gross_RR_floor']for x,y in zip(unknown,rows)))
            self.assertTrue(all(x['local_conditional_gross_RR_floor']>=0 for x in unknown))
            # Incomplete independent raw enumeration must not manufacture a floor.
            v=inventory(raw2,False);rr=calculate(d,v)
            missing=entry_corridors(d,v,rr)
            self.assertTrue(all(x['local_conditional_gross_RR_floor']is None and x['singleton_local_reference_target']is None for x in missing))
            bad=dict(r,source_frame_sha256='wrong');bad['reference_sha256']=digest({k:v for k,v in bad.items()if k!='reference_sha256'})
            with self.assertRaisesRegex(ValueError,'ENTRY_CORRIDOR_OWNER_REFERENCE_BINDING'):
                entry_corridors(d,iv,bad)
            print('ENTRY_CORRIDOR_CONDITIONAL_GROSS_FLOORS',strategy,
                  [round(x['local_conditional_gross_RR_floor'],6) for x in rows],
                  [round(x['local_conditional_gross_RR_floor'],6) for x in unknown])
