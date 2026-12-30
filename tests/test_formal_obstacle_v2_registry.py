import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from src.production.structure.formal_obstacle_v2_registry import read_actual_v2_registry,_member_map
from src.production.structure.registry import ZoneRegistry
from src.production.__main__ import rule_hash
from tests.test_formal_obstacle_v2 import fixture
from tests.test_production_zone_registry import zone,clustering,ts

class TestV2ActualReadback(unittest.TestCase):
    def test_actual_grant_gate_precedes_source_read(self):
        with TemporaryDirectory() as temp:
            missing=Path(temp)/'must-not-create.sqlite'
            u=fixture()
            r=replace(u.root,lane='ACTUAL_REVIEW_ONLY',instrument_id='G18',rules_hash=rule_hash())
            u=replace(u,root=r)
            with ZoneRegistry(Path(temp)/'registry.sqlite') as registry:
                result=read_actual_v2_registry(u,db_path=missing,registry=registry,registry_scope='G18')
                self.assertEqual(result['reason'],'EXACT_DATED_FORMAL_PRIVATE_SOURCE_GRANT_MISSING')
                self.assertFalse(result['source_verified'])
                self.assertFalse(result['formal_obstacle_set_verified'])
                self.assertIsNone(result['formal_net_RR'])
                self.assertFalse(missing.exists())
                self.assertEqual(read_actual_v2_registry(fixture(),db_path=missing,registry=registry,registry_scope='G18')['reason'],'ACTUAL_V2_SCOPE_REQUIRED')
    def test_candidate_registry_exact_member_and_parent(self):
        from src.production.structure import record_cluster_versions
        with TemporaryDirectory() as temp:
            p=Path(temp)/'registry.sqlite'
            clusters=clustering(zone('parent','W1'),zone('child','D1',low=9.1,high=9.5))
            d=record_cluster_versions(clusters,ts(15))
            ids={x.timeframe:x.zone_id for x in d.values()}
            with ZoneRegistry(p) as reg:
                batch=reg.append('SYNTHETIC_V2_READBACK',clusters,ts(15),parent_links={ids['D1']:ids['W1']})
            with ZoneRegistry(p) as reg:
                read=reg.as_of('SYNTHETIC_V2_READBACK',ts(15))
                rows={x['zone_id']:{'timeframe':x['timeframe'],'kind':x['kind'],
                       'bounds':(x['zone_lower'],x['zone_upper']),'constituents':tuple(x['constituent_ids']),
                       'actual_parent_id':x['parent_zone_id']} for x in read['zones']}
                self.assertEqual(len(_member_map({'rows':rows},read,reg,'SYNTHETIC_V2_READBACK',ts(15))),2)
                self.assertFalse(batch['formal_eligible'])
                wrong={k:dict(v) for k,v in rows.items()}
                child=ids['D1'];wrong[child]['actual_parent_id']=None
                with self.assertRaisesRegex(ValueError,'PARENT_VERSION_MISMATCH'):
                    _member_map({'rows':wrong},read,reg,'SYNTHETIC_V2_READBACK',ts(15))
