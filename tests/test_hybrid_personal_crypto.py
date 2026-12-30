import json,sqlite3,unittest,hmac,hashlib
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from tests.test_hybrid_personal_batch import Fake
from tests.test_hybrid_personal_metadata_expansion import MetaFake
from src.collectors import hybrid_personal_collector as c,hybrid_personal_crypto as crypto,hybrid_personal_expansion_rights as rights

class CryptoFake(Fake):
    def send(self,path,params,key):
        raw,t=super().send(path,params,key)
        if path=='/time_series':
            z=json.loads(raw);z['meta'].update(exchange='Binance',type='Digital Currency',timezone='UTC')
            raw=json.dumps(z).encode()
        return raw,t

def grant(f):
    salt='ab'*32
    obj={'schema':rights.SCHEMA,'provider':rights.PROVIDER,'account_plan':'basic','valid_from_utc':(f.t-timedelta(days=1)).isoformat(),'valid_until_utc':(f.t+timedelta(days=2)).isoformat(),'provider_entitlement_evidence_sha256':'1'*64,'retention_evidence_sha256':'2'*64,'independent_review_evidence_sha256':'3'*64,'account_salt':salt,'account_binding':hmac.new(b'SYNTHETIC_FIXTURE_ONLY',bytes.fromhex(salt),hashlib.sha256).hexdigest(),'private_only':True,'scopes':{'G15':crypto.scope_spec('G15')}}
    return rights.validate_grant(json.dumps(obj).encode(),f.t)

