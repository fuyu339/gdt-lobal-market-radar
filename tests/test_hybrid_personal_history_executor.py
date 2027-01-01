import base64,hmac,hashlib,json,os,sqlite3,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from tempfile import TemporaryDirectory
from contextlib import closing
from src.collectors import hybrid_personal_history_executor as x,hybrid_personal_history_preflight as p,hybrid_twelve_owner as owner
from src.research_simplified import hybrid_simple_backup as b
KEY='SYNTHETIC_FIXTURE_ONLY';NOW=datetime(2026,12,31,12,tzinfo=timezone.utc)
class HistoryExecutor(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.dir=Path(self.tmp.name);self.state=b.private(self.dir/'state');self.data=b.private(self.state/'data');self.reports=b.private(self.state/'reports');self.store=b.LocalStore(self.dir/'store');self.t=NOW;self.clock=0;self.calls=[];self.fail=False;self.wrong=False
        with closing(owner._open_database(self.data,False)):pass
        qpath=self.data/'personal-quota.sqlite';fd=os.open(qpath,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        with closing(sqlite3.connect(qpath)) as q:q.execute('CREATE TABLE debits(id INTEGER PRIMARY KEY,start_utc TEXT NOT NULL,kind TEXT NOT NULL,outcome TEXT NOT NULL)')
        self.report=self.reports/'report.txt';b.write(self.report,b'healthy unchanged report')
    def scope(self,native=False):
        provider=b'SYNTHETIC PROVIDER';retention=b'SYNTHETIC RETENTION';periods={}
        for period in p.PERIODS:
            label='2024-01-01 00:00:00' if period=='H4' else '2024-01-01';cal={'schema':'GDT_NATIVE_HISTORY_CALENDAR_V1','provider':p.PROVIDER,'asset':'G18','symbol':'EUR/JPY','period':period,'timezone':('Australia/Sydney' if native and period!='H4' else 'UTC'),'labels':[{'label':label,'closed_at_utc':'2024-02-02T00:00:00+00:00'}]};raw=x.canonical(cal);pin=p.digest(raw);self.store.put(x.CALENDAR_PREFIX+pin+'.json',raw)
            periods[period]={'first':label,'last':label,'native_calendar_sha256':pin,'max_rows_per_request':1000}
        salt='1'*64;g={'schema':p.SCHEMA,'provider':p.PROVIDER,'account_plan':'basic','account_salt':salt,'account_binding':hmac.new(KEY.encode(),bytes.fromhex(salt),hashlib.sha256).hexdigest(),'valid_from_utc':'2026-12-30T00:00:00+00:00','valid_until_utc':'2027-01-02T00:00:00+00:00','provider_evidence_sha256':p.digest(provider),'retention_evidence_sha256':p.digest(retention),'private_only':True,'scopes':{'G18':{'symbol':'EUR/JPY','periods':periods}}}
        review=x.canonical({**g,'schema':'GDT_PRIVATE_HISTORY_RANGE_REVIEW_V1','decision':'APPROVED_PRIVATE_HISTORY_EXACT_RANGE'});g['review_sha256']=p.digest(review)
        pack={'schema':'GDT_PRIVATE_HISTORY_RANGE_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(x.canonical(g),provider,retention,review))}};self.store.put(x.REGISTRY,x.canonical(pack))
    def advance(self,s):self.clock+=s;self.t+=timedelta(seconds=s)
    def checkpoint(self):
        r=b.publish_locked(self.state,self.store,'current-product.sqlite',[self.report],extra_databases=('personal-quota.sqlite',));self.assertEqual(b.latest(self.store,'current-product.sqlite')[0],r['manifest']);return r
    def send(self,path,params,key):
        # Before network the actual private backup contains the debit/intent.
        self.assertEqual(key,KEY);self.calls.append((path,params));name,m=b.latest(self.store,'current-product.sqlite');r=self.dir/f'restored-{len(self.calls)}.sqlite';b.reconstruct(self.store,m,'personal-quota.sqlite',r)
        with closing(sqlite3.connect(r)) as q:self.assertEqual(q.execute("SELECT count(*) FROM debits WHERE outcome='ATTEMPTED'").fetchone()[0]>=1,True)
        self.advance(1)
        if path=='/api_usage':return x.canonical({'status':'ok','plan_category':'basic','current_usage':0,'plan_limit':8,'daily_usage':len(self.calls),'plan_daily_limit':800,'timestamp':self.t.strftime('%Y-%m-%d %H:%M:%S')}),self.t
        if self.fail:raise ValueError('SYNTHETIC_TRANSPORT_UNKNOWN')
        row={'datetime':('2024-01-02' if self.wrong else params['start_date']),'open':'1','high':'2','low':'0.5','close':'1.2'}
        return x.canonical({'status':'ok','meta':{'symbol':params['symbol'],'interval':params['interval'],'timezone':'UTC'},'values':[row]}),self.t
    def go(self,**kw):
        opts=dict(lock_path=self.state/'production.lock',publish_intent=self.checkpoint,enabled=True,now=lambda:self.t,send=self.send,sleep=self.advance,monotonic=lambda:self.clock);opts.update(kw);return x.execute_after_report(self.data,self.store,lambda:KEY,**opts)
    def test_default_disabled_and_missing_registration(self):
        self.assertEqual(self.go(enabled=False)['status'],'HISTORY_V2_DISABLED');self.assertEqual(self.go()['status'],'HISTORY_V2_NO_REVIEWED_REGISTRATION');self.assertFalse(self.calls)
    def test_four_periods_and_resume(self):
        self.scope();r=self.go();self.assertEqual(r['status'],'HISTORY_V2_BATCH_COMPLETE',r);self.assertEqual(r['new_rows'],4);self.assertEqual(len(self.calls),5);self.assertEqual(set(v['interval'] for k,v in self.calls if k=='/time_series'),set(x.INTERVAL.values()));n=len(self.calls);self.assertEqual(self.go()['status'],'HISTORY_V2_NO_PENDING_OR_BUDGET');self.assertEqual(len(self.calls),n)
        with closing(sqlite3.connect(self.data/'personal-quota.sqlite')) as q:self.assertEqual(q.execute('SELECT count(*) FROM history_v2_rows').fetchone()[0],4)
        with closing(sqlite3.connect(self.data/'current-product.sqlite')) as d:self.assertEqual(d.execute('SELECT count(*) FROM rows').fetchone()[0],0)
        self.assertEqual(self.report.read_bytes(),b'healthy unchanged report')
    def test_unknown_durable_no_replay(self):
        self.scope();self.fail=True;r=self.go();self.assertEqual(r['status'],'HISTORY_V2_STOP_PRESERVE_ATTEMPTS');first=self.calls[-1][1]['interval'];self.fail=False;r=self.go();self.assertEqual(r['new_rows'],3);self.assertEqual([v['interval'] for k,v in self.calls if k=='/time_series'].count(first),1)
    def test_bad_label_rejected(self):
        self.scope();self.wrong=True;r=self.go();self.assertEqual(r['status'],'HISTORY_V2_REJECTED_PAGE');self.assertEqual(r['new_rows'],0)
    def test_checkpoint_failure_before_send(self):
        self.scope();r=self.go(publish_intent=lambda:None);self.assertEqual(r['status'],'HISTORY_V2_STOP_PRESERVE_ATTEMPTS');self.assertFalse(self.calls)
    def test_actual_after_report_entry_preserves_report_and_private_restore(self):
        from unittest.mock import patch
        from src.research_simplified import hybrid_personal_expansion_after_report as ar
        self.scope();before=self.checkpoint();old=b.latest(self.store,'current-product.sqlite')[1]
        original=x.execute_after_report
        def routed(*args,**kwargs):return original(*args,**{**kwargs,'now':lambda:self.t,'send':self.send,'sleep':self.advance,'monotonic':lambda:self.clock})
        with patch.dict(os.environ,{'GDT_ENABLE_HISTORY_V2':'true','GDT_HISTORY_V2_DEADLINE_UTC':'2026-12-31T13:00:00+00:00'}),patch.object(x,'execute_after_report',routed),patch.object(ar.collector,'now',lambda:self.t):
            r=ar.advance(self.state,self.store,self.data,[self.report],lambda:KEY,None,lambda *a,**k:(_ for _ in ()).throw(AssertionError('ordinary expansion must not repeat')),database='current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        self.assertEqual(r['status'],'HISTORY_V2_BATCH_REPORT_PRESERVED');self.assertEqual(r['stages'][0]['new_rows'],4)
        newest=b.latest(self.store,'current-product.sqlite')[1];self.assertEqual(old['files']['report.txt'],newest['files']['report.txt'])
        fresh=b.private(self.dir/'fresh');b.hydrate(fresh,self.store,'current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        with closing(sqlite3.connect(fresh/'data'/'personal-quota.sqlite')) as q:
            self.assertEqual(q.execute('SELECT count(*) FROM history_v2_rows').fetchone()[0],4)
            self.assertEqual(x.verify_archive(q,x._registered(self.store,self.t)),4)
            q.execute("UPDATE history_v2_rows SET c='999' WHERE scope_id=(SELECT scope_id FROM history_v2_rows LIMIT 1)")
            with self.assertRaisesRegex(ValueError,'HISTORY_ARCHIVE_ROW_PARITY'):x.verify_archive(q,x._registered(self.store,self.t))
    def test_account_mismatch_before_network(self):
        self.scope()
        with self.assertRaisesRegex(ValueError,'EXPANSION_RIGHTS_ACCOUNT_MISMATCH'):
            x.execute_after_report(self.data,self.store,lambda:'OTHER_SYNTHETIC_KEY',lock_path=self.state/'production.lock',publish_intent=self.checkpoint,enabled=True,now=lambda:self.t,send=self.send,sleep=self.advance,monotonic=lambda:self.clock)
        self.assertEqual(self.calls,[])

    def test_observed_fx_shape_missing_both_zones_and_archival_readback(self):
        self.scope(native=True);original=self.send
        def shaped(path,params,key):
            raw,t=original(path,params,key)
            if path=='/time_series':
                obj=json.loads(raw);del obj['meta']['timezone'];obj['meta']['type']='Physical Currency'
                raw=x.canonical(obj)
            return raw,t
        self.send=shaped
        r=self.go();self.assertEqual(r['status'],'HISTORY_V2_BATCH_COMPLETE',r)
        self.assertEqual(r['new_rows'],4)
        fresh=b.private(self.dir/'omitted-zone-fresh');b.hydrate(fresh,self.store,'current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        with closing(sqlite3.connect(fresh/'data'/'personal-quota.sqlite')) as q:
            self.assertEqual(x.verify_archive(q,x._registered(self.store,self.t)),4)
            self.assertEqual(q.execute('SELECT count(*) FROM history_v2_rows').fetchone()[0],4)
        self.assertEqual(self.report.read_bytes(),b'healthy unchanged report')
    def test_omitted_timezone_requires_exact_pins_type_native_zone_and_request(self):
        from src.collectors import hybrid_personal_history_lifecycle as life
        from dataclasses import replace
        self.scope(native=True);reg=x._registered(self.store,self.t)
        for period in p.PERIODS:
            calendar=reg.calendars['G18',period];label=calendar.first
            page={'asset':'G18','symbol':'EUR/JPY','period':period,'lower_label':label,'upper_label':label,'reviewed_max_rows_per_request':calendar.page_limit,'grant_sha256':reg.pin,'native_calendar_sha256':calendar.calendar_pin,'executable':False}
            request=life.request_args(page)
            meta={'symbol':'EUR/JPY','interval':x.INTERVAL[period],'type':'Physical Currency'}
            values=[{'datetime':label,'open':'1','high':'2','low':'0.5','close':'1.2'}]
            def raw(m=meta,v=values):return x.canonical({'status':'ok','meta':m,'values':v})
            self.assertEqual(len(x._rows(raw(),page,calendar,self.t,request=request)[0]),1)
            self.assertEqual(x._rows(raw(v=[]),page,calendar,self.t,request=request,allow_empty=True),([],[label]))
            for m in [dict(meta,timezone=None),dict(meta,timezone='Unverified/Zone'),dict(meta,timezone=calendar.zone,exchange_timezone='Unverified/Zone'),dict(meta,exchange_timezone='Unverified/Zone'),dict(meta,type='Common Stock'),{k:v for k,v in meta.items() if k!='type'},dict(meta,symbol='USD/JPY'),dict(meta,interval='1minute')]:
                with self.subTest(period=period,metadata=m),self.assertRaisesRegex(ValueError,'HISTORY_RESPONSE_SCOPE'):
                    x._rows(raw(m),page,calendar,self.t,request=request)
            for pg,cal,req in [(dict(page,grant_sha256='f'*64),calendar,request),(dict(page,native_calendar_sha256='f'*64),calendar,request),(page,tuple(calendar),request),(page,calendar,dict(request,symbol='USD/JPY')),(page,calendar,dict(request,timezone='Unverified/Zone')),(page,replace(calendar,zone='Unverified/Zone'),request)]:
                with self.subTest(period=period,page=pg),self.assertRaisesRegex(ValueError,'HISTORY_RESPONSE_SCOPE'):
                    x._rows(raw(),pg,cal,self.t,request=req)
            with self.assertRaisesRegex(ValueError,'HISTORY_RESPONSE_LABEL'):
                x._rows(raw(),page,calendar,next(iter(calendar.labels.values())),request=request)
