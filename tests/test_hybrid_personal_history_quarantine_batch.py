"""Offline four-period raw acquisition: independently reviewed page grants, no live calls."""
import base64,json,sqlite3,unittest
from contextlib import closing
from unittest.mock import patch
from src.collectors import hybrid_personal_history_quarantine as p
from src.collectors import hybrid_personal_collector as c
from src.research_simplified import hybrid_simple_backup as b
from tests import test_hybrid_personal_history_quarantine as legacy

class Batch(unittest.TestCase):
    def setUp(self):
        q=legacy.Quarantine();q.setUp();self.addCleanup(q.doCleanups);self.q=q;self.f=q.f
        self.failed=None;self.invalid=None;self.local=None;self.response_override=None
    def grant(self,period,first,last,**changes):
        salt,binding=self.q.query('SELECT salt,binding FROM history_metadata_account')[0]
        pins={s:json.loads(r)['body_sha256'] for s,r in self.q.query('SELECT step,receipt_json FROM history_metadata_steps')}
        provider=b'SYNTHETIC PROVIDER';retention=b'SYNTHETIC RETENTION'
        g={'schema':p.PAGE_SCHEMA,'provider':p.pre.PROVIDER,'account_plan':'basic','account_salt':salt,'account_binding':binding,'valid_from_utc':'2026-12-30T00:00:00+00:00','valid_until_utc':'2027-01-02T00:00:00+00:00','provider_evidence_sha256':p.pre.digest(provider),'retention_evidence_sha256':p.pre.digest(retention),'private_only':True,'asset':'G18','symbol':'EUR/JPY','period':period,'first':first,'last':last,'max_rows_per_request':1000,'directory_body_sha256':pins['directory'],'earliest_body_sha256':pins[period]}
        g.update(changes)
        review=p.canonical({**g,'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_REVIEW_V2','decision':'APPROVED_PRIVATE_RAW_EXACT_PAGE_NO_SCIENTIFIC_ADMISSION'})
        g['review_sha256']=p.pre.digest(review)
        return p.canonical({'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(p.canonical(g),provider,retention,review))}})
    def register(self,*pages):
        self.f.store.put(p.BATCH_REGISTRY,p.canonical({'schema':p.BATCH_SCHEMA,'registrations_b64':[base64.b64encode(x).decode() for x in pages]}))
    def send(self,path,params,key):
        f=self.f
        if path=='/api_usage':return f.send(path,params,key)
        f.calls.append((path,params));f.advance(1)
        _,manifest=b.latest(f.store,'current-product.sqlite')
        target=f.dir/f'batch-intent-{len(f.calls)}.sqlite';b.reconstruct(f.store,manifest,'personal-quota.sqlite',target)
        with closing(sqlite3.connect(target)) as q:
            self.assertEqual(q.execute('SELECT COUNT(*) FROM history_quarantine_attempts WHERE period=? AND lower_label=? AND upper_label=? AND status=?',(next(k for k,v in p.metadata.INTERVAL.items() if v==params['interval']),params['start_date'],params['end_date'],'ATTEMPTED_UNKNOWN')).fetchone()[0],1)
        if self.failed==params['interval']:raise ValueError('SYNTHETIC_UNKNOWN')
        if self.local==params['interval']:raise c._NetworkStop({'category':'HTTP_STATUS','status_code':400,'local_parameter':'START_DATE'})
        if self.invalid==params['interval']:return p.canonical({'status':'error','code':429,'message':'PROVIDER_QUOTA'}),f.t
        row={'datetime':params['start_date'],'open':'1','high':'2','low':'0.5','close':'1.2'}
        obj={'status':'ok','meta':{'symbol':'EUR/JPY','interval':params['interval'],'type':'Physical Currency'},'values':[row]}
        if self.response_override and params['interval']=='1day':obj=self.response_override(obj)
        return p.canonical(obj),f.t
    def go(self,**kw):
        return p.execute_after_report(self.f.data,self.f.store,lambda:legacy.fm.KEY,**{**self.q.options(),'send':self.send,**kw})
    def test_all_periods_disjoint_old_pilot_and_readback(self):
        self.q.register();self.assertEqual(self.q.go()['status'],'QUARANTINE_CAPTURED_PRIVATE_ONLY')
        self.register(self.grant('D1','2020-01-02','2020-01-31'),self.grant('D1','2020-02-01','2022-01-31'),self.grant('MN','2020-01-01','2025-12-01'),self.grant('W1','2020-01-06','2025-10-01'),self.grant('H4','2020-02-01 00:00:00','2020-06-30 00:00:00'))
        self.assertEqual(self.go(enabled=False)['actual_requests'],0)
        r=self.go(max_seconds=1200);self.assertEqual(r['status'],'QUARANTINE_BATCH_COMPLETE',r)
        self.assertEqual(r['actual_requests'],8);self.assertEqual(r['quarantined_rows'],4);self.assertEqual(r['new_rows'],0)
        self.assertEqual(r['pages'][0]['status'],'QUARANTINE_OVERLAP_NO_REPLAY')
        self.assertEqual(self.f.calls[-1][1]['timezone'],'UTC')
        self.assertEqual(self.go()['actual_requests'],0)
        fresh=b.private(self.f.dir/'fresh-batch');b.hydrate(fresh,self.f.store,'current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        with closing(sqlite3.connect(fresh/'data'/'personal-quota.sqlite')) as q:
            self.assertEqual(q.execute('SELECT count(*) FROM history_quarantine_captures').fetchone()[0],5)
            self.assertEqual(q.execute('PRAGMA integrity_check').fetchone(),('ok',))
        with closing(sqlite3.connect(fresh/'data'/'current-product.sqlite')) as db:self.assertEqual(db.execute('SELECT count(*) FROM rows').fetchone()[0],0)
    def test_unknown_error_stops_then_next_run_advances_disjoint(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01'),self.grant('W1','2020-02-01','2020-04-01'))
        self.failed='1day';r=self.go();self.assertEqual(r['status'],'QUARANTINE_BATCH_STOP_PRESERVE_ATTEMPTS');self.assertEqual(r['actual_requests'],2);self.assertEqual(r['price_requests'],1)
        self.failed=None;r=self.go();self.assertEqual(r['quarantined_rows'],1);self.assertEqual(r['pages'][0]['status'],'QUARANTINE_OVERLAP_NO_REPLAY')
    def test_http200_provider_error_stops_not_local(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01'),self.grant('W1','2020-02-01','2020-04-01'))
        self.invalid='1day';r=self.go();self.assertEqual(r['status'],'QUARANTINE_BATCH_STOP_PRESERVE_ATTEMPTS');self.assertEqual(r['actual_requests'],2)
    def test_known_local_http400_advances_never_replays(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01'),self.grant('W1','2020-02-01','2020-04-01'))
        self.local='1day';r=self.go();self.assertEqual(r['quarantined_rows'],1);self.assertEqual(r['pages'][0]['status'],'QUARANTINE_LOCAL_PARAMETER_NO_REPLAY')
        self.assertEqual(self.go()['actual_requests'],0)
    def test_overlap_and_unreviewed_or_out_of_range_rejected_before_any_request(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01'),self.grant('D1','2020-03-01','2020-05-01'))
        with self.assertRaisesRegex(ValueError,'BATCH_SCOPE_OVERLAP'):self.go()
        self.assertEqual(len(self.f.calls),0)
        for period,a,z,changes in [('D1','2020-01-01','2025-01-01',{}),('H4','2020-01-01 00:00:00','2026-09-02 00:00:00',{}),('MN','2020-01-01','2026-12-01',{}),('D1','2020-02-01','2020-04-01',{'max_rows_per_request':1001})]:
            with self.subTest(period=period,changes=changes):
                with self.assertRaises(ValueError):p.parse_registration(self.grant(period,a,z,**changes),self.f.t)
    def test_page_cap_defers_without_replaying(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01'),self.grant('W1','2020-02-01','2020-04-01'))
        with patch.object(p,'MAX_PAGES',1):
            r=self.go();self.assertEqual(r['status'],'QUARANTINE_BATCH_DEFERRED');self.assertEqual(r['deferred_pages'],1);self.assertEqual(r['price_requests'],1)
            r=self.go();self.assertEqual(r['quarantined_rows'],1);self.assertEqual(r['price_requests'],1);self.assertEqual(r['preflight_pages_checked'],2)

    def test_expired_or_local_missing_pin_skipped_valid_page_continues(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01',valid_until_utc='2026-12-30T00:01:00+00:00'),
                      self.grant('MN','2020-02-01','2020-04-01',earliest_body_sha256='0'*64),
                      self.grant('W1','2020-02-01','2020-04-01'))
        r=self.go();self.assertEqual(r['quarantined_rows'],1);self.assertEqual(r['actual_requests'],2)
        self.assertEqual(r['expired_or_not_yet_valid_pages'],1)
        self.assertEqual(r['pages'][0]['status'],'QUARANTINE_PAGE_METADATA_REJECTED')


    def test_regulator_49_page_preflight_rejects_never_starve_tail_twice(self):
        from datetime import date,timedelta
        # Exact pinned-review fixtures but 48 bad local earliest metadata pins.
        # A separately valid 49th D1 page must not be perpetually deferred.
        start=date(2020,2,1)
        bad=[]
        for i in range(48):
            a=(start+timedelta(days=2*i)).isoformat()
            z=(start+timedelta(days=2*i+1)).isoformat()
            bad.append(self.grant('D1',a,z,earliest_body_sha256='0'*64))
        self.register(*bad,self.grant('D1','2021-01-01','2021-01-31'))
        first=self.go();self.assertEqual(first['quarantined_rows'],1,first)
        self.assertEqual(first['actual_requests'],2);self.assertEqual(first['price_requests'],1)
        self.assertEqual(first['preflight_pages_checked'],49);self.assertEqual(first['deferred_pages'],0)
        self.assertEqual(sum(x['status']=='QUARANTINE_PAGE_METADATA_REJECTED' for x in first['pages']),48)
        self.assertTrue(all(x['price_requests']==0 for x in first['pages'][:48]))
        self.assertEqual(first['pages'][48]['status'],'QUARANTINE_CAPTURED_PRIVATE_ONLY')
        n=len(self.f.calls);second=self.go()
        self.assertEqual(second['actual_requests'],0);self.assertEqual(second['price_requests'],0)
        self.assertEqual(second['preflight_pages_checked'],49);self.assertEqual(second['deferred_pages'],0)
        self.assertEqual(second['pages'][48]['status'],'QUARANTINE_OVERLAP_NO_REPLAY')
        self.assertEqual(len(self.f.calls),n)
        self.assertEqual(self.q.query('SELECT COUNT(*) FROM history_quarantine_attempts'),[(1,)])


    def test_bound_local_rejection_preserved_then_independent_page(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01'),self.grant('W1','2020-02-01','2020-04-01'))
        def bad(obj):obj['values'][0]['high']='not-a-number';return obj
        self.response_override=bad
        r=self.go();self.assertEqual(r['quarantined_rows'],1);self.assertEqual(r['price_requests'],2)
        page=r['pages'][0];self.assertEqual(page['status'],'QUARANTINE_LOCAL_PROVIDER_DATA_REJECTED_NO_REPLAY')
        d=page['rejection_diagnostic'];self.assertEqual(d['reason'],'QUARANTINE_RESPONSE_OHLC');self.assertTrue(d['raw_retained_private'])
        with closing(sqlite3.connect(self.f.data/'personal-quota.sqlite')) as q:
            receipt,raw=q.execute('SELECT receipt_json,raw FROM history_quarantine_rejections').fetchone()
            self.assertEqual(json.loads(receipt),d);self.assertEqual(p.pre.digest(raw),d['body_sha256'])
            self.assertEqual(q.execute('SELECT count(*) FROM history_quarantine_captures').fetchone()[0],1)
            self.assertEqual(q.execute("SELECT status FROM history_quarantine_attempts WHERE period='D1'").fetchone()[0],'REJECTED_PROVIDER_DATA')
        fresh=b.private(self.f.dir/'reject-fresh');b.hydrate(fresh,self.f.store,'current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        with closing(sqlite3.connect(fresh/'data'/'personal-quota.sqlite')) as q:
            self.assertEqual(q.execute('SELECT count(*) FROM history_quarantine_rejections WHERE raw IS NOT NULL').fetchone()[0],1)
            self.assertEqual(q.execute('PRAGMA integrity_check').fetchone(),('ok',))
        self.assertEqual(self.go()['actual_requests'],0)

    def test_local_count_and_duplicate_can_continue_when_whole_scope_proved(self):
        for mode in ('count','duplicate'):
            with self.subTest(mode=mode):
                lo,hi=('2020-02-01','2020-03-01') if mode=='count' else ('2021-02-01','2021-03-01')
                self.register(self.grant('D1',lo,hi,max_rows_per_request=40),self.grant('W1',lo,hi))
                def bad(obj):
                    obj['values']=[] if mode=='count' else obj['values']*2
                    return obj
                self.response_override=bad
                r=self.go();self.assertEqual(r['quarantined_rows'],1)
                self.assertEqual(r['pages'][0]['rejection_diagnostic']['reason'],'QUARANTINE_RESPONSE_COUNT' if mode=='count' else 'QUARANTINE_RESPONSE_LABEL')
                if mode=='count':self.f.store.root.joinpath(p.BATCH_REGISTRY).unlink()

    def test_scope_identity_status_and_unknown_shapes_stop_never_retain(self):
        cases=[('QUARANTINE_RESPONSE_RANGE',lambda x:{**x,'values':[{**x['values'][0],'datetime':'2019-01-01'}]}),
               ('QUARANTINE_RESPONSE_RANGE',lambda x:{**x,'values':[{**x['values'][0],'high':'bad'},{**x['values'][0],'datetime':'2019-01-01'}]}),
               ('QUARANTINE_RESPONSE_SCOPE',lambda x:{**x,'meta':{**x['meta'],'symbol':'WRONG'}}),
               ('QUARANTINE_RESPONSE_SCOPE',lambda x:{**x,'meta':{**x['meta'],'exchange_timezone':'UTC'}}),
               ('QUARANTINE_PROVIDER_STATUS',lambda x:{'status':'error','code':429,'message':'SYNTHETIC private error'}),
               ('QUARANTINE_RESPONSE_LABEL_FORMAT',lambda x:{**x,'values':[{**x['values'][0],'datetime':'unknown'}]}),
               ('QUARANTINE_RESPONSE_ROW_SHAPE',lambda x:{**x,'values':{'unknown':'payload'}})]
        from datetime import date,timedelta
        for i,(reason,fn) in enumerate(cases):
            with self.subTest(reason=reason):
                a=date(2020,2,1)+timedelta(days=3*i);lo=a.isoformat();hi=(a+timedelta(days=2)).isoformat()
                self.register(self.grant('D1',lo,hi),self.grant('W1',lo,hi))
                self.response_override=fn;r=self.go()
                self.assertEqual(r['status'],'QUARANTINE_BATCH_STOP_PRESERVE_ATTEMPTS');self.assertEqual(r['price_requests'],1)
                d=r['pages'][0]['rejection_diagnostic'];self.assertEqual(d['reason'],reason);self.assertFalse(d['local_page_rejection']);self.assertFalse(d['raw_retained_private']);self.assertTrue(d['body_sha256'])
                if reason=='QUARANTINE_PROVIDER_STATUS':self.assertEqual(d['provider_status_code'],429)
                self.assertEqual(len(r['pages']),1);self.assertEqual(r['deferred_pages'],1)
                self.f.store.root.joinpath(p.BATCH_REGISTRY).unlink()
        self.assertEqual(self.q.query('SELECT count(*) FROM history_quarantine_rejections WHERE raw IS NOT NULL'),[(0,)])
        self.assertEqual(self.q.query('SELECT count(*) FROM history_quarantine_captures'),[(0,)])


    def test_secret_never_persisted_or_hash_retained_and_batch_stops(self):
        self.register(self.grant('D1','2020-02-01','2020-04-01'),self.grant('W1','2020-02-01','2020-04-01'))
        self.response_override=lambda x:{**x,'meta':{**x['meta'],'unexpected':legacy.fm.KEY}}
        r=self.go();self.assertEqual(r['status'],'QUARANTINE_BATCH_STOP_PRESERVE_ATTEMPTS');self.assertEqual(r['price_requests'],1)
        d=r['pages'][0]['rejection_diagnostic'];self.assertEqual(d['reason'],'QUARANTINE_SECRET_IN_BODY')
        self.assertFalse(d['local_page_rejection']);self.assertFalse(d['raw_retained_private']);self.assertIsNone(d['body_sha256'])
        self.assertEqual(self.q.query('SELECT count(*) FROM history_quarantine_rejections WHERE raw IS NOT NULL'),[(0,)])

    def test_native_review_dynamic_h4_wire_limit_and_missing_edge(self):
        from datetime import timedelta
        from src.collectors import hybrid_personal_history_executor as ex,hybrid_personal_history_quarantine_promotion as promote
        a,z='2020-02-01 00:00:00','2020-02-01 04:00:00'
        self.register(self.grant('H4',a,z))
        def sydney_exchange(path,params,key):
            raw,t=self.send(path,params,key)
            if path=='/time_series':
                self.assertEqual(params['timezone'],'UTC')
                obj=json.loads(raw);obj['meta'].update(exchange_timezone='Australia/Sydney',timezone='UTC')
                raw=p.canonical(obj)
            return raw,t
        self.assertEqual(self.go(send=sydney_exchange)['quarantined_rows'],1)
        salt,binding=self.q.query('SELECT salt,binding FROM history_metadata_account')[0]
        f=self.f;provider=b'SYNTHETIC PROVIDER';retention=b'SYNTHETIC RETENTION'
        cal={'schema':'GDT_NATIVE_HISTORY_CALENDAR_V1','provider':p.pre.PROVIDER,'asset':'G18','symbol':'EUR/JPY','period':'H4','timezone':'UTC','labels':[{'label':a,'closed_at_utc':'2020-02-01T04:00:00+00:00'},{'label':z,'closed_at_utc':'2020-02-01T08:00:00+00:00'}]}
        raw=p.canonical(cal);cpin=p.pre.digest(raw);f.store.put(ex.CALENDAR_PREFIX+cpin+'.json',raw)
        g={'schema':p.pre.SCHEMA,'provider':p.pre.PROVIDER,'account_plan':'basic','account_salt':salt,'account_binding':binding,'valid_from_utc':f.t.isoformat(),'valid_until_utc':(f.t+timedelta(hours=2)).isoformat(),'provider_evidence_sha256':p.pre.digest(provider),'retention_evidence_sha256':p.pre.digest(retention),'private_only':True,'scopes':{'G18':{'symbol':'EUR/JPY','periods':{'H4':{'first':a,'last':z,'native_calendar_sha256':cpin,'max_rows_per_request':1000}}}}}
        review=p.canonical({**g,'schema':'GDT_PRIVATE_HISTORY_RANGE_REVIEW_V1','decision':'APPROVED_PRIVATE_HISTORY_EXACT_RANGE'});g['review_sha256']=p.pre.digest(review)
        f.store.put(ex.REGISTRY,p.canonical({'schema':'GDT_PRIVATE_HISTORY_RANGE_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(p.canonical(g),provider,retention,review))}}))
        n=len(f.calls);reg=ex._registered(f.store,f.t)
        with closing(sqlite3.connect(f.data/'personal-quota.sqlite')) as q:
            self.assertEqual(promote.promote_pending(q,reg,now=lambda:f.t),1)
            rec=json.loads(q.execute('SELECT receipt_json FROM history_quarantine_promotions').fetchone()[0])
            self.assertEqual(rec['missing_labels'],[z]);self.assertEqual(rec['page']['reviewed_max_rows_per_request'],1000)
            self.assertEqual(promote.verify_archive(q,reg,access_at=f.t),1)
        self.assertEqual(len(f.calls),n)

if __name__=='__main__':unittest.main()
