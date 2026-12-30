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
            from src.collectors import hybrid_personal_treasury_reference as tr
            today=datetime.now(timezone.utc).date()
            refs={'source':tr.SOURCE,'kind':'REFERENCE_ONLY','attribution':tr.ATTRIBUTION,'actual_market_ohlc':False,'as_of_new_york_exclusive_date':today.isoformat(),'assets':[{'asset':x,'latest':{'date':(today-timedelta(days=2)).isoformat(),'value_percent':3.1}}for x in tr.ASSETS]}
            r=core.run(Path(d),('G15',),Path(d)/'report',registered_expansion=g,reference_context=refs)
            self.assertIn('官方美债期限收益率参考',(Path(d)/'report'/'paired-report.zh.html').read_text())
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
    def test_crypto_incremental_explicit_grant_tail_and_no_replay(self):
        from datetime import datetime,timezone
        class Many(CryptoFake):
            def send(self,path,params,key):
                raw,t=super().send(path,params,key)
                if path=='/time_series':
                    z=json.loads(raw);fmt='%Y-%m-%d' if params['interval']=='1day' else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if params['interval']=='1day' else timedelta(hours=4)
                    lo=datetime.fromisoformat(params['start_date']);hi=datetime.fromisoformat(params['end_date']);n=int((hi-lo)/step)+1
                    z['values']=[{'datetime':(lo+step*i).strftime(fmt),'open':'1.10','high':'1.20','low':'1.00','close':'1.11'} for i in range(n)];raw=json.dumps(z).encode()
                return raw,t
        with TemporaryDirectory() as d:
            f=Many();f.t=datetime.now(timezone.utc)-timedelta(days=1,hours=3);m=MetaFake();m.t=f.t;m.run(d,metadata_batch='catalog');f.t=m.t+timedelta(seconds=61)
            old=grant(f);g,_=old;g=json.loads(json.dumps(g));g['scopes']['G15']=crypto.incremental_scope('G15');registered=rights.validate_grant(json.dumps(g).encode(),f.t)
            r=f.run(d,crypto_price=True,registered_expansion=registered);self.assertEqual(r['actual_requests'],3)
            n=len(f.calls);none=f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=registered);self.assertEqual(none['status'],'CRYPTO_NO_PENDING_INCREMENTAL');self.assertEqual(len(f.calls),n)
            f.t+=timedelta(days=1);got=f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=registered);self.assertEqual(got['status'],'CRYPTO_INCREMENTAL_CAPTURED');self.assertEqual(got['actual_requests'],3)
            with closing(sqlite3.connect(Path(d)/'current-product.sqlite')) as db:
                for tf in ('D1','H4'):
                    src=crypto.load_source(db,'G15',tf,registered,f.t);self.assertEqual(len(src['frame']),250);self.assertEqual(len(src['receipt_sha256s']),2);self.assertTrue(src['cutoff_diagnostic']['source_nominal_latest_verified'])
                    if tf=='D1':self.assertGreater(len(src['verified_higher_frame']),250)
                self.assertEqual(db.execute("SELECT count(*) FROM crypto_incremental_reads WHERE status='CAPTURED'").fetchone()[0],2)
            n=len(f.calls);self.assertEqual(f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=registered)['status'],'CRYPTO_NO_PENDING_INCREMENTAL');self.assertEqual(len(f.calls),n)
            self.assertEqual(f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=old)['status'],'CRYPTO_NO_PENDING_INCREMENTAL');self.assertEqual(len(f.calls),n)
    def test_crypto_incremental_old_pin_partial_warmup_and_unknown_no_replay(self):
        from datetime import datetime,timezone
        class Many(CryptoFake):
            def send(self,path,params,key):
                raw,t=super().send(path,params,key)
                if path=='/time_series':
                    z=json.loads(raw);fmt='%Y-%m-%d' if params['interval']=='1day' else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if params['interval']=='1day' else timedelta(hours=4)
                    lo=datetime.fromisoformat(params['start_date']);hi=datetime.fromisoformat(params['end_date']);n=int((hi-lo)/step)+1
                    first_skip=1 if n==250 and params['interval']=='1day' else 0
                    z['values']=[{'datetime':(lo+step*i).strftime(fmt),'open':'1.10','high':'1.20','low':'1.00','close':'1.11'} for i in range(first_skip,n)];raw=json.dumps(z).encode()
                return raw,t
        with TemporaryDirectory() as d:
            f=Many();f.t=datetime.now(timezone.utc)-timedelta(days=2,hours=3);m=MetaFake();m.t=f.t;m.run(d,metadata_batch='catalog');f.t=m.t+timedelta(seconds=61)
            old=grant(f);self.assertEqual(f.run(d,crypto_price=True,registered_expansion=old)['actual_requests'],3)
            n=len(f.calls);f.t+=timedelta(days=1)
            self.assertEqual(f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=old)['status'],'CRYPTO_NO_PENDING_INCREMENTAL')
            g=json.loads(json.dumps(old[0]));g['scopes']['G15']=crypto.incremental_scope('G15')
            wrong=rights.validate_grant(json.dumps(g).encode(),f.t)
            self.assertEqual(f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=wrong)['status'],'CRYPTO_NO_PENDING_INCREMENTAL')
            self.assertEqual(len(f.calls),n)
            g['scopes']['G15']=crypto.incremental_scope('G15',prior_first_grant_sha256=old[1])
            # Explicit longer synthetic review, not runtime extension.
            g['valid_until_utc']=(f.t+timedelta(days=3)).isoformat()
            new=rights.validate_grant(json.dumps(g).encode(),f.t)
            with closing(sqlite3.connect(Path(d)/'current-product.sqlite')) as db:self.assertEqual(crypto.admitted_assets(db,new,f.t),())
            r=f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=new)
            self.assertEqual(r['status'],'CRYPTO_INCREMENTAL_CAPTURED');self.assertEqual(r['actual_requests'],3)
            self.assertEqual(r['expansion_assets'],['G15'])
            # Next day an uncertain D1 request is retained. The other period can
            # still progress independently; no crossed gap or replay.
            f.t+=timedelta(days=1);f.unknown='BTC/USDT'
            failed=f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=new)
            self.assertEqual(failed['actual_requests'],2)
            f.unknown=None;n=len(f.calls)
            repaired=f.run(d,crypto_price=True,crypto_incremental=True,registered_expansion=new)
            self.assertEqual(repaired['status'],'CRYPTO_INCREMENTAL_CAPTURED')
            self.assertEqual([p['interval'] for _,route,p in f.calls[n:] if route=='/time_series'],['4h'])
            with closing(sqlite3.connect(Path(d)/'current-product.sqlite')) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM crypto_incremental_reads WHERE status='ATTEMPTED' AND period='D1'").fetchone()[0],1)
                src=crypto.load_source(db,'G15','D1',new,f.t)
                self.assertTrue(src['cutoff_diagnostic']['incremental_history_blocked'])
                self.assertFalse(src['cutoff_diagnostic']['source_nominal_latest_verified'])
    def test_registered_crypto_daily_increment_before_scan_and_private_backup(self):
        import base64
        from datetime import datetime,timezone
        from unittest.mock import patch
        from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as b
        from tests.test_hybrid_personal_daily import PersonalDaily
        class Both(MetaFake):
            def send(self,path,params,key):
                if path!='/time_series':return super().send(path,params,key)
                raw,t=Fake.send(self,path,params,key)
                if params['symbol']=='BTC/USDT':
                    z=json.loads(raw);z['meta'].update(exchange='Binance',type='Digital Currency',exchange_timezone='UTC')
                    fmt='%Y-%m-%d' if params['interval']=='1day' else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if params['interval']=='1day' else timedelta(hours=4)
                    lo=datetime.fromisoformat(params['start_date']);hi=datetime.fromisoformat(params['end_date'])
                    z['values']=[{'datetime':(lo+step*i).strftime(fmt),'open':'1.10','high':'1.20','low':'1.00','close':'1.11'} for i in range(int((hi-lo)/step)+1)];raw=json.dumps(z).encode()
                return raw,t
        h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups);f=Both();f.t=datetime.now(timezone.utc)-timedelta(days=1,hours=3)
        g,_=grant(f);g['scopes']['G15']=crypto.incremental_scope('G15');provider=b'SYNTHETIC_PROVIDER';retention=b'SYNTHETIC_RETENTION';dig=lambda x:hashlib.sha256(x).hexdigest()
        g['provider_entitlement_evidence_sha256']=dig(provider);g['retention_evidence_sha256']=dig(retention)
        review=json.dumps({'schema':'GDT_EXPANSION_INDEPENDENT_REVIEW_V1','decision':'APPROVED_PRIVATE_PRICE_AND_RETENTION','provider':g['provider'],'account_plan':g['account_plan'],'account_binding':g['account_binding'],'provider_entitlement_evidence_sha256':dig(provider),'retention_evidence_sha256':dig(retention),'scopes':g['scopes'],'valid_until_utc':g['valid_until_utc']}).encode()
        g['independent_review_evidence_sha256']=dig(review)
        h.store.put(rights.REGISTRY_NAME,json.dumps({'schema':'GDT_PRIVATE_EXPANSION_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(json.dumps(g).encode(),provider,retention,review))}}).encode())
        calls=[]
        def scan(root,assets,output,**kwargs):
            calls.append(assets)
            if 'G15' in assets:
                with closing(sqlite3.connect(root/daily.DATA)) as db:
                    for tf in ('D1','H4'):
                        source=crypto.load_source(db,'G15',tf,kwargs['registered_expansion'],f.t)
                        self.assertEqual(len(source['receipt_sha256s']),2)
                        self.assertTrue(source['cutoff_diagnostic']['source_nominal_latest_verified'])
            return h.scan(root,assets,output)
        def run(path,allow_new=False):
            with patch.object(c,'now',f.now),patch.object(c.time,'sleep',f.wait),patch.object(c,'_send',f.send):
                return daily.run(h.root/path,h.store,lambda:'SYNTHETIC_FIXTURE_ONLY',now=f.t,allow_new=allow_new,capture=c.collect_batches,scan=scan,archive_report=lambda o,r:list(o.iterdir()),assets=('G18',),enable_registered_expansion=True,advance_registered_expansion=True)
        first=run('first',True)
        self.assertEqual(first['status'],'PRIVATE_DAILY_COMPLETE')
        self.assertEqual(calls,[('G18',)]);self.assertEqual(first['after_report_expansion']['stages'][-1]['status'],'PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION')
        f.t+=timedelta(days=1)
        second=run('second')
        self.assertEqual(second['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(second['crypto_incremental']['status'],'CRYPTO_INCREMENTAL_CAPTURED')
        self.assertEqual(calls,[('G18',),('G18','G15')])
        before=b.latest(h.store,daily.DATA)[1];n=len(f.calls)
        later=run('third');self.assertEqual(later['status'],'ALREADY_COMPLETE_CLOUD_BACKUP');self.assertEqual(len(f.calls),n);self.assertEqual(b.latest(h.store,daily.DATA)[1],before)
        self.assertEqual(len(calls),2)
        with closing(sqlite3.connect(h.root/'third'/'data'/daily.DATA)) as db:self.assertEqual(db.execute("SELECT count(*) FROM crypto_incremental_reads WHERE status='CAPTURED' AND raw IS NOT NULL").fetchone()[0],2)
    def test_fx_h4_phase_stays_strict_when_crypto_utc_enabled(self):
        import pandas as pd
        from src.collectors import hybrid_twelve_current as intake
        from src.research_simplified.hybrid_current_kernel import _frame_digest,_calculate_bound
        from src.research_simplified.hybrid_nonhorizontal_roles import _bind
        from src.research_simplified.hybrid_g3456_kernel import Scope
        t=pd.date_range('2026-06-01',periods=250,freq='4h',tz='UTC')
        f=pd.DataFrame({'open':[2.]*250,'high':[3.]*250,'low':[1.]*250,'close':[2.]*250,'is_closed':[True]*250},index=t)
        h=_frame_digest(f)[1];cap=(t[-1]+pd.Timedelta(hours=5)).isoformat()
        with self.assertRaisesRegex(ValueError,'CURRENT_H4_NATIVE_WALL_PHASE'):
            _calculate_bound(f,'EURJPY','EURJPY',intake.PROVIDER,cap,h,synthetic=False,period='H4')
        with self.assertRaisesRegex(ValueError,'NONHORIZONTAL_NATIVE_WALL_PHASE'):
            _bind(f,Scope('EURJPY',intake.PROVIDER,'H4',cap,h),False)
        self.assertEqual(_bind(f,Scope('BTCUSDT',crypto.CLOCK,'H4',cap,h),False)[1],h)
        fx=f.copy();fx.index=fx.index+pd.Timedelta(hours=1);fxh=_frame_digest(fx)[1];fxcap=(fx.index[-1]+pd.Timedelta(hours=5)).isoformat()
        self.assertEqual(_bind(fx,Scope('EURJPY',intake.PROVIDER,'H4',fxcap,fxh),False)[1],fxh)
        with self.assertRaisesRegex(ValueError,'NONHORIZONTAL_NATIVE_WALL_PHASE'):_bind(fx,Scope('BTCUSDT',crypto.CLOCK,'H4',fxcap,fxh),False)
