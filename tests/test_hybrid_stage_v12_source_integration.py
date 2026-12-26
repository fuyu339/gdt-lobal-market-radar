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

    def test_source_side_pa_and_g34_fact_contract(self):
        from src.research_simplified.hybrid_stage_evidence import build,attach_ownership
        from tests.test_hybrid_stage_score import detail
        # Explicit synthetic source ABI unit, not pattern/role science:
        # passing a mocked established phase into the producer tests gate
        # transport only. No new positive market fixture is manufactured.
        f=pd.DataFrame([[100,101,99,100.2,True]]*24,index=pd.date_range('2024-01-01',periods=24,tz='UTC'),columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f)
        for method in ('PA','G3'):
            d=detail(method);d.update(instrument_id='SYNTHETIC_STAGE_SOURCE',origin_period='D1')
            row={'candidate_id':d['candidate_id'],'local_geometry':True,'independent_anchor':True,'direction':'long','quality_checks':{'K1':True,'K2':False,'K3':True}}
            phase={'breakout_idx':20,'first_idx':22,'status':'ACTIVE','stop':98.}
            d['stage_score_evidence']=build(candidate_id=d['candidate_id'],strategy=method,row=row,
                position_original_role=True,replay_state=phase,phase={'confirm':True},current_close=100.2)
            attach_ownership(d,source='SYNTHETIC_FIXTURE',frame_sha=h,zone_key=['fixed_origin',1],anchors=[f.index[2].isoformat(),f.index[8].isoformat()],
                origin_role_material={'unit_mock_original_role':True},frame=f,signal_indices=([23] if method=='PA' else [20,22]),
                phase_material={'checks':row['quality_checks'],'atr_prior':1.,'projected_bounds':[[99,100]]} if method=='PA' else phase)
            r=assess_detail(d);ledger=r['positive_atom_proof_ledger']
            names=['pa_standard_shape','pa_shape_quality'] if method=='PA' else ['breakout_valid','c_first_independent_retest']
            for fact in names:self.assertEqual(ledger[fact]['status'],'PROVED_DISTINCT')
            self.assertNotIn('attention_incremental',ledger)
