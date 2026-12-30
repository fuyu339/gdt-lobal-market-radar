import unittest
import pandas as pd
from src.research_simplified.hybrid_h4_aux_obstacles import prefix
from src.research_simplified.hybrid_current_kernel import _frame_digest

def record(asset,p,ix,capture):
    f=pd.DataFrame([(100.,101.,99.,100.,True)]*len(ix),index=ix,columns=['open','high','low','close','is_closed'])
    return {'asset':asset,'period':p,'frame':f,'captured_at':capture,'frame_sha256':_frame_digest(f)[1],'receipt_sha256s':['a'*64]}

class TestH4Aux(unittest.TestCase):
    def test_nominal_cutoff_and_future_rows(self):
        d=record('G18','D1',pd.date_range('2026-12-01','2026-12-29',tz='UTC'),'2026-12-30T02:00:00+00:00')
        h=record('G18','H4',pd.date_range(end='2026-12-30T00:00:00Z',periods=252,freq='4h'),'2026-12-30T08:00:00+00:00')
        x,end=prefix(d,h,'2026-12-30T09:00:00+00:00')
        self.assertEqual(len(x),250)
        self.assertEqual(x.index[-1],end-pd.Timedelta(hours=4))
    def test_missing_tail_and_mismatched_source(self):
        d=record('G18','D1',pd.date_range('2026-12-01','2026-12-29',tz='UTC'),'2026-12-30T02:00:00+00:00')
        h=record('G18','H4',pd.date_range(end='2026-12-29T16:00:00Z',periods=250,freq='4h'),'2026-12-30T08:00:00+00:00')
        with self.assertRaisesRegex(ValueError,'H4_AUX_STALE'):prefix(d,h,'2026-12-30T09:00:00+00:00')
        h['asset']='G19'
        with self.assertRaisesRegex(ValueError,'H4_AUX_SOURCE'):prefix(d,h,'2026-12-30T09:00:00+00:00')

class TestH4DynamicCompletion(unittest.TestCase):
    def test_exact_aligned_completion_reuses_independent_role(self):
        from tests.test_hybrid_nonhorizontal_roles import dynamic_fixture
        from src.research_simplified.hybrid_h4_aux_obstacles import dynamic_at_completion
        from src.research_simplified.hybrid_math import _snapshot_exact
        x=dynamic_fixture();end=x.index[-1]+pd.Timedelta(hours=4)
        before=_frame_digest(x)
        known,counts=dynamic_at_completion(x,end,asset='TEST_H4_DYNAMIC',captured_at=(end+pd.Timedelta(days=1)).isoformat(),root_snapshot=_snapshot_exact(x,'H4'))
        self.assertTrue(known)
        self.assertTrue(all(q['projected_at']==end.isoformat() and q['bounds'][0]==q['bounds'][1] and len(q['nested_proof_sha256'])==64 and q['method'] in ('trendline','channel') for q in known))
        self.assertEqual(before,_frame_digest(x))

    def test_fractional_cutoff_never_projects_intermediate_unclosed_bar(self):
        from tests.test_hybrid_nonhorizontal_roles import dynamic_fixture
        from src.research_simplified.hybrid_h4_aux_obstacles import dynamic_at_completion
        x=dynamic_fixture();end=x.index[-1]+pd.Timedelta(hours=5)
        known,counts=dynamic_at_completion(x,end,asset='TEST_H4_DYNAMIC',captured_at=(end+pd.Timedelta(days=1)).isoformat(),root_snapshot=None)
        self.assertEqual(known,[])
        self.assertEqual(counts,{'DYNAMIC_NOMINAL_CUTOFF_NOT_ALIGNED':1})

def density_fixture(sign=1):
    c=[100.03]*25+[101.,100.9,100.8,101.1,101.2,101.3,101.4,101.5,101.6]
    ix=pd.date_range('2020-01-01',periods=len(c),freq='4h',tz='UTC')
    f=pd.DataFrame(dict(open=c,high=[v+.1 for v in c],low=[v-.1 for v in c],close=c,is_closed=True),index=ix)
    f.loc[ix[27],'low']=100.03
    if sign<0:
        o,h,l,c=(f[k].copy() for k in ('open','high','low','close'))
        f['open']=200-o;f['high']=200-l;f['low']=200-h;f['close']=200-c
    return f

