import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime,timezone
from hashlib import sha256
from src.research_simplified import hybrid_private_report as r

A={'instrument_id':'SYNTHETIC_A','symbol':'DEMO-A','pool':'global','name':'合成甲'}
B={'instrument_id':'SYNTHETIC_B','symbol':'DEMO-B','pool':'global','name':'合成乙'}
E={'instrument_id':'SYNTHETIC_E','symbol':'DEMO-E','pool':'etf','name':'合成基金'}
NOW=datetime(2026,12,26,12,tzinfo=timezone.utc)

def candidate(cid,method,score,high=None,direction='long',blocked=()):
    return {'candidate_id':cid,'strategy':method,'score_lower':score,'score_upper':score if high is None else high,
            'direction':direction,'blocked_reasons':list(blocked),'phase':'SYNTHETIC_GEOMETRY','position_type':'horizontal'}

def scope(asset,cs,period='D1'):
    st=dict.fromkeys(r.METHODS,'NOT_RUN')
    for c in cs:st[c['strategy']]='COMPUTED'
    return {**asset,'period':period,'lane':r.SYNTH,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
            'source':'SYNTHETIC_FIXTURE','actual_capture_at':None,'last_market_label':'2026-12-25','strategy_status':st,'candidates':cs}

class TestReport(unittest.TestCase):
    def test_private_thresholds_dedup_conflict_and_partial(self):
        rows=[scope(A,[candidate('a','G5',60),candidate('b','PA',69,95,'short'),candidate('c','G3',72)]),
              scope(B,[candidate('d','G1',69,99),candidate('e','G4',90,98,blocked=('SYNTHETIC_BLOCK',))]),
              scope(E,[candidate('f','G6',59,100),candidate('g','G2',70)])]
        d=r.build(rows,synthetic=True,fixture_roster=[A,B,E],now=NOW)
        self.assertEqual([v['candidate_id'] for v in d['boards']['global']],['c'])
        self.assertTrue(d['boards']['global'][0]['direction_conflict'])
        self.assertEqual(d['boards']['global'][0]['other_observations'][1]['candidate_id'],'a')
        self.assertTrue(d['boards']['global'][0]['other_observations'][1]['eligible'])
        self.assertEqual([v['candidate_id'] for v in d['boards']['etf']],['g'])
        self.assertEqual(d['pool_status']['global']['coverage'],'PARTIAL')
        self.assertEqual(d['candidate_count'],7)
        html=r.render(d).decode()
        self.assertIn('UNKNOWN（未证）',html)
        self.assertIn('<th>关键位置周期</th>',html)
        self.assertIn('<th>参考RR</th>',html)
        self.assertIn('<td>CONFLICT</td>',html)
    def test_nonhorizontal_scope_disclosure_without_candidate(self):
        one=scope(A,[],period='H4')
        one['method_scope']='H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA';one['strategy_status']['PA']='COMPUTED'
        d=r.build([one],synthetic=True,fixture_roster=[A,E],now=NOW)
        self.assertEqual(d['method_scope'],'H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA')
        self.assertEqual(d['candidate_count'],0)
        self.assertIn('H4_HORIZONTAL_AND_CONDITIONAL_NONH_PA',r.render(d).decode())
        self.assertIn('非完整七类位置验收',r.render(d).decode())
    def test_not_run_is_not_empty_complete_and_rejects_synthetic_actual(self):
        d=r.build([scope(A,[])],synthetic=True,fixture_roster=[A,E],now=NOW)
        self.assertEqual(d['pool_status']['etf']['coverage'],'NOT_RUN')
        self.assertIn('不代表市场没有机会',r.render(d).decode())
        with self.assertRaises(ValueError):r._scope_from_owner({'schema':'GDT_HYBRID_OWNER_CURRENT_SCAN_V1','lane':'SYNTHETIC_ONLY'})
        with self.assertRaises(ValueError):r.build([scope(A,[candidate('a','G6',65),candidate('a','G4',70)])],synthetic=True,fixture_roster=[A],now=NOW)
    def test_exclusive_private_write_and_receipt_and_block_actual_cli(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve();out=root/'demo'
            receipt=r.write_synthetic([scope(A,[candidate('a','G5',60)])],[A,E],out)
            self.assertEqual(receipt['status'],'COMPLETE_PRIVATE_REPORT_WRITE')
            self.assertEqual(out.stat().st_mode&0o777,0o700)
            for k,v in receipt['file_sha256'].items():
                self.assertEqual((out/k).stat().st_mode&0o777,0o600)
                self.assertEqual(sha256((out/k).read_bytes()).hexdigest(),v)
            with self.assertRaises(ValueError):r.write_synthetic([], [A,E],out)
            command=[sys.executable,'-B','-m','src.research_simplified.hybrid_run','current','--runtime','mac','--asset','G18','--period','D1','--output',str(root/'real')]
            p=subprocess.run(command,capture_output=True,text=True,check=False)
            self.assertEqual(p.returncode,3);self.assertFalse((root/'real').exists())
            self.assertEqual(json.loads(p.stdout)['requests'],0)
