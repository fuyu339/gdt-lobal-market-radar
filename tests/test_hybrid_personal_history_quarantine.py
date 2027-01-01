import base64,json,os,sqlite3,unittest
from contextlib import closing
from unittest.mock import patch
from src.collectors import hybrid_personal_history_quarantine as pilot,hybrid_personal_history_metadata as meta,hybrid_personal_history_executor as ex
from src.research_simplified import hybrid_personal_expansion_after_report as ar,hybrid_simple_backup as b
from tests import test_hybrid_personal_history_metadata as fm

class Quarantine(unittest.TestCase):
    def setUp(self):
        md=fm.Metadata();md.setUp();self.addCleanup(md.doCleanups);self.f=md.f;self.md=md
        send=md.send
        def directory(path,params,key):
            raw,t=send(path,params,key)
            if path=='/symbol_search':
                x=json.loads(raw);x['data'][0]['exchange_timezone']='Australia/Sydney';raw=pilot.canonical(x)
            return raw,t
        md.send=directory;md.runit()
        self.f.calls.clear()
        self.bad=False;self.fail=False;self.explicit_zone=False
    def query(self,sql):
        with closing(sqlite3.connect(self.f.data/'personal-quota.sqlite')) as q:return q.execute(sql).fetchall()
    def register(self,**changes):
        salt,binding=self.query('SELECT salt,binding FROM history_metadata_account')[0]
        pins={s:json.loads(r)['body_sha256'] for s,r in self.query("SELECT step,receipt_json FROM history_metadata_steps WHERE step IN ('directory','D1')")}
        provider=b'SYNTHETIC PROVIDER PRICE REVIEW EVIDENCE';retention=b'SYNTHETIC RETENTION REVIEW EVIDENCE'
        g={'schema':pilot.SCHEMA,'provider':pilot.pre.PROVIDER,'account_plan':'basic','account_salt':salt,'account_binding':binding,'valid_from_utc':'2026-12-30T00:00:00+00:00','valid_until_utc':'2027-01-02T00:00:00+00:00','provider_evidence_sha256':pilot.pre.digest(provider),'retention_evidence_sha256':pilot.pre.digest(retention),'private_only':True,'asset':'G18','symbol':'EUR/JPY','period':'D1','first':'2020-01-02','last':'2020-01-31','directory_body_sha256':pins['directory'],'earliest_body_sha256':pins['D1']}
        g.update(changes)
        review=pilot.canonical({**g,'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_REVIEW_V1','decision':'APPROVED_PRIVATE_RAW_D1_ONLY_NO_SCIENTIFIC_ADMISSION'});g['review_sha256']=pilot.pre.digest(review)
        self.f.store.put(pilot.REGISTRY,pilot.canonical({'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(pilot.canonical(g),provider,retention,review))}}))
    def send(self,path,params,key):
        if path=='/api_usage':return self.f.send(path,params,key)
        # Existing production publisher must preserve the exact durable attempt.
        name,m=b.latest(self.f.store,'current-product.sqlite');p=self.f.dir/'pilot-intent.sqlite';b.reconstruct(self.f.store,m,'personal-quota.sqlite',p)
        with closing(sqlite3.connect(p)) as q:self.assertEqual(q.execute('SELECT status FROM history_quarantine_attempts').fetchone(),('ATTEMPTED_UNKNOWN',))
        self.f.calls.append((path,params));self.f.advance(1)
        if self.fail:raise ValueError('SYNTHETIC_UNKNOWN')
        row={'datetime':'2020-01-02','open':'1','high':'2','low':'0.5','close':'1.2'}
        return pilot.canonical({'status':'ok','meta':{'symbol':'EUR/JPY','interval':'1day','type':'Physical Currency',**({'timezone':'UTC'} if self.bad else {'timezone':'Australia/Sydney'} if self.explicit_zone else {})},'values':[row]}),self.f.t
    def options(self):
        f=self.f;return dict(lock_path=f.state/'production.lock',publish_intent=f.checkpoint,enabled=True,now=lambda:f.t,send=self.send,sleep=f.advance,monotonic=lambda:f.clock)
    def go(self,**opts):
        return pilot.execute_after_report(self.f.data,self.f.store,lambda:fm.KEY,**{**self.options(),**opts})
    def test_default_and_missing_grant(self):
        self.assertEqual(self.go(enabled=False)['status'],'QUARANTINE_DISABLED')
        self.assertEqual(self.go()['status'],'QUARANTINE_NO_REVIEWED_REGISTRATION')
        self.assertFalse(self.f.calls)
    def test_manifest_recovery_real_entry_and_strict_no_overlap(self):
        self.register();f=self.f;before=f.checkpoint();original=pilot.execute_after_report
        def route(*a,**kw):return original(*a,**{**kw,'now':lambda:f.t,'send':self.send,'sleep':f.advance,'monotonic':lambda:f.clock})
        with patch.dict(os.environ,{'GDT_ENABLE_HISTORY_QUARANTINE':'true','GDT_HISTORY_V2_DEADLINE_UTC':'2026-12-31T13:00:00+00:00'}),patch.object(pilot,'execute_after_report',route),patch.object(ar.collector,'now',lambda:f.t):
            r=ar.advance(f.state,f.store,f.data,[f.report],lambda:fm.KEY,None,lambda *a,**kw:(_ for _ in ()).throw(AssertionError('unexpected collector')),database='current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        self.assertEqual(r['stages'][0]['quarantined_rows'],1);self.assertEqual(r['stages'][0]['new_rows'],0)
        self.assertEqual(self.go()['status'],'QUARANTINE_OVERLAP_NO_REPLAY')
        fresh=b.private(f.dir/'fresh');b.hydrate(fresh,f.store,'current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        with closing(sqlite3.connect(fresh/'data'/'personal-quota.sqlite')) as q:
            receipt,raw=q.execute('SELECT receipt_json,raw FROM history_quarantine_captures').fetchone();receipt=json.loads(receipt)
            self.assertEqual(receipt['body_sha256'],pilot.pre.digest(raw));self.assertFalse(receipt['scientific_admission'])
            self.assertEqual(pilot.exclusions(q)[0]['lower_label'],'2020-01-02')
        with closing(sqlite3.connect(fresh/'data'/'current-product.sqlite')) as db:self.assertEqual(db.execute('SELECT count(*) FROM rows').fetchone()[0],0)
        self.assertEqual(f.report.read_bytes(),b'healthy unchanged report')
    def test_failed_unknown_never_replayed(self):
        self.register();self.fail=True;self.assertEqual(self.go()['status'],'QUARANTINE_STOP_PRESERVE_ATTEMPTS')
        self.fail=False;self.assertEqual(self.go()['status'],'QUARANTINE_OVERLAP_NO_REPLAY');self.assertEqual(sum(p=='/time_series' for p,_ in self.f.calls),1)
    def test_checkpoint_and_metadata_pin(self):
        self.register();self.assertEqual(self.go(publish_intent=lambda:None)['status'],'QUARANTINE_STOP_PRESERVE_ATTEMPTS');self.assertFalse(self.f.calls)
    def test_bad_timezone_rejected(self):
        self.register();self.bad=True;self.assertEqual(self.go()['status'],'QUARANTINE_REJECTED_PROVIDER_DATA');self.assertEqual(self.query('SELECT COUNT(*) FROM history_quarantine_captures'),[(0,)])
    def test_wrong_metadata_pin(self):
        self.register(directory_body_sha256='0'*64);self.assertEqual(self.go()['status'],'QUARANTINE_STOP_PRESERVE_ATTEMPTS');self.assertFalse(self.f.calls)

    def test_later_native_review_reads_same_raw_without_network_or_promotion(self):
        self.register();self.assertEqual(self.go()['status'],'QUARANTINE_CAPTURED_PRIVATE_ONLY')
        f=self.f;sid=self.query('SELECT scope_id FROM history_quarantine_attempts')[0][0];count=len(f.calls)
        salt,binding=self.query('SELECT salt,binding FROM history_metadata_account')[0]
        provider=b'SYNTHETIC PROVIDER';retention=b'SYNTHETIC RETENTION'
        cal={'schema':'GDT_NATIVE_HISTORY_CALENDAR_V1','provider':pilot.pre.PROVIDER,'asset':'G18','symbol':'EUR/JPY','period':'D1','timezone':'Australia/Sydney','labels':[{'label':'2020-01-02','closed_at_utc':'2020-01-03T00:00:00+00:00'},{'label':'2020-01-31','closed_at_utc':'2020-02-01T00:00:00+00:00'}]}
        raw=pilot.canonical(cal);cpin=pilot.pre.digest(raw);f.store.put(ex.CALENDAR_PREFIX+cpin+'.json',raw)
        g={'schema':pilot.pre.SCHEMA,'provider':pilot.pre.PROVIDER,'account_plan':'basic','account_salt':salt,'account_binding':binding,'valid_from_utc':'2026-12-30T00:00:00+00:00','valid_until_utc':'2027-01-02T00:00:00+00:00','provider_evidence_sha256':pilot.pre.digest(provider),'retention_evidence_sha256':pilot.pre.digest(retention),'private_only':True,'scopes':{'G18':{'symbol':'EUR/JPY','periods':{'D1':{'first':'2020-01-02','last':'2020-01-31','native_calendar_sha256':cpin,'max_rows_per_request':32}}}}}
        review=pilot.canonical({**g,'schema':'GDT_PRIVATE_HISTORY_RANGE_REVIEW_V1','decision':'APPROVED_PRIVATE_HISTORY_EXACT_RANGE'});g['review_sha256']=pilot.pre.digest(review)
        f.store.put(ex.REGISTRY,pilot.canonical({'schema':'GDT_PRIVATE_HISTORY_RANGE_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(pilot.canonical(g),provider,retention,review))}}))
        with closing(sqlite3.connect(f.data/'personal-quota.sqlite')) as q:
            v=pilot.review_existing_with_native_calendar(q,f.store,sid,f.t)
            self.assertEqual(v['valid_rows'],1);self.assertEqual(v['missing_labels'],['2020-01-31']);self.assertEqual(v['actual_requests'],0);self.assertFalse(v['scientific_admission'])
            receipt,raw=q.execute('SELECT receipt_json,raw FROM history_quarantine_captures').fetchone();obj=json.loads(raw);obj['meta']['timezone']='UTC';bad=pilot.canonical(obj);bad_receipt=json.loads(receipt);bad_receipt['body_sha256']=pilot.pre.digest(bad)
            q.execute('UPDATE history_quarantine_captures SET receipt_json=?,raw=?',(pilot.canonical(bad_receipt).decode(),bad))
            with self.assertRaisesRegex(ValueError,'QUARANTINE_RESPONSE_SCOPE'):pilot.review_existing_with_native_calendar(q,f.store,sid,f.t)
            q.rollback()
        v=ex.execute_after_report(f.data,f.store,lambda:fm.KEY,**self.options())
        self.assertEqual(v['status'],'HISTORY_V2_NO_PENDING_OR_BUDGET',v);self.assertEqual(len(f.calls),count)
        self.assertEqual(self.query('SELECT COUNT(*) FROM history_v2_rows'),[(0,)])
