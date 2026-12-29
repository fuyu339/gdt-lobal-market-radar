"""Explicit synthetic state-machine controls; role proof inputs are unit mocks."""
from unittest.mock import patch
import unittest
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import Scope,PrefixCache,_compute
from src.research_simplified.hybrid_nonhorizontal_roles import ConditionalRole
from src.research_simplified.hybrid_nonhorizontal_candidates import dynamic_g_records_at

class TestDynamicState(unittest.TestCase):
    def fixture(self,terminal=False):
        t=pd.date_range('2024-03-01',periods=64,freq='4h',tz='UTC')
        rows=[[99.,99.4,98.6,99.,True] for _ in t]
        # Unit case: line 100 resistance, one bar breaks above. If selected
        # terminal control then next bar crosses fixed B protection. This is
        # not a historical waveform or a claimed valid upstream market role.
        rows[62]=[99.,101.2,98.8,101.,True]
        rows[63]=[101.,101.5,100.5,101.2,True] if not terminal else [101.,101.2,98.,99.,True]
        f=pd.DataFrame(rows,index=t,columns=['open','high','low','close','is_closed'])
        _,h=_frame_digest(f);s=Scope('SYNTHETIC_DYNAMIC_G_UNIT','SYNTHETIC_FIXTURE','H4','2024-03-20T00:00:00+00:00',h)
        cache=PrefixCache(f,s)
        model=tuple(sorted({'base_idx':0,'base_price':100.,'slope':0.,'offset':0.,'recognition_idx':10,'recognition_at':t[10].isoformat(),'recognition_sha256':'a'*64,'source_timeframe':'H4'}.items()))
        def proof(j):
            _,h0=_frame_digest(f.iloc[:j+1])
            return ConditionalRole('trendline','resistance','unit-line','1',tuple(t[k].isoformat() for k in (0,4,8)),
                'SOURCE_LABEL','H4',s.source_id,s.instrument_id,h0,h,t[j].isoformat(),t[10].isoformat(),s.captured_at,
                (100.,100.),'synthetic-proof-'+str(j),('native-unit-reaction',),model)
        return cache,proof

    def run_unit(self,terminal=False):
        cache,proof=self.fixture(terminal)
        def role_source(c,j,*,synthetic):
            # This explicit mocked original proof is supplied only at two
            # independent prior roots, same stable identity, no reactivation.
            return ([proof(j)] if j in (60,61) else [],{},None)
        empty=(([],{},None),({},[],{'horizontal':[]}),{})
        with patch.object(cache,'root',return_value=empty),patch('src.research_simplified.hybrid_nonhorizontal_candidates.dynamic_roles_at',side_effect=role_source):
            return _compute(cache,.01,synthetic=True,return_private_details=True)

    def test_one_early_candidate_no_invented_c(self):
        out,details=self.run_unit()
        self.assertEqual(out['current_model_phase_count'],1)
        self.assertEqual(len(details),1)
        c=details[0]
        self.assertEqual(c['strategy'],'G5')
        self.assertEqual(c['position_type'],'trendline')
        self.assertIsNone(c['C_nominal_observation'])
        self.assertIsNone(c['current_role_verified'])
        self.assertIsNone(c['target']);self.assertIsNone(c['reference_RR'])
        self.assertEqual(c['display_threshold'],60)
        self.assertEqual(c['publication'],'BLOCKED_PRIVATE_ONLY')
        self.assertEqual(out['scores']['G5']['count'],1)
    def test_current_layout_projection_score_replays_original_model(self):
        from copy import deepcopy
        from src.research_simplified.hybrid_stage_score_v12 import assess_detail
        from src.research_simplified.hybrid_math import digest
        from tests.test_hybrid_stage_score_v12 import atom
        _,details=self.run_unit()
        d=details[0]
        def score(item):return atom(assess_detail(item),'future_layout_geometry')
        self.assertEqual(score(d)['lower'],10)
        # Every altered proof is internally rehashed: ownership alone
        # cannot turn a different model, frame, event or price into layout.
        changes=[
            ('evidence','current_bounds',[105.,105.]),
            ('evidence','original_model',{**d['projection_model'],'slope':.1}),
            ('evidence','exact_role_proof','unrelated-role'),
            ('observation_material','source_frame_sha256','b'*64),
            ('subject_material','identity',['unrelated-structure']),
        ]
        for scope,k,v in changes:
            with self.subTest(scope=scope,key=k):
                bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['future_layout_geometry'][0]
                m=t['observation_material']['evidence'] if scope=='evidence' else t[scope]
                m[k]=v;t['observation']=digest(t['observation_material']);t['subject']=digest(t['subject_material'])
                o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
                self.assertEqual((score(bad)['state'],score(bad)['lower']),('UNKNOWN',0))
        # Retained old anchor identity must constrain even matching detail edits.
        bad=deepcopy(d);o=bad['stage_proof_ownership'];t=o['atoms']['future_layout_geometry'][0]
        bad['projection_model']['slope']=.1
        t['observation_material']['evidence']['original_model']=bad['projection_model']
        t['observation']=digest(t['observation_material'])
        o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
        self.assertEqual(score(bad)['lower'],0)
        for field in ('position_original_role','breakout_valid','protection_valid'):
            bad=deepcopy(d);o=bad['stage_proof_ownership'];o['atoms'].pop(field)
            o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'})
            self.assertEqual(score(bad)['lower'],0)

    def test_new_small_unmocked_role_to_replay_dispatch(self):
        from math import sin,cos
        from src.research_simplified.hybrid_g3456_kernel import run_synthetic
        t=pd.date_range('2024-04-01',periods=64,freq='4h',tz='UTC')
        bars=[]
        for i in range(64):
            c=70+.02*i+sin(i/4);o=c+.08*cos(i/3)
            bars.append([o,max(o,c)+.35,min(o,c)-.35,c,True])
        f=pd.DataFrame(bars,index=t,columns=['open','high','low','close','is_closed'])
        r=run_synthetic(f,fixture_id='SYNTHETIC_DYNAMIC_DISPATCH64',period='H4',captured_at='2024-05-01T00:00:00+00:00',assumed_tick=.01)
        self.assertEqual(r['cache']['unique_prefixes'],31)
        self.assertEqual(r['dynamic_role_scope'],'H4_CONDITIONAL_TREND_CHANNEL')
        self.assertTrue(r['dynamic_role_diagnostics'])
        self.assertEqual(r['impulse_G3456'],'H4_STRICT_CURRENT_PREFIX_TWO_TEST_A')
        self.assertFalse(r['whole_market_scan'])
    def test_reverse_close_or_fixed_protection_invalid(self):
        out,details=self.run_unit(terminal=True)
        self.assertEqual(details,[])
        self.assertEqual(out['strategy_counts']['G5']['TERMINAL_NOT_CURRENT_CANDIDATE'],1)
        self.assertEqual(out['current_model_phase_count'],0)
if __name__=='__main__':unittest.main()
