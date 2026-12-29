"""Chapter 29.1 boundary tests: cannot infer missing/unknown is an exclusion."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
import pandas as pd
from src.production.pa import ObstacleEvidence, _target, TRUE, FALSE, UNKNOWN
from src.production.g import Obstacle, _first_obstacle

AT=pd.Timestamp("2025-01-02T00:00:00Z")
PRE=AT-pd.Timedelta(hours=4)
P=ObstacleEvidence("far",108.,108.5,"resistance",PRE,PRE,True,True,4.)
G=Obstacle("far",108.,108.5,"resistance",4.,"horizontal",True,10,True)

class ObstacleCompleteness(unittest.TestCase):
    def pa(self,rows,complete=True):
        return _target(rows,"long",100.,3.,AT,"source",complete=complete)
    def g(self,rows,complete=True):
        return _first_obstacle(rows,SimpleNamespace(zone_id="source"),"long",11,100.,3.,.15,complete)

    def test_empty_audit_is_distinct_from_missing_audit(self):
        self.assertEqual(self.pa([]),(None,FALSE))
        self.assertEqual(self.pa([],False),(None,UNKNOWN))
        self.assertEqual(self.g([]),(None,None,False,"AUDITED_NO_RELIABLE_OBSTACLE_WITHIN_4ATR"))
        self.assertEqual(self.g([],False),(None,None,None,"OBSTACLE_SET_INCOMPLETE"))
        self.assertEqual(self.pa([P],False),(None,UNKNOWN))
        self.assertEqual(self.g([G],False),(None,None,None,"OBSTACLE_SET_INCOMPLETE"))

    def test_unknown_role_or_nonverified_exclusion_blocks_nearer(self):
        p=replace(P,obstacle_id="near",lower=101.,upper=101.5)
        g=replace(G,obstacle_id="near",lower=101.,upper=101.5)
        for pp,gg in ((replace(p,kind="unknown"),replace(g,role="unknown")),
                      (replace(p,evidence_verified=False,valid=False),replace(g,evidence_verified=False,valid=False)),
                      (replace(p,kind="support",evidence_verified=None),replace(g,role="support",evidence_verified=None)),
                      (replace(p,stars=None),replace(g,stars=None)),
                      (replace(p,valid=False,created_at=None),replace(g,valid=False,available_idx=None)),
                      (replace(p,kind="support",confirmed_at=None),replace(g,role="support",available_idx=-1)),
                      (replace(p,stars=2.,confirmed_at=None),replace(g,stars=2.,available_idx=.5))):
            self.assertEqual(self.pa([P,pp]),(None,UNKNOWN))
            self.assertEqual(self.g([G,gg]),(None,None,None,"NEARER_OBSTACLE_UNVERIFIED"))

    def test_explicitly_invalid_low_star_or_future_region_excluded(self):
        p=replace(P,obstacle_id="near",lower=101.,upper=101.5)
        g=replace(G,obstacle_id="near",lower=101.,upper=101.5)
        for pp,gg in ((replace(p,valid=False),replace(g,valid=False)),
                      (replace(p,stars=2.),replace(g,stars=2.)),
                      (replace(p,created_at=AT+pd.Timedelta(hours=4)),replace(g,available_idx=12))):
            self.assertEqual(self.pa([P,pp]),(P,TRUE))
            self.assertEqual(self.g([G,gg])[1:3],("far",True))

    def test_duplicate_identity_rejected_even_if_values_identical(self):
        self.assertEqual(self.pa([P,P]),(None,UNKNOWN))
        self.assertEqual(self.g([G,G]),(None,None,None,"DUPLICATE_OBSTACLE_ID"))

    def test_valid_nonhorizontal_barrier_nearer_than_far_high_star(self):
        geometry=SimpleNamespace(zone_id="gap",zone_lower=101.,zone_upper=101.5,
                     kind="resistance",confirmed_at=PRE,created_at=PRE,active=True,
                     zone_stars=2.,evidence_types=("gap",))
        p=ObstacleEvidence.from_structure(geometry,evidence_verified=True)
        g=replace(G,obstacle_id="gap",lower=101.,upper=101.5,kind="gap",stars=2.)
        self.assertEqual(self.pa([P,p]),(p,TRUE))
        self.assertEqual(self.g([G,g])[1:3],("gap",True))

if __name__=="__main__":unittest.main()
