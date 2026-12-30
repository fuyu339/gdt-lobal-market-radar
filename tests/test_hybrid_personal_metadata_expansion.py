from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,sqlite3,unittest
from src.collectors import hybrid_personal_collector as c
from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b
from tests.test_hybrid_personal_batch import Fake
from tests.test_hybrid_personal_daily import PersonalDaily

class MetaFake(Fake):
    def send(self,path,params,key):
        if path=='/api_usage':return super().send(path,params,key)
        self.calls.append((self.t,path,dict(params)))
        if path=='/symbol_search':
            if params['symbol']==self.unknown:raise ValueError('PERSONAL_NETWORK_OR_HTTP_STOP')
            obj={'status':'ok','data':[{'symbol':params['symbol'],'access':{'plan':'basic' if params['symbol']!=self.bad else 'pro'}}]}
        elif path=='/cryptocurrencies':
            obj={'data':[{'symbol':params['symbol'],'available_exchanges':['Binance'],'currency_quote':'Tether'}]}
        elif path=='/earliest_timestamp':
            stamp=datetime(2025,1,1,tzinfo=timezone.utc)
            obj={'datetime':stamp.strftime('%Y-%m-%d %H:%M:%S'),'unix_time':int(stamp.timestamp())}
        else:raise AssertionError('NO_PRICE_REQUEST')
        return json.dumps(obj).encode(),self.t

class ExpansionMetadata(unittest.TestCase):
    def test_batch_same_ledger_and_no_price_no_replay(self):
        with TemporaryDirectory() as d:
            f=MetaFake();r=f.run(d,metadata_batch='1')
            self.assertEqual(r['actual_requests'],10)
            self.assertEqual(r['status'],'METADATA_PASS_RECORDED')
            self.assertEqual(len(r['expansion_metadata']['status_by_asset']),3)
            self.assertEqual({x[2].get('symbol') for x in f.calls[1:]},{'GBP/CAD','GBP/CHF','CAD/CHF'})
            self.assertEqual(f.run(d,metadata_batch='1')['status'],'METADATA_NO_REPLAY')
            with sqlite3.connect(Path(d)/'personal-quota.sqlite') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM debits').fetchone()[0],10)
                rows=db.execute('SELECT status,receipt FROM expansion_metadata').fetchall()
                self.assertTrue(all(s=='METADATA_COMPLETE_PRICE_RIGHTS_UNVERIFIED' and json.loads(r)['price_entitlement']=='NOT_VERIFIED' for s,r in rows))
            self.assertEqual(f.run(d,assets=('G18',),metadata_batch='2')['actual_requests'],7)
            self.assertEqual(len(c.ALLOWED),12)
            self.assertFalse(c._metadata_route_allowed('/symbol_search',{'symbol':'EUR/CAD','show_plan':'true'}))
    def test_unknown_and_high_plan_no_replay(self):
        with TemporaryDirectory() as d:
            f=MetaFake(bad='GBP/CAD',unknown='GBP/CHF')
            r=f.run(d,metadata_batch='1')
            self.assertEqual(r['actual_requests'],3)
            with sqlite3.connect(Path(d)/'personal-quota.sqlite') as db:
                self.assertEqual(db.execute('SELECT status FROM expansion_metadata ORDER BY asset').fetchall(),[('HIGHER_OR_UNKNOWN_PLAN',),('ATTEMPTED_UNKNOWN',)])
                self.assertEqual(db.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0],1)
            f.unknown=None
            self.assertEqual(f.run(d,metadata_batch='1')['actual_requests'],4)
            self.assertEqual(f.run(d,metadata_batch='1')['actual_requests'],0)
    def test_manual_preserves_exact_report_and_day_db(self):
        helper=PersonalDaily();helper.setUp();self.addCleanup(helper.doCleanups)
        root,store=helper.root,helper.store
        daily.run(root/'first',store,lambda:None,now=helper.now,allow_new=True,capture=helper.capture,scan=helper.scan,archive_report=lambda o,r:list(o.iterdir()))
        _,before=b.latest(store,daily.DATA)
        def capture(path,**kwargs):
            self.assertEqual(kwargs['metadata_batch'],'1')
            with sqlite3.connect(path/daily.EXTRA[0]) as q:q.execute('INSERT INTO fixture VALUES (2)')
            return {'actual_requests':1,'status':'METADATA_PASS_RECORDED'}
        result=daily.run_metadata(root/'meta',store,lambda:None,batch='1',capture=capture)
        self.assertEqual(result['status'],'METADATA_PASS_RECORDED')
        _,after=b.latest(store,daily.DATA)
        self.assertEqual(set(before['files']),set(after['files']))
        self.assertEqual(before['files'][daily.EXTRA[1]],after['files'][daily.EXTRA[1]])
        for k in before['files']:
            if k not in before['databases']:self.assertEqual(before['files'][k],after['files'][k])
        self.assertNotEqual(before['files'][daily.EXTRA[0]],after['files'][daily.EXTRA[0]])
    def test_metadata_invalid_batch_and_schedule_block_before_credentials(self):
        with TemporaryDirectory() as d:
            f=MetaFake()
            with self.assertRaisesRegex(ValueError,'PERSONAL_METADATA_SCOPE'):f.run(d,metadata_batch='4')
            self.assertFalse(f.calls)
            with patch.object(daily,'schedule_eligible',return_value=True),patch.object(daily.backup,'DriveStore') as store:
                self.assertEqual(daily.main(['--state',d,'--credentials',d,'--metadata-batch','1']),3)
                store.assert_not_called()
