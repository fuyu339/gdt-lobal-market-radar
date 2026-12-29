"""Fixed synthetic original E4 layout and per-entry owner obstacle evidence."""
import unittest
from copy import deepcopy
from tests.test_hybrid_conditional_plan import fixture
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_math import digest
from src.research_simplified.hybrid_known_seven_path_reference import calculate,compact_reference_inventory,verify_owner_reference
from src.research_simplified.hybrid_higher_obstacles import _path_references
from src.research_simplified.hybrid_phase_paired_report import _pa_e4_scenario_display

class PaE4EntryPriority(unittest.TestCase):
    def example(self,direction,overlap=False):
        d=fixture();sign=1 if direction=='long'else -1
        lo,hi=([99.1,101.] if sign==1 else [99.,100.9]);extreme=99. if sign==1 else 101.
        stop=extreme-sign*.2;role='support'if sign==1 else'resistance';now=d['B_nominal_observation']
        d.update(lane='SYNTHETIC_ONLY',direction=direction,origin_period='D1',execution_period='D1',position_type='horizontal',
            current_role_verified=True,original_role=role,instrument_id='SYNTHETIC_E4',layout_geometry_bounds=[lo,hi],
            conditional_model_protection=stop,reference_current_close=100.+3*sign,current_market_label=now)
        atoms=d['stage_proof_ownership']['atoms']
        def update(name,e):
            t=atoms[name][0];t['observation_material']['evidence']=e;t['observation']=digest(t['observation_material'])
        update('position_geometry',{'exact_origin_geometry':['D1','z','v',role,['prior'],lo.hex(),hi.hex()]})
        update('position_original_role',{'role':role})
        bar=(100.,104.,99.,103.) if sign==1 else (100.,101.,96.,97.)
        update('pa_standard_shape',{'bars':[[now,*[v.hex()for v in bar]]]})
        ref={'nominal_protection_valid':True,'conditional_model_protection':stop,'tick_basis':'EXPLICIT_CONDITIONAL_TICK',
             'conditional_target_buffer_basis':{'tick_size':.01,'atr_prior':2.,'target_buffer':.1}}
        update('protection_valid',ref);d['conditional_reference']=dict(ref)
        own=d['stage_proof_ownership'];own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
        far=100.+10*sign;near=100.+(4.01 if overlap else 106.-100.)*sign;opp='resistance'if sign==1 else'support'
        d['nearest_known_local_obstacle']=known_local_obstacle(rows=[dict(identity='far',geometry=True,anchor=True,role_verified=True,
             method='horizontal',stars=3,lower=far,upper=far,role=opp)],direction=direction,entry=d['reference_current_close'],atr=2.)
        d['conditional_plan']=build(d);raw=[];known=[]
        for ident,edge in [('far',far),('near',near)]:
            raw.append(dict(identity=ident,method='horizontal',bounds=[edge,edge],geometry=True,role_state='EXACT_CURRENT_VALID_RAW_ROLE',proved_role=opp))
            known.append(dict(identity=ident,method='horizontal',bounds=[edge,edge],role=opp,proof_id=('a'if ident=='far'else'b')*64,role_scope='CURRENT_CONDITIONAL_VALID_RAW_HORIZONTAL',formal=None))
        inv={'schema':'GDT_PRIVATE_SEVEN_OBSTACLE_INVENTORY_V1','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','score_authority':False,
             'actual_global_first_obstacle_verified':False,'snapshot_id':d['snapshot_id'],'instrument_id':d['instrument_id'],'period':'D1','current_market_label':now,'raw_geometry_in_memory':raw,'known_geometry':known,'source_frame_sha256':'fixed'}
        d['known_seven_path_reference']=calculate(d,inv);self.assertTrue(verify_owner_reference(d,compact_reference_inventory(inv),'fixed'))
        return d
    def test_e4_independent_stop_and_higher_precedence(self):
        for direction in ('long','short'):
            d=self.example(direction);p=d['conditional_plan'];local=_pa_e4_scenario_display(d,p)
            self.assertAlmostEqual(local['risk_distance'],5.11)
            self.assertAlmostEqual(local['gross_scenario_RR'],1.89/5.11)
            self.assertAlmostEqual(local['observed_close_conditioned_gross_RR'],5.89/5.11)
            sign=1 if direction=='long'else -1;edge=100.+5*sign
            h=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
            h['known_combined_layout_paths']=_path_references(d,[dict(role='resistance'if sign==1 else'support',period='W1',method='horizontal',bounds=[edge,edge])],h,'fixed')
            d['higher_obstacle_diagnostic']=h;combined=_pa_e4_scenario_display(d,p)
            self.assertAlmostEqual(combined['gross_scenario_RR'],.89/5.11)
            self.assertIsNone(combined['net_RR']);self.assertFalse(combined['score_authority'])
            print('PA_E4_ENTRY_PRECEDENCE',direction,round(local['observed_close_conditioned_gross_RR'],6),round(local['gross_scenario_RR'],6),round(combined['gross_scenario_RR'],6))
    def test_overlap_and_resealed_tamper_unknown(self):
        d=self.example('long',True);p=d['conditional_plan'];self.assertIsNone(_pa_e4_scenario_display(d,p)['gross_scenario_RR'])
        bad=self.example('short');r=bad['known_seven_path_reference'];next(x for x in r['paths'] if x['path']=='E2')['gross_scenario_RR']+=1
        r['reference_sha256']=digest({k:v for k,v in r.items()if k!='reference_sha256'})
        self.assertIsNone(_pa_e4_scenario_display(bad,bad['conditional_plan'])['gross_scenario_RR'])
        self.assertIsNone(_pa_e4_scenario_display({**d,'lane':'PRIVATE_CURRENT_PRODUCT'},p))
