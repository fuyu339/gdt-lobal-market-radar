import base64,hashlib,hmac,json,sqlite3,unittest
from contextlib import closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
from src.collectors import hybrid_personal_history_executor as ex,hybrid_personal_history_preflight as pre,hybrid_personal_history_lifecycle as life
from src.research_simplified import hybrid_personal_history_source as source,hybrid_simple_backup as b
from tests import test_hybrid_personal_history_executor as fixture

KEY=fixture.KEY
UTC=timezone.utc

class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.f=fixture.HistoryExecutor();self.f.setUp();self.addCleanup(self.f.doCleanups)
    def make_grant(self,labels=('2024-01-01','2024-01-02'),*,retained=(),valid_from='2026-12-30T00:00:00+00:00',valid_until='2027-01-02T00:00:00+00:00',key=KEY,alter_calendar=False,earliest=None):
        p=b'SYNTHETIC reviewed provider';r=b'SYNTHETIC reviewed retention';salt='1'*64;account=hmac.new(key.encode(),bytes.fromhex(salt),hashlib.sha256).hexdigest()
        cal={'schema':'GDT_NATIVE_HISTORY_CALENDAR_V1','provider':pre.PROVIDER,'asset':'G18','symbol':'EUR/JPY','period':'D1','timezone':'UTC','labels':[{'label':l,'closed_at_utc':(datetime.fromisoformat(l).replace(tzinfo=UTC)+timedelta(days=1,minutes=10 if alter_calendar else 0)).isoformat()} for l in labels]};raw=ex.canonical(cal);pin=pre.digest(raw);self.f.store.put(ex.CALENDAR_PREFIX+pin+'.json',raw)
        scope={'first':labels[0],'last':labels[-1],'native_calendar_sha256':pin,'max_rows_per_request':1000}
        if earliest:
            body=ex.canonical({'datetime':earliest,'unix_time':int(datetime.fromisoformat(earliest).replace(tzinfo=UTC).timestamp())})
            proof={'schema':'GDT_REVIEWED_HISTORY_EARLIEST_V1','provider':pre.PROVIDER,'account_binding':account,'asset':'G18','symbol':'EUR/JPY','period':'D1','source_timezone':'UTC','observed_at_utc':self.f.t.isoformat(),'request':{'symbol':'EUR/JPY','interval':'1day'},'raw_response_b64':base64.b64encode(body).decode(),'body_sha256':pre.digest(body),'earliest_label':earliest}
            raw=ex.canonical(proof);pin_earliest=pre.digest(raw);self.f.store.put(life.AVAIL_PREFIX+pin_earliest+'.json',raw);scope['source_availability_sha256']=pin_earliest
        g={'schema':pre.SCHEMA,'provider':pre.PROVIDER,'account_plan':'basic','account_salt':salt,'account_binding':account,'valid_from_utc':valid_from,'valid_until_utc':valid_until,'provider_evidence_sha256':pre.digest(p),'retention_evidence_sha256':pre.digest(r),'private_only':True,'scopes':{'G18':{'symbol':'EUR/JPY','periods':{'D1':scope}}}}
        if retained:g['retained_history_grant_pins']=list(retained)
        review=ex.canonical({**g,'schema':'GDT_PRIVATE_HISTORY_RANGE_REVIEW_V1','decision':'APPROVED_PRIVATE_HISTORY_EXACT_RANGE'});g['review_sha256']=pre.digest(review);grant=ex.canonical(g)
        packet={'schema':'GDT_PRIVATE_HISTORY_RANGE_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(grant,p,r,review))}}
        raw=ex.canonical(packet)
        # These are only synthetic test stores, not user's production object.
        if (self.f.store.root/ex.REGISTRY).exists():(self.f.store.root/ex.REGISTRY).unlink()
        self.f.store.put(ex.REGISTRY,raw)
        return pre.digest(grant),raw
    def read(self):
        s=source.HistorySource(self.f.store,access_at=self.f.t,clock=lambda:self.f.t)
        with closing(sqlite3.connect(self.f.data/'personal-quota.sqlite')) as q:return s.load(q,'G18','D1',analysis_at=self.f.t)
    def test_partial_retry_singleton_once_and_backup_read(self):
        self.make_grant();r=self.f.go();self.assertEqual(r['new_rows'],1);self.assertEqual(self.read()['reviewed_missing_labels'],1)
        # Later retry returns sole remaining label; no duplicate first label.
        r=self.f.go();self.assertEqual(r['new_rows'],1);self.assertEqual(self.read()['reviewed_missing_labels'],0);n=len(self.f.calls)
        self.assertEqual(self.f.go()['actual_requests'],0);self.assertEqual(len(self.f.calls),n)
        reqs=[v for k,v in self.f.calls if k=='/time_series'];self.assertEqual([(v['start_date'],v['end_date']) for v in reqs],[('2024-01-01','2024-01-02'),('2024-01-02','2024-01-02')])
        fresh=b.private(self.f.dir/'fresh');b.hydrate(fresh,self.f.store,'current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        qpath=fresh/'data'/'personal-quota.sqlite';s=source.HistorySource(life.BackupRegistrationStore(qpath),access_at=self.f.t,clock=lambda:self.f.t)
        with closing(sqlite3.connect(qpath)) as q:self.assertEqual(s.load(q,'G18','D1',analysis_at=self.f.t)['available_rows'],2)
    def test_empty_retry_terminal_and_unknown_never_replayed(self):
        self.make_grant();self.assertEqual(self.f.go()['new_rows'],1)
        original=self.f.send
        def empty(*args):
            raw,t=original(*args)
            if args[0]=='/time_series':v=json.loads(raw);v['values']=[];raw=ex.canonical(v)
            return raw,t
        r=self.f.go(send=empty);self.assertEqual(r['new_rows'],0);self.assertEqual(r['pages'][0]['retry_status'],'UNAVAILABLE_CONFIRMED_EMPTY_AFTER_RETRY');n=len(self.f.calls);self.assertEqual(self.f.go()['actual_requests'],0);self.assertEqual(len(self.f.calls),n)
        self.assertEqual(self.read()['retry_status_counts'],{'UNAVAILABLE_CONFIRMED_EMPTY_AFTER_RETRY':1});self.assertEqual(self.read()['target_reviewed_coverage']['7']['unresolved_missing'],0)
    def test_unknown_retry_never_replayed(self):
        self.make_grant();self.assertEqual(self.f.go()['new_rows'],1);self.f.fail=True
        r=self.f.go();self.assertEqual(r['status'],'HISTORY_V2_STOP_PRESERVE_ATTEMPTS');self.f.fail=False;n=len(self.f.calls);self.assertEqual(self.f.go()['actual_requests'],0);self.assertEqual(len(self.f.calls),n);self.assertEqual(self.read()['retry_status_counts'],{'ATTEMPTED_UNKNOWN':1});self.assertEqual(self.read()['target_reviewed_coverage']['7']['unresolved_missing'],1)
    def test_reviewed_source_earliest_unavailable_no_request_before_boundary(self):
        self.make_grant(earliest='2024-01-02');r=self.f.go();self.assertEqual(r['source_unavailable_ranges'],1);self.assertEqual(r['new_rows'],1);self.assertEqual([v['start_date'] for k,v in self.f.calls if k=='/time_series'],['2024-01-02'])
        self.assertEqual(self.read()['source_unavailable_reviewed_labels'],1);self.assertEqual(self.read()['target_reviewed_coverage']['7']['unresolved_missing'],0)
        with closing(sqlite3.connect(self.f.data/'personal-quota.sqlite')) as q:self.assertEqual(q.execute('SELECT status FROM history_v2_availability').fetchone()[0],'SOURCE_UNAVAILABLE_AS_OF_REVIEWED_EARLIEST')
    def test_grant_renewal_retains_original_and_incremental_no_repeat(self):
        pin,raw=self.make_grant();self.assertEqual(self.f.go()['new_rows'],1);self.assertEqual(self.f.go()['new_rows'],1)
        self.f.store.put(life.RETAINED_PREFIX+pin+'.json',raw);self.f.t=datetime(2027,1,2,12,tzinfo=UTC)
        self.make_grant(('2024-01-01','2024-01-02','2024-01-03'),retained=(pin,),valid_from='2027-01-02T00:00:00+00:00',valid_until='2027-01-05T00:00:00+00:00')
        self.assertEqual(self.read()['available_rows'],2);n=len(self.f.calls);self.assertEqual(self.f.go()['new_rows'],1);self.assertEqual(self.read()['available_rows'],3)
        self.assertEqual([v['start_date'] for k,v in self.f.calls[n:] if k=='/time_series'],['2024-01-03'])
    def test_retained_wrong_account_and_calendar_rejected(self):
        pin,raw=self.make_grant();self.assertEqual(self.f.go()['new_rows'],1);self.f.store.put(life.RETAINED_PREFIX+pin+'.json',raw);self.f.t=datetime(2027,1,2,12,tzinfo=UTC)
        kwargs=dict(retained=(pin,),valid_from='2027-01-02T00:00:00+00:00',valid_until='2027-01-05T00:00:00+00:00');n=len(self.f.calls)
        self.make_grant(key='OTHER_SYNTHETIC_KEY',**kwargs)
        with self.assertRaisesRegex(ValueError,'HISTORY_RETAINED_GRANT_OR_ACCOUNT'):self.f.go()
        self.make_grant(alter_calendar=True,**kwargs)
        with self.assertRaisesRegex(ValueError,'HISTORY_RETAINED_CALENDAR_CONFLICT'):self.f.go()
        self.assertEqual(len(self.f.calls),n)
    def test_workflow_default_disabled_same_schedule_and_deadline(self):
        text=(Path(__file__).resolve().parents[1]/'.github/workflows/gdt-personal-daily.yml').read_text()
        self.assertIn("cron: '30 21 * * *'",text);self.assertIn("cron: '30 22 * * *'",text);self.assertIn('timeout-minutes: 90',text);self.assertIn('GDT_ENABLE_HISTORY_V2: ${{ vars.GDT_ENABLE_HISTORY_V2 }}',text);self.assertIn('GDT_HISTORY_V2_DEADLINE_UTC=',text);self.assertIn('gdt-personal-production',text)
