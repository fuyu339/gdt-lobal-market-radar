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
