"""Synthetic-only actual production dispatcher and daily integration. No live inputs."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from math import sin,cos
import json,unittest
from src.research_simplified import hybrid_personal_formal_v2 as formal,hybrid_personal_daily as daily,hybrid_simple_backup as backup
from src.production.integration import formal_v2_transport as transport
from tests.test_formal_v2_transport import pa_packet,g_packet,raw
from tests.test_formal_v2_production_entry import pa
from tests.test_hybrid_personal_batch import Fake

class ManyFX(Fake):
    def send(self,path,params,key):
        raw,t=super().send(path,params,key)
        if path=='/time_series':
            z=json.loads(raw);d=params['interval']=='1day';fmt='%Y-%m-%d' if d else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if d else timedelta(hours=4)
            hi=datetime.fromisoformat(params['end_date']);lo=hi-step*249
            assert lo>=datetime.fromisoformat(params['start_date'])
            values=[]
            for i in range(250):
                c=100+.003*i+4*sin(i/5.7)+cos(i/2.3);o=c+.35*sin(i/2.1)
                values.append({'datetime':(lo+step*i).strftime(fmt),'open':f'{o:.6f}','high':f'{max(o,c)+.3:.6f}','low':f'{min(o,c)-.3:.6f}','close':f'{c:.6f}'})
            z['values']=values;raw=json.dumps(z).encode()
        return raw,t

def staged_fixture(root,store):
    p=backup.private(root/'fixture-source')
    packet,_,_=pa_packet();packet=raw(packet)
    # This is NOT a real source DB or trust grant. The actual lane must
    # reject this synthetic packet even when its integrity pins match.
    backup.write(p/'source.sqlite',b'SYNTHETIC_NOT_SOURCE')
    backup.write(p/'registry.sqlite',b'SYNTHETIC_NOT_AUTHORITY')
    backup.write(p/'request.json',packet)
    backup.write(p/'calendar-fixture.json',b'SYNTHETIC_CALENDAR_NOT_AUTHORITY')
    m={'schema':formal.SCHEMA,'files':{n:backup.files_for(p/n,store) for n in formal.REQUIRED|{'request.json','calendar-fixture.json'}}}
    store.put(formal.MANIFEST_NAME,backup.canonical(m))
    trust={'schema':transport.TRUST_SCHEMA,'requests':{'request.json':{'packet_sha256':sha256(packet).hexdigest(),'reviews':{}}}}
    store.put(formal.TRUST_NAME,backup.canonical(trust))

class FormalV2Daily(unittest.TestCase):
    def test_complete_positive_and_negative_same_daily_dispatch_never_actual(self):
        for maker,wanted in ((pa_packet,'E1'),(g_packet,'G1')):
            packet,f,a=maker();prepared=transport.materialize_synthetic(raw(packet),f,a)
            decision=prepared.as_of if prepared.as_of is not None else prepared.request.cutoff
            result=formal.execute_materialized(prepared,assets=(a['instrument_id'],),analysis_at=formal._iso(decision),synthetic=True)
            match=next(x['evidence'] for x in result['formal_path_results'] if x['path_id']==wanted)
            self.assertEqual(result['status'],'FORMAL_V2_SYNTHETIC_REHEARSAL_ONLY')
            self.assertEqual(match['synthetic_classification'],'QUALIFIED');self.assertGreaterEqual(match['synthetic_net_RR'],1.5)
            self.assertIsNone(match['formal_net_RR']);self.assertFalse(result['source_authority_verified'])
            self.assertEqual(result['actual_verified_path_count'],0)
            full=next(x['original_decision'] for x in result['formal_path_results'] if x['path_id']==wanted)
            self.assertIsNone(full['formal_trade_eligible']);self.assertEqual(result['actual_fully_eligible_path_count'],0)
            # One synthetic PA case passes original decision arithmetic. G1's
            # verified RR alone is not enough for the separate full decision.
            if wanted=='E1':self.assertTrue(full['synthetic_strategy_eligible']);self.assertEqual(full['synthetic_strategy_score'],89.0)
            else:self.assertIsNone(full['synthetic_strategy_eligible'])
            print('ORIGINAL_FULL_DECISION_SYNTHETIC_ONLY',wanted,full['synthetic_strategy_eligible'],full['synthetic_strategy_score'],flush=True)
            with self.assertRaisesRegex(ValueError,'FORMAL_V2_PREPARED_LANE_MISMATCH'):
                formal.execute_materialized(prepared,assets=(a['instrument_id'],),analysis_at=formal._iso(decision),synthetic=False)
            print('ACTUAL_ENTRY_SYNTHETIC_ONLY',wanted,match['synthetic_net_RR'],flush=True)
        u,f,a,i,c,h,cut,arc,cost=pa(103.45)
        prepared=transport.PreparedRequest(u,f,a,'PA',i,'long',c,h,quote_archive=arc,timed_cost=cost,as_of=cut,synthetic=True)
        result=formal.execute_materialized(prepared,assets=(a['instrument_id'],),analysis_at=formal._iso(cut),synthetic=True)
        neg=next(x['evidence'] for x in result['formal_path_results'] if x['path_id']=='E1')
        self.assertEqual(neg['synthetic_classification'],'PROVED_NEGATIVE');self.assertLess(neg['synthetic_net_RR'],1.5)
        self.assertIsNone(neg['formal_net_RR']);self.assertEqual(result['actual_verified_path_count'],0)
        full=next(x['original_decision'] for x in result['formal_path_results'] if x['path_id']=='E1')
        self.assertIsNone(full['formal_trade_eligible']);self.assertIsNot(full['synthetic_strategy_eligible'],True)
        print('ACTUAL_ENTRY_SYNTHETIC_ONLY_NEGATIVE',neg['synthetic_net_RR'],flush=True)

    def test_missing_unpinned_and_synthetic_evidence_fail_closed(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=backup.LocalStore(root/'store');state=backup.private(root/'state')
            with formal.stage_store(state,store) as (status,folder):
                self.assertEqual(status,'FORMAL_V2_EVIDENCE_NOT_REGISTERED')
                self.assertIsNone(folder);self.assertEqual(formal.evaluate(folder,assets=('G18',),analysis_at=now)['formal_net_RR'],'UNKNOWN')
            staged_fixture(root,store)
            with formal.stage_store(state,store) as (status,folder):
                self.assertEqual(status,'FORMAL_V2_INPUT_MATERIALIZED_NOT_ADMITTED')
                self.assertEqual((folder/'calendar-fixture.json').read_bytes(),b'SYNTHETIC_CALENDAR_NOT_AUTHORITY')
                result=formal.evaluate(folder,assets=('G18',),analysis_at=now,input_status=status)
                self.assertEqual(result['status'],'FORMAL_V2_EVIDENCE_INCOMPLETE_UNKNOWN')
                self.assertEqual(result['formal_net_RR'],'UNKNOWN');self.assertFalse(result['actual_verified_path_count'])
                self.assertIn('FORMAL_REQUEST_LANE',result['request_reason_counts'])
            self.assertFalse(folder.exists())

    def test_actual_daily_candidate_and_private_archive_survive_formal_missing_evidence(self):
        # New integration path: one synthetic FX asset, actual core and private
        # report/segmented backup. Never an actual account request or new data.
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=backup.LocalStore(root/'store');staged_fixture(root,store)
            now=datetime.now(timezone.utc);fake=ManyFX();fake.t=now-timedelta(hours=3)
            def collect(p,**kw):
                return fake.run(p,assets=tuple(kw['assets']),lock_path=kw['lock_path'])
            outcome=daily.run(root/'daily',store,lambda:None,allow_new=True,now=now,assets=('G18',),capture=collect)
            self.assertEqual(outcome['status'],'PRIVATE_DAILY_COMPLETE',outcome)
            self.assertEqual(outcome['report']['formal_net_RR'],'UNKNOWN')
            self.assertGreater(outcome['report']['total_candidates'],0)
            self.assertEqual(len(fake.calls),3)
            rep=next((root/'daily'/'reports').glob('*/paired-report.json'));data=json.loads(rep.read_bytes())
            self.assertEqual(data['formal_v2_execution']['status'],'FORMAL_V2_EVIDENCE_INCOMPLETE_UNKNOWN')
            self.assertFalse(data['formal_v2_execution']['actual_verified_path_count'])
            self.assertEqual(data['formal_v2_execution']['formal_net_RR'],'UNKNOWN')
            self.assertFalse(data['formal_A_board']['formal_A_board_complete'])
            self.assertIsNone(data['formal_A_board']['pools']['global']['entries'])
            self.assertIsNone(data['formal_A_board']['pools']['etf']['displayed_assets'])
            self.assertEqual(data['safe_summary']['formal_A_board']['global']['status'],'NOT_RUN_EVIDENCE_INCOMPLETE')
            self.assertTrue(all(r['detail']['formal_trade_eligible'] is None for r in data['pair_rows']))
            html=rep.with_name('paired-report.zh.html').read_text()
            self.assertIn('正式V2路径实际计算与证据状态',html)
            self.assertIn('B基础候选排名',html)
            self.assertIsNotNone(backup.latest(store,daily.DATA))
            print('NEW_DAILY_FORMAL_UNKNOWN_WITH_B_CANDIDATES',outcome['report']['total_candidates'],flush=True)

    def test_standalone_actual_missing_is_private_unknown_not_a_grant(self):
        import io
        from contextlib import redirect_stdout
        with TemporaryDirectory() as tmp:
            root=Path(tmp);output=root/'result.json'
            log=io.StringIO()
            with redirect_stdout(log):rc=formal.main(['--evidence-dir',str(root/'missing'),'--asset','G18','--output',str(output)])
            self.assertEqual(rc,3)
            self.assertEqual(json.loads(output.read_bytes())['formal_net_RR'],'UNKNOWN')
            self.assertEqual(output.stat().st_mode&0o777,0o600)
            self.assertEqual(set(json.loads(log.getvalue())),{'status','M5','publication'})
            original=output.read_bytes()
            with redirect_stdout(io.StringIO()):self.assertEqual(formal.main(['--evidence-dir',str(root/'missing'),'--asset','G18','--output',str(output)]),3)
            self.assertEqual(original,output.read_bytes())
