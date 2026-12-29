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

class RetestOwnership(unittest.TestCase):
    def test_mirror_existing_replay_and_resealed_contradictions(self):
        for side in ('long','short'):
            bars=[(1.02,1.03,1.01,1.02)]*25+[(1.04,1.09,1.03,1.08),(1.045,1.09,1.04,1.075)]
            if side=='short':bars=[(2-o,2-l,2-h,2-c)for o,h,l,c in bars]
            f=pd.DataFrame(bars,columns=['open','high','low','close'],index=pd.date_range('2020-01-01',freq='D',periods=len(bars),tz='UTC')).assign(is_closed=True)
            bounds=(1.,1.05)if side=='long'else(.95,1.)
            ind=compute_indicators(f);name='SYNTHETIC_G3_V2'
            state=_replay(f,ind,freeze_idx=24,lower=bounds[0],upper=bounds[1],direction=side,instrument=name,timeframe='D1',tick=.0001)
            phase=_stage(state,side,len(f)-1);self.assertEqual((state['breakout_idx'],state['first_idx']),(25,26))
            d=detail(phase['strategy']);d.update(instrument_id=name,origin_period='D1',original_role='resistance' if side=='long' else 'support',B_nominal_observation=_stamp(f.index[25]),C_nominal_observation=_stamp(f.index[26]))
            # Bind the fixed synthetic role to the same identity ABI as the phase producer.
            scope=[name,'SYNTHETIC_FIXTURE','D1']
            lineage=digest(scope+['fixed_mock_role']);key=(lineage,'1',float(bounds[0]).hex(),float(bounds[1]).hex())
            d['structure_id']=digest(scope+[lineage,key])
            d['physical_id']=digest(scope+[lineage,key,d['B_nominal_observation'],'CURRENT_NOMINAL_A_B'])
            d['phase']=phase['phase'];d['candidate_id']=digest([d['physical_id'],phase['strategy'],phase['phase'],d['C_nominal_observation'] or d['B_nominal_observation']])
            d['stage_score_evidence']=build(candidate_id=d['candidate_id'],strategy=d['strategy'],row={'candidate_id':d['candidate_id'],'direction':side,'local_geometry':True},position_original_role=True,replay_state=state,phase=phase,current_close=float(f.close.iloc[-1]))
            atr=float(ind.atr20_prev.iloc[25]);b,_,_=buffers(name,'D1',.0001,atr)
            attach_ownership(d,source='SYNTHETIC_FIXTURE',frame_sha=_frame_digest(f)[1],zone_key=key,anchors=[_stamp(f.index[0])],origin_role_material={'mock':True,'role':d['original_role']},frame=f,signal_indices=(25,26),phase_material={**state,'breakout_bounds':list(bounds),'breakout_atr':atr,'breakout_buffer':b,'layout_basis':{'tick_size':.0001},'C_prefix_bounds':[list(bounds)]})
            def score(v):return atom(assess_detail(v),'c_first_independent_retest')
            self.assertGreater(score(d)['lower'],0)
            # The G3/G4 first retest cannot validate an unrelated A even
            # when both B and C identities are resealed consistently.
            for mutation in ('foreign_structure','foreign_frame','missing_role'):
                bad=deepcopy(d);own=bad['stage_proof_ownership']
                if mutation=='missing_role':own['atoms'].pop('position_original_role')
                else:
                    for name in ('breakout_valid','c_first_independent_retest'):
                        t=own['atoms'][name][0]
                        if mutation=='foreign_structure':t['subject_material']['identity'][-2]=['foreign_A']
                        else:t['observation_material']['source_frame_sha256']='f'*64
                        t['subject']=digest(t['subject_material']);t['observation']=digest(t['observation_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
                self.assertEqual(score(bad)['lower'],0,mutation)
            for key,val in [('prefix_closed',[False]),('prefix_bounds',[[1.5,1.8]]),('replayed_first_idx',25),('breakout_clock',_stamp(f.index[24])),('B_to_C_prefix',[])]:
                bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['c_first_independent_retest'][0]
                t['observation_material']['evidence'][key]=val;t['observation']=digest(t['observation_material'])
                o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
                self.assertEqual((score(bad)['state'],score(bad)['lower']),('UNKNOWN',0))
            bad=deepcopy(d);o=bad['stage_proof_ownership'];o['atoms'].pop('breakout_valid');o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
            self.assertEqual(score(bad)['lower'],0)

            # A self-consistently resealed claim of a later "first" retest
            # cannot ignore a prior qualifying reaction in its own prefix.
            bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['c_first_independent_retest'][0];e=t['observation_material']['evidence']
            earlier=deepcopy(e['B_to_C_prefix'][0]);earlier[0]=(f.index[25]+pd.Timedelta(hours=12)).isoformat()
            e['B_to_C_prefix'].insert(0,earlier);e['prefix_bounds'].insert(0,list(bounds));e['prefix_closed'].insert(0,True);e['replayed_first_idx']+=1
            t['observation']=digest(t['observation_material']);o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
            self.assertEqual(score(bad)['lower'],0)
