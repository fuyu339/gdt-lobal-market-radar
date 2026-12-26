import unittest
from copy import deepcopy
from src.research_simplified.hybrid_stage_score import assess_detail,verify_definition,CLASSES,PHASES
from src.research_simplified.hybrid_stage_evidence import build

def detail(method):
    cls=CLASSES[method];direction='short' if method in ('G2','G4','G6') else 'long'
    return dict(schema='GDT_PRIVATE_CANDIDATE_EVIDENCE_V1',lane='SYNTHETIC_ONLY',publication='BLOCKED_PRIVATE_ONLY',
        M5='LOCKED',formal_trade_eligible=None,actual_order=False,candidate_id='UNIT_'+method,snapshot_id='UNIT_SNAPSHOT',
        physical_id='UNIT_PHYSICAL',structure_id='UNIT_STRUCTURE',strategy=method,direction=direction,phase=PHASES[cls],
        display_threshold=60 if cls=='G56' else 70,score_lower=41,score_upper=89,display_eligible=False,blocked_reasons=[],
        origin_period='D1',original_role='resistance' if direction=='short' else 'support',
        current_role_verified=True if cls in ('PA','G12') else None,
        A_nominal_observation='A',B_nominal_observation='B',C_nominal_observation='C' if cls=='G34' else None,
        pattern='PINBAR' if method=='PA' else None,
        components={'position':{'evidence':['KNOWN_TRUE','KNOWN_TRUE','KNOWN_TRUE' if cls in ('PA','G12') else 'UNKNOWN']},
                    'signal':{'evidence':['KNOWN','KNOWN_TRUE','KNOWN_FALSE','KNOWN_TRUE','UNKNOWN','UNKNOWN']}},
        conditional_reference=None)

class TestStageScore(unittest.TestCase):
    def test_phase_fixed_and_lower_only(self):
        p=verify_definition()
        for m in CLASSES:
            d=detail(m);original=deepcopy(d);s=assess_detail(d);self.assertEqual(d,original)
            self.assertEqual(sum(x['weight'] for x in s['components'].values()),100)
            self.assertLess(s['components']['position']['lower'],s['components']['position']['weight'])
            self.assertEqual(s['old_score_lower'],41);self.assertEqual(s['display_eligible'],s['score_lower']>=s['threshold'])
            self.assertEqual(s['threshold'],60 if m in ('G5','G6') else 70)
            self.assertFalse(s['formal_trade_eligible'] is True)
            self.assertEqual(s['components']['freshness']['lower'],0)
            if m in ('G5','G6'):
                self.assertNotIn('first_retest_conversion',s['components'])
                self.assertLess(s['components']['breakout']['lower'],30)
            elif m in ('G1','G2'):self.assertLess(s['components']['approach']['lower'],25)
    def test_explicit_source_stage_facts_and_unknown_not_reweighted(self):
        d=detail('G1');d['stage_score_evidence']=build(candidate_id=d['candidate_id'],strategy='G1',
            row={'candidate_id':d['candidate_id'],'local_geometry':True,'independent_anchor':True},
            position_original_role=True,proximity={'approach':True,'distance_pct':4,'distance_atr':2.4,'current_bar_touches':False})
        s=assess_detail(d);self.assertAlmostEqual(s['components']['approach']['lower'],17)
        self.assertEqual(s['components']['historical_reaction']['lower'],0)
        self.assertEqual(s['components']['historical_reaction']['upper'],10)
        self.assertEqual(s['components']['background_attention']['lower'],0)
        d['actual_age']=0;self.assertEqual(assess_detail(d)['components']['freshness']['lower'],0)
        ev=d['stage_score_evidence']['facts'];ev['layout_geometry']={'state':'FUTURE','basis':'UNIT_FUTURE_NOT_EVIDENCE'}
        ev['target_rr_quality']={'state':'NA','basis':'UNIT_NOT_APPLICABLE'}
        t=assess_detail(d);self.assertEqual(t['score_lower'],s['score_lower'])
        self.assertIn('layout_geometry',t['future_unobserved_facts']);self.assertIn('target_rr_quality',t['not_applicable_facts'])
    def test_reject_conflict_duplicate_and_gate(self):
        d=detail('PA');d['stage_score_evidence']={'schema':'GDT_STAGE_SCORE_FACTS_V1','candidate_id':d['candidate_id'],
            'facts':{'position_original_role':{'state':'FALSE','basis':'UNIT_CONTRADICTION'}}}
        with self.assertRaisesRegex(ValueError,'CONTRADICTS'):assess_detail(d)
        d['stage_score_evidence']['facts']={'background_context':{'state':'TRUE','basis':'UNIT','evidence_id':'DUP'},
                                          'attention_incremental':{'state':'TRUE','basis':'UNIT','evidence_id':'DUP'}}
        with self.assertRaisesRegex(ValueError,'DUPLICATE'):assess_detail(d)
        d.pop('stage_score_evidence');d['blocked_reasons']=['KNOWN_TERMINAL'];self.assertFalse(assess_detail(d)['display_eligible'])
