import sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.research_simplified import hybrid_simple_backup as b,hybrid_simple_mac_recovery as r
class MacRecovery(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
        self.cloud=b.private(self.root/'cloud');b.private(self.cloud/'data')
        self.mac=b.private(self.root/'mac');self.store=b.LocalStore(self.root/'store')
        self.main='current.sqlite';self.quota='quota.sqlite'
        for name,x in ((self.main,42),(self.quota,100)):
            p=self.cloud/'data'/name
            with sqlite3.connect(p) as db:db.execute('CREATE TABLE x(v)');db.execute('INSERT INTO x VALUES(?)',(x,))
            p.chmod(0o600)
        b.publish(self.cloud,self.store,self.main,extra_databases=[self.quota])
        b.pull(self.mac,self.store,self.main)
    def stage(self,idle=True):
        return r.stage(self.mac,self.store,self.main,[self.quota],no_active_job=lambda:idle)
    def newer(self,main=43,quota=120):
        for name,x in ((self.main,main),(self.quota,quota)):
            with sqlite3.connect(self.cloud/'data'/name) as db:db.execute('UPDATE x SET v=?',(x,))
        b.publish(self.cloud,self.store,self.main,extra_databases=[self.quota])
    def corrupt(self,key):
        _,m=b.latest(self.store,self.main);spec=m['files'][key]
        path=self.store.root/(b.PREFIX+'chunk-'+spec['segments'][0][0]);path.write_bytes(b'corrupt');return path
    def test_valid_cloud_and_unavailable_no_stage(self):
        self.assertEqual(self.stage()['status'],'VALID_CLOUD_DATA_NOT_STAGED')
        with patch.object(self.store,'names',side_effect=ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT')):
            with self.assertRaisesRegex(ValueError,'UNAVAILABLE'):self.stage()
        self.assertEqual(self.store.names(r.PROPOSAL),[])
    def test_damage_idle_recovery_keeps_newer_quota(self):
        self.newer();old=self.corrupt(self.main)
        with self.assertRaisesRegex(ValueError,'CLOUD_JOB_ACTIVE'):self.stage(False)
        self.assertEqual(self.store.names(r.PROPOSAL),[])
        out=self.stage();self.assertEqual(out['status'],'MAC_RECOVERY_STAGED')
        self.assertEqual(self.stage(),out)
        fresh=b.private(self.root/'fresh')
        response=r.receive(fresh,self.store,out['proposal'],self.main,[self.quota])
        self.assertEqual(response['status'],'CLOUD_RECOVERY_COMMITTED');self.assertFalse(response['quota_rollback'])
        self.assertEqual(old.read_bytes(),b'corrupt')
        self.assertEqual(r.receive(fresh,self.store,out['proposal'],self.main,[self.quota])['status'],'VALID_CLOUD_DATA_NOT_OVERWRITTEN')
        self.assertEqual(b.hydrate(fresh,self.store,self.main,[self.quota])['status'],'CLOUD_HYDRATE_OK')
        for n,v in ((self.main,42),(self.quota,120)):
            with sqlite3.connect(fresh/'data'/n) as db:self.assertEqual(db.execute('SELECT v FROM x').fetchone(),(v,))
    def test_damaged_new_quota_never_rolls_back(self):
        self.newer();self.corrupt(self.main);self.corrupt(self.quota)
        out=self.stage();fresh=b.private(self.root/'fresh')
        with self.assertRaisesRegex(ValueError,'PROVIDER_QUOTA_REVERIFICATION_REQUIRED'):r.receive(fresh,self.store,out['proposal'],self.main,[self.quota])
        self.assertEqual(len(self.store.names(b.PREFIX+'manifest-')),2)
    def test_valid_new_cloud_wins_after_stage(self):
        self.newer();self.corrupt(self.main);out=self.stage()
        self.newer(main=44,quota=130);fresh=b.private(self.root/'fresh')
        self.assertEqual(r.receive(fresh,self.store,out['proposal'],self.main,[self.quota])['status'],'VALID_CLOUD_DATA_NOT_OVERWRITTEN')
        self.assertEqual(len(self.store.names(b.PREFIX+'manifest-')),3)
    def test_confirmed_absent_cloud_stage_only_no_quota_rollback(self):
        # Fresh private mock store: prior local Mac backup is retained but no
        # authoritative cloud high-water mark remains.
        self.store=b.LocalStore(self.root/'empty_store')
        out=self.stage();fresh=b.private(self.root/'fresh')
        self.assertEqual(out['status'],'MAC_RECOVERY_STAGED')
        with self.assertRaisesRegex(ValueError,'PROVIDER_QUOTA_REVERIFICATION_REQUIRED'):r.receive(fresh,self.store,out['proposal'],self.main,[self.quota])
        self.assertEqual(self.store.names(b.PREFIX+'manifest-'),[])