class TestH4AuxiliaryCompletion(unittest.TestCase):
    def test_completed_density_original_neutral_identity_mirror(self):
        from src.research_simplified.hybrid_math import _snapshot_exact
        from src.research_simplified.hybrid_h4_aux_obstacles import auxiliary_at_completion
        for sign,side in ((1,'support'),(-1,'resistance')):
            f=density_fixture(sign)
            end=f.index[-1]+pd.Timedelta(hours=4)
            known,counts=auxiliary_at_completion(f,end,asset='TEST_DENSITY',captured_at=end.isoformat(),root_snapshot=_snapshot_exact(f,'H4'))
            self.assertTrue(known,counts)
            self.assertTrue(all(x['method']=='density' and x['role']==side and 0<x['bounds'][0]<=x['bounds'][1] for x in known))

    def test_non_aligned_auxiliary_no_new_obstacle(self):
        from src.research_simplified.hybrid_h4_aux_obstacles import auxiliary_at_completion
        f=density_fixture(1);end=f.index[-1]+pd.Timedelta(hours=5)
        known,counts=auxiliary_at_completion(f,end,asset='TEST_DENSITY',captured_at=end.isoformat(),root_snapshot=None)
        self.assertEqual(known,[])
        self.assertEqual(counts,{'AUX_NOMINAL_CUTOFF_NOT_ALIGNED':1})

    def test_prior_horizontal_and_dynamic_withholding_never_released(self):
        from unittest.mock import patch
        from src.research_simplified import hybrid_h4_aux_obstacles as m
        from src.research_simplified.hybrid_math import digest,_stamp
        d=record('TEST','D1',pd.date_range('2026-12-01','2026-12-29',tz='UTC'),'2026-12-30T02:00:00+00:00')
        h=record('TEST','H4',pd.date_range(end='2026-12-29T20:00:00Z',periods=250,freq='4h'),'2026-12-30T08:00:00+00:00')
        src=m.intake.PROVIDER
        detail={'roster_asset_id':'TEST','strategy':'G1','execution_period':'D1','source':src,
                'current_market_label':_stamp(d['frame'].index[-1]),'actual_capture_at':d['captured_at'],'instrument_id':'TEST','candidate_id':'TEST_C'}
        detail['snapshot_id']=digest(['TEST',src,'D1',d['captured_at'],_frame_digest(d['frame'])[1]])
        binding={'candidate_id':'TEST_C','snapshot_id':detail['snapshot_id'],'local_reference_sha256':'a'*64,'plan_sha256':'b'*64}
        path={'path':'conditional','reference_entry':100.,'reference_stop':99.,'gross_scenario_RR':3.,
              'status':'KNOWN_COMBINED_SCENARIO','nearest_known_periods':['H4'],'nearest_known_methods':['density'],'known_subset_buffered_target':103.}
        old={**binding,'paths':[path]}; old['reference_sha256']=digest(old)
        detail['higher_obstacle_diagnostic']={'known_combined_layout_paths':old}
        better={**path,'gross_scenario_RR':2.,'known_subset_buffered_target':102.}
        for earlier in ('KNOWN_COMBINED_OVERLAP_OR_TIE_NO_SCENARIO','NEAREST_EDGE_NO_POSITIVE_BUFFERED_REWARD'):
            for idx in (1,2):
                with self.subTest(earlier=earlier,stage=idx):
                    stages=[better.copy(),better.copy(),better.copy()]
                    stages[idx].update(status=earlier,gross_scenario_RR=None,known_subset_buffered_target=None)
                    with patch.object(m,'_snapshot_exact',return_value=(([],{},None),(None,None,None),{})), \
                         patch.object(m,'dynamic_at_completion',return_value=([],{})), \
                         patch.object(m,'auxiliary_at_completion',return_value=([],{})), \
                         patch.object(m,'_path_references',side_effect=[{**binding,'paths':[q]} for q in stages]):
                        _,out=m.compare(d,h,[detail],analysis_at='2026-12-30T09:00:00+00:00')
                    result=out['TEST_C']['paths'][0]
                    self.assertEqual(result['status'], 'H4_OVERLAP_OR_TIE_WITHHOLDS_REFERENCE' if earlier.startswith('KNOWN') else 'H4_EDGE_NO_POSITIVE_BUFFERED_SPACE')
                    self.assertIsNone(result['lower_conditional_gross_RR'])
                    self.assertIsNone(result['lower_conditional_buffered_target'])
