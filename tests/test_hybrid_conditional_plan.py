import unittest
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_math import digest
def fixture(strategy='PA'):
    d={'candidate_id':'c','snapshot_id':'s','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED','actual_order':False,
       'strategy':strategy,'direction':'long','layout_geometry_bounds':[99.,101.],'conditional_model_protection':98.,
       'B_nominal_observation':'2024-01-02T00:00:00+00:00','C_nominal_observation':None}
    atoms={}
    def add(name,kind,e):
        sm={'source':['SYNTHETIC','SYNTHETIC_ONLY','D1'],'identity':'fixture'};om={'source_frame_sha256':'fixed','evidence':e}
        atoms[name]=[{'kind':kind,'subject':digest(sm),'observation':digest(om),'subject_material':sm,'observation_material':om}]
    add('position_geometry','POSITION_RAW_GEOMETRY',{'bounds':[99.,101.]});add('position_original_role','POSITION_ORIGINAL_ROLE',{'role':'support'})
    if strategy=='PA':
        add('pa_standard_shape','PA_STANDARD_PATTERN',{'bars':[['2024-01-02T00:00:00+00:00',*[x.hex()for x in (100.,104.,99.,103.)]]]})
        add('protection_valid','CONDITIONAL_PA_PROTECTION',{'nominal_protection_valid':True,'conditional_model_protection':98.})
    elif strategy=='G1':
        d.update(execution_period='D1',origin_period='D1')
        add('g12_approach','G12_APPROACH_GATE',{'approach':True})
        d['conditional_model_protection']=None
        d['conditional_reference']={'prospective_layout':{'scope':'G12_PROSPECTIVE_GEOMETRIC_BOUNDARY_ONLY','conditional_layout':[99.,101.],'provisional_buffered_boundary':98.8,'score_authority':False,'actual_trigger_protection':None}}
    else:
        add('breakout_valid','G_BREAKOUT_B',{'breakout':True});add('protection_valid','CONDITIONAL_G_BREAKOUT_PROTECTION',{'frozen_model_stop':98.})
    payload={'schema':'GDT_STAGE_PROOF_OWNERSHIP_V1','candidate_id':'c','snapshot_id':'s','atoms':atoms}
    d['stage_proof_ownership']={**payload,'ownership_sha256':digest(payload)}
    return d
