import unittest
from copy import deepcopy
from src.research_simplified import hybrid_stage_score_v12 as v12,hybrid_stage_score_v11 as v11
from src.research_simplified.hybrid_math import digest
from tests.test_hybrid_stage_score import detail

def token(kind,subject,observation):
    return v12._token(kind,{'source':'SYNTHETIC_UNIT','subject':subject},{'source':'SYNTHETIC_UNIT','measurement':observation})

def standard_token(d,subject='UNIT_PA'):
    label='2024-01-21T00:00:00+00:00';values=(100.,100.5,94.,100.2)
    d.update(B_nominal_observation=label,current_market_label=label,reference_current_close=values[-1])
    return v12._token('PA_STANDARD_PATTERN',{'source':'SYNTHETIC_UNIT','subject':subject},
                      {'evidence':{'bars':[[label,*(v.hex() for v in values)]],
                                   'signal_closed':[True],'standard_pattern':'PINBAR'}})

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
                          fact:[standard_token(d,'same_native_bar') if method=='PA' else token(kind,'same_native_bar',{'actual_signal_check':True})]})
                result=v12.assess_detail(d)
                self.assertEqual(atom(result,'position_geometry')['lower'],atom(baseline,'position_geometry')['lower'])
                if method in ('G3','G5'):
                    self.assertEqual(atom(result,fact)['lower'],0)
                else:self.assertGreater(atom(result,fact)['lower'],0)
                self.assertEqual(sum(g['weight'] for g in result['components'].values()),100)
                self.assertFalse(result['raw_proof_material_returned'])
                self.assertNotIn('subject_material',str(result['positive_atom_proof_ledger']))
                # Merely re-labeling identical evidence is not independence.
                a=token('POSITION_RAW_GEOMETRY','bar',{'same_fact':True})
                b=standard_token(d,'another_subject') if method=='PA' else token(kind,'another_subject',{'same_fact':True})
                if method=='PA':a=v12._token('POSITION_RAW_GEOMETRY',a['subject_material'],b['observation_material'])
                attach(d,{'position_geometry':[a],fact:[b]})
                result=v12.assess_detail(d)
                self.assertEqual(atom(result,'position_geometry')['lower'],atom(baseline,'position_geometry')['lower'] if method in ('G3','G5') else 0);self.assertEqual(atom(result,fact)['lower'],0)
                self.assertEqual(atom(result,fact)['upper'],atom(result,fact)['weight'])
    def test_standard_engulfing_mirrored_and_strict_edge(self):
        for side in ('long','short'):
            d=detail('PA');d.update(pattern='ENGULFING',direction=side)
            values=[(101.,102.,98.,99.),(98.5,102.,98.,101.5)] if side=='long' else [(99.,102.,98.,101.),(101.5,102.,98.,98.5)]
            labels=['2024-01-20T00:00:00+00:00','2024-01-21T00:00:00+00:00']
            d.update(B_nominal_observation=labels[-1],current_market_label=labels[-1],reference_current_close=values[-1][-1])
            def proof(vals):
                rows=[[stamp,*(v.hex()for v in row)]for stamp,row in zip(labels,vals)]
                return v12._token('PA_STANDARD_PATTERN',{'source':'SYNTHETIC_UNIT','subject':'same_signal'},
                    {'evidence':{'bars':rows,'signal_closed':[True,True],'standard_pattern':'ENGULFING'}})
            attach(d,{'pa_standard_shape':[proof(values)]})
            self.assertGreater(atom(v12.assess_detail(d),'pa_standard_shape')['lower'],0)
            # Equal body edges are not a strict engulfing.
            equal=[values[0],(values[0][-1],102.,98.,values[0][0])]
            d['reference_current_close']=equal[-1][-1]
            attach(d,{'pa_standard_shape':[proof(equal)]})
            self.assertEqual(atom(v12.assess_detail(d),'pa_standard_shape')['lower'],0)

    def test_four_breakout_classes_use_mirror_frozen_buffer(self):
        for method in ('G3','G4','G5','G6'):
            d=detail(method)
            d.update(instrument_id='SYNTHETIC_G_BREAKOUT_UNIT',B_nominal_observation='B')
            scope=[d['instrument_id'],'SYNTHETIC_FIXTURE','D1']
            long=d['direction']=='long'
            eligible=101.5 if long else 98.5
            def proof(close,buf=.2,clock='B'):
                bar=[clock,*(float(v).hex()for v in (100,max(100,close)+.1,min(100,close)-.1,close))]
                return v12._token('G_BREAKOUT_B',{'source':scope,'identity':scope+[clock,'zone',d['direction']]},
                    {'evidence':{'breakout_bar':[bar],'breakout_boundary':[99.,101.],'prior_ATR':2.,'tick_size':.01,
                                  'original_buffer':buf,'replayed_breakout_idx':22}})
            def score(t):
                attach(d,{'breakout_valid':[t]})
                return atom(v12.assess_detail(d),'breakout_valid')
            self.assertGreater(score(proof(eligible))['lower'],0)
            for invalid in (proof(101.1 if long else 98.9),proof(eligible,.01),proof(eligible,clock='A')):
                self.assertEqual(score(invalid)['lower'],0)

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
        # Proper distinct historical proof must bind two origin anchors,
        # an independent post-origin response and the exact frozen bucket.
        scope=['UNIT_ASSET','SYNTHETIC_UNIT','D1']
        def clock(day):return f'2024-01-{day:02d}T00:00:00+00:00'
        def reaction(kind,day,mag=1.2,delta=3):
            return v12._token(kind,{'source':scope,'identity':scope+[clock(day)]},
                {'source_frame_sha256':'f'*64,'evidence':{'exact_origin_geometry':zone,'reaction_clock_and_magnitude':
                    [clock(day),clock(day+1),clock(day+2),clock(day+delta),mag,'CONFIRMED']}})
        # Same-period reaction ledgers from a different A geometry or frame
        # must not be borrowed for an otherwise valid candidate.
        zone=['horizontal','support','S1',0,[clock(1),clock(7)]]
        d['instrument_id']=scope[0];d['original_role']='support'
        d['structure_id']=digest(scope+[zone])
        d['candidate_id']=digest([d['snapshot_id'],'G1',zone,d['direction']])
        d['physical_id']=digest([d['structure_id'],'G1',d['direction']])
        d['stage_score_evidence']['candidate_id']=d['candidate_id']
        role=v12._token('POSITION_ORIGINAL_ROLE',{'source':scope,'identity':scope+[zone]},
                         {'source_frame_sha256':'f'*64,'evidence':{'role':'support'}})
        geometry=v12._token('POSITION_RAW_GEOMETRY',{'source':scope,'identity':scope+[zone]},
                             {'source_frame_sha256':'f'*64,'evidence':{'exact_origin_geometry':zone}})
        origin1=reaction('ORIGINAL_ROLE_REACTION',1)
        origin2=reaction('ORIGINAL_ROLE_REACTION',7)
        distinct=reaction('EXTRA_INDEPENDENT_REACTION',13)
        d['current_market_label']=clock(21)
        attach(d,{'position_geometry':[geometry],'position_original_role':[role,origin1,origin2],'g12_historical_reaction_quality':[distinct]})
        self.assertEqual(atom(v12.assess_detail(d),'g12_historical_reaction_quality')['lower'],8)
        for change in ('foreign_geometry','foreign_frame'):
            tokens=deepcopy([origin1,origin2,distinct])
            for t in tokens:
                o=t['observation_material']
                if change=='foreign_geometry':o['evidence']['exact_origin_geometry']=['unrelated zone']
                else:o['source_frame_sha256']='a'*64
                t['observation']=digest(o)
            attach(d,{'position_geometry':[geometry],'position_original_role':[role,*tokens[:2]],
                      'g12_historical_reaction_quality':[tokens[2]]})
            self.assertEqual(atom(v12.assess_detail(d),'g12_historical_reaction_quality')['lower'],0,change)
        for bad in (reaction('EXTRA_INDEPENDENT_REACTION',13,.6),
                    reaction('EXTRA_INDEPENDENT_REACTION',8),
                    reaction('EXTRA_INDEPENDENT_REACTION',18)):
            attach(d,{'position_geometry':[geometry],'position_original_role':[role,origin1,origin2],'g12_historical_reaction_quality':[bad]})
            self.assertEqual(atom(v12.assess_detail(d),'g12_historical_reaction_quality')['lower'],0)
        attach(d,{'position_geometry':[geometry],'position_original_role':[role],'g12_historical_reaction_quality':[distinct]})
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

    def test_pa_partial_shape_preserves_known_negative_and_independent_positive(self):
        # Recompute with the actual independent class scorer, not a
        # preassigned report total. K1 true/K3 false means exactly 5/10.
        for negative in ('KNOWN_FALSE','UNKNOWN'):
            d=detail('PA')
            d['components']['signal']['evidence'][3]=negative
            from datetime import datetime,timedelta,timezone
            def bar(i,values):
                return [(datetime(2024,1,1,tzinfo=timezone.utc)+timedelta(days=i)).isoformat(),*(float(v).hex() for v in values)]
            prior=[bar(i,(100,101,99,100)) for i in range(20)]
            signal=bar(20,(100,102,93,101.5));d.update(B_nominal_observation=signal[0],current_market_label=signal[0],reference_current_close=101.5)
            d.update(instrument_id='UNIT_PA',origin_period='D1')
            scope=[d['instrument_id'],'SYNTHETIC_UNIT',d['origin_period']]
            key=['fixed_unit_geometry']
            subject={'source':scope,'identity':scope+[[signal[0]],d['direction']]}
            geom=v12._token('POSITION_RAW_GEOMETRY',{'source':scope,'identity':scope+[key]},
                           {'source_frame_sha256':'f'*64,'evidence':{'exact_origin_geometry':key}})
            def shape(kind,evidence):
                return v12._token(kind,subject,{'source_frame_sha256':'f'*64,'evidence':evidence})
            standard=shape('PA_STANDARD_PATTERN',{'bars':[signal],'standard_pattern':'PINBAR','signal_closed':[True],'signal_atr_prior':2.})
            k1=shape('PA_K1_SHAPE',{'pattern_extent':9.,'prior_ATR':2.,'prior20_median_range':2.,'prior20_bars':prior,'prior20_closed':[True]*20,'result':True})
            k3=shape('PA_K3_SHAPE',{'pattern_extent':9.,'left_bar':[prior[-1]],'left_closed':True,'pattern_open':100.,'pattern_close':101.5,'result':False})
            attach(d,{'position_geometry':[geom],'pa_shape_quality':[k1],'pa_standard_shape':[standard]})
            r=atom(v12.assess_detail(d),'pa_shape_quality')
            self.assertEqual((r['lower'],r['upper']),(5,5 if negative=='KNOWN_FALSE' else 10))
            attach(d,{'position_geometry':[geom],'pa_shape_quality':[k1,k3],'pa_standard_shape':[standard]})
            r=atom(v12.assess_detail(d),'pa_shape_quality')
            self.assertEqual((r['lower'],r['upper']),(5,5))
            # Missing or contradictory positive proof cannot manufacture 5.
            attach(d,{'position_geometry':[geom],'pa_shape_quality':[k3],'pa_standard_shape':[standard]})
            r=atom(v12.assess_detail(d),'pa_shape_quality')
            self.assertEqual((r['state'],r['lower']),('UNKNOWN',0))
