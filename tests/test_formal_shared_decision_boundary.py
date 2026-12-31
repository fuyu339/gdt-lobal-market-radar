"""Synthetic full daily/production integration exercises the real clock entry.

The fake source lacks market authority; current routing is not proof of A.
"""
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from unittest import TestCase
from unittest.mock import patch
from src.production.integration.formal_decision_clock import CURRENT,HISTORY
from src.research_simplified import hybrid_personal_core as core,hybrid_personal_formal_v2 as formal,hybrid_personal_formal_a_board as board
from src.research_simplified import hybrid_personal_daily as daily,hybrid_simple_backup as backup
from src.production.integration import current_source_report_freshness as freshness,current_attention_producer as att
from test_formal_decision_clock_entry import write_review,register,ManyFX

class SharedDecisionBoundary(TestCase):
    def _fixture(self,root,now,review_at):
        store=backup.LocalStore(root/'store');p=backup.private(root/'fixture')
        pin=write_review(p,review_at);register(p,{'G18':pin})
        backup.write(p/'source.sqlite',b'SYNTHETIC_NOT_SOURCE')
        store.put(formal.MANIFEST_NAME,backup.canonical({'schema':formal.SCHEMA,'files':{n:backup.files_for(p/n,store) for n in ('source.sqlite','freshness-G18.json')}}))
        store.put(formal.CURRENT_TRUST_NAME,(p/'current-inventory-trust.json').read_bytes())
        fake=ManyFX();fake.t=now-timedelta(hours=3)
        def capture(d,**kw):return fake.run(d,assets=tuple(kw['assets']),lock_path=kw['lock_path'])
        return store,capture

    def _run(self,root,store,capture,now,b_clock):
        def scan(d,assets,out,**kw):return core.run(d,assets,out,analysis_at=b_clock,**kw)
        outcome=daily.run(root/'daily',store,lambda:None,allow_new=True,now=now,
                          assets=('G18',),capture=capture,scan=scan)
        self.assertEqual(outcome['status'],'PRIVATE_DAILY_COMPLETE',outcome)
        self.assertEqual(outcome['report']['formal_net_RR'],'UNKNOWN')
        self.assertGreater(outcome['report']['total_candidates'],0)
        self.assertIsNotNone(backup.latest(store,daily.DATA))
        rep=next((root/'daily'/'reports').glob('*/paired-report.json'))
        report=json.loads(rep.read_bytes())
        self.assertFalse(report['formal_A_board']['formal_A_board_complete'])
        self.assertFalse(report['formal_source_current_freshness']['actual_latest_market_verified'])
        self.assertEqual(report['formal_decision_clock']['B_analysis_at_utc'],b_clock.isoformat())
        return report,outcome

    def test_older_review_equal_to_B_clock_cannot_mint_current(self):
        now=datetime.now(timezone.utc);old=now-timedelta(hours=1)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store,capture=self._fixture(root,now,old)
            with patch.object(board,'production_current',wraps=board.production_current) as a,patch.object(att,'produce_private_current_attention',wraps=att.produce_private_current_attention) as attention:
                report,outcome=self._run(root,store,capture,now,old)
            clock=report['formal_decision_clock']
            self.assertEqual(clock['mode'],HISTORY)
            self.assertEqual(clock['formal_decision_at_utc'],old.isoformat())
            self.assertGreater(datetime.fromisoformat(clock['current_decision_boundary_at_utc']),old)
            self.assertFalse(report['formal_as_of_reference']['current_checkpoint_written'])
            a.assert_not_called();attention.assert_not_called()
            print('STALE_B_EQUAL_REVIEW_HISTORICAL_B_COUNT',outcome['report']['total_candidates'],flush=True)

    def test_exact_current_review_uses_frozen_boundary_not_B_cutoff(self):
        fixed=datetime.now(timezone.utc);old=fixed-timedelta(hours=1)
        class FixedDatetime(datetime):
            @classmethod
            def now(cls,tz=None):
                return fixed if tz is not None else fixed.replace(tzinfo=None)
        with TemporaryDirectory() as tmp:
            root=Path(tmp);store,capture=self._fixture(root,fixed,fixed)
            # Control the entry boundary only; all formal evaluators below
            # execute unchanged and still reject the synthetic source.
            with patch.object(core,'datetime',FixedDatetime),patch.object(formal,'evaluate',wraps=formal.evaluate) as p,patch.object(board,'production_current',wraps=board.production_current) as a,patch.object(att,'produce_private_current_attention',wraps=att.produce_private_current_attention) as attention,patch.object(freshness,'verify_registered_current_source_coverage',wraps=freshness.verify_registered_current_source_coverage) as source:
                report,outcome=self._run(root,store,capture,fixed,old)
            clock=report['formal_decision_clock']
            self.assertEqual(clock['mode'],CURRENT)
            self.assertEqual(clock['formal_decision_at_utc'],fixed.isoformat())
            self.assertEqual(clock['current_decision_boundary_at_utc'],fixed.isoformat())
            self.assertNotIn('formal_as_of_reference',report)
            for called in (p,a,attention,source):
                called.assert_called_once()
                self.assertEqual(called.call_args.kwargs['analysis_at'],fixed)
            print('EXACT_CURRENT_BOUNDARY_ROUTING_NO_AUTHORITY_B_COUNT',outcome['report']['total_candidates'],flush=True)
