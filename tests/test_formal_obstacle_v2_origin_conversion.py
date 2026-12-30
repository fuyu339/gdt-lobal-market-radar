"""V2 role conversion / origin-only §13.2 separation; synthetic only."""
from dataclasses import replace
from unittest import TestCase
from src.production.structure.formal_obstacle_v2 import (ImpulseOriginEvidence,RoleConversionEvidence,
    evaluate_path, verify, _rows)
from tests.test_formal_obstacle_v2 import fixture, rows, path, H, OLD, T

class TestV2OriginConversion(TestCase):
    def test_independent_impulse_origin_is_not_a_target(self):
        u=fixture();m=u.members[0]
        two=ImpulseOriginEvidence("5c1b000f7b3da422a1ab0ea4d5e075153ff8f932e970ce34ee9ccb2cdf78d983",H,H,("r1","r6"))
        m=replace(m,method="impulse_origin",stars=None,reaction_ids=("r1","r6"),impulse_origin=two)
        nearer=replace(m,stable_id="nearer_origin",role="resistance",bounds=(104.,105.),
                       reaction_ids=("r7","r8"),impulse_origin=replace(two,two_test_ids=("r7","r8")))
        u=rows(replace(u,members=(m,*u.members[1:],nearer)))
        self.assertTrue(verify(u)[0])
        self.assertNotIn("nearer_origin",{r[0] for r in _rows(u)})
        for strategy in ("PA","G1"):
            r=evaluate_path(u,path(u,strategy))
            self.assertEqual(r["obstacle_id"],"trend")
            self.assertAlmostEqual(r["gross_RR"],7.75/3)
            self.assertIsNone(r["formal_net_RR"])
        self.assertFalse(verify(rows(replace(u,members=(replace(m,impulse_origin=None),*u.members[1:]))))[0])
        self.assertFalse(verify(rows(replace(u,members=(replace(m,impulse_origin=replace(two,two_test_ids=("r1","r1"))),*u.members[1:]))))[0])
        actual=replace(u,root=replace(u.root,lane="ACTUAL_REVIEW_ONLY"))
        self.assertIsNone(evaluate_path(actual,path(actual))["formal_net_RR"])

    def test_conversion_independent_retest_time_and_no_double_credit(self):
        u=fixture()
        # The new resistance is closer than the trendline and has no
        # horizontal star rating. Conversion is §29.1 evidence in its own
        # right, not a fabricated third star or a new geometric method.
        conversion=RoleConversionEvidence("support","r-retest",T,H)
        near=replace(u.members[0],stable_id="conversion",role="resistance",bounds=(104.,105.),
                     stars=None, reaction_ids=("r6",),conversion=conversion,known_at=T)
        u=rows(replace(u,members=(*u.members,near)))
        self.assertTrue(verify(u)[0])
        record=next(r for r in _rows(u) if r[0]=="conversion")
        self.assertEqual((record[4],record[5],record[6]),("role_conversion",T,T))
        for strategy in ("PA","G1"):
            r=evaluate_path(u,path(u,strategy))
            self.assertEqual(r["obstacle_id"],"conversion")
            self.assertAlmostEqual(r["target"],103.75)
            self.assertIsNone(r["formal_net_RR"])
        for wrong in (replace(conversion,retest_event_id="r1"),replace(conversion,original_role="resistance"),
                      replace(conversion,retest_at="2026-01-06T00:00:00Z")):
            broken=rows(replace(u,members=(*u.members[:-1],replace(near,conversion=wrong))))
            self.assertFalse(verify(broken)[0])
        missing=rows(replace(u,members=(*u.members[:-1],replace(near,conversion=None))))
        self.assertFalse(verify(missing)[0])
