"""New changed-path test: unchanged fixed mock owner capture → detail → report."""
from hashlib import sha256
import json
import unittest
from src.research_simplified import hybrid_owner_scan as scan, hybrid_private_report as report
from tests import test_hybrid_owner_scan as fixture

class OwnerReportIntegration(unittest.TestCase):
    def test_fixed_mock_capture_scan_private_report(self):
        # Reuse existing fixed 250-bar owner fixture exactly, no new positive tuning.
        f=fixture.TestOwnedScan('test_owner_to_both_branches')
        f.setUp();self.addCleanup(f.tearDown)
        result=scan.run_synthetic_owner(f.dbroot,'G18','D1',return_private_details=True)
        self.assertEqual(result['lane'],'SYNTHETIC_ONLY')
        self.assertFalse(result['actual_market']);self.assertEqual(result['branch_errors'],{})
        scope=report._scope_from_owner(result,synthetic=True)
        self.assertTrue(scope['instrument_id'].startswith('SYNTHETIC_'))
        self.assertEqual(scope['strategy_status']['G1'],'COMPUTED')
        self.assertEqual(scope['strategy_status']['G5'],'COMPUTED')
        self.assertEqual(len(scope['candidates']),len(result['candidate_details']['candidates']))
        self.assertIsNone(scope['actual_capture_at'])
        # A second unrun synthetic pool membership may not be characterized as no signals.
        roster=[{k:scope[k] for k in ('instrument_id','symbol','name','pool')},
                {'instrument_id':'SYNTHETIC_UNRUN_ETF','symbol':'SYNTHETIC_UNRUN_ETF','name':'未运行模拟ETF','pool':'etf'}]
        d=report.build([scope],synthetic=True,fixture_roster=roster)
        self.assertEqual(d['candidate_count'],len(scope['candidates']))
        self.assertEqual(d['pool_status']['global']['coverage'],'PARTIAL')
        self.assertEqual(d['pool_status']['etf']['coverage'],'NOT_RUN')
        # Direct evidence scores unchanged, lower bound only used for threshold.
        actual={x['candidate_id']:x for x in result['candidate_details']['candidates']}
        for c in d['boards']['global']:
            self.assertEqual(c['score_lower'],actual[c['candidate_id']]['score_lower'])
            self.assertEqual(c['score_upper'],actual[c['candidate_id']]['score_upper'])
            self.assertGreaterEqual(c['score_lower'],c['threshold'])
        self.assertEqual(len(d['boards']['global']),len({x['instrument_id'] for x in d['boards']['global']}))
        out=f.root/'report';receipt=report.write(d,out)
        self.assertEqual(receipt['lane'],'SYNTHETIC_ONLY')
        self.assertEqual(receipt['publication'],'BLOCKED_PRIVATE_ONLY')
        for name,digest in receipt['file_sha256'].items():
            self.assertEqual(sha256((out/name).read_bytes()).hexdigest(),digest)
        self.assertEqual(json.loads((out/'report.json').read_text()),d)
        self.assertIn('合成工程演示', (out/'report.zh.html').read_text())
        self.assertIn('不代表市场没有机会',(out/'report.zh.html').read_text())
        print(json.dumps({'fixture_rows':result['current_source_rows'],'strategies':scope['strategy_status'],
                          'candidate_count':len(actual),'scores':[x['score_lower'] for x in actual.values()],
                          'qualified_assets':len(d['boards']['global']),'ETF':d['pool_status']['etf']['coverage'],
                          'capture_clock':scope['actual_capture_at'],'scope':'SYNTHETIC_ONLY','real_price_reads':0,'API_calls':0}))
