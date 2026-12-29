import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import pandas as pd
from src.research_simplified import hybrid_g3456_kernel as k,hybrid_math as m
from src.research_simplified.hybrid_g_stage_layout import calculate,verify
from src.indicators import compute_indicators
from tests.test_hybrid_dynamic_g3456_connection import TestDynamicState

class GStageLayout(unittest.TestCase):
    def test_existing_g5_owner_replay_and_chinese_layout(self):
        _,rows=TestDynamicState().run_unit();self.assertEqual(len(rows),1)
        d=rows[0];q=d['conditional_g_stage_layout'];self.assertTrue(verify(d))
        self.assertEqual((d['strategy'],q['next_layout_state'],q['complete_bars_until_sixth_close']),('G5','WAIT_FIRST_RETEST_C',5))
        self.assertIsNone(q['C']);self.assertEqual(q['current_reverse_close_boundary'],100.)
        self.assertTrue(q['future_projection_must_be_rechecked']);self.assertEqual(q['B']['clearance'],1.)
        self.assertFalse(q['score_authority']);self.assertEqual((d['score_lower'],d['score_upper']),(41.,94.))
        print('G5_LAYOUT_REPLAY',q['B']['clearance'],q['B']['frozen_breakout_buffer'],q['frozen_B_stop_touch_boundary'],q['current_reverse_close_boundary'],q['next_layout_state'],q['complete_bars_until_sixth_close'])
        forged=deepcopy(d);p=forged['conditional_g_stage_layout'];p['frozen_B_stop_touch_boundary']=99.;p['receipt_sha256']=m.digest({x:y for x,y in p.items()if x!='receipt_sha256'})
        self.assertFalse(verify(forged))
        forged=deepcopy(d);p=forged['conditional_g_stage_layout'];p['next_layout_state']='SEPARATION_OBSERVED_WAIT_INDEPENDENT_D';p['receipt_sha256']=m.digest({x:y for x,y in p.items()if x!='receipt_sha256'})
        self.assertFalse(verify(forged))
        self.assertFalse(verify({**d,'lane':'PRIVATE_CURRENT_PRODUCT'}))
        from src.research_simplified import hybrid_phase_paired_report as report,hybrid_stage_score_v12 as score
        from tests.test_hybrid_phase_paired_report import scope,NOW
        asset={'instrument_id':d['instrument_id'],'symbol':d['symbol'],'pool':'global','name':'固定合成G5'}
        view=report._build([scope(asset,rows,period='H4')],synthetic=True,fixture_roster=[asset],now=NOW,model_definition_sha=score.DEFINITION_SHA256)
        with TemporaryDirectory()as t:
            out=Path(t)/'report';rec=report._write(view,out)['file_receipt']
            self.assertIn('G3—G6实际突破/回测及布局失效参考',(out/'paired-report.zh.html').read_text())
            print('G5_LAYOUT_PRIVATE_REPORT',len(rec['file_sha256']),len(view['boards']['new']['global']))
    def test_existing_fixed_mirrored_b_c_separation_lifecycle(self):
        for side in ('long','short'):
            # Same fixed mirror fixture already used for first-C Attention.
            base=[(1.02,1.03,1.01,1.02)]*25
            bars=base+[(1.04,1.09,1.03,1.08),(1.045,1.09,1.04,1.075),(1.07,1.09,1.06,1.08),(1.045,1.09,1.04,1.075)]
            if side=='short':bars=[(2-o,2-l,2-h,2-c)for o,h,l,c in bars]
            full=pd.DataFrame(bars,columns=['open','high','low','close'],index=pd.date_range('2020-01-01',freq='D',periods=len(bars),tz='UTC')).assign(is_closed=True)
            bounds=(1.,1.05)if side=='long'else(.95,1.)
            for size in (26,27,28,29):
                f=full.iloc[:size];h=k._frame_digest(f)[1];s=k.Scope('SYNTHETIC_G3_V2','SYNTHETIC_FIXTURE','D1','2020-03-01T00:00:00+00:00',h);cache=k.PrefixCache(f,s);ind=compute_indicators(f)
                state=m._replay(f,ind,freeze_idx=24,lower=bounds[0],upper=bounds[1],direction=side,instrument=s.instrument_id,timeframe='D1',tick=.0001)
                phase=m._stage(state,side,len(f)-1);strategy=phase['strategy']
                scope=[s.instrument_id,s.source_id,s.timeframe]
                original_role='resistance'if side=='long'else'support'
                lineage=m.digest(scope+['horizontal','fixed-mock-role',(m._stamp(f.index[0]),),original_role])
                zone_key=(lineage,'1',float(bounds[0]).hex(),float(bounds[1]).hex())
                structure_id=m.digest(scope+[lineage,zone_key])
                B=m._stamp(f.index[25]);physical_id=m.digest(scope+[lineage,zone_key,B,'CURRENT_NOMINAL_A_B'])
                signal=m._stamp(f.index[phase['signal_idx']]);candidate_id=m.digest([physical_id,strategy,phase['phase'],signal])
                d=dict(lane='SYNTHETIC_ONLY',strategy=strategy,direction=side,instrument_id=s.instrument_id,execution_period='D1',
                    snapshot_id=m.digest([s.instrument_id,s.source_id,s.timeframe,s.captured_at,s.frame_digest]),candidate_id=candidate_id,physical_id=physical_id,structure_id=structure_id,original_role=original_role,phase=phase['phase'],
                    A_nominal_observation=m._stamp(f.index[24]),B_nominal_observation=m._stamp(f.index[25]),
                    C_nominal_observation=None if size==26 else m._stamp(f.index[26]),D_nominal_observation=m._stamp(f.index[28]) if size==29 else None,
                    current_market_label=m._stamp(f.index[-1]),layout_geometry_bounds=list(bounds),conditional_model_protection=state['stop'])
                r=dict(idx=24,role='resistance'if side=='long'else'support',bounds=bounds)
                q=calculate(cache,ind,d,r,state,phase,None,.0001)
                self.assertEqual(q['next_layout_state'],{26:'WAIT_FIRST_RETEST_C',27:'WAIT_SEPARATION_BEFORE_INDEPENDENT_D',28:'SEPARATION_OBSERVED_WAIT_INDEPENDENT_D',29:'SECOND_RETEST_D_ALREADY_OBSERVED'}[size])
                self.assertEqual(q['complete_bars_until_sixth_close'],{28:5,29:4}.get(size,6))
                self.assertEqual(q['B']['effective_breakout'],True);self.assertEqual(q['C']is None,size==26)
                self.assertFalse(q['score_authority']);self.assertIsNone(q['actual_fill'])
                # Validate the same source-backed receipt at report ingress,
                # with explicitly mocked original role only in this fixture.
                from src.research_simplified.hybrid_stage_evidence import attach_ownership
                from src.production.g import buffers
                d.update(origin_period='D1',lane='SYNTHETIC_ONLY',reference_current_close=float(f.close.iloc[-1]),
                         stage_score_evidence={'candidate_id':candidate_id,'facts':{k:{'state':'TRUE'}for k in ('position_geometry','position_original_role','position_independent_anchor','breakout_valid','protection_valid','c_first_independent_retest')}})
                b_atr=float(ind.atr20_prev.iloc[25]);sb,_,tb=buffers(s.instrument_id,'D1',.0001,b_atr);ci=state['first_idx']
                attach_ownership(d,source=s.source_id,frame_sha=h,zone_key=zone_key,anchors=[m._stamp(f.index[0])],
                    origin_role_material={'role':r['role']},frame=f,signal_indices=(25,)if ci is None else(25,ci),
                    phase_material={**state,'breakout_bounds':list(bounds),'breakout_atr':b_atr,'breakout_buffer':sb,
                        'layout_basis':{'projection_kind':'STATIC_ORIGINAL_ZONE','tick_size':.0001},
                        'protection_prefix_bounds':[list(bounds)]*(size-26),
                        'C_prefix_bounds':None if ci is None else [list(bounds)]*(ci-25),
                        'nominal_lifecycle':{'phase_age':phase['age'],'structure_status':state['structure_status'],
                            'first_body':state['first_body'],'first_distance':state['first_distance'],
                            'C_bounds':None if ci is None else list(bounds),'C_prior_ATR':None if ci is None else float(ind.atr20_prev.iloc[ci]),
                            'C_prior10_median_body':None if ci is None else float((f.close-f.open).abs().iloc[ci-10:ci].median())}})
                d['conditional_g_stage_layout']=q;self.assertTrue(verify(d))
                if size==28:
                    forged=deepcopy(d);r=forged['conditional_g_stage_layout'];o=forged['stage_proof_ownership']
                    atom=o['atoms']['protection_valid'][0];e=atom['observation_material']['evidence']
                    # A separated candle is not D. Old ingress trusted the
                    # asserted D label and phase rather than replaying bars.
                    forged['D_nominal_observation']=m._stamp(f.index[-1])
                    e['nominal_lifecycle']['structure_status']='SECOND_REACTION_OBSERVED'
                    r['D_already_observed']=True;r['next_layout_state']='SECOND_RETEST_D_ALREADY_OBSERVED'
                    atom['observation']=m.digest(atom['observation_material'])
                    o['ownership_sha256']=m.digest({x:y for x,y in o.items()if x!='ownership_sha256'})
                    r['receipt_sha256']=m.digest({x:y for x,y in r.items()if x!='receipt_sha256'})
                    self.assertFalse(verify(forged))

                print('G_FIXED_STAGE',strategy,size,q['next_layout_state'],q['complete_bars_until_sixth_close'],q['B']['clearance_ATR'],None if q['C']is None else (q['C']['body_check'],q['C']['quarter_ATR_distance_check']))
