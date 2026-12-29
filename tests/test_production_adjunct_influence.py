import unittest
from collections import Counter
from src.production.structure.fusion_audit import _candidate_influence_components,audit_adjunct_influence,_hash

class AdjunctInfluenceTests(unittest.TestCase):
    def test_distinct_fibonacci_ratio_identity_independently_verified(self):
        import numpy as np,pandas as pd
        from dataclasses import replace
        from src.production.structure.automatic import calculate_automatic_structure
        from src.production.structure.reviewer import oracle,_tr_atr,_raw_aux_integrity
        x=100+np.cumsum(np.random.default_rng(0).normal(0,.8,80))
        f=pd.DataFrame(dict(open=x-.1,high=x+.8,low=x-.8,close=x+.1,is_closed=True),
                       index=pd.date_range("2020-01-01",periods=80,tz="UTC"))
        r=calculate_automatic_structure({"D1":f},f.index[-1],include_raw_evidence=True)
        fib=r["raw_method_evidence"]["D1"]["fibonacci"]
        self.assertEqual(len(fib),2)
        self.assertEqual(len({z.zone_id for z in fib}),2)
        self.assertEqual(len({z.zone_lower for z in fib}),2)
        _,points=oracle(f,"D1",include_points=True)
        for z in fib:
            anchors=tuple(f.index.get_loc(t) for t in z.anchor_dates)
            self.assertFalse(_raw_aux_integrity(f,z,"fibonacci",anchors,_tr_atr(f),points))
        z=fib[0];anchors=tuple(f.index.get_loc(t) for t in z.anchor_dates)
        self.assertIn("AUXILIARY_ID_MISMATCH",_raw_aux_integrity(f,replace(z,zone_id=fib[1].zone_id),"fibonacci",anchors,_tr_atr(f),points))
        self.assertIn("FIBONACCI_ANCHOR_OR_RATIO_MISMATCH",_raw_aux_integrity(f,replace(z,zone_lower=z.zone_lower+.001,zone_upper=z.zone_upper+.001),"fibonacci",anchors,_tr_atr(f),points))

    def test_component_partition_cascade_and_role_compatibility(self):
        # A distant adjunct can affect connected components through a chain;
        # neither local .25/.5ATR nor actual current partition alone is proof.
        a=('D1','horizontal','A');b=('D1','impulse_origin','B');c=('D1','fibonacci','C');d=('D1','horizontal','D');e=('D1','impulse_origin','E')
        rows=[(a,10.,10.2,('support',)),(b,10.9,11.1,('support','resistance')),
              (c,11.8,12.,('support',)),(d,11.8,12.,('resistance',)),(e,15.,17.,('support',))]
        out=_candidate_influence_components(rows,1.)
        self.assertEqual(set(out[(a,'support')][0]),{a,b,c})
        self.assertEqual(out[(c,'support')][1],(10.,12.))
        self.assertEqual(set(out[(d,'resistance')][0]),{b,d})
        self.assertNotIn((d,'support'),out);self.assertNotIn((e,'support'),out)
    def test_actual_raw_membership_and_influence_bound(self):
        from test_production_structure_reviewer import IndependentReviewTests
        IndependentReviewTests.setUpClass()
        r=audit_adjunct_influence(IndependentReviewTests.frames,IndependentReviewTests.fin,IndependentReviewTests.cut,
              IndependentReviewTests.det,instrument_id='SYNTH')
        self.assertEqual(r['proof_sha256'],_hash({k:v for k,v in r.items() if k!='proof_sha256'}))
        self.assertEqual(r['actual_fusion_expected_sha256'],r['actual_fusion_actual_sha256'])
        self.assertTrue(r['rows']);self.assertFalse(r['formal_eligible'])
        # Impulse raw candidates must stay in the influence universe even
        # though their unapproved completion precludes actual fused membership.
        impulse=[x for x in r['rows'] if x['candidate_key'][1]=='impulse_origin']
        self.assertTrue(impulse)
        self.assertTrue(all(x['actual_candidate_membership'] is None and x['disposition']=='UNKNOWN' and x['state']=='POTENTIAL_FUSION_INFLUENCE' for x in impulse))
        self.assertTrue(any({g['role'] for g in x['possible_role_components']}=={'support','resistance'} for x in impulse))
        self.assertTrue(any(x['state']=='POTENTIAL_FUSION_INFLUENCE' for x in r['rows']))
        for x in r['rows']:
            if x['state']=='NONSTANDALONE_ISOLATED':self.assertEqual(x['candidate_key'][1],'fibonacci')
            for g in x['possible_role_components']:
                self.assertIn(x['candidate_key'],g['members'])
                self.assertTrue(g['influence_bounds'][0]<=x['geometry'][0]<=x['geometry'][1]<=g['influence_bounds'][1])
if __name__=='__main__':unittest.main()
