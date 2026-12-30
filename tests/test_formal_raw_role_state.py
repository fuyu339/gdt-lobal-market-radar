"""SQLite chronological original raw role observation protocol."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from src.production.structure.formal_obstacle_v2 import digest
from src.production.structure.formal_obstacle_v2_producer import RawRoleDraft,V2CandidateInputs
from src.production.structure.formal_raw_role_state import _persist,read_raw_role_observation,observe_actual_raw_roles
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.structure.registry import ZoneRegistry

def moment(day):return f'2025-01-{day:02d}T00:00:00+00:00'

def data(day,events=('r1',),**changes):
    h=digest([])
    d=RawRoleDraft('raw1','D1','horizontal',h,'VERIFIED_HORIZONTAL',h,(10.,11.),'support',
                   moment(1),moment(1),moment(day),events,2.,'candidate-only-fused',77,None,None,None)
    d=replace(d,**changes)
    return V2CandidateInputs('SYNTHETIC_ONLY','PARTIAL_REVIEWED_INPUTS','synthetic protocol',
        {'source_id':'synthetic','instrument_id':'SYNTHETIC_TEST','execution_timeframe':'D1',
         'rules_hash':h,'market_as_of':moment(day),'decision_at':moment(day),'registry_known_at':moment(day)},
         (),(),(d,),())

def save(path,inputs,when):return _persist(path,inputs,'scope',observed_at=when,lane='SYNTHETIC_ONLY')

class RawRoleStateTests(unittest.TestCase):
    def test_versions_and_independent_readback(self):
        with TemporaryDirectory() as temp:
            p=Path(temp)/'state.sqlite'
            a=save(p,data(2),moment(3))
            self.assertEqual(a['versioned_roles'],1)
            self.assertEqual(save(p,data(2),moment(4))['observed_at'],a['observed_at'])
            self.assertEqual(save(p,data(2),moment(4))['status'],'ALREADY_OBSERVED')
            b=save(p,data(3),moment(4))
            c=save(p,data(4,('r1','r2')),moment(5))
            d=save(p,data(5,('r1','r2'),bounds=(10.,12.)),moment(6))
            x=read_raw_role_observation(p,a['observation_id'],'raw1',known_by=moment(3))
            y=read_raw_role_observation(p,b['observation_id'],'raw1',known_by=moment(4))
            z=read_raw_role_observation(p,c['observation_id'],'raw1',known_by=moment(5))
            self.assertEqual((x['version'],y['version'],z['version']),(1,1,2))
            self.assertEqual(x['first_version_observed_at'],x['observed_at'])
            self.assertNotEqual(y['first_version_observed_at'],y['observed_at'])
            self.assertNotEqual(x['version'],77)
            self.assertFalse(z['formal_role_ready'])
            self.assertEqual(read_raw_role_observation(p,d['observation_id'],'raw1',known_by=moment(6))['status'],'UNKNOWN_AT_OBSERVATION')
            # A later matching shape is not a reconstructed continuous role after an unresolved observation.
            e=save(p,data(6,('r1','r2')),moment(7))
            self.assertEqual(e['unknown_roles'],1)
            self.assertEqual(read_raw_role_observation(p,c['observation_id'],'raw1',known_by=moment(4))['status'],'UNKNOWN_AT_REQUESTED_CLOCK')
            with self.assertRaisesRegex(ValueError,'HISTORICAL_REPLAY'):
                save(p,data(3,('r1','different')),moment(8))
            with self.assertRaisesRegex(ValueError,'CLOCK_INVALID'):
                save(p,data(8),moment(7))
            with self.assertRaisesRegex(ValueError,'CLOCK_INVALID'):
                save(p,data(8),'2050-01-01T00:00:00+00:00')

    def test_actual_entry_cannot_accept_fabricated_partial_input_or_missing_source(self):
        with TemporaryDirectory() as temp:
            p=Path(temp)/'state.sqlite';missing=Path(temp)/'absent.sqlite'
            with ZoneRegistry(Path(temp)/'candidate.sqlite') as reg:
                params=dict(registry=reg,registry_scope='scope',logical_snapshot_id='logic',registry_known_at=moment(2))
                bogus=replace(data(2),lane='ACTUAL_REVIEW_ONLY')
                self.assertEqual(observe_actual_raw_roles(p,bogus,**params)['status'],'NOT_RUN')
                q=ActualAttentionRequest(missing,'physical','G18','D1',moment(2),moment(2))
                self.assertEqual(observe_actual_raw_roles(p,q,**params)['status'],'NOT_RUN')
            self.assertFalse(p.exists())
            self.assertFalse(missing.exists())
            with self.assertRaises(ValueError):_persist(p,data(2),'scope',observed_at=moment(3),lane='ACTUAL_REVIEW_ONLY')

    def test_ambiguous_conversion_not_versioned(self):
        with TemporaryDirectory() as temp:
            p=Path(temp)/'state.sqlite'
            a=save(p,data(2,disposition='VERIFIED_CONVERTED',conversion_review_digest=digest(['ret'])),moment(3))
            self.assertEqual(a['versioned_roles'],0)
            self.assertEqual(a['unknown_roles'],1)
            self.assertEqual(read_raw_role_observation(p,a['observation_id'],'raw1',known_by=moment(3))['status'],'UNKNOWN_AT_OBSERVATION')

if __name__=='__main__':unittest.main()
