import unittest
from copy import deepcopy
from src.research_simplified import hybrid_stage_score_v12 as v12,hybrid_stage_score_v11 as v11
from src.research_simplified.hybrid_math import digest
from tests.test_hybrid_stage_score import detail

def token(kind,subject,observation):
    return v12._token(kind,{'source':'SYNTHETIC_UNIT','subject':subject},{'source':'SYNTHETIC_UNIT','measurement':observation})

def attach(d,atoms):
    x={'schema':'GDT_STAGE_PROOF_OWNERSHIP_V1','candidate_id':d['candidate_id'],'snapshot_id':d['snapshot_id'],'atoms':atoms}
    d['stage_proof_ownership']={**x,'ownership_sha256':digest(x)}

def atom(score,name):
    return next(g['atoms'][name] for g in score['components'].values() if name in g['atoms'])

class TestStageProofOwnership(unittest.TestCase):
    def test_all_four_phases_no_proof_unknown_and_nonoverlap(self):
        names={'PA':('pa_standard_shape','PA_STANDARD_PATTERN'),
               'G1':('g12_approach','G12_APPROACH_GATE'),'G3':('breakout_valid','G_BREAKOUT_B'),'G5':('breakout_valid','G_BREAKOUT_B')}
        for method,(fact,kind) in names.items():
            with self.subTest(method=method):
                d=detail(method);baseline=v11.assess_detail(d);empty=v12.assess_detail(d)
                self.assertEqual(empty['score_lower'],0);self.assertEqual(empty['v1_1_score_lower'],baseline['score_lower'])
                attach(d,{'position_geometry':[token('POSITION_RAW_GEOMETRY','same_native_bar',{'bounds':[1,2]})],
                          fact:[token(kind,'same_native_bar',{'actual_signal_check':True})]})
                result=v12.assess_detail(d)
                self.assertEqual(atom(result,'position_geometry')['lower'],atom(baseline,'position_geometry')['lower'])
                self.assertGreater(atom(result,fact)['lower'],0)
                self.assertEqual(sum(g['weight'] for g in result['components'].values()),100)
                self.assertFalse(result['raw_proof_material_returned'])
                self.assertNotIn('subject_material',str(result['positive_atom_proof_ledger']))
                # Merely re-labeling identical evidence is not independence.
                a=token('POSITION_RAW_GEOMETRY','bar',{'same_fact':True})
                b=token(kind,'another_subject',{'same_fact':True})
                attach(d,{'position_geometry':[a],fact:[b]})
                result=v12.assess_detail(d)
                self.assertEqual(atom(result,'position_geometry')['lower'],0);self.assertEqual(atom(result,fact)['lower'],0)
                self.assertEqual(atom(result,fact)['upper'],atom(result,fact)['weight'])
    def test_g12_original_and_extra_same_reaction_even_different_hash(self):
        d=detail('G1');d['stage_score_evidence']={'schema':'GDT_STAGE_SCORE_FACTS_V1','candidate_id':d['candidate_id'],
            'facts':{'g12_historical_reaction_quality':{'state':'MEASURED','value':.8,'basis':'UNIT_EXTRA_REACTION'}}}
        origin=token('ORIGINAL_ROLE_REACTION','same_event',{'confirmed':True})
        extra=token('EXTRA_INDEPENDENT_REACTION','same_event',{'confirmed':True,'different_value':.8})
        role=token('POSITION_ORIGINAL_ROLE','zone',{'role':'support'})
        attach(d,{'position_original_role':[role,origin],'g12_historical_reaction_quality':[extra]})
        r=v12.assess_detail(d)
        self.assertEqual(atom(r,'g12_historical_reaction_quality')['lower'],0)
        self.assertEqual(atom(r,'position_original_role')['lower'],0)
        distinct=token('EXTRA_INDEPENDENT_REACTION','extra_event',{'reaction_ratio':.8})
        attach(d,{'position_original_role':[role,origin],'g12_historical_reaction_quality':[distinct]})
        self.assertEqual(atom(v12.assess_detail(d),'g12_historical_reaction_quality')['lower'],8)
        attach(d,{'position_original_role':[role],'g12_historical_reaction_quality':[distinct]})
        self.assertEqual(atom(v12.assess_detail(d),'g12_historical_reaction_quality')['lower'],0)
    def test_known_false_na_and_future_do_not_become_positive(self):
        d=detail('G5');d['stage_score_evidence']={'schema':'GDT_STAGE_SCORE_FACTS_V1','candidate_id':d['candidate_id'],
            'facts':{'breakout_quality':{'state':'FALSE','basis':'UNIT_FALSE'},'future_layout_geometry':{'state':'FUTURE','basis':'NO_FUTURE_C'},'future_layout_accessibility':{'state':'NA','basis':'UNIT_NA'}}}
        r=v12.assess_detail(d)
        self.assertEqual(atom(r,'breakout_quality')['upper'],0)
        self.assertEqual(atom(r,'future_layout_geometry')['state'],'FUTURE')
        self.assertEqual(atom(r,'future_layout_accessibility')['state'],'NA')
        self.assertEqual(r['threshold'],60)
        self.assertFalse(r['display_eligible'])
        # Tamper material but leave ID string unchanged; cannot create points.
        t=token('POSITION_RAW_GEOMETRY','zone',{'bounds':[1,2]});t['observation_material']['measurement']['bounds']=[1,3]
        attach(d,{'position_geometry':[t]})
        self.assertEqual(atom(v12.assess_detail(d),'position_geometry')['lower'],0)
