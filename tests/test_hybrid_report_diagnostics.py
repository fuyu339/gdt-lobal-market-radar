"""Same-scan reporting tests using existing synthetic report fixtures; no scan."""
import unittest
from src.research_simplified import hybrid_private_report as report
from tests import test_hybrid_private_report as fixture

class TestDiagnostics(unittest.TestCase):
    def test_existing_score_fixture_and_missing_data_distinction(self):
        A,B,E=fixture.A,fixture.B,fixture.E
        c=fixture.candidate('b','PA',69,95,'short')
        c['components']={k:{'lower':0,'upper':1,'evidence':['UNKNOWN']} for k in report.COMPONENTS}
        c['components']['position']={'lower':25,'upper':30,'evidence':['KNOWN_TRUE','KNOWN_FALSE','UNKNOWN']}
        c['risk_notes']=['UNKNOWN_LIFECYCLE']
        d=report.build([fixture.scope(A,[fixture.candidate('a','G5',60),c,fixture.candidate('c','G3',72)]),
                        fixture.scope(B,[fixture.candidate('d','G1',69,99),fixture.candidate('e','G4',90,98,blocked=('SYNTHETIC_BLOCK',))]),
                        fixture.scope(E,[fixture.candidate('f','G6',59,100),fixture.candidate('g','G2',70)])],
                       synthetic=True,fixture_roster=[A,B,E],now=fixture.NOW)
        ix={(x['instrument_id'],x['execution_period'],x['strategy']):x for x in d['score_diagnostics']}
        a=ix[(A['instrument_id'],'D1','PA')]
        self.assertEqual(a['candidate_detail_count'],1);self.assertEqual(a['deduplicated_candidate_count'],1)
        self.assertEqual(a['unblocked_count'],1);self.assertEqual(a['display_eligible_count'],0)
        self.assertEqual(a['unblocked_mean'],69);self.assertEqual(a['unblocked_median'],69)
        self.assertEqual(a['unblocked_score_distribution']['60–<70'],1)
        self.assertEqual(a['highest_reliable_six_components']['position']['lower'],25)
        self.assertEqual(a['near70']['explicit_component_evidence_counts']['position']['EXPLICIT_KNOWN_FALSE_ATOM'],1)
        self.assertEqual(a['near70']['explicit_component_evidence_counts']['position']['EXPLICIT_UNKNOWN_ATOM'],1)
        self.assertEqual(a['near70']['explicit_risk_reason_counts']['UNKNOWN_LIFECYCLE'],1)
        self.assertEqual(a['near70']['upper_at_least_70_unconfirmed_count'],1)
        self.assertIsNone(a['original_observations'])
        early=ix[(A['instrument_id'],'D1','G5')]
        self.assertEqual(early['display_threshold'],60);self.assertEqual(early['display_eligible_count'],1)
        self.assertEqual(early['near70']['display_eligible_at_strategy_threshold'],1)
        hard=ix[(B['instrument_id'],'D1','G4')]
        self.assertEqual(hard['hard_blocked_count'],1);self.assertEqual(hard['unblocked_count'],0)
        self.assertIsNone(hard['unblocked_max'])
        unrun=ix[(E['instrument_id'],'H4','G2')]
        self.assertEqual(unrun['strategy_status'],'NOT_RUN')
        self.assertIsNone(unrun['candidate_detail_count']);self.assertIsNone(unrun['unknown_score_detail_count'])
        html=report.render(d).decode();self.assertIn('执行周期 / 策略评分诊断',html)

    def test_existing_counter_shapes_keep_root_and_prefix_distinct(self):
        # Synthetic metadata using existing actual branch key schemas; no source scan.
        branches={'PA_G12':{'approach_counts':{'PA|PINBAR|long|STANDARD_SHAPE':1,'PA|MODELED_A_B_NEAR':2,
            'G1|OBSERVED_PROXIMITY':3,'G1|INVALID_ADVERSE_CLOSE':1,'G1|LOCAL_ATTENTION_UNKNOWN':3},
            'position_geometry_role_counts':{'horizontal|DETECTED':5,'horizontal|CURRENT_RECONSTRUCTED_ROLE':2,
            'trendline|DETECTED':4,'trendline|INDEPENDENT_GEOMETRY':3,'trendline|ROLE_NOT_INDEPENDENT_CURRENTLY_PROVED':4}},
            'G3456':{'methods':{'horizontal|ROLE':100},'counts':{'A_ROOT_ROW_OBSERVATIONS':200},
            'strategy_counts':{'G3':{'PHASE_ROWS':6},'G4':{},'G5':{},'G6':{}}}}
        o=report.observation_inventory(branches)
        self.assertEqual(o['by_strategy']['PA']['original_observation_count'],2)
        self.assertEqual(o['by_strategy']['G1']['original_observation_count'],4)
        self.assertEqual(o['by_strategy']['G3']['original_observation_count'],6)
        p=o['position_inventory']
        self.assertEqual(p['current_root_by_position']['horizontal']['effective_candidate_roles'],2)
        self.assertEqual(p['current_root_by_position']['trendline']['independent_geometry'],3)
        self.assertIsNone(p['current_root_by_position']['trendline']['effective_candidate_roles'])
        self.assertEqual(p['g3456_prefix_state_observation_counts']['A_ROOT_ROW_OBSERVATIONS'],200)
        self.assertTrue(p['nonhorizontal_geometry_is_not_effective_role'])
        scope=fixture.scope(fixture.A,[])
        scope['observation_inventory']=o
        scope['strategy_status']['G1']='COMPUTED';scope['strategy_status']['G3']='BLOCKED'
        d=report.build([scope],synthetic=True,fixture_roster=[fixture.A],now=fixture.NOW)
        ix={x['strategy']:x for x in d['score_diagnostics'] if x['execution_period']=='D1'}
        self.assertEqual(ix['G1']['candidate_detail_count'],0)
        self.assertEqual(ix['G1']['original_observations']['original_observation_count'],4)
        self.assertIsNone(ix['G3']['candidate_detail_count']);self.assertIsNone(ix['G3']['original_observations'])
        self.assertEqual(ix['G3']['partial_original_observations']['original_observation_count'],6)
