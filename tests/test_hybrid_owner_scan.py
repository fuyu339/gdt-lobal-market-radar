import unittest,tempfile,sqlite3,json
from pathlib import Path
from datetime import datetime, timezone, timedelta
from math import sin,cos
from src.collectors import hybrid_twelve_owner as owner,hybrid_twelve_current as intake
from src.research_simplified import hybrid_coordination as coord, hybrid_owner_scan as scan

class TestOwnedScan(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name).resolve()
        self.dbroot=self.root/'db';self.coordroot=self.root/'coord'
        for d in (self.dbroot,self.coordroot):d.mkdir(mode=0o700)
        now=datetime(2026,12,26,10,tzinfo=timezone.utc);self.backend=coord.LocalCAS(self.coordroot)
        h='a'*64
        self.backend.compare_exchange(None,lambda _:coord.initialize(owner='mac',at=now.isoformat(),rolling_attempts=[],independently_verified_ledger_sha=h,public_head=None,independently_verified_public_head_sha=h))
        first=datetime(2025,11,1,tzinfo=timezone.utc)
        rows=[]
        for i in range(250):
            c=80+sin(i/7)*2+i*.012;o=c+cos(i/5)*.09
            rows.append(dict(datetime=(first+timedelta(days=i)).date().isoformat(),open=f'{o:.5f}',close=f'{c:.5f}',high=f'{max(c,o)+.2:.5f}',low=f'{min(c,o)-.2:.5f}'))
        self.p=intake.plan('G18','D1',rows[0]['datetime'],rows[-1]['datetime'],now=now)
        raw=json.dumps({'status':'ok','meta':{'symbol':'EUR/JPY','interval':'1day'},'values':rows}).encode()
        owner._run_capture(self.p,self.backend,'mac',self.dbroot,{'rights_receipt_sha256':h,'canonical_owner_receipt_sha256':h},
                           lambda *_:(raw,now),lambda:'synthetic-no-real-key',clock=lambda:now,synthetic=True)
    def tearDown(self):self.temp.cleanup()
    def test_owner_to_both_branches(self):
        r=scan.run_synthetic_owner(self.dbroot,'G18','D1')
        self.assertEqual(r['lane'],'SYNTHETIC_ONLY')
        self.assertEqual(r['current_source_rows'],250)
        self.assertFalse(r['actual_market'])
        self.assertEqual(r['branch_errors'],{})
        self.assertEqual(set(r['branches']),{'PA_G12','G3456'})
        self.assertEqual(r['branches']['G3456']['cache']['unique_prefixes'],31)
        self.assertEqual(r['publication'],'BLOCKED_PRIVATE_ONLY')
    def test_owner_private_detail_handoff(self):
        r=scan.run_synthetic_owner(self.dbroot,'G18','D1',return_private_details=True)
        d=r['candidate_details']
        self.assertEqual(d['schema'],'GDT_PRIVATE_CANDIDATE_HANDOFF_V1')
        self.assertEqual(d['lane'],'SYNTHETIC_ONLY')
        self.assertEqual(d['candidate_details_sha256'],owner._digest(d['candidates']))
        self.assertEqual(r['seven_obstacle_coverage']['status'],'CURRENT_CONDITIONAL_LOCAL_ONLY')
        self.assertTrue(all(c['seven_obstacle_diagnostic']['reference_RR'] is None for c in d['candidates']))
        self.assertEqual(r['branch_errors'],{})
        self.assertTrue(all(c['roster_asset_id']=='G18' and c['source']=='SYNTHETIC_FIXTURE' for c in d['candidates']))
    def test_tamper_rejected_before_compute(self):
        with sqlite3.connect(self.dbroot/'current-product.sqlite') as c:
            c.execute("UPDATE rows SET o='99.999' WHERE source_label=(SELECT min(source_label) FROM rows)")
        c.close()
        with self.assertRaisesRegex(ValueError,'ROW_PARITY'):
            scan.run_synthetic_owner(self.dbroot,'G18','D1')
    def test_actual_runtime_unregistered(self):
        with self.assertRaisesRegex(PermissionError,'NOT_REGISTERED'):
            scan.run_registered_current('mac','G18','D1')
if __name__=='__main__':unittest.main()
