"""Synthetic owner-seed marker, no network or private receipt pins."""
from contextlib import closing
from hashlib import sha256
import sqlite3,unittest
from src.collectors import hybrid_personal_retained_seed as seed
from src.collectors import hybrid_twelve_owner as owner

class RetainedSeed(unittest.TestCase):
    def setup(self):
        db=sqlite3.connect(':memory:'); self.addCleanup(db.close)
        db.execute('CREATE TABLE retained_imports(scope_id,asset,period,source_db_sha256,receipt_sha256,body_sha256)')
        db.execute('CREATE TABLE captures(scope_id,receipt_json,original_response)')
        sid='a'*64; raw=b'SYNTHETIC_ONLY'; body=sha256(raw).hexdigest()
        receipt={'schema':'GDT_HYBRID_CAPTURE_OWNER_V1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','historical_scientific_use':'FORBIDDEN','historical_publication_at':None,'actual_network_verified':True,'source_owner_registered':True,'rights_receipt_sha256':'b'*64,'account_lease_receipt_sha256':'c'*64,'canonical_reservation_sha256':'d'*64,'body_sha256':body,'scope_id':sid,'asset':'G20','period':'D1'}
        db.execute('INSERT INTO retained_imports VALUES(?,?,?,?,?,?)',(sid,'G20','D1','e'*64,owner._digest(receipt),body))
        db.execute('INSERT INTO captures VALUES(?,?,?)',(sid,owner._json(receipt),raw));return db,sid,receipt
    def test_only_reviewed_seed_and_exact_identity(self):
        db,sid,r=self.setup()
        self.assertFalse(seed.admitted_seed(db,'G20','D1',sid,r))
        with self.assertRaisesRegex(ValueError,'RETAINED_SEED_SOURCE_NOT_REVIEWED'):seed.stamp_verified_export(db,lambda *_:False)
        self.assertEqual(seed.stamp_verified_export(db,lambda *_:True)['verified_pages'],1)
        self.assertTrue(seed.admitted_seed(db,'G20','D1',sid,r))
        self.assertFalse(seed.admitted_seed(db,'G29','D1',sid,r))
        self.assertFalse(seed.admitted_seed(db,'G20','D1',sid,{**r,'historical_scientific_use':'ALLOWED'}))
        self.assertFalse(seed.admitted_seed(db,'G20','D1',sid,{**r,'rights_receipt_sha256':'f'*64}))
        self.assertEqual(seed.stamp_verified_export(db,lambda *_:True)['verified_pages'],1)
        db.execute("UPDATE retained_imports SET source_db_sha256=?",('f'*64,))
        self.assertFalse(seed.admitted_seed(db,'G20','D1',sid,r))
        with self.assertRaisesRegex(ValueError,'RETAINED_SEED_AUTHORITY_CHANGED'):seed.stamp_verified_export(db,lambda *_:True)
    def test_corrupt_source_bytes_fail_before_stamp(self):
        db,sid,r=self.setup(); db.execute('UPDATE captures SET original_response=?',(b'CHANGED',))
        with self.assertRaisesRegex(ValueError,'RETAINED_SEED_SOURCE_NOT_REVIEWED'):seed.stamp_verified_export(db,lambda *_:True)
        self.assertFalse(seed.admitted_seed(db,'G20','D1',sid,r))
import sqlite3,unittest
from contextlib import closing
from hashlib import sha256
from src.collectors import hybrid_personal_retained_seed as s,hybrid_twelve_owner as o

class PersonalRetainedSeed(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE retained_imports(scope_id TEXT,asset TEXT,period TEXT,source_db_sha256 TEXT,receipt_sha256 TEXT,body_sha256 TEXT)')
        self.db.execute('CREATE TABLE captures(scope_id TEXT,receipt_json TEXT,original_response BLOB)')
        raw=b'SYNTHETIC PRIVATE FIXTURE'
        self.sid='a'*64
        self.receipt={'schema':'GDT_HYBRID_CAPTURE_OWNER_V1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED',
             'publication':'BLOCKED_PRIVATE_ONLY','historical_scientific_use':'FORBIDDEN','historical_publication_at':None,
             'actual_network_verified':True,'source_owner_registered':True,'rights_receipt_sha256':'b'*64,
             'account_lease_receipt_sha256':'c'*64,'canonical_reservation_sha256':'d'*64,'body_sha256':sha256(raw).hexdigest(),
             'scope_id':self.sid,'asset':'G20','period':'D1'}
        self.db.execute('INSERT INTO captures VALUES(?,?,?)',(self.sid,o._json(self.receipt),raw))
        self.db.execute('INSERT INTO retained_imports VALUES(?,?,?,?,?,?)',(self.sid,'G20','D1','e'*64,o._digest(self.receipt),self.receipt['body_sha256']))
    def admit(self,r=None):
        return s.admitted_seed(self.db,'G20','D1',self.sid,self.receipt if r is None else r)
    def test_marker_exact_and_no_scope_expansion(self):
        self.assertFalse(self.admit())
        with self.assertRaisesRegex(ValueError,'SOURCE_NOT_REVIEWED'):
            s.stamp_verified_export(self.db,lambda *args:False)
        self.assertEqual(s.stamp_verified_export(self.db,lambda *args:True)['verified_pages'],1)
        self.assertTrue(self.admit())
        self.assertFalse(self.admit({**self.receipt,'M5':'UNLOCKED'}))
        self.assertFalse(self.admit({**self.receipt,'actual_network_verified':False}))
        self.assertFalse(s.admitted_seed(self.db,'G30','D1',self.sid,self.receipt))
        self.db.execute('UPDATE retained_imports SET source_db_sha256=?',('f'*64,))
        self.assertFalse(self.admit())
    def test_original_raw_must_match_before_stamp(self):
        self.db.execute('UPDATE captures SET original_response=?',(b'CHANGED',))
        with self.assertRaisesRegex(ValueError,'SOURCE_NOT_REVIEWED'):
            s.stamp_verified_export(self.db,lambda *args:True)
