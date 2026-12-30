from datetime import timedelta
from hashlib import sha256
import hmac,json,sqlite3,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from src.collectors import hybrid_personal_expansion_rights as rights,hybrid_personal_collector as c,hybrid_twelve_current as intake
from src.research_simplified import hybrid_personal_daily as daily
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from tests.test_hybrid_personal_batch import Fake

class ExpansionRights(unittest.TestCase):
    def permit(self,root,time,scope=('G31','G32','G33'),key='SYNTHETIC_FIXTURE_ONLY'):
        salt='ab'*32
        obj={'schema':rights.SCHEMA,'provider':rights.PROVIDER,'account_plan':'basic','valid_from_utc':(time-timedelta(days=1)).isoformat(),'valid_until_utc':(time+timedelta(days=3)).isoformat(),'provider_entitlement_evidence_sha256':'1'*64,'retention_evidence_sha256':'2'*64,'independent_review_evidence_sha256':'3'*64,'account_salt':salt,'account_binding':hmac.new(key.encode(),bytes.fromhex(salt),sha256).hexdigest(),'private_only':True,'scopes':{a:{'symbol':rights.ASSETS[a],'periods':['D1','H4'],'private_history':True} for a in scope}}
        path=Path(root)/'private-grant.json';path.write_text(json.dumps(obj));path.chmod(0o600);return path,sha256(path.read_bytes()).hexdigest()
    def test_unregistered_and_metadata_only_block_before_credentials(self):
        with TemporaryDirectory() as d:
            m=MetaFake();m.run(d,metadata_batch='1');p,pin=self.permit(d,m.t)
            f=Fake()
            with self.assertRaisesRegex(ValueError,'EXPANSION_RIGHTS_UNREGISTERED'):f.run(d,price_batch='1',expansion_rights=p)
            self.assertFalse(f.calls)
            with patch.object(daily.backup,'DriveStore') as store:
                self.assertEqual(daily.main(['--state',d,'--credentials',d,'--manual','--price-batch','1','--expansion-rights',str(p)]),3);store.assert_not_called()
    def test_account_and_metadata_gates(self):
        with TemporaryDirectory() as d:
            f=Fake();p,pin=self.permit(d,f.t)
            with patch.object(rights,'REVIEWED_RIGHTS_SHA256',{pin}):
                self.assertEqual(f.run(d,price_batch='1',expansion_rights=p)['status'],'EXPANSION_NO_VERIFIED_SCOPE');self.assertFalse(f.calls)
            m=MetaFake();m.run(d,metadata_batch='1');f.t=m.t+timedelta(seconds=61)
            p,pin=self.permit(d,f.t,key='WRONG_ACCOUNT_SYNTHETIC')
            with patch.object(rights,'REVIEWED_RIGHTS_SHA256',{pin}):
                self.assertEqual(f.run(d,price_batch='1',expansion_rights=p)['status'],'EXPANSION_RIGHTS_ACCOUNT_MISMATCH');self.assertFalse(f.calls)
    def test_exact_first_reads_bind_raw_receipts_and_no_replay(self):
        with TemporaryDirectory() as d:
            m=MetaFake();m.run(d,metadata_batch='1');f=Fake();f.t=m.t+timedelta(seconds=61);p,pin=self.permit(d,f.t,scope=('G31','G32'))
            with patch.object(rights,'REVIEWED_RIGHTS_SHA256',{pin}):
                r=f.run(d,price_batch='1',expansion_rights=p);self.assertEqual(r['actual_requests'],5)
                self.assertEqual(r['status'],'PERSONAL_CAPTURE_COMPLETE');self.assertEqual({q['symbol'] for _,route,q in f.calls if route=='/time_series'},{'GBP/CAD','GBP/CHF'})
                with sqlite3.connect(Path(d)/'current-product.sqlite') as db:
                    caps=db.execute('SELECT receipt_json,original_response FROM captures').fetchall();self.assertEqual(len(caps),4)
                    for receipt,raw in caps:
                        j=json.loads(receipt);self.assertEqual(j['expansion_rights_sha256'],pin);self.assertTrue(j['request_plan']['personal_expansion']);self.assertEqual(j['body_sha256'],sha256(raw).hexdigest())
                        intake.validate_response(raw,j['request_plan'],rights.utc(j['captured_at_utc']))
                f.t+=timedelta(days=1);self.assertEqual(f.run(d,price_batch='1',expansion_rights=p)['status'],'EXPANSION_FIRST_READ_NO_REPLAY');self.assertEqual(len(f.calls),5)
            with self.assertRaisesRegex(ValueError,'PRODUCT_ASSET_PERIOD_STOP'):intake.plan('G31','D1','2026-01-01','2026-01-02',now=f.t)
            self.assertNotIn('G30',rights.ASSETS);self.assertEqual(len(c.ALLOWED),12)
    def test_unknown_first_read_never_replayed(self):
        with TemporaryDirectory() as d:
            m=MetaFake();m.run(d,metadata_batch='1');f=Fake(unknown='GBP/CAD');f.t=m.t+timedelta(seconds=61);p,pin=self.permit(d,f.t,scope=('G31',))
            with patch.object(rights,'REVIEWED_RIGHTS_SHA256',{pin}):
                self.assertEqual(f.run(d,price_batch='1',expansion_rights=p)['status'],'PERSONAL_NETWORK_OR_HTTP_STOP')
                first=[q['interval'] for _,route,q in f.calls if route=='/time_series'];self.assertEqual(first,['1day'])
                f.unknown=None;f.t+=timedelta(days=1)
                self.assertEqual(f.run(d,price_batch='1',expansion_rights=p)['actual_requests'],2)
                self.assertEqual([q['interval'] for _,route,q in f.calls if route=='/time_series'],['1day','4h'])
    def test_price_mode_preserves_previous_report(self):
        from src.research_simplified import hybrid_simple_backup as b
        from tests.test_hybrid_personal_daily import PersonalDaily
        helper=PersonalDaily();helper.setUp();self.addCleanup(helper.doCleanups)
        root,store=helper.root,helper.store
        daily.run(root/'first',store,lambda:None,now=helper.now,allow_new=True,capture=helper.capture,scan=helper.scan,archive_report=lambda o,r:list(o.iterdir()))
        _,before=b.latest(store,daily.DATA)
        def capture(path,**kwargs):
            self.assertEqual(kwargs['price_batch'],'1');self.assertEqual(kwargs['expansion_rights'],'synthetic-private-grant')
            with sqlite3.connect(path/daily.DATA) as db:db.execute('CREATE TABLE fixture_expansion(id INTEGER)')
            return {'actual_requests':1,'status':'PERSONAL_CAPTURE_COMPLETE'}
        with patch.object(rights,'load',return_value=({},'synthetic-pin')):
            result=daily.run_metadata(root/'price',store,lambda:None,batch='1',price_rights='synthetic-private-grant',capture=capture)
        self.assertEqual(result['status'],'PERSONAL_CAPTURE_COMPLETE')
        _,after=b.latest(store,daily.DATA)
        self.assertEqual(before['files'][daily.EXTRA[-1]],after['files'][daily.EXTRA[-1]])
        self.assertNotEqual(before['files'][daily.DATA],after['files'][daily.DATA])
        for k in before['files']:
            if k not in before['databases']:self.assertEqual(before['files'][k],after['files'][k])
