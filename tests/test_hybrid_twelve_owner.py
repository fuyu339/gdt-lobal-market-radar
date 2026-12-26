from datetime import datetime,timezone,timedelta
from pathlib import Path
import json
import tempfile
import sqlite3
import unittest
from unittest import mock
from src.collectors import hybrid_twelve_owner as owner
from src.collectors import hybrid_twelve_current as intake
from src.research_simplified import hybrid_coordination as coord

NOW=datetime(2026,12,26,12,tzinfo=timezone.utc)
KEY='synthetic-not-a-real-token'
HASH='a'*64
PROOFS={'rights_receipt_sha256':HASH,'canonical_owner_receipt_sha256':HASH}

class HybridTwelveOwner(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name).resolve()
        self.coordroot=self.root/'coord';self.dbroot=self.root/'db'
        for p in (self.coordroot,self.dbroot):p.mkdir(mode=0o700)
        self.backend=coord.LocalCAS(self.coordroot)
        self.backend.compare_exchange(None,lambda _:coord.initialize(owner='mac',at=NOW.isoformat(),rolling_attempts=[],independently_verified_ledger_sha=HASH,public_head=None,independently_verified_public_head_sha=HASH))
        self.p=intake.plan('G18','D1','2026-12-24','2026-12-25',now=NOW)
        self.raw=json.dumps({'status':'ok','meta':{'symbol':'EUR/JPY','interval':'1day'},'values':[
            {'datetime':'2026-12-24','open':'2.000','high':'3','low':'1','close':'2.1'},
            {'datetime':'2026-12-25','open':'4','high':'3','low':'1','close':'2'}]}).encode()
    def tearDown(self):self.t.cleanup()
    def run_mock(self,transport,credential=lambda:KEY):
        return owner._run_capture(self.p,self.backend,'mac',self.dbroot,PROOFS,transport,credential,clock=lambda:NOW,synthetic=True)
    def test_atomic_custody_and_canonical_reservation_before_transport(self):
        def transport(p,key):
            state,_=self.backend.read()
            self.assertEqual(len(state['attempts']),1);self.assertEqual(state['active']['owner'],'mac')
            self.assertEqual(key,KEY);return self.raw,NOW
        receipt=self.run_mock(transport)
        self.assertEqual(receipt['lane'],'SYNTHETIC_ONLY')
        self.assertFalse(receipt['actual_network_verified']);self.assertFalse(receipt['source_owner_registered'])
        self.assertIsNone(receipt['rights_receipt_sha256']);self.assertEqual(receipt['valid_rows'],1)
        path=self.dbroot/'current-product.sqlite';self.assertEqual(path.stat().st_mode & 0o777,0o600)
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute('SELECT source_label,o FROM rows').fetchall(),[('2026-12-24','2.000')])
            self.assertEqual(db.execute('SELECT source_label FROM invalid_labels').fetchall(),[('2026-12-25',)])
            self.assertEqual(db.execute('SELECT original_response FROM captures').fetchone()[0],self.raw)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
        db.close()
        self.assertNotIn(KEY.encode(),path.read_bytes())
        self.assertIsNone(self.backend.read()[0]['active'])
        with self.assertRaisesRegex(ValueError,'ALREADY_ATTEMPTED'):self.run_mock(transport)
        self.assertEqual(len(self.backend.read()[0]['attempts']),1)
    def test_capture_original_reservation_11s_bound(self):
        for age,within in ((11,True),(11.000001,False)):
            with self.subTest(age=age),tempfile.TemporaryDirectory()as d:
                root=Path(d).resolve();ledger=root/'coord';dbroot=root/'db'
                for p in (ledger,dbroot):p.mkdir(mode=0o700)
                backend=coord.LocalCAS(ledger)
                backend.compare_exchange(None,lambda _:coord.initialize(owner='mac',at=NOW.isoformat(),rolling_attempts=[],independently_verified_ledger_sha=HASH,public_head=None,independently_verified_public_head_sha=HASH))
                now=[NOW]
                def credential():
                    now[0]+=timedelta(seconds=age);return KEY
                transport=mock.Mock(return_value=(self.raw,NOW+timedelta(seconds=age)))
                args=(self.p,backend,'mac',dbroot,PROOFS,transport,credential)
                if within:
                    receipt=owner._run_capture(*args,clock=lambda:now[0],synthetic=True)
                    self.assertEqual(receipt['lane'],'SYNTHETIC_ONLY');transport.assert_called_once()
                else:
                    with self.assertRaisesRegex(ValueError,'OWNER_CAPTURE_RESERVATION_STALE'):
                        owner._run_capture(*args,clock=lambda:now[0],synthetic=True)
                    transport.assert_not_called()
                state,_=backend.read();self.assertIsNone(state['active']);self.assertEqual(len(state['attempts']),1)
    def test_failed_transport_consumes_reservation_no_price_write(self):
        def transport(*_): raise ValueError('TEST_NETWORK')
        with self.assertRaisesRegex(ValueError,'TEST_NETWORK'):self.run_mock(transport)
        with sqlite3.connect(self.dbroot/'current-product.sqlite') as db:
            self.assertEqual(db.execute('SELECT status FROM attempts').fetchone(),('FAILED_RESERVED',))
            self.assertEqual(db.execute('SELECT count(*) FROM captures').fetchone(),(0,))
        db.close()
        self.assertEqual(len(self.backend.read()[0]['attempts']),1)
        self.assertIsNone(self.backend.read()[0]['active'])
    def test_budget_gate_precedes_credential_and_transport(self):
        for transition in (lambda s:coord.begin(s,actor='mac',run_id='budget-fixture',at=NOW.isoformat()),
                           lambda s:coord.reserve(s,actor='mac',run_id='budget-fixture',credits=7,at=NOW.isoformat()),
                           lambda s:coord.finish(s,actor='mac',run_id='budget-fixture',at=NOW.isoformat())):
            _,sha=self.backend.read()
            self.backend.compare_exchange(sha,transition)
        cred=mock.Mock();transport=mock.Mock()
        with self.assertRaisesRegex(ValueError,'BUDGET'):self.run_mock(transport,cred)
        cred.assert_not_called();transport.assert_not_called()
    def test_unregistered_runtime_never_calls_real_transport(self):
        with mock.patch.object(owner,'_https_transport') as t,mock.patch.object(intake,'_keychain_secret') as key:
            with self.assertRaisesRegex(PermissionError,'NOT_REGISTERED'):owner.run_registered(self.p,'mac')
        t.assert_not_called();key.assert_not_called()