class PersonalCrypto(unittest.TestCase):
    def test_exact_reference_then_registered_price_and_no_replay(self):
        with TemporaryDirectory() as d:
            f=MetaFake();meta=f.run(d,metadata_batch='catalog')
            self.assertEqual(meta['status'],'METADATA_PASS_RECORDED')
            self.assertEqual([(route,params.get('exchange')) for _,route,params in f.calls if route=='/cryptocurrencies'],[('/cryptocurrencies','Binance')]*2)
            self.assertFalse(any(route=='/time_series' for _,route,_ in f.calls))
            self.assertFalse(c._metadata_route_allowed('/cryptocurrencies',{'symbol':'BTC/USDT','exchange':'Other'}))
            f2=CryptoFake();f2.t=f.t
            with self.assertRaisesRegex(ValueError,'CRYPTO_SCOPE'):f2.run(d,crypto_price=True)
            self.assertFalse(f2.calls)
            g=grant(f2);r=f2.run(d,crypto_price=True,registered_expansion=g)
            self.assertEqual(r['status'],'PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION');self.assertEqual(r['actual_requests'],3)
            self.assertEqual({q['symbol'] for _,route,q in f2.calls if route=='/time_series'},{'BTC/USDT'})
            with closing(sqlite3.connect(Path(d)/'current-product.sqlite')) as db,closing(sqlite3.connect(Path(d)/'personal-quota.sqlite')) as q:
                self.assertEqual(db.execute('SELECT count(*) FROM crypto_first_reads WHERE status=?',('PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION',)).fetchone()[0],2)
                self.assertEqual(rights.admitted_assets(db,q,g),());self.assertEqual(q.execute('SELECT count(*) FROM debits').fetchone()[0],meta['actual_requests']+3)
            n=len(f2.calls);self.assertEqual(f2.run(d,crypto_price=True,registered_expansion=g)['status'],'CRYPTO_NO_ADMITTED_OR_PENDING_SCOPE');self.assertEqual(len(f2.calls),n)
    def test_missing_exchange_or_timezone_blocks_raw(self):
        f=CryptoFake();g=grant(f);scope=g[0]['scopes']['G15'];p=crypto.plan('G15','H4',f.t,scope)
        raw,t=f.send('/time_series',p['params'],'SYNTHETIC_FIXTURE_ONLY');self.assertEqual(len(crypto.validate(raw,p,t,scope)[0]),1)
        alias=json.loads(raw);alias['meta']['exchange_timezone']=alias['meta'].pop('timezone')
        self.assertEqual(len(crypto.validate(json.dumps(alias).encode(),p,t,scope)[0]),1)
        conflict=json.loads(raw);conflict['meta']['exchange_timezone']='Australia/Sydney'
        with self.assertRaisesRegex(ValueError,'CRYPTO_SOURCE_IDENTITY'):crypto.validate(json.dumps(conflict).encode(),p,t,scope)
        for key in ('exchange','timezone'):
            z=json.loads(raw);z['meta'].pop(key)
            with self.assertRaisesRegex(ValueError,'CRYPTO_SOURCE_IDENTITY'):crypto.validate(json.dumps(z).encode(),p,t,scope)
    def test_grant_without_exact_reference_does_not_call(self):
        with TemporaryDirectory() as d:
            f=CryptoFake();r=f.run(d,crypto_price=True,registered_expansion=grant(f))
            self.assertEqual(r['status'],'CRYPTO_NO_ADMITTED_OR_PENDING_SCOPE')
            self.assertEqual(f.calls,[])
    def test_daily_post_report_registered_crypto_persists_without_fx_admission(self):
        import base64
        from unittest.mock import patch
        from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b
        from tests.test_hybrid_personal_daily import PersonalDaily
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
        class Both(MetaFake):
            def send(self,path,params,key):
                if path!='/time_series':return super().send(path,params,key)
                raw,t=Fake.send(self,path,params,key)
                if params['symbol']=='BTC/USDT':
                    z=json.loads(raw);z['meta'].update(exchange='Binance',type='Digital Currency',timezone='UTC');raw=json.dumps(z).encode()
                return raw,t
        f=Both();f.t=f.t.replace(hour=1,minute=3)-timedelta(days=2)
        g,_=grant(f);provider=b'SYNTHETIC_PROVIDER';retention=b'SYNTHETIC_RETENTION'
        dig=lambda x:hashlib.sha256(x).hexdigest()
        g['provider_entitlement_evidence_sha256']=dig(provider);g['retention_evidence_sha256']=dig(retention)
        review=json.dumps({'schema':'GDT_EXPANSION_INDEPENDENT_REVIEW_V1','decision':'APPROVED_PRIVATE_PRICE_AND_RETENTION','provider':g['provider'],'account_plan':g['account_plan'],'account_binding':g['account_binding'],'provider_entitlement_evidence_sha256':dig(provider),'retention_evidence_sha256':dig(retention),'scopes':g['scopes'],'valid_until_utc':g['valid_until_utc']}).encode()
        g['independent_review_evidence_sha256']=dig(review)
        h.store.put(rights.REGISTRY_NAME,json.dumps({'schema':'GDT_PRIVATE_EXPANSION_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(json.dumps(g).encode(),provider,retention,review))}}).encode())
        with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
            result=daily.run(h.root/'first',h.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=f.t,allow_new=True,capture=c.collect_batches,scan=h.scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
        self.assertEqual(result['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(result['expansion_coverage']['admitted'],[])
        self.assertEqual(result['after_report_expansion']['stages'][-1]['status'],'PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION')
        # New host pulls same existing manifest and raw/normalized data.
        pulled=h.root/'pull';b.private(pulled)
        b.hydrate(pulled,h.store,daily.DATA,extra_databases=daily.EXTRA)
        with closing(sqlite3.connect(pulled/'data'/daily.DATA)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM crypto_first_reads WHERE raw IS NOT NULL AND rows_json IS NOT NULL').fetchone()[0],2)
    def test_utc_private_readback_actual_core_and_long_only(self):
        from datetime import datetime,timezone
        from math import sin,cos
        from src.research_simplified import hybrid_personal_core as core
        class Many(CryptoFake):
            def send(self,path,params,key):
                raw,t=super().send(path,params,key)
                if path=='/time_series':
                    z=json.loads(raw);tf=params['interval'];fmt='%Y-%m-%d' if tf=='1day' else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if tf=='1day' else timedelta(hours=4);lo=datetime.fromisoformat(params['start_date'])
                    values=[]
                    for i in range(250):
                        close=100+.003*i+4*sin(i/5.7)+cos(i/2.3);op=close+.35*sin(i/2.1)
                        values.append({'datetime':(lo+step*i).strftime(fmt),'open':f'{op:.6f}','high':f'{max(op,close)+.3:.6f}','low':f'{min(op,close)-.3:.6f}','close':f'{close:.6f}'})
                    z['values']=values;raw=json.dumps(z).encode()
                return raw,t
        with TemporaryDirectory() as d:
            f=Many();f.t=datetime.now(timezone.utc)-timedelta(hours=3);m=MetaFake();m.t=f.t;m.run(d,metadata_batch='catalog');f.t=m.t+timedelta(seconds=61)
            g=grant(f);res=f.run(d,crypto_price=True,registered_expansion=g);self.assertEqual(res['status'],'PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION');self.assertEqual(res['actual_requests'],3)
            with closing(sqlite3.connect(Path(d)/'current-product.sqlite')) as db:
                a=crypto.load_source(db,'G15','D1',g,f.t);h=crypto.load_source(db,'G15','H4',g,f.t)
                self.assertEqual(len(a['frame']),250);self.assertEqual(len(h['frame']),250);self.assertTrue(all(x.hour%4==0 for x in h['frame'].index))
                self.assertEqual(crypto.admitted_assets(db,g,f.t),('G15',))
                higher=crypto.utc_higher(a,h);self.assertEqual(higher['MN']['status'],'INSUFFICIENT_WARMUP');self.assertFalse(higher['MN']['score_authority'])
                with self.assertRaisesRegex(ValueError,'CRYPTO_READ_NOT_REGISTERED'):crypto.load_source(db,'G15','D1',None,f.t)
            r=core.run(Path(d),('G15',),Path(d)/'report',registered_expansion=g)
            self.assertEqual(r['status'],'PRIVATE_PERSONAL_REPORT_WRITTEN');self.assertEqual(len(r['scopes']),2);self.assertFalse(r['errors'])
            self.assertEqual(r['formal_net_RR'],'UNKNOWN');self.assertFalse(r['actual_latest_market_verified'])
            for s in r['scopes']:self.assertNotIn('FAILED',s['strategy_status'].values())
            report=json.loads((Path(d)/'report'/'paired-report.json').read_bytes())
            self.assertGreater(r['total_candidates'],0,'nonzero actual synthetic-fixture candidates required')
            self.assertTrue(all(x['direction']=='long' and x['source']==crypto.CLOCK for x in report['pair_rows']))
            excluded=sum(s['crypto_long_only_disclosure']['short_excluded'] for s in r['scopes'])
            self.assertGreater(excluded,0,'nonzero short observations must be demonstrably excluded')
            print('CRYPTO_ACTUAL_CORE_FIXTURE',r['total_candidates'],'CANDIDATES',len(report['pair_rows']),'LONG_ONLY',excluded,'SHORTS_EXCLUDED')
            with closing(sqlite3.connect(Path(d)/'current-product.sqlite')) as db:
                db.execute("UPDATE crypto_first_reads SET rows_json='[]' WHERE period='D1'");db.commit()
                with self.assertRaisesRegex(ValueError,'CRYPTO_RAW_NORMALIZED_OR_WARMUP'):crypto.load_source(db,'G15','D1',g,f.t)
