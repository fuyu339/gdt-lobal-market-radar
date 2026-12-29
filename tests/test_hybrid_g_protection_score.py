import unittest
from copy import deepcopy
import pandas as pd
from src.indicators import compute_indicators
from src.production.g import buffers
from src.research_simplified.hybrid_stage_evidence import build,attach_ownership
from src.research_simplified.hybrid_stage_score_v12 import assess_detail
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_math import _replay,_stage,_stamp,digest
from tests.test_hybrid_stage_score import detail
from tests.test_hybrid_stage_score_v12 import atom

class ProtectionOwnership(unittest.TestCase):
    def test_all_four_fixed_mirror_prefix_and_stop(self):
        for side in ('long','short'):
            bars=[(1.02,1.03,1.01,1.02)]*25+[(1.04,1.09,1.03,1.08),(1.045,1.09,1.04,1.075),(1.07,1.09,1.06,1.08)]
            if side=='short':bars=[(2-o,2-l,2-h,2-c)for o,h,l,c in bars]
            full=pd.DataFrame(bars,columns=['open','high','low','close'],index=pd.date_range('2020-01-01',freq='D',periods=len(bars),tz='UTC')).assign(is_closed=True)
            bounds=(1.,1.05)if side=='long'else(.95,1.)
            for size in (26,27,28):
                f=full.iloc[:size];ind=compute_indicators(f);name='SYNTHETIC_G3_V2'
                state=_replay(f,ind,freeze_idx=24,lower=bounds[0],upper=bounds[1],direction=side,instrument=name,timeframe='D1',tick=.0001)
                phase=_stage(state,side,len(f)-1);d=detail(phase['strategy']);ci=state['first_idx'];bi=state['breakout_idx']
                d.update(instrument_id=name,origin_period='D1',original_role='resistance' if side=='long' else 'support',B_nominal_observation=_stamp(f.index[bi]),C_nominal_observation=None if ci is None else _stamp(f.index[ci]),reference_current_close=float(f.close.iloc[-1]),current_market_label=_stamp(f.index[-1]),conditional_model_protection=state['stop'],layout_geometry_bounds=list(bounds))
                # Bind the fixed synthetic role to the same identity ABI as the phase producer.
                scope=[name,'SYNTHETIC_FIXTURE','D1']
                lineage=digest(scope+['fixed_mock_role']);key=(lineage,'1',float(bounds[0]).hex(),float(bounds[1]).hex())
                d['structure_id']=digest(scope+[lineage,key])
                d['physical_id']=digest(scope+[lineage,key,d['B_nominal_observation'],'CURRENT_NOMINAL_A_B'])
                d['phase']=phase['phase'];d['candidate_id']=digest([d['physical_id'],phase['strategy'],phase['phase'],d['C_nominal_observation'] or d['B_nominal_observation']])
                d['stage_score_evidence']=build(candidate_id=d['candidate_id'],strategy=d['strategy'],row={'candidate_id':d['candidate_id'],'direction':side,'local_geometry':True},position_original_role=True,replay_state=state,phase=phase,current_close=float(f.close.iloc[-1]))
                atr=float(ind.atr20_prev.iloc[bi]);buf,_,_=buffers(name,'D1',.0001,atr)
                attach_ownership(d,source='SYNTHETIC_FIXTURE',frame_sha=_frame_digest(f)[1],zone_key=key,anchors=[_stamp(f.index[0])],origin_role_material={'mock':True,'role':d['original_role']},frame=f,signal_indices=(bi,) if ci is None else (bi,ci),phase_material={**state,'breakout_bounds':list(bounds),'breakout_atr':atr,'breakout_buffer':buf,'layout_basis':{'tick_size':.0001},'C_prefix_bounds':None if ci is None else [list(bounds)]*(ci-bi),'protection_prefix_bounds':[list(bounds)]*(size-1-bi),'nominal_lifecycle':{'phase_age':phase['age']}})
                def score(v):return atom(assess_detail(v),'protection_valid')
                self.assertGreater(score(d)['lower'],0)
                controls=[('frozen_model_stop',state['stop']+.001),('evaluation_clock','2020-01-01T00:00:00+00:00'),('nominal_lifecycle',{'phase_age':6}),('current_close',1.01),('post_B_prefix',None),('prefix_bounds',None)]
                for k,v in controls:
                    bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['protection_valid'][0]
                    t['observation_material']['evidence'][k]=v;t['observation']=digest(t['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
                    self.assertEqual((score(bad)['state'],score(bad)['lower']),('UNKNOWN',0))
                if size==26:
                    bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['protection_valid'][0];e=t['observation_material']['evidence']
                    row=full.iloc[26];clock=_stamp(full.index[26]);close=float(row.close)
                    e.update(post_B_prefix=[[clock,*[float(row[k]).hex()for k in ('open','high','low','close')]]],prefix_bounds=[list(bounds)],prefix_closed=[True],evaluation_clock=clock,current_close=close,nominal_lifecycle={'phase_age':1})
                    bad.update(reference_current_close=close,current_market_label=clock)
                    t['observation']=digest(t['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
                    self.assertEqual(score(bad)['lower'],0)
                if size==28:
                    bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['protection_valid'][0];e=t['observation_material']['evidence']
                    e['post_B_prefix'][-1][3 if side=='long' else 2]=float(state['stop']).hex()
                    t['observation']=digest(t['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
                    self.assertEqual(score(bad)['lower'],0)

    def test_dynamic_owner_existing_g5_protection(self):
        from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
        _,rows=TestDynamicState().run_unit()
        self.assertEqual(len(rows),1)
        self.assertGreater(atom(assess_detail(rows[0]),'protection_valid')['lower'],0)