class ConditionalPlanTest(unittest.TestCase):
    def test_pa_original_limit_paths_and_risk(self):
        d=fixture();p=build(d);self.assertEqual([x['path']for x in p['reference_entry_paths']],['E5','E6','E7'])
        for x,q in zip(p['reference_entry_paths'],(.382,.5,.618)):self.assertAlmostEqual(x['reference_price'],104.-5*q)
        self.assertAlmostEqual(p['conditional_risk_distance_range'][0],104-5*.618-98.)
        self.assertIsNone(p['effective_target']);self.assertIsNone(p['reference_RR']);self.assertFalse(p['score_authority'])
        d['stage_proof_ownership']['candidate_id']='wrong';self.assertEqual(build(d)['reference_entry_paths'],[])
    def test_e2_same_event_tick_long_short_and_tamper(self):
        for direction in ('long','short'):
            d=fixture();d['direction']=direction
            # Mirror all prices about 100, preserving ordered extrema.
            stop=98. if direction=='long'else 102.
            d['conditional_model_protection']=stop
            owner=d['stage_proof_ownership'];atom=owner['atoms']['protection_valid'][0];ev=atom['observation_material']['evidence']
            ev.update(conditional_model_protection=stop,tick_basis='EXPLICIT_CONDITIONAL_TICK',
                conditional_target_buffer_basis={'tick_size':.01,'atr_prior':2.,'target_buffer':.1})
            d['conditional_reference']=dict(ev);atom['observation']=digest(atom['observation_material'])
            if direction=='short':
                pa=owner['atoms']['pa_standard_shape'][0];pa['observation_material']['evidence']['bars'][0][1:]=[x.hex()for x in (100.,101.,96.,97.)]
                pa['observation']=digest(pa['observation_material'])
            owner['ownership_sha256']=digest({k:v for k,v in owner.items()if k!='ownership_sha256'})
            d['reference_current_close']=103. if direction=='long'else 97.
            target_edge=110. if direction=='long'else 90.
            d['nearest_known_local_obstacle']=known_local_obstacle(rows=[{
                'identity':'synthetic-mirror-edge','geometry':True,'anchor':True,'role_verified':True,
                'method':'horizontal','stars':3,'lower':target_edge,'upper':target_edge,
                'role':'resistance'if direction=='long'else'support'}],
                direction=direction,entry=d['reference_current_close'],atr=2.)
            ref=build(d);e2=next(x for x in ref['reference_entry_paths']if x['path']=='E2')
            self.assertAlmostEqual(e2['reference_price'],104.01 if direction=='long'else 95.99)
            self.assertAlmostEqual(e2['conditional_risk_distance'],6.01)
            self.assertEqual(e2['condition'],'FUTURE_BREAKOUT_TOUCH_AFTER_SIGNAL_CLOSE')
            self.assertIsNone(e2['actual_fill']);self.assertIsNone(ref['reference_RR']);self.assertFalse(ref['score_authority'])
            e2_rr=next(x for x in ref['conditional_local_target_scenarios']if x['path']=='E2')
            self.assertAlmostEqual(e2_rr['known_subset_buffered_target'],109.9 if direction=='long'else 90.1)
            self.assertAlmostEqual(e2_rr['gross_scenario_RR'],5.89/6.01)
            self.assertIsNone(e2_rr['net_RR']);self.assertFalse(e2_rr['score_authority'])
            oco=ref['conditional_pa_oco_observations']
            self.assertEqual([v['path'] for v in oco],['E8_E5','E8_E6','E8_E7'])
            self.assertEqual(len(ref['reference_entry_paths']),4)
            for v,other in zip(oco,ref['reference_entry_paths'][:3]):
                self.assertEqual(v['constituent_paths'],['E2',other['path']])
                self.assertEqual(v['exclusive_reference_risk_range'],sorted([e2['conditional_risk_distance'],other['conditional_risk_distance']]))
                rr=next((x for x in ref['conditional_local_target_scenarios']if x['path']==other['path']),None)
                self.assertEqual(v['conditional_local_gross_RR_range'],None if rr is None else sorted([e2_rr['gross_scenario_RR'],rr['gross_scenario_RR']]))
                self.assertIsNone(v['first_trigger']);self.assertFalse(v['actual_order']);self.assertIsNone(v['actual_fill'])
                self.assertIsNone(v['effective_target']);self.assertIsNone(v['net_RR']);self.assertFalse(v['score_authority'])
            d['nearest_known_local_obstacle']=None
            self.assertTrue(all(x['conditional_local_gross_RR_range'] is None for x in build(d)['conditional_pa_oco_observations']))
            d['conditional_reference']['tick_basis']='UNKNOWN'
            self.assertNotIn('E2',[x['path']for x in build(d)['reference_entry_paths']])
            self.assertNotIn('conditional_pa_oco_observations',build(d))
    def test_g12_watch_and_g56_no_future_fill(self):
        a=build(fixture('G1'));self.assertIsNone(a['conditional_model_protection']);self.assertIsNone(a['conditional_risk_distance_range']);self.assertAlmostEqual(a['provisional_watch_distance_range'][0],.2)
        b=build(fixture('G5'));self.assertEqual(b['conditional_risk_distance_range'],[1.,3.]);self.assertEqual(b['reference_entry_paths'],[]);self.assertIsNone(b['actual_entry'])
    def test_g12_scope_missing_or_h4_stays_unknown(self):
        for change in ({'execution_period':None},{'origin_period':None},{'execution_period':'H4'},{'origin_period':'W1'}):
            d=fixture('G1');d.update(change)
            p=build(d)
            self.assertIsNone(p['provisional_watch_distance_range'])
            self.assertIsNone(p['reference_RR'])
            self.assertFalse(p['score_authority'])
    def test_known_local_obstacle_does_not_skip_unknown(self):
        r=lambda id,lo,hi,valid:dict(identity=id,geometry=True,anchor=True,role_verified=valid,role='resistance',method='horizontal',stars=3,lower=lo,upper=hi)
        p=known_local_obstacle(rows=[r('unknown',101.,102.,None),r('known',103.,104.,True)],direction='long',entry=100.,atr=2.)
        self.assertEqual(p['nearest_known_edge'],103.);self.assertTrue(p['unreviewed_nearer_possible']);self.assertIsNone(p['global_first_obstacle'])
        x=known_local_obstacle(rows=[r('overlap',99.,101.,True)],direction='long',entry=100.,atr=2.)
        self.assertIsNone(x['nearest_known_edge']);self.assertEqual(x['status'],'OVERLAPPING_KNOWN_LOCAL_OBSTACLE')
if __name__=='__main__':unittest.main()
