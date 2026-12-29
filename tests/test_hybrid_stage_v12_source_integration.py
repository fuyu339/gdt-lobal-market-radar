import unittest
from math import sin,cos
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _frame_digest,_calculate_bound
from src.research_simplified.hybrid_stage_score_v12 import assess_detail

class TestSourceGateIntegration(unittest.TestCase):
    def test_source_generated_g12_proofs_score_same_event(self):
        rows=[]
        for i in range(250):
            c=100+sin(i/5)*3+i/100;o=c+cos(i/3)*.1
            rows.append([o,max(c,o)+.5,min(c,o)-.5,c,True])
        f=pd.DataFrame(rows,index=pd.date_range('2024-01-01',periods=250,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f)
        _,details=_calculate_bound(f,'SYNTHETIC_OWNERSHIP','SYNTHETIC_OWNERSHIP','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',h,synthetic=True,return_private_details=True)
        self.assertEqual(len(details),10)
        for d in details:
            r=assess_detail(d);ledger=r['positive_atom_proof_ledger']
            self.assertEqual(r['candidate_id'],d['candidate_id'])
            self.assertEqual(r['ownership_status'],'OWNERSHIP_RECEIPT_BOUND')
            for fact in ('position_geometry','position_independent_anchor','position_original_role','position_timeframe_quality','g12_approach','g12_proximity_quality'):
                self.assertEqual(ledger[fact]['status'],'PROVED_DISTINCT',fact)
            self.assertFalse(r['raw_proof_material_returned'])
            # The verified original role cannot belong to a different
            # geometry or source frame while this candidate retains A.
            from copy import deepcopy
            from src.research_simplified.hybrid_math import digest
            from tests.test_hybrid_stage_score_v12 import atom
            for mutation in ('role_structure','role_frame','missing_geometry','opposite_role'):
                bad=deepcopy(d);own=bad['stage_proof_ownership']
                t=next(t for t in own['atoms']['position_original_role'] if t['kind']=='POSITION_ORIGINAL_ROLE')
                if mutation=='role_structure':t['subject_material']['identity'][-1]=['unrelated_role']
                elif mutation=='role_frame':t['observation_material']['source_frame_sha256']='f'*64
                elif mutation=='missing_geometry':own['atoms'].pop('position_geometry')
                else:t['observation_material']['evidence']['role']='resistance' if d['original_role']=='support' else 'support'
                t['subject']=digest(t['subject_material']);t['observation']=digest(t['observation_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
                self.assertEqual(atom(assess_detail(bad),'position_original_role')['lower'],0,mutation)
            # A resealed anchor set must still identify this exact geometry
            # and retain the independent original anchor observations.
            from copy import deepcopy
            from src.research_simplified.hybrid_math import digest
            for mutation in ('duplicate_anchor','arbitrary_anchor','different_structure','different_frame','missing_geometry'):
                bad=deepcopy(d);own=bad['stage_proof_ownership'];tok=own['atoms']['position_independent_anchor'][0]
                labels=tok['observation_material']['evidence']['anchor_labels']
                if mutation=='duplicate_anchor':labels[1]=labels[0]
                elif mutation=='arbitrary_anchor':labels[0]='2024-01-01T00:00:00+00:00'
                elif mutation=='different_structure':
                    tok['subject_material']['identity'].append('different_structure')
                    tok['subject']=digest(tok['subject_material'])
                elif mutation=='different_frame':tok['observation_material']['source_frame_sha256']='f'*64
                else:own['atoms'].pop('position_geometry')
                tok['observation']=digest(tok['observation_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
                result=assess_detail(bad)
                anchor=next(g['atoms']['position_independent_anchor'] for g in result['components'].values() if 'position_independent_anchor' in g['atoms'])
                self.assertEqual(anchor['lower'],0,mutation)
            # Timeframe metadata does not independently establish the
            # original role whose quality is being rated.
            from copy import deepcopy
            from src.research_simplified.hybrid_math import digest
            def period_score(item):
                return next(g['atoms']['position_timeframe_quality'] for g in assess_detail(item)['components'].values() if 'position_timeframe_quality' in g['atoms'])
            self.assertGreater(period_score(d)['lower'],0)
            for mutation in ('missing_role','wrong_period','different_role_subject','different_frame'):
                bad=deepcopy(d);own=bad['stage_proof_ownership'];tok=own['atoms']['position_timeframe_quality'][0]
                if mutation=='missing_role':own['atoms'].pop('position_original_role')
                elif mutation=='wrong_period':tok['observation_material']['evidence']['origin_period']='MN'
                elif mutation=='different_role_subject':
                    tok['subject_material']['identity'].append('different_structure')
                    tok['subject']=digest(tok['subject_material'])
                else:tok['observation_material']['source_frame_sha256']='f'*64
                tok['observation']=digest(tok['observation_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
                self.assertEqual(period_score(bad)['lower'],0,mutation)
            # Changing a measured fact while preserving original canonical
            # distance proof cannot expand the reliable score. The producer
            # and independent ownership gate both replay the unchanged scale.
            from copy import deepcopy
            from src.research_simplified.hybrid_math import digest
            def prox(score):
                return next(g['atoms']['g12_proximity_quality'] for g in score['components'].values() if 'g12_proximity_quality' in g['atoms'])
            original=prox(r)
            from src.research_simplified.hybrid_stage_score_v11 import assess_detail as prior_assess
            self.assertEqual(original,prox(prior_assess(d)))
            self.assertGreater(original['lower'],0)
            self.assertLess(original['lower'],original['weight'])
            bad=deepcopy(d)
            bad['stage_score_evidence']['facts']['g12_proximity_quality']['value']=1.
            rejected=assess_detail(bad)
            self.assertEqual(prox(rejected)['lower'],0)
            self.assertEqual(prox(rejected)['basis'],'OWNERSHIP_G12_PROXIMITY_MEASUREMENT_MISMATCH')
            # Even a self-consistently resealed transport missing the
            # measured distance cannot award lower points.
            bad=deepcopy(d)
            own=bad['stage_proof_ownership'];tok=own['atoms']['g12_proximity_quality'][0]
            tok['observation_material']['evidence'].pop('distance_pct')
            tok['observation']=digest(tok['observation_material'])
            own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
            rejected=assess_detail(bad)
            self.assertEqual(prox(rejected)['lower'],0)
            self.assertEqual(prox(rejected)['basis'],'OWNERSHIP_G12_PROXIMITY_MATERIAL')

    def test_g12_geometry_cannot_be_reassigned_to_other_candidate(self):
        from copy import deepcopy
        from src.research_simplified.hybrid_math import digest
        rows=[]
        for i in range(250):
            c=100+sin(i/5)*3+i/100;o=c+cos(i/3)*.1
            rows.append([o,max(c,o)+.5,min(c,o)-.5,c,True])
        f=pd.DataFrame(rows,index=pd.date_range('2024-01-01',periods=250,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f)
        _,details=_calculate_bound(f,'SYNTHETIC_OWNERSHIP','SYNTHETIC_OWNERSHIP','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',h,synthetic=True,return_private_details=True)
        def atom(r,name):return next(g['atoms'][name] for g in r['components'].values() if name in g['atoms'])
        for d in details:
            self.assertGreater(atom(assess_detail(d),'position_geometry')['lower'],0)
            for field in ('structure_id','physical_id'):
                bad=deepcopy(d);bad[field]='f'*64
                r=assess_detail(bad)
                for name in ('position_geometry','position_original_role','position_independent_anchor','position_timeframe_quality','g12_approach','g12_proximity_quality'):
                    self.assertEqual(atom(r,name)['lower'],0,(field,name))

    def test_g12_approach_event_cannot_borrow_other_structure_or_clock(self):
        from copy import deepcopy
        from src.research_simplified.hybrid_math import digest
        rows=[]
        for i in range(250):
            c=100+sin(i/5)*3+i/100;o=c+cos(i/3)*.1
            rows.append([o,max(c,o)+.5,min(c,o)-.5,c,True])
        f=pd.DataFrame(rows,index=pd.date_range('2024-01-01',periods=250,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f)
        _,details=_calculate_bound(f,'SYNTHETIC_OWNERSHIP','SYNTHETIC_OWNERSHIP','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',h,synthetic=True,return_private_details=True)
        self.assertEqual(len(details),10)
        def atom(r,name):return next(g['atoms'][name] for g in r['components'].values() if name in g['atoms'])
        for d in details:
            for name in ('g12_approach','g12_proximity_quality'):
                self.assertGreater(atom(assess_detail(d),name)['lower'],0)
            for mutation in ('structure','clock','direction','frame','missing_geometry'):
                with self.subTest(candidate=d['candidate_id'],mutation=mutation):
                    bad=deepcopy(d);own=bad['stage_proof_ownership']
                    for name in ('g12_approach','g12_proximity_quality'):
                        t=own['atoms'][name][0];sm=t['subject_material'];om=t['observation_material']
                        if mutation=='structure':sm['identity'][-1]=['different_geometry']
                        elif mutation=='clock':sm['identity'][-3]=['2024-01-01T00:00:00+00:00']
                        elif mutation=='direction':sm['identity'][-2]='short' if d['direction']=='long' else 'long'
                        elif mutation=='frame':om['source_frame_sha256']='f'*64
                        t['subject']=digest(sm);t['observation']=digest(om)
                    if mutation=='missing_geometry':own['atoms'].pop('position_geometry')
                    own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
                    r=assess_detail(bad)
                    for name in ('g12_approach','g12_proximity_quality'):
                        self.assertEqual(atom(r,name)['lower'],0,mutation)

    def test_g12_resealed_false_touch_and_adverse_score_rejected(self):
        from copy import deepcopy
        from src.research_simplified.hybrid_math import digest
        rows=[]
        for i in range(250):
            c=100+sin(i/5)*3+i/100;o=c+cos(i/3)*.1
            rows.append([o,max(c,o)+.5,min(c,o)-.5,c,True])
        f=pd.DataFrame(rows,index=pd.date_range('2024-01-01',periods=250,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f)
        _,details=_calculate_bound(f,'SYNTHETIC_OWNERSHIP','SYNTHETIC_OWNERSHIP','SYNTHETIC_FIXTURE','2024-12-01T00:00:00+00:00',h,synthetic=True,return_private_details=True)
        def atom(r,name):return next(g['atoms'][name] for g in r['components'].values() if name in g['atoms'])
        # Alter both fact and proximity token to claim a touch; original
        # observed bar and zone remain unchanged.
        for d in details:
            bad=deepcopy(d);own=bad['stage_proof_ownership'];tok=own['atoms']['g12_proximity_quality'][0]
            tok['observation_material']['evidence'].update(distance_pct=0.,distance_atr=0.,bar_touches=True)
            tok['observation']=digest(tok['observation_material'])
            own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
            bad['stage_score_evidence']['facts']['g12_proximity_quality']['value']=1.
            self.assertEqual(atom(assess_detail(bad),'g12_proximity_quality')['lower'],0)
            bad=deepcopy(d);own=bad['stage_proof_ownership'];tok=own['atoms']['g12_approach'][0]
            lo,hi=bad['layout_geometry_bounds']
            close=lo*.99 if d['direction']=='long' else hi*1.01
            row=tok['observation_material']['evidence']['current_bar'][0]
            row[1:]=[close.hex()]*4;bad['reference_current_close']=close
            tok['observation']=digest(tok['observation_material'])
            own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
            r=assess_detail(bad)
            self.assertEqual(atom(r,'g12_approach')['lower'],0)
            self.assertEqual(atom(r,'g12_proximity_quality')['lower'],0)

    def test_g5_existing_mock_role_replay_source_gate(self):
        from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
        # Existing exact synthetic state control; original upstream role is
        # explicitly mocked, no market positive or new waveform.
        _,details=TestDynamicState().run_unit()
        self.assertEqual(len(details),1)
        d=details[0];self.assertEqual(d['strategy'],'G5')
        r=assess_detail(d);ledger=r['positive_atom_proof_ledger']
        self.assertEqual(ledger['breakout_valid']['status'],'PROVED_DISTINCT')
        self.assertNotIn('c_first_independent_retest',ledger)
        self.assertEqual(r['threshold'],60)
        from copy import deepcopy
        from src.research_simplified.hybrid_math import digest
        def bscore(result):
            return result['components']['breakout']['atoms']['breakout_valid']
        self.assertGreater(bscore(r)['lower'],0)
        # Source-generated fixed G5, same B and no C. A resealed receipt
        # cannot award B for a close inside the boundary or altered gate.
        for field,value in [('breakout_boundary',[102.,102.]),('original_buffer',.00001),('tick_size',None),('breakout_bar',None),('breakout_closed',False),('breakout_closed',1),('breakout_closed',None)]:
            bad=deepcopy(d);own=bad['stage_proof_ownership'];t=own['atoms']['breakout_valid'][0]
            t['observation_material']['evidence'][field]=value
            t['observation']=digest(t['observation_material'])
            own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
            a=bscore(assess_detail(bad))
            self.assertEqual((a['state'],a['lower']),('UNKNOWN',0))
            self.assertEqual(a['basis'],'OWNERSHIP_G_BREAKOUT_REPLAY_MISMATCH')

    def test_g5_phase_geometry_cannot_borrow_candidate_identity(self):
        from copy import deepcopy
        from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
        from src.research_simplified.hybrid_math import digest
        from tests.test_hybrid_stage_score_v12 import atom
        _,details=TestDynamicState().run_unit()
        d=details[0]
        facts=('position_geometry','position_original_role','position_independent_anchor',
               'position_timeframe_quality','breakout_valid','protection_valid','future_layout_geometry')
        valid=assess_detail(d)
        for fact in facts:
            self.assertGreater(atom(valid,fact)['lower'],0,fact)
        for field in ('physical_id','structure_id','candidate_id'):
            with self.subTest(field=field):
                bad=deepcopy(d);bad[field]='f'*64
                own=bad['stage_proof_ownership']
                if field=='candidate_id':
                    own[field]=bad[field]
                    bad['stage_score_evidence'][field]=bad[field]
                own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
                result=assess_detail(bad)
                for fact in facts:
                    self.assertEqual(atom(result,fact)['lower'],0,(field,fact))

    def test_g5_breakout_and_protection_cannot_borrow_role_event(self):
        from copy import deepcopy
        from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState
        from src.research_simplified.hybrid_math import digest
        from tests.test_hybrid_stage_score_v12 import atom
        _,details=TestDynamicState().run_unit()
        d=details[0]
        for fact in ('breakout_valid','protection_valid'):
            self.assertGreater(atom(assess_detail(d),fact)['lower'],0)
        for mutation in ('borrowed_structure','borrowed_frame','missing_role'):
            with self.subTest(mutation=mutation):
                bad=deepcopy(d);own=bad['stage_proof_ownership']
                if mutation=='missing_role':
                    own['atoms'].pop('position_original_role')
                else:
                    for fact in ('breakout_valid','protection_valid'):
                        t=own['atoms'][fact][0]
                        if mutation=='borrowed_structure':
                            t['subject_material']['identity'][-2]=['unrelated_role']
                        else:
                            t['observation_material']['source_frame_sha256']='f'*64
                        t['subject']=digest(t['subject_material']);t['observation']=digest(t['observation_material'])
                own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
                for fact in ('breakout_valid','protection_valid'):
                    self.assertEqual(atom(assess_detail(bad),fact)['lower'],0,mutation)

    def test_source_side_pa_and_g34_fact_contract(self):
        from src.research_simplified.hybrid_stage_evidence import build,attach_ownership
        from tests.test_hybrid_stage_score import detail
        # Explicit synthetic source ABI unit, not pattern/role science:
        # passing a mocked established phase into the producer tests gate
        # transport only. No new positive market fixture is manufactured.
        f=pd.DataFrame([[100.,101.,99.,100.2,True]]*24,index=pd.date_range('2024-01-01',periods=24,tz='UTC'),columns=['open','high','low','close','is_closed'])
        f.iloc[-1]=[100.,100.5,94.,100.2,True]
        _,h=_frame_digest(f)
        for method in ('PA','G3'):
            d=detail(method);d.update(instrument_id='SYNTHETIC_STAGE_SOURCE',origin_period='D1',B_nominal_observation=f.index[-1].isoformat(),current_market_label=f.index[-1].isoformat(),reference_current_close=100.2)
            row={'candidate_id':d['candidate_id'],'local_geometry':True,'independent_anchor':True,'direction':'long','quality_checks':{'K1':True,'K2':False,'K3':True}}
            phase={'breakout_idx':20,'first_idx':22,'status':'ACTIVE','stop':98.}
            d['stage_score_evidence']=build(candidate_id=d['candidate_id'],strategy=method,row=row,
                position_original_role=True,replay_state=phase,phase={'confirm':True},current_close=100.2)
            attach_ownership(d,source='SYNTHETIC_FIXTURE',frame_sha=h,zone_key=['fixed_origin',1],anchors=[f.index[2].isoformat(),f.index[8].isoformat()],
                origin_role_material={'unit_mock_original_role':True},frame=f,signal_indices=([23] if method=='PA' else [20,22]),
                phase_material={'checks':row['quality_checks'],'atr_prior':1.,'projected_bounds':[[99,100]]} if method=='PA' else phase)
            r=assess_detail(d);ledger=r['positive_atom_proof_ledger']
            names=['pa_standard_shape','pa_shape_quality'] if method=='PA' else ['breakout_valid','c_first_independent_retest']
            for fact in names:self.assertEqual(ledger[fact]['status'],'UNKNOWN'if fact in ('breakout_valid','c_first_independent_retest')else'PROVED_DISTINCT')
            self.assertNotIn('attention_incremental',ledger)

    def test_source_pa_mixed_k1_k3_retains_score_bounds(self):
        from src.research_simplified.hybrid_stage_evidence import build,attach_ownership
        from src.research_simplified.hybrid_math import digest
        from tests.test_hybrid_stage_score import detail
        # Same fixed source ABI input as previous integration test; only
        # K1/K3 evidence receipt handling is under test, not a new PA claim.
        f=pd.DataFrame([[100.,101.,99.,100.2,True]]*24,index=pd.date_range('2024-01-01',periods=24,tz='UTC'),columns=['open','high','low','close','is_closed'])
        f.iloc[-1]=[100.,101.3,94.,101.2,True]
        _,h=_frame_digest(f)
        d=detail('PA');d.update(instrument_id='SYNTHETIC_STAGE_SOURCE',origin_period='D1',B_nominal_observation=f.index[-1].isoformat(),current_market_label=f.index[-1].isoformat(),reference_current_close=101.2)
        d['components']['signal']['evidence'][3]='KNOWN_FALSE'
        row={'candidate_id':d['candidate_id'],'local_geometry':True,'independent_anchor':True,'direction':'long',
             'quality_checks':{'K1':True,'K2':False,'K3':False}}
        d['stage_score_evidence']=build(candidate_id=d['candidate_id'],strategy='PA',row=row,position_original_role=True)
        attach_ownership(d,source='SYNTHETIC_FIXTURE',frame_sha=h,zone_key=['fixed_origin',1],anchors=[f.index[2].isoformat(),f.index[8].isoformat()],
            origin_role_material={'unit_mock_original_role':True},frame=f,signal_indices=[23],
            phase_material={'checks':row['quality_checks'],'atr_prior':1.,'projected_bounds':[[99,100]]})
        own=d['stage_proof_ownership']
        def bounds():
            result=assess_detail(d)
            atom=next(g['atoms']['pa_shape_quality']for g in result['components'].values()if 'pa_shape_quality'in g['atoms'])
            return atom['lower'],atom['upper'],result['display_eligible']
        self.assertEqual(bounds()[:2],(5,5))
        from copy import deepcopy
        # Resealing both hash layers cannot hide false range arithmetic,
        # unclosed/future bars, or a K3 scalar detached from the signal.
        for kind,field,value in (
            ('PA_K1_SHAPE','pattern_extent',99.),
            ('PA_K1_SHAPE','prior20_median_range',.1),
            ('PA_K1_SHAPE','prior20_closed',[True]*19+[False]),
            ('PA_K1_SHAPE','prior20_bars',[]),
            ('PA_K3_SHAPE','pattern_open',99.),
            ('PA_K3_SHAPE','left_closed',False),
        ):
            bad=deepcopy(d);o=bad['stage_proof_ownership']
            t=next(t for t in o['atoms']['pa_shape_quality'] if t['kind']==kind)
            t['observation_material']['evidence'][field]=value
            t['observation']=digest(t['observation_material'])
            o['ownership_sha256']=digest({k:v for k,v in o.items() if k!='ownership_sha256'})
            score=assess_detail(bad)
            a=next(g['atoms']['pa_shape_quality'] for g in score['components'].values() if 'pa_shape_quality' in g['atoms'])
            self.assertEqual((a['state'],a['lower']),('UNKNOWN',0))
            self.assertEqual(a['basis'],'OWNERSHIP_PA_K13_SHAPE_REPLAY_MISMATCH')
        own['atoms']['pa_shape_quality']=[t for t in own['atoms']['pa_shape_quality']if t['kind']=='PA_K1_SHAPE']
        own['ownership_sha256']=digest({k:v for k,v in own.items()if k!='ownership_sha256'})
        self.assertEqual(bounds()[:2],(5,5))
