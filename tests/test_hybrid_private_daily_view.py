"""Synthetic local compact private text and immutable backup readback only."""
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch
import os,sqlite3
from src.research_simplified import hybrid_private_daily_view as v,hybrid_simple_backup as b
from src.research_simplified.hybrid_math import digest

class PrivateDailyView(TestCase):
    now=datetime(2026,12,30,22,tzinfo=timezone.utc);day='2026-12-31'
    def fixture(self):
        plan={'schema':'GDT_PRIVATE_CONDITIONAL_PLAN_V1','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
             'candidate_id':'selected','snapshot_id':'snap','actual_order':False,'actual_entry':None,'actual_stop':None,
             'score_authority':False,'formal_trade_eligible':None}
        plan['plan_sha256']=digest(plan)
        seven={'schema':'GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1','candidate_id':'selected','snapshot_id':'snap',
             'plan_sha256':plan['plan_sha256'],'score_authority':False,'global_first_obstacle':None,
             'paths':[{'path':'conditional1','status':'CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED','reference_entry':100,
                       'reference_stop':97,'known_subset_buffered_target':106,'gross_scenario_RR':2}]}
        seven['reference_sha256']=digest(seven)
        row={'asset':'SYNTHETIC_A','symbol':'TEST','candidate_id':'selected','strategy':'G1','direction':'long',
             'score_lower':75,'direction_conflict':False}
        return {'lane':'SYNTHETIC_ONLY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
                'formal_A_board':{'pools':{'global':{'status':'NOT_RUN_EVIDENCE_INCOMPLETE','entries':None},'etf':{'status':'NOT_RUN_EVIDENCE_INCOMPLETE'}}},
                'formal_source_current_freshness':{'status':'FORMAL_SOURCE_CURRENT_UNVERIFIED','requested_asset_count':1,'verified_latest_asset_count':0},
                'safe_summary':{'total_candidate_count':2},'boards':{'new':{'global':[row],'etf':[]}},
                'pool_coverage':{'global':{'ranking_status':'COMPUTED','coverage':'PARTIAL'},'etf':{'ranking_status':'NOT_RUN','coverage':'UNKNOWN'}},
                'independent_attention':{'coverage':'UNKNOWN','verified_asset_count':0,'global_attention':[],'etf_attention':[]},
                'pair_rows':[{'asset':'SYNTHETIC_A','candidate_id':'selected','period':'D1','phase':'EARLY',
                  'new':{'score_lower':75,'display_eligible':True},'detail':{'candidate_id':'selected','snapshot_id':'snap',
                    'conditional_plan':plan,'known_seven_path_reference':seven}},
                    {'asset':'SYNTHETIC_B','candidate_id':'NOT_SELECTED','new':{'score_lower':99,'display_eligible':True},'detail':{'private_name':'NEVER_PRINT'}}]}
    def test_synthetic_view_only_existing_rank_and_readable_private_backup(self):
        with TemporaryDirectory() as td:
            root=Path(td);state=b.private(root/'state');data=b.private(state/'data');reports=b.private(state/'reports')
            db=data/'fixture.sqlite';os.close(os.open(db,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600))
            with closing(sqlite3.connect(db)) as c:c.execute('CREATE TABLE t(x)');c.commit()
            view=v.write_view(self.fixture(),reports/(self.day+'-synthetic-run'),analysis_at=self.now,
                         report_receipt_sha256='1'*64,synthetic=True)
            p=reports/view['file'];text=p.read_text()
            self.assertIn('GDT合成测试日报',text);self.assertIn('A榜保持UNKNOWN',text)
            self.assertIn('B榜 TOP10',text);self.assertIn('参考毛RR 2',text);self.assertIn('正式净RR UNKNOWN',text)
            self.assertNotIn('NEVER_PRINT',text);self.assertIn('ETF',text)
            store=b.LocalStore(root/'remote')
            b.publish(state,store,db.name,[p])
            _,manifest=b.latest(store,db.name)
            result=v.publish_committed_view(store,manifest,self.day,local_file=p,synthetic=True)
            self.assertEqual(result['status'],'SYNTHETIC_DAILY_VIEW_ONLY')
            self.assertEqual(store.get(result['name']),p.read_bytes())
            self.assertTrue(result['name'].startswith(b.PREFIX+'fixture-daily-view-'))
            self.assertEqual(v.publish_committed_view(store,manifest,self.day,synthetic=True),result)
            with self.assertRaisesRegex(ValueError,'ACTUAL_OR_DAY_MISMATCH'):
                v.publish_committed_view(store,manifest,self.day)
            with self.assertRaises(ValueError):v.publish_committed_view(store,manifest,'2026-12-30',synthetic=True)
            self.assertEqual(store.names(b.PREFIX+'daily-view-'),[])
    def test_selected_candidate_missing_or_tamper_rejected_and_unsafe_lane(self):
        d=self.fixture();d['pair_rows'].pop(0)
        with self.assertRaisesRegex(ValueError,'SELECTION_MISMATCH'):v.render(d,analysis_at=self.now,report_receipt_sha256='1'*64,synthetic=True)
        with self.assertRaises(ValueError):v.render(self.fixture(),analysis_at=self.now,report_receipt_sha256='1'*64)
    def test_drive_text_mime_scoped_no_network(self):
        d=b.DriveStore.__new__(b.DriveStore);d.folder_id='fixture-folder';raw='测试'.encode()
        name=b.PREFIX+'daily-view-2026-12-31.zh.txt'
        with patch.object(d,'_list',side_effect=[[],[{'mimeType':'text/plain'}]]),patch.object(d,'_request',return_value=b'{}')as req,patch.object(d,'get',return_value=raw):
            d.put_text(name,raw)
            self.assertEqual(req.call_count,1)
            self.assertIn(b'"mimeType":"text/plain"',req.call_args.args[2])
            self.assertIn(b'Content-Type: text/plain',req.call_args.args[2])
            self.assertIn(raw,req.call_args.args[2])
            with self.assertRaises(ValueError):d.put_text('wrong.txt',raw)
    def test_daily_same_day_retry_only_committed_compact_view_no_rescan(self):
        from src.research_simplified import hybrid_personal_daily as daily
        class FixtureStore(b.LocalStore):
            fail=True
            def put_text(self,name,raw):
                if self.fail:
                    self.fail=False
                    raise OSError('synthetic direct text write interruption')
                return super().put_text(name,raw)
        with TemporaryDirectory() as td:
            root=Path(td);store=FixtureStore(root/'fixture-store');calls={'capture':0,'scan':0}
            def capture(data,**kwargs):
                calls['capture']+=1
                for name in (daily.DATA,daily.EXTRA[0]):
                    p=data/name
                    if not p.exists():os.close(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
                    with closing(sqlite3.connect(p)) as c:c.execute('CREATE TABLE IF NOT EXISTS fixture (x INTEGER)');c.commit()
                return {'status':'SYNTHETIC_ONLY','actual_requests':0,'confirmed_http_200':0,'db_integrity':'ok'}
            def scan(data,assets,out):
                calls['scan']+=1
                out.mkdir(mode=0o700);b.write(out/'fixture.json',b'{}')
                # Local fake publication marker exercises ordinary production
                # order/idempotence only. Explicitly no actual market/rank data.
                raw=(v.PRIVATE_MARK+' '+self.day+'\n合成LocalStore测试，非实际行情\n').encode()
                p=out.with_name(out.name+v.SUFFIX);b.write(p,raw)
                return {'status':'PRIVATE_PERSONAL_REPORT_WRITTEN','daily_view':{'status':'PRIVATE_VIEW_PREPARED','file':p.name,'sha256':b.sha(raw),'bytes':len(raw)}}
            kw=dict(now=self.now,capture=capture,scan=scan,archive_report=lambda o,r:list(o.iterdir()))
            first=daily.run(root/'initial',store,lambda:None,allow_new=True,**kw)
            self.assertEqual(first['status'],'PRIVATE_DAILY_COMPLETE')
            self.assertEqual(first['daily_view']['status'],'PRIVATE_DAILY_VIEW_UNAVAILABLE_BACKUP_PRESERVED')
            self.assertEqual(store.names(b.PREFIX+'daily-view-'),[])
            _,manifest=b.latest(store,daily.DATA)
            self.assertEqual(sum(k.endswith(v.SUFFIX) for k in manifest['files']),1)
            second=daily.run(root/'restored',store,lambda:None,**kw)
            self.assertEqual(second['status'],'ALREADY_COMPLETE_CLOUD_BACKUP')
            self.assertEqual(second['daily_view']['status'],'PRIVATE_DAILY_VIEW_READY')
            self.assertEqual(calls,{'capture':1,'scan':1})
            self.assertIn('合成LocalStore测试',store.get(second['daily_view']['name']).decode())
