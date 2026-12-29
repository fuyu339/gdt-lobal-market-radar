import unittest
import pandas as pd
from src.research_simplified import hybrid_g3456_kernel as k,hybrid_math as m
from src.research_simplified.hybrid_g_phase_attention import PhaseAttention
from src.indicators import compute_indicators
from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState

class TestGPhaseAttention(unittest.TestCase):
    def test_report_phase_ingress_replays_original_breakout_and_completed_clock(self):
        from copy import deepcopy
        from src.research_simplified.hybrid_g_phase_attention import verify_report_attention
        _,rows=TestDynamicState().run_unit();d=rows[0]
        self.assertTrue(verify_report_attention(d))
        for change in ('fake_breakout','future_clock','bad_prefix','fake_C','invalid_atr','missing_slope'):
            with self.subTest(change=change):
                bad=deepcopy(d);q=bad['conditional_g_phase_attention']
                if change=='fake_breakout':
                    owner=bad['stage_proof_ownership'];tok=owner['atoms']['breakout_valid'][0]
                    # Re-seal original B token, but close no longer clears the frozen boundary.
                    tok['observation_material']['evidence']['breakout_bar'][0][-1]=float(99.).hex()
                    tok['observation']=m.digest(tok['observation_material'])
                    owner['ownership_sha256']=m.digest({k:v for k,v in owner.items()if k!='ownership_sha256'})
                elif change=='future_clock':bad['current_market_label']=bad['A_nominal_observation']
                elif change=='bad_prefix':q['event_prefix_sha256']='invalid'
                elif change=='fake_C':bad['C_nominal_observation']=bad['current_market_label']
                elif change=='invalid_atr':q['event_scalar_replay']['event_ATR']=-1.
                else:
                    q['event_scalar_replay']['absolute_slope20_over_ATR']=None
                    q['R_slope']=None
                    q['R_interval']=m._interval([q['R_structure'],None,None],[.4,.3,.3])
                    q['S_interval']=m._interval([None,None,q['R_interval']],[.4,.3,.3])
                q['attention_evidence_sha256']=m.digest({k:v for k,v in q.items()if k!='attention_evidence_sha256'})
                self.assertFalse(verify_report_attention(bad))
        print('G_PHASE_CAUSAL_INGRESS_1_VALID_6_TAMPER_REFUSED')

    def test_existing_g5_state_mock_original_role(self):
        _,rows=TestDynamicState().run_unit()
        self.assertEqual(len(rows),1)
        d=rows[0];v=d['conditional_g_phase_attention']
        self.assertIsNone(v['C']);self.assertEqual(v['R_slope'],50)
        self.assertEqual(v['S_interval'],[4.5,95.5]);self.assertIsNone(v['T']);self.assertIsNone(v['Attention'])
        self.assertEqual(v['signal_nominal'],d['B_nominal_observation']);self.assertFalse(v['score_authority'])
        self.assertNotIn('attention_incremental',d['stage_proof_ownership']['atoms'])
        self.assertEqual((d['score_lower'],d['score_upper']),(41.,94.))
    def test_owner_g5_report_replays_scalar_receipt_and_rejects_resealed_interval(self):
        from copy import deepcopy
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from src.research_simplified.hybrid_g_phase_attention import verify_report_attention
        from src.research_simplified import hybrid_phase_paired_report as report,hybrid_stage_score_v12 as scoring
        from tests.test_hybrid_phase_paired_report import scope,NOW
        _,rows=TestDynamicState().run_unit();d=rows[0];v=d['conditional_g_phase_attention']
        self.assertTrue(verify_report_attention(d))
        self.assertFalse(verify_report_attention(d,frame_sha='a'*64))
        bad=deepcopy(d);q=bad['conditional_g_phase_attention'];q['S_interval']=[90.,100.]
        q['attention_evidence_sha256']=m.digest({k:x for k,x in q.items() if k!='attention_evidence_sha256'})
        self.assertFalse(verify_report_attention(bad))
        asset={'instrument_id':d['instrument_id'],'symbol':d['symbol'],'pool':'global','name':'固定合成G5'}
        for item,expected in [(d,1),(bad,0)]:
            view=report._build([scope(asset,[item],period='H4')],synthetic=True,fixture_roster=[asset],now=NOW,model_definition_sha=scoring.DEFINITION_SHA256)
            with TemporaryDirectory() as t:
                out=Path(t).resolve()/'report';report._write(view,out)
                html=(out/'paired-report.zh.html').read_text()
                self.assertEqual(html.count('G阶段条件Attention（B或C事件前缀'),expected)
                self.assertIsNone(item['reference_RR'])
        print('G5_PHASE_SCALAR_REPORT_VALID_AND_TAMPER_WITHHELD')
    def test_fixed_replay_mirror_first_c_event_prefix(self):
        for direction,strategy in [('long','G3'),('short','G4')]:
            # Existing mirrored engineering fixture, tests/test_g3_candidate_v2_stage5.py. Original A modeled only.
            base=[(1.02,1.03,1.01,1.02)]*25
            breakout=(1.04,1.09,1.03,1.08);first=(1.045,1.09,1.04,1.075);away=(1.07,1.09,1.06,1.08)
            bars=base+[breakout,first,away]
            if direction=='short':bars=[(2-o,2-l,2-h,2-c) for o,h,l,c in bars]
            f=pd.DataFrame(bars,columns=['open','high','low','close'],index=pd.date_range('2020-01-01',freq='D',periods=len(bars),tz='UTC')).assign(is_closed=True)
            bounds=(1,1.05) if direction=='long' else(.95,1)
            h=k._frame_digest(f)[1];s=k.Scope('SYNTHETIC_G3_V2','SYNTHETIC_FIXTURE','D1','2020-03-01T00:00:00+00:00',h);cache=k.PrefixCache(f,s)
            state=m._replay(f,compute_indicators(f),freeze_idx=24,lower=bounds[0],upper=bounds[1],direction=direction,instrument=s.instrument_id,timeframe='D1',tick=.0001)
            phase=m._stage(state,direction,len(f)-1)
            self.assertEqual((state['status'],state['first_idx']),('ACTIVE',26))
            d=dict(strategy=strategy,direction=direction,instrument_id=s.instrument_id,execution_period=s.timeframe,
                snapshot_id=m.digest([s.instrument_id,s.source_id,s.timeframe,s.captured_at,s.frame_digest]),candidate_id='UNIT',physical_id='UNIT_PHYSICAL',phase=phase['phase'],actual_capture_at=None,
                A_nominal_observation=m._stamp(f.index[24]),B_nominal_observation=m._stamp(f.index[25]),C_nominal_observation=m._stamp(f.index[26]),current_market_label=m._stamp(f.index[-1]))
            r=dict(idx=24,role='resistance' if direction=='long' else 'support',bounds=bounds)
            v=PhaseAttention(cache).calculate(d,r,state,phase,None)
            self.assertEqual((v['C'],v['R_slope']),(70,70));self.assertEqual(v['S_interval'],[34.3,85.3]);self.assertEqual(v['signal_nominal'],d['C_nominal_observation'])
            self.assertIsNone(v['T']);self.assertIsNone(v['Attention']);self.assertFalse(v['score_authority'])
            self.assertEqual(v['event_prefix_sha256'],k._frame_digest(f.iloc[:27])[1]);self.assertNotEqual(v['event_prefix_sha256'],h)
            with self.assertRaises(ValueError):PhaseAttention(cache).calculate(dict(d,C_nominal_observation=m._stamp(f.index[-1])),r,state,phase,None)
