import base64,json,sqlite3,unittest
from contextlib import closing
from datetime import datetime,timedelta,timezone
from src.collectors import hybrid_personal_history_quarantine as pilot,hybrid_personal_history_executor as ex,hybrid_personal_history_quarantine_promotion as promotion
from src.research_simplified import hybrid_personal_history_source as h,hybrid_simple_backup as b
from src.collectors import hybrid_personal_history_lifecycle as life
from tests import test_hybrid_personal_history_quarantine as fq
from tests import test_hybrid_personal_history_metadata as fm

class Promotion(unittest.TestCase):
    def setUp(self):
        x=fq.Quarantine();x.setUp();self.addCleanup(x.doCleanups);self.x=x;self.f=x.f
        x.register();self.assertEqual(x.go()['status'],'QUARANTINE_CAPTURED_PRIVATE_ONLY')
        self.sid=x.query('SELECT scope_id FROM history_quarantine_attempts')[0][0]
        self.source_received=self.f.t;self.f.advance(10)
    def register_native(self,**changes):
        f=self.f;salt,binding=self.x.query('SELECT salt,binding FROM history_metadata_account')[0]
        provider=b'SYNTHETIC NATIVE PROVIDER';retention=b'SYNTHETIC NATIVE RETENTION'
        cal={'schema':'GDT_NATIVE_HISTORY_CALENDAR_V1','provider':pilot.pre.PROVIDER,'asset':'G18','symbol':'EUR/JPY','period':'D1','timezone':'Australia/Sydney','labels':[{'label':'2020-01-02','closed_at_utc':'2020-01-03T00:00:00+00:00'},{'label':'2020-01-31','closed_at_utc':'2020-02-01T00:00:00+00:00'}]}
        raw=pilot.canonical(cal);cpin=pilot.pre.digest(raw);f.store.put(ex.CALENDAR_PREFIX+cpin+'.json',raw)
        g={'schema':pilot.pre.SCHEMA,'provider':pilot.pre.PROVIDER,'account_plan':'basic','account_salt':salt,'account_binding':binding,'valid_from_utc':f.t.isoformat(),'valid_until_utc':(f.t+timedelta(hours=2)).isoformat(),'provider_evidence_sha256':pilot.pre.digest(provider),'retention_evidence_sha256':pilot.pre.digest(retention),'private_only':True,'scopes':{'G18':{'symbol':'EUR/JPY','periods':{'D1':{'first':'2020-01-02','last':'2020-01-31','native_calendar_sha256':cpin,'max_rows_per_request':32}}}}}
        g.update(changes)
        review=pilot.canonical({**g,'schema':'GDT_PRIVATE_HISTORY_RANGE_REVIEW_V1','decision':'APPROVED_PRIVATE_HISTORY_EXACT_RANGE'});g['review_sha256']=pilot.pre.digest(review)
        rawgrant=pilot.canonical(g);pack=pilot.canonical({'schema':'GDT_PRIVATE_HISTORY_RANGE_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(rawgrant,provider,retention,review))}})
        if (f.store.root/ex.REGISTRY).exists():(f.store.root/ex.REGISTRY).unlink()
        f.store.put(ex.REGISTRY,pack)
        return pilot.pre.digest(rawgrant),pack
    def go(self):
        f=self.f;return ex.execute_after_report(f.data,f.store,lambda:fm.KEY,**self.x.options())
    def test_real_entry_readback_without_reacquisition_or_backdating(self):
        pin,_=self.register_native();f=self.f;n=len(f.calls);r=self.go();self.assertEqual(r['promoted_quarantine_rows'],1);self.assertEqual(r['new_rows'],0);self.assertEqual(r['actual_requests'],0);self.assertEqual(len(f.calls),n)
        self.assertEqual(self.go()['actual_requests'],0)
        fresh=b.private(f.dir/'promotion-fresh');b.hydrate(fresh,f.store,'current-product.sqlite',extra_databases=('personal-quota.sqlite',));qpath=fresh/'data'/'personal-quota.sqlite'
        source=h.HistorySource(life.BackupRegistrationStore(qpath),access_at=f.t,clock=lambda:f.t)
        with closing(sqlite3.connect(qpath)) as q:
            self.assertEqual(q.execute('SELECT COUNT(*) FROM history_v2_attempts').fetchone(),(0,));self.assertEqual(q.execute('SELECT COUNT(*) FROM history_v2_rows').fetchone(),(0,))
            rec=json.loads(q.execute('SELECT receipt_json FROM history_quarantine_promotions').fetchone()[0]);self.assertEqual(rec['native_review_grant_sha256'],pin);self.assertGreater(pilot.pre.utc(rec['promoted_at_utc']),self.source_received);self.assertEqual(rec['missing_labels'],['2020-01-31']);self.assertFalse(rec['formal_qualification'])
            report=source.load(q,'G18','D1',analysis_at=f.t);self.assertEqual(report['available_rows'],1);self.assertEqual(report['promoted_quarantine_rows'],1);self.assertEqual(report['reviewed_missing_labels'],1);self.assertFalse(report['formal_qualification']);self.assertEqual(report['target_reviewed_coverage']['7']['full_target_market_coverage'],'NOT_PROVED')
            self.assertEqual(source.load(q,'G18','D1',analysis_at=self.source_received)['available_rows'],0)
            self.assertEqual(ex.verify_archive(q,source.registration,access_at=f.t),1)
        self.assertEqual(f.report.read_bytes(),b'healthy unchanged report')
    def test_missing_native_grant_no_promotion(self):
        n=len(self.f.calls);self.assertEqual(self.go()['status'],'HISTORY_V2_NO_REVIEWED_REGISTRATION');self.assertEqual(len(self.f.calls),n);self.assertFalse(self.x.query("SELECT name FROM sqlite_master WHERE name='history_quarantine_promotions'"))
    def test_original_debit_and_promotion_tamper_rejected(self):
        self.register_native();self.go();f=self.f
        source=h.HistorySource(f.store,access_at=f.t,clock=lambda:f.t)
        with closing(sqlite3.connect(f.data/'personal-quota.sqlite')) as q:
            q.execute("UPDATE debits SET kind='/api_usage' WHERE id=(SELECT debit_id FROM history_quarantine_attempts)")
            with self.assertRaisesRegex(ValueError,'PROMOTION_ORIGIN_DEBIT'):source.load(q,'G18','D1',analysis_at=f.t)
            q.rollback();q.execute("UPDATE history_quarantine_promotions SET receipt_sha256=?",('0'*64,))
            with self.assertRaisesRegex(ValueError,'PROMOTION_RECEIPT_PARITY'):source.load(q,'G18','D1',analysis_at=f.t)
            q.rollback();q.execute("UPDATE history_quarantine_captures SET raw=?",(b'{}',))
            with self.assertRaises((ValueError,KeyError,TypeError)):source.load(q,'G18','D1',analysis_at=f.t)
    def test_retention_expired_before_price_blob_read(self):
        self.register_native();self.go();f=self.f;source=h.HistorySource(f.store,access_at=f.t,clock=lambda:f.t);f.advance(7201);reads=[]
        with closing(sqlite3.connect(f.data/'personal-quota.sqlite')) as q:
            def auth(action,table,*args):
                if action==sqlite3.SQLITE_READ and table=='history_quarantine_captures':reads.append(table)
                return sqlite3.SQLITE_OK
            q.set_authorizer(auth)
            with self.assertRaisesRegex(ValueError,'HISTORY_GRANT_EXPIRED'):source.load(q,'G18','D1',analysis_at=f.t)
        self.assertEqual(reads,[])

    def test_renewed_access_requires_retained_native_grant_then_reuses_original(self):
        pin,packet=self.register_native();self.go();f=self.f;n=len(f.calls)
        f.advance(7201);self.register_native()
        s=h.HistorySource(f.store,access_at=f.t,clock=lambda:f.t)
        with closing(sqlite3.connect(f.data/'personal-quota.sqlite')) as q:
            reads=[]
            def auth(action,table,*args):
                if action==sqlite3.SQLITE_READ and table=='history_quarantine_captures':reads.append(table)
                return sqlite3.SQLITE_OK
            q.set_authorizer(auth)
            with self.assertRaisesRegex(ValueError,'HISTORY_READ_PRIOR_GRANT_REVIEW_REQUIRED'):s.load(q,'G18','D1',analysis_at=f.t)
            self.assertEqual(reads,[])
        f.store.put(life.RETAINED_PREFIX+pin+'.json',packet);self.register_native(retained_history_grant_pins=[pin])
        s=h.HistorySource(f.store,access_at=f.t,clock=lambda:f.t)
        with closing(sqlite3.connect(f.data/'personal-quota.sqlite')) as q:
            self.assertEqual(s.load(q,'G18','D1',analysis_at=f.t)['available_rows'],1)
        self.assertEqual(self.go()['actual_requests'],0);self.assertEqual(len(f.calls),n)
