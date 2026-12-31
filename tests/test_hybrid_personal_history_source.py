import json,sqlite3,unittest
from contextlib import closing
from datetime import datetime,timedelta,timezone
from math import sin,cos
from unittest.mock import patch
import pandas as pd
from src.collectors import hybrid_personal_history_preflight as pre
from src.research_simplified import hybrid_personal_history_source as h,hybrid_personal_core as core
from src.research_simplified.hybrid_current_kernel import _frame_digest
from tests import test_hybrid_personal_history_executor as fixture
from tests import test_hybrid_personal_history_preflight as planner_fixture
from tests.test_hybrid_personal_batch import Fake

class ReadSide(unittest.TestCase):
    def setUp(self):
        self.f=fixture.HistoryExecutor();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.f.scope();self.assertEqual(self.f.go()['new_rows'],4)
        self.verified=h.HistorySource(self.f.store,access_at=self.f.t,clock=lambda:self.f.t)
    def q(self):return sqlite3.connect(self.f.data/'personal-quota.sqlite')
    def v1(self,period='D1',start='2026-01-01'):
        frame=pd.DataFrame([(1.,2.,.5,1.2,True)]*250,index=pd.date_range(start=start,periods=250,freq='D' if period=='D1' else '4h',tz='UTC'),columns=['open','high','low','close','is_closed'])
        return {'asset':'G18','period':period,'frame':frame,'frame_sha256':_frame_digest(frame)[1],'receipt_sha256s':['a'*64]}
    def test_four_period_read_parity_and_disjoint_prefix(self):
        with closing(self.q()) as q:
            for p in pre.PERIODS:
                r=self.verified.load(q,'G18',p,analysis_at=self.f.t);self.assertEqual(r['available_rows'],1);self.assertFalse(r['formal_qualification']);self.assertEqual(r['target_reviewed_coverage']['7']['full_target_market_coverage'],'NOT_PROVED')
                if p in ('D1','H4'):
                    v=self.v1(p);w=h.prepare_older_prefix(v,r);self.assertEqual(w['merged_rows'],251);self.assertEqual(_frame_digest(v['frame'])[1],w['unchanged_trailing250_sha256']);self.assertFalse(w['formal_qualification'])
            inventory=h.inventory(q,self.verified,'G18',{'D1':self.v1()},analysis_at=self.f.t)
            self.assertFalse(inventory['MN']['derived_formal_evidence_replaced']);self.assertNotIn('prefix',inventory['W1'])
    def test_exact_old_grant_expired_without_price_read(self):
        q=self.q();self.addCleanup(q.close);reads=[]
        def auth(code,table,*args):
            if code==sqlite3.SQLITE_READ and table in ('history_v2_captures','history_v2_rows'):reads.append(table)
            return sqlite3.SQLITE_OK
        q.set_authorizer(auth);self.f.t=datetime(2027,1,3,tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError,'HISTORY_GRANT_EXPIRED'):self.verified.load(q,'G18','D1',analysis_at=self.f.t)
        self.assertFalse(reads)
    def test_prior_grant_mismatch_and_tampered_prices_rejected(self):
        with closing(self.q()) as q:
            row=q.execute("SELECT scope_id,plan_json FROM history_v2_attempts WHERE period='D1'").fetchone();page=json.loads(row[1]);page['grant_sha256']='f'*64
            q.execute('UPDATE history_v2_attempts SET plan_json=? WHERE scope_id=?',(json.dumps(page),row[0]))
            with self.assertRaisesRegex(ValueError,'HISTORY_READ_PRIOR_GRANT_REVIEW_REQUIRED'):self.verified.load(q,'G18','D1',analysis_at=self.f.t)
            q.execute('UPDATE history_v2_attempts SET plan_json=? WHERE scope_id=?',(row[1],row[0]));q.execute("UPDATE history_v2_rows SET c='999' WHERE scope_id=?",(row[0],))
            with self.assertRaisesRegex(ValueError,'HISTORY_READ_ROW_PARITY'):self.verified.load(q,'G18','D1',analysis_at=self.f.t)
    def test_overlap_rejected_even_if_equal(self):
        with closing(self.q()) as q:r=self.verified.load(q,'G18','D1',analysis_at=self.f.t)
        with self.assertRaisesRegex(ValueError,'HISTORY_PREFIX_NOT_DISJOINT'):h.prepare_older_prefix(self.v1(start='2024-01-01'),r)
    def test_seven_year_priority_with_ten_year_grant_no_truncation(self):
        g={'G18':{'symbol':'EUR/JPY','periods':{'D1':{'first':'2017-01-01','last':'2026-12-30','native_calendar_sha256':'a'*64,'max_rows_per_request':5000}}}}
        raw=planner_fixture.HistoryPreflight().fixture(g)
        plan=pre.plan(*raw,attempts=[],now=planner_fixture.NOW,local_rolling_reserved=0,provider_daily_used=0,reserve_credits=30,remaining_seconds=3600,provider_usage_observed_at=planner_fixture.NOW.isoformat(),priority_years=7)
        self.assertEqual([(x['lower_label'],x['upper_label']) for x in plan['pages']],[('2019-12-31','2026-12-30'),('2017-01-01','2019-12-30')])
    def test_opt_in_actual_core_inventory_without_changing_v1_tail(self):
        # Actual V1 collector receipt validation and core, one asset; no live API.
        class Many(Fake):
            def send(self,path,params,key):
                raw,t=super().send(path,params,key)
                if path=='/time_series':
                    z=json.loads(raw);daily=params['interval']=='1day';fmt='%Y-%m-%d' if daily else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if daily else timedelta(hours=4)
                    hi=datetime.fromisoformat(params['end_date']);lo=hi-step*249;vals=[]
                    for i in range(250):
                        c=100+.003*i+4*sin(i/5.7)+cos(i/2.3);o=c+.35*sin(i/2.1)
                        vals.append({'datetime':(lo+step*i).strftime(fmt),'open':f'{o:.6f}','high':f'{max(o,c)+.3:.6f}','low':f'{min(o,c)-.3:.6f}','close':f'{c:.6f}'})
                    z['values']=vals;raw=json.dumps(z).encode()
                return raw,t
        f=Many();f.t=self.f.t+timedelta(minutes=20);r=f.run(str(self.f.data),assets=('G18',));self.assertEqual(r['status'],'PERSONAL_CAPTURE_COMPLETE')
        analysis=f.t+timedelta(seconds=1);pins={}
        with closing(sqlite3.connect(self.f.data/'current-product.sqlite')) as c:
            for period in ('D1','H4'):pins[period]=core.load_source(c,'G18',period,analysis_at=analysis)['frame_sha256']
        original=core._scan_jobs
        def inspect(jobs,workers):
            def check():
                for a,ps,t,bc in jobs:
                    self.assertEqual({p:v['frame_sha256'] for p,v in ps.items()},pins);self.assertEqual([len(v['frame']) for v in ps.values()],[250,250]);yield a,ps,t,bc
            return original(check(),workers)
        with patch.object(core,'_scan_jobs',inspect):r=core.run(self.f.data,('G18',),self.f.reports/'core-read',analysis_at=analysis,private_history_store=self.f.store)
        self.assertEqual(r['status'],'PRIVATE_PERSONAL_REPORT_WRITTEN');self.assertEqual(r['formal_net_RR'],'UNKNOWN');self.assertFalse(r['actual_latest_market_verified']);self.assertFalse(r['errors'])
        report=json.loads((self.f.reports/'core-read'/'paired-report.json').read_bytes());inv=report['private_history_inventory']['assets']['G18'];self.assertEqual(inv['D1']['prefix']['merged_rows'],251);self.assertEqual(inv['H4']['prefix']['merged_rows'],251);self.assertEqual(inv['MN']['available_rows'],1);self.assertFalse(inv['W1']['derived_formal_evidence_replaced']);self.assertTrue(all(x['detail']['formal_trade_eligible'] is None for x in report['pair_rows']))
    def test_daily_explicit_opt_in_passes_private_store_only_to_core(self):
        from tests import test_hybrid_personal_daily as fixtures
        from src.research_simplified import hybrid_personal_daily as daily
        import os
        f=fixtures.PersonalDaily();f.setUp();self.addCleanup(f.doCleanups);seen=[]
        def scanner(root,assets,output,**kw):seen.append(kw);return f.scan(root,assets,output)
        for flag,name in (('false','off'),('true','on')):
            # Separate local stores so each ordinary report path is first run.
            from src.research_simplified import hybrid_simple_backup as b
            store=b.LocalStore(f.root/('remote-'+name))
            with patch.dict(os.environ,{'GDT_ENABLE_HISTORY_V2':flag}),patch.object(daily.core,'run',scanner):
                r=daily.run(f.root/name,store,lambda:None,now=f.now,capture=f.capture,scan=scanner,archive_report=lambda o,r:list(o.iterdir()),allow_new=True,enable_registered_expansion=True)
            self.assertEqual(r['status'],'PRIVATE_DAILY_COMPLETE');self.assertEqual(seen[-1].get('private_history_store'),store if flag=='true' else None)
