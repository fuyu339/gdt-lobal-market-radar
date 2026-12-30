"""Private owner scenario transport; actual local backup and report seam, no provider."""
import json,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from src.research_simplified import hybrid_private_broker_context as bc,hybrid_personal_daily as daily,hybrid_simple_backup as backup
from tests import test_hybrid_private_broker_context as broker_fixture
from tests import test_hybrid_g12_entry_priority as g_fixture
from tests import test_hybrid_personal_daily as daily_fixture

class BrokerTransport(unittest.TestCase):
    def test_optional_private_packet_reference_actual_daily_transport(self):
        h=daily_fixture.PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
        d=g_fixture.G12EntryPriority().example('G1')
        packet=broker_fixture.OwnerBrokerContext().packet(d)
        clock=datetime.now(timezone.utc);q=clock-timedelta(minutes=2);received=clock-timedelta(minutes=1);until=clock+timedelta(minutes=5)
        packet.update(quote_at=q.isoformat(),received_at=received.isoformat(),quote_valid_through=until.isoformat(),cost_effective_at=q.isoformat(),cost_valid_through=until.isoformat())
        raw=json.dumps({'schema':bc.SCHEMA,'entries':[packet]}).encode()
        h.store.put(bc.DRIVE_NAME,raw)
        before=h.store.get(bc.DRIVE_NAME)
        seen=[]
        def scan(root,assets,output,**kw):
            self.assertIn('analysis_at',kw)
            v=bc.apply(d,kw['broker_context']);seen.append(v)
            self.assertEqual(v['status'],'OWNER_BROKER_CONTEXT_SCENARIO_ONLY')
            self.assertTrue(any(p['conditional_net_RR_cost_scenario'] is not None for p in v['scenario_paths']))
            self.assertIsNone(v['formal_net_RR']);self.assertFalse(v['score_authority'])
            return {**h.scan(root,assets,output),'formal_net_RR':'UNKNOWN'}
        r=daily.run(h.root/'first',h.store,lambda:None,now=h.now,allow_new=True,capture=h.capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(r['broker_reference_status'],'OWNER_BROKER_CONTEXT_PARSED')
        self.assertEqual(len(seen),1);self.assertEqual(h.store.get(bc.DRIVE_NAME),before)
        _,m=backup.latest(h.store,daily.DATA);name=next(k for k in m['files'] if k.endswith('.run-summary.json'));target=h.root/'safe-summary.json';backup.reconstruct(h.store,m,name,target)
        self.assertEqual(json.loads(target.read_bytes())['broker_reference_status'],'OWNER_BROKER_CONTEXT_PARSED')
        self.assertNotIn('synthetic test only',target.read_text())
    def test_unknown_or_invalid_never_admits_and_report_survives(self):
        h=daily_fixture.PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
        h.store.put(bc.DRIVE_NAME,b'{"not_the_schema":true}')
        seen=[]
        def scan(root,assets,output,**kw):
            ctx=kw['broker_context'];seen.append(ctx)
            self.assertEqual(ctx,('OWNER_BROKER_CONTEXT_INVALID',{}))
            return h.scan(root,assets,output)
        r=daily.run(h.root/'first',h.store,lambda:None,now=h.now,allow_new=True,capture=h.capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()))
        self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(len(seen),1)
        class Unavailable:
            def names(self,name):raise OSError('UNAVAILABLE')
        self.assertEqual(bc.load_store(Unavailable()),('OWNER_BROKER_CONTEXT_UNAVAILABLE_OR_INVALID',{}))
        class Ambiguous:
            def names(self,name):return [name,name]
            def get(self,name):raise AssertionError('AMBIGUOUS_SHOULD_NOT_READ')
        self.assertEqual(bc.load_store(Ambiguous()),('OWNER_BROKER_CONTEXT_UNAVAILABLE_OR_INVALID',{}))
