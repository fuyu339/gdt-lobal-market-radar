import json,os,tempfile,unittest
from datetime import datetime
from pathlib import Path
from src.production.costs import COST_NAMES
from src.research_simplified.hybrid_private_broker_context import FILENAME,SCHEMA,load,apply
from tests import test_hybrid_g12_entry_priority as fixture_module

class OwnerBrokerContext(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.path=self.root/FILENAME
        self.now=datetime.fromisoformat('2026-12-30T00:10:00+00:00')
    def packet(self,d):
        return {'instrument_id':d['instrument_id'],'direction':d['direction'],'broker':'synthetic test only',
            'evidence_sha256':'a'*64,'quote_at':'2026-12-30T00:00:00Z','received_at':'2026-12-30T00:01:00Z',
            'quote_valid_through':'2026-12-30T00:20:00Z','cost_effective_at':'2026-12-29T00:00:00Z',
            'cost_valid_through':'2026-12-31T00:00:00Z','bid':99.99,'ask':100.01,
            'components':{n:dict(win=.021 if n=='spread' else .01,loss=.021 if n=='spread' else .01,
              applicability='APPLICABLE',evidence='synthetic test') for n in COST_NAMES}}
    def write(self,e):
        self.path.write_text(json.dumps({'schema':SCHEMA,'entries':[e]}));os.chmod(self.path,0o600)
    def test_mirror_and_optional_absence_never_formal(self):
        for strategy in ('G1','G2'):
            d=fixture_module.G12EntryPriority().example(strategy)
            self.write(self.packet(d));status,rows=load(self.root,now=self.now)
            self.assertEqual(status,'OWNER_BROKER_CONTEXT_PARSED')
            v=apply(d,(status,rows));self.assertEqual(v['status'],'OWNER_BROKER_CONTEXT_SCENARIO_ONLY')
            self.assertTrue(any(p['conditional_net_RR_cost_scenario'] is not None for p in v['scenario_paths']))
            self.assertIsNone(v['formal_net_RR']);self.assertFalse(v['actual_quote_verified'])
            self.assertFalse(v['score_authority'])
        self.path.unlink()
        self.assertEqual(apply(d,load(self.root,now=self.now))['status'],'OWNER_BROKER_CONTEXT_MISSING')
    def test_stale_incomplete_and_withheld_are_unknown(self):
        d=fixture_module.G12EntryPriority().example('G1')
        e=self.packet(d);e['quote_valid_through']='2026-12-30T00:03:00Z'
        self.write(e)
        self.assertEqual(apply(d,load(self.root,now=self.now))['status'],'OWNER_BROKER_CONTEXT_STALE')
        e=self.packet(d);del e['components']['overnight'];self.write(e)
        self.assertEqual(load(self.root,now=self.now)[0],'OWNER_BROKER_CONTEXT_INVALID')
        self.write(self.packet(d));d['h4_aux_obstacle_status']='H4_AUDIT_FAILED'
        v=apply(d,load(self.root,now=self.now))
        self.assertTrue(all(p['conditional_net_RR_cost_scenario'] is None for p in v['scenario_paths']))
