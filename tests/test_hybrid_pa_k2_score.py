import unittest
from copy import deepcopy
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_stage_score_v12 import assess_detail
from src.research_simplified.hybrid_math import digest
from tests.test_hybrid_current_kernel import TestKernel
from tests.test_hybrid_stage_score_v12 import atom

class PaK2Replay(unittest.TestCase):
    def test_native_h4_k2_and_resealed_tampering(self):
        f=TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1];iid='SYNTHETIC_H4_PA_UNIT';cap='2024-03-01T00:00:00+00:00';src='SYNTHETIC_FIXTURE'
        _,rows=_calculate_bound(f,iid,iid,src,cap,h,synthetic=True,period='H4',return_private_details=True,
                prefix_cache=PrefixCache(f,Scope(iid,src,'H4',cap,h)),tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        self.assertEqual(len(rows),24)
        for d in rows:
            self.assertGreater(atom(assess_detail(d),'pa_standard_shape')['lower'],0)
            for mutation in ('wrong_directional_shape','unclosed','wrong_label'):
                bad=deepcopy(d);own=bad['stage_proof_ownership'];t=own['atoms']['pa_standard_shape'][0];e=t['observation_material']['evidence']
                if mutation=='wrong_directional_shape':
                    row=e['bars'][-1];close=float.fromhex(row[-1])
                    row[1:]=[close.hex(),(close+1).hex(),(close-1).hex(),close.hex()]
                elif mutation=='unclosed':e['signal_closed'][-1]=False
                else:e['bars'][-1][0]='2024-01-01T00:00:00+00:00'
                t['observation']=digest(t['observation_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
                score=assess_detail(bad)
                for fact in ('pa_standard_shape','pa_shape_quality','pa_position_behavior','protection_valid'):
                    self.assertEqual(atom(score,fact)['lower'],0)
        print('PA_STANDARD_NATIVE_H4_POSITIVE',len(rows),'TAMPER_REJECT',3*len(rows))
        positives=[d for d in rows if d['stage_score_evidence']['facts']['pa_position_behavior']['state']=='TRUE']
        self.assertGreater(len(positives),0)
        for d in positives:
            self.assertGreater(atom(assess_detail(d),'pa_position_behavior')['lower'],0)
            for field,value in [('prior_ATR',1000.),('projected_zone_bounds',[[90.,90.]]),('bars',[]),('zone_response',False)]:
                bad=deepcopy(d);own=bad['stage_proof_ownership'];t=own['atoms']['pa_position_behavior'][0]
                t['observation_material']['evidence'][field]=value
                t['observation']=digest(t['observation_material']);own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
                a=atom(assess_detail(bad),'pa_position_behavior')
                self.assertEqual((a['state'],a['lower']),('UNKNOWN',0))
            bad=deepcopy(d);own=bad['stage_proof_ownership']
            # Both hashed tokens agree, but the frozen threshold is not met.
            for name,field in [('pa_position_behavior','prior_ATR'),('pa_standard_shape','signal_atr_prior')]:
                t=own['atoms'][name][0];t['observation_material']['evidence'][field]=1000.
                t['observation']=digest(t['observation_material'])
            own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
            self.assertEqual(atom(assess_detail(bad),'pa_position_behavior')['lower'],0)
        shape_positive=[d for d in rows if atom(assess_detail(d),'pa_shape_quality')['lower']>0]
        self.assertGreater(len(shape_positive),0)
        checked=0
        for d in shape_positive:
            for tok in d['stage_proof_ownership']['atoms']['pa_shape_quality']:
                bad=deepcopy(d);own=bad['stage_proof_ownership']
                t=next(t for t in own['atoms']['pa_shape_quality'] if t['kind']==tok['kind'])
                proof=t['observation_material']['evidence']
                proof['pattern_extent']+=1
                t['observation']=digest(t['observation_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
                self.assertEqual(atom(assess_detail(bad),'pa_shape_quality')['lower'],0)
                checked+=1
        print('PA_K13_NATIVE_H4_POSITIVE',len(shape_positive),'TAMPER_REJECT',checked)
        print('PA_K2_NATIVE_H4_POSITIVE',len(positives),'TAMPER_REJECT',5*len(positives))

    def test_native_pa_signal_identity_cannot_borrow_clock_direction_frame(self):
        f=TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1];iid='SYNTHETIC_H4_PA_UNIT';cap='2024-03-01T00:00:00+00:00';src='SYNTHETIC_FIXTURE'
        _,rows=_calculate_bound(f,iid,iid,src,cap,h,synthetic=True,period='H4',return_private_details=True,
                prefix_cache=PrefixCache(f,Scope(iid,src,'H4',cap,h)),tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        self.assertEqual(len(rows),24)
        for d in rows:
            self.assertGreater(atom(assess_detail(d),'pa_standard_shape')['lower'],0)
            for mutation in ('wrong_subject_clock','wrong_subject_direction','wrong_frame','missing_geometry'):
                bad=deepcopy(d);own=bad['stage_proof_ownership']
                for name in ('pa_standard_shape','pa_shape_quality','pa_position_behavior','protection_valid'):
                    for t in own['atoms'].get(name,[]):
                        identity=t['subject_material']['identity']
                        if mutation=='wrong_subject_clock':identity[3]=['2024-01-01T00:00:00+00:00']
                        elif mutation=='wrong_subject_direction':identity[4]='short' if d['direction']=='long' else 'long'
                        elif mutation=='wrong_frame':t['observation_material']['source_frame_sha256']='f'*64
                        t['subject']=digest(t['subject_material']);t['observation']=digest(t['observation_material'])
                if mutation=='missing_geometry':own['atoms'].pop('position_geometry')
                own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
                result=assess_detail(bad)
                for name in ('pa_standard_shape','pa_shape_quality','pa_position_behavior','protection_valid'):
                    self.assertEqual(atom(result,name)['lower'],0,mutation)


    def test_pa_zone_dependent_proofs_cannot_borrow_another_geometry(self):
        f=TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1];iid='SYNTHETIC_H4_PA_UNIT';cap='2024-03-01T00:00:00+00:00';src='SYNTHETIC_FIXTURE'
        _,rows=_calculate_bound(f,iid,iid,src,cap,h,synthetic=True,period='H4',return_private_details=True,
                prefix_cache=PrefixCache(f,Scope(iid,src,'H4',cap,h)),tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        counts={}
        for name in ('pa_position_behavior','protection_valid'):
            valid=[d for d in rows if atom(assess_detail(d),name)['lower']>0]
            self.assertTrue(valid,name)
            counts[name]=len(valid)
            for d in valid:
                q=deepcopy(d);own=q['stage_proof_ownership'];t=own['atoms'][name][0]
                t['subject_material']['identity'][-1]=['unrelated_geometry']
                t['subject']=digest(t['subject_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
                self.assertEqual(atom(assess_detail(q),name)['lower'],0,name)
        print('PA_EXACT_ZONE_DEPENDENT_PROOFS',counts)
