"""Offline clock integration fixtures; never market/quote authority."""
import json
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from src.production.integration.formal_decision_clock import resolve,CURRENT,HISTORY,BLOCKED
from src.research_simplified import hybrid_personal_core as core,hybrid_personal_formal_v2 as formal,hybrid_personal_formal_a_board as board
from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as backup
from test_formal_current_freshness import fixture
from test_hybrid_personal_formal_v2_daily import ManyFX

def write_review(root,decision,iid='G18',wrong_hash=False):
    x,_=fixture()
    x.update(instrument_id=iid,analysis_at=decision.isoformat(),reviewed_at=decision.isoformat(),market_as_of=(decision-timedelta(minutes=1)).isoformat())
    raw=json.dumps(x).encode();name=f'freshness-{iid}.json'
    (root/name).write_bytes(raw);(root/name).chmod(0o600)
    return {'file':name,'sha256':'0'*64 if wrong_hash else sha256(raw).hexdigest()}

def register(root,rows):
    f=root/'current-inventory-trust.json'
    f.write_text(json.dumps({'schema':'GDT_PRIVATE_CURRENT_INVENTORY_TRUST_V1','assets':rows}))
    f.chmod(0o600)

class FormalClockEntry(TestCase):
    def test_all_formal_lanes_share_exact_fixed_current_cutoff(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);register(root,{'G18':write_review(root,now)})
            self.assertEqual(resolve(root,assets=('G18',),analysis_at=now).mode,CURRENT)
            with patch.object(formal,'evaluate',return_value=formal._unknown('FIXTURE')) as paths,patch.object(board,'production_current',return_value=board._unknown('FIXTURE')) as a,patch('src.production.integration.current_attention_producer.produce_private_current_attention',return_value={'coverage':'UNKNOWN'}) as att,patch('src.production.integration.current_source_report_freshness.verify_registered_current_source_coverage',return_value={'actual_latest_market_verified':False}) as source:
                p,b,t,f,c,h=core._formal_at_decision(root,('G18',),now,state_db='fixture')
            self.assertEqual(c['formal_decision_at_utc'],now.isoformat())
            self.assertEqual(c['independent_review_at_utc'],now.isoformat())
            self.assertIsNone(h)
            self.assertFalse(b.serialized()['formal_A_board_complete'])
            for called in (paths,a,att,source):
                self.assertEqual(called.call_args.kwargs['analysis_at'],now)
            self.assertEqual(a.call_args.kwargs['state_db'],'fixture')

    def test_historical_routing_preserves_reference_never_current(self):
        now=datetime.now(timezone.utc);cut=now-timedelta(hours=2)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);register(root,{'G18':write_review(root,cut)})
            result=formal._unknown('FIXTURE')
            result['formal_path_results']=[{'instrument_id':'G18','timeframe':'D1','path_id':'G1','decision_at':cut.isoformat(),'evidence':{'formal_net_RR':2.0,'classification':'QUALIFIED'},'original_decision':{'formal_trade_eligible':True}}]
            with patch.object(formal,'evaluate',return_value=result) as paths,patch.object(board,'production_current') as a,patch('src.production.integration.current_attention_producer.produce_private_current_attention') as att,patch('src.production.integration.current_source_report_freshness.verify_registered_current_source_coverage',return_value={'per_asset':[{'instrument_id':'G18','source_authority_verified':True}],'actual_latest_market_verified':True}) as source:
                p,b,t,f,c,h=core._formal_at_decision(root,('G18',),now,state_db='fixture')
            self.assertEqual(c['mode'],HISTORY);self.assertEqual(c['formal_decision_at_utc'],cut.isoformat())
            a.assert_not_called();att.assert_not_called()
            self.assertEqual(paths.call_args.kwargs['analysis_at'],cut)
            self.assertEqual(source.call_args.kwargs['analysis_at'],cut)
            self.assertFalse(f['actual_latest_market_verified']);self.assertFalse(b.serialized()['formal_A_board_complete'])
            self.assertEqual(p['formal_net_RR'],'UNKNOWN')
            self.assertEqual(h['status'],HISTORY);self.assertFalse(h['current_checkpoint_written']);self.assertIsNone(h['historical_path_results'][0]['formal_trade_eligible'])
            self.assertEqual(h['historical_path_results'][0]['historical_net_RR'],2.0)

    def test_future_mixed_and_tamper_reject_all_formal_current_calls(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            for rows in ({'G18':write_review(root,now+timedelta(minutes=1))}, {'G18':write_review(root,now,wrong_hash=True)}, {'G18':write_review(root,now),'G19':write_review(root,now-timedelta(minutes=1),'G19')}):
                register(root,rows)
                self.assertEqual(resolve(root,assets=tuple(rows),analysis_at=now).mode,BLOCKED)
                with patch.object(core,'_optional_formal_lanes') as a:
                    p,b,t,f,c,h=core._formal_at_decision(root,tuple(rows),now,state_db='fixture')
                a.assert_not_called();self.assertFalse(f['actual_latest_market_verified']);self.assertFalse(b.serialized()['formal_A_board_complete']);self.assertIsNone(h)

    def test_historical_missing_actual_proof_through_full_daily_stays_unknown(self):
        now=datetime.now(timezone.utc);cut=now-timedelta(hours=1)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store=backup.LocalStore(root/'store');p=backup.private(root/'fixture')
            pin=write_review(p,cut);register(p,{'G18':pin})
            backup.write(p/'source.sqlite',b'SYNTHETIC_NOT_SOURCE')
            files={'source.sqlite','freshness-G18.json'}
            store.put(formal.MANIFEST_NAME,backup.canonical({'schema':formal.SCHEMA,'files':{n:backup.files_for(p/n,store) for n in files}}))
            store.put(formal.CURRENT_TRUST_NAME,(p/'current-inventory-trust.json').read_bytes())
            fake=ManyFX();fake.t=now-timedelta(hours=3)
            def capture(d,**kw):return fake.run(d,assets=tuple(kw['assets']),lock_path=kw['lock_path'])
            outcome=daily.run(root/'daily',store,lambda:None,allow_new=True,now=now,assets=('G18',),capture=capture)
            self.assertEqual(outcome['status'],'PRIVATE_DAILY_COMPLETE',outcome)
            self.assertEqual(outcome['report']['formal_net_RR'],'UNKNOWN');self.assertGreater(outcome['report']['total_candidates'],0)
            rep=next((root/'daily'/'reports').glob('*/paired-report.json'));data=json.loads(rep.read_bytes())
            self.assertEqual(data['formal_decision_clock']['mode'],HISTORY)
            self.assertEqual(data['formal_as_of_reference']['source_verified_asset_count'],0)
            self.assertFalse(data['formal_A_board']['formal_A_board_complete'])
            self.assertFalse(data['formal_source_current_freshness']['actual_latest_market_verified'])
            self.assertIn(HISTORY,rep.with_name('paired-report.zh.html').read_text())
            self.assertIsNotNone(backup.latest(store,daily.DATA))
            print('FORMAL_HISTORICAL_CLOCK_B_CANDIDATES',outcome['report']['total_candidates'],flush=True)
