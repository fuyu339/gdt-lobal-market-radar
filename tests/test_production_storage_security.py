import os,stat,tempfile,unittest,sqlite3
from pathlib import Path
from contextlib import closing
from src.production.data.storage import connect,load_bars
class TestProductionStorageSecurity(unittest.TestCase):
    def test_create_private_even_umask_zero_and_journal(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'private.db';old=os.umask(0)
            try:
                with closing(connect(p)) as db:
                    self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
                    db.execute("BEGIN IMMEDIATE");db.execute("INSERT INTO snapshots VALUES ('synthetic','t','c','{}')")
                    j=Path(str(p)+'-journal')
                    self.assertTrue(j.exists());self.assertEqual(stat.S_IMODE(j.stat().st_mode),0o600)
                    db.rollback()
            finally:os.umask(old)
    def test_existing_permissions_and_no_read_insecure(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'old.db'
            with closing(connect(p)):pass
            p.chmod(0o644)
            with self.assertRaises(ValueError):load_bars(p,'x','x','D1')
            with closing(connect(p)):pass
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
    def test_link_parent_target_sidecar_and_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'target.db';p.write_bytes(b'not sqlite');p.chmod(0o644)
            q=root/'link.db';q.symlink_to(p)
            with self.assertRaises(ValueError):connect(q)
            with self.assertRaises(ValueError):load_bars(q,'x','x','D1')
            self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o644);self.assertEqual(p.read_bytes(),b'not sqlite')
            h=root/'hard.db';os.link(p,h)
            with self.assertRaises(ValueError):connect(h)
            folder=root/'alias';folder.symlink_to(root,target_is_directory=True)
            with self.assertRaises(ValueError):connect(folder/'new.db')
            with self.assertRaises(ValueError):connect(root/'some'/'..'/'new.db')
            other=root/'other.db';Path(str(other)+'-journal').symlink_to(p)
            with self.assertRaises(ValueError):connect(other)
            self.assertFalse(other.exists())
    def test_uri_encoded_special_filename_and_revision_index(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'safe?name#x.db'
            with closing(connect(p)) as db:
                plan=db.execute("EXPLAIN QUERY PLAN select revision,content_hash,payload_json from raw where instrument_id=? and source_id=? and timeframe=? and bar_start=? order by revision desc,id desc limit 1",('A','B','D1','t')).fetchall()
                self.assertTrue(any('raw_revision_lookup' in r[-1] for r in plan))
            self.assertTrue(p.exists());self.assertEqual(load_bars(p,'x','x','D1'),[])
