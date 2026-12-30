import json,os,sqlite3,subprocess,sys,tempfile,unittest
from contextlib import closing
from pathlib import Path
from deploy.macos import verify_private_core_offline as v,private_state as ps
from src.research_simplified import hybrid_simple_backup as b
from tests.test_hybrid_personal_core import PersonalCoreReader
ROOT=Path(__file__).resolve().parents[1]
class BackupEntry(unittest.TestCase):
    def test_scan_command_recomputes_data_only_snapshot_without_mutation(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root=Path(tmp).resolve();state=b.private(root/'state');s=b.private(b.private(state/'backups')/'snapshot-20261230T123456123456Z')
            fixture=PersonalCoreReader('test_exact_raw_and_marker');fixture.setUp();self.addCleanup(fixture.doCleanups);fixture.c.execute('CREATE TABLE identity(k,v)');fixture.c.executemany('INSERT INTO identity VALUES (?,?)',{'schema':'GDT_HYBRID_PRIVATE_CUSTODY_V1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}.items());fixture.c.commit()
            for name in v.EXPECTED_DBS:
                p=s/name
                with closing(sqlite3.connect(p)) as c:
                    if name==v.DB:fixture.c.backup(c)
                    else:c.execute('CREATE TABLE sample (x INTEGER)');c.commit()
                p.chmod(0o600)
            summary='test.run-summary.json';b.write(s/summary,b.canonical({'day':'2026-12-30','status':'PRIVATE_DATA_ONLY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}));hashes={k:ps.digest(s/k) for k in (*v.EXPECTED_DBS,summary)}
            marker=s.parent/('day-2026-12-30-'+v.DB+'.json');b.write(marker,b.canonical({'directory':s.name,'sha256':hashes[v.DB],'databases':sorted(v.EXPECTED_DBS),'hashes':hashes}));pin=ps.digest(marker)
            from src.research_simplified.hybrid_private_broker_context import FILENAME
            b.write(b.private(state/'rights')/FILENAME,b'{"not_the_schema":true}')
            cmd=['bash',str(ROOT/'deploy/macos/scan.command'),'--backup-report','2026-12-30'];env={**os.environ,'GDT_MAC_STATE':str(state),'GDT_PYTHON':sys.executable};p=subprocess.run(cmd,env=env,cwd=ROOT,capture_output=True,text=True,timeout=180)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr);r=json.loads(p.stdout);self.assertEqual(r['status'],'MAC_OFFLINE_BACKUP_REPORT_READY');self.assertEqual(r['broker_context'],'OWNER_BROKER_CONTEXT_INVALID');self.assertEqual(r['coverage_status'],'PARTIAL');self.assertEqual(r['actual_scopes'],1);self.assertFalse(r['actual_latest_market_verified']);self.assertEqual(r['formal_net_RR'],'UNKNOWN');self.assertEqual(r['market_API_calls'],0);self.assertEqual(r['Drive_calls'],0);self.assertTrue(Path(r['private_report_path']).is_file());self.assertEqual(r['compact_reference_status'],'MAC_LOCAL_COMPACT_REFERENCE_READY');self.assertIn('GDT Mac本地备份参考日报（非云端实时日报）',Path(r['private_compact_reference_path']).read_text());self.assertIn('Mac本地备份参考日报（非云端实时日报）',Path(r['private_report_path']).read_text());self.assertEqual(r['formal_A_board_status']['global']['status'],'NOT_RUN_EVIDENCE_INCOMPLETE');self.assertFalse(r['independent_formal_source_freshness']['actual_latest_market_verified']);self.assertEqual(r['independent_formal_source_freshness']['requested_asset_count'],12);self.assertEqual(ps.digest(marker),pin);self.assertEqual({k:ps.digest(s/k)for k in hashes},hashes)

    def test_approved_local_crypto_policy_enables_offline_private_scope_only(self):
        import base64,hashlib
        from datetime import datetime,timedelta,timezone
        from tests.test_hybrid_personal_crypto import CryptoFake,grant
        from tests.test_hybrid_personal_metadata_expansion import MetaFake
        from src.collectors import hybrid_personal_expansion_rights as rights
        class Many(CryptoFake):
            def send(self,path,params,key):
                raw,t=super().send(path,params,key)
                if path=='/time_series':
                    z=json.loads(raw);fmt='%Y-%m-%d' if params['interval']=='1day' else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if params['interval']=='1day' else timedelta(hours=4)
                    lo=datetime.fromisoformat(params['start_date']);hi=datetime.fromisoformat(params['end_date'])
                    z['values']=[{'datetime':(lo+step*i).strftime(fmt),'open':'1.10','high':'1.20','low':'1.00','close':'1.11'} for i in range(int((hi-lo)/step)+1)];raw=json.dumps(z).encode()
                return raw,t
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root=Path(tmp).resolve();state=b.private(root/'state');s=b.private(b.private(state/'backups')/'snapshot-20261230T123456123456Z');f=Many();f.t=datetime.now(timezone.utc)-timedelta(hours=3)
            m=MetaFake();m.t=f.t;m.run(s,metadata_batch='catalog');f.t=m.t+timedelta(seconds=61)
            g,_=grant(f);provider=b'SYNTHETIC_PROVIDER';retention=b'SYNTHETIC_RETENTION';dig=lambda x:hashlib.sha256(x).hexdigest()
            g['provider_entitlement_evidence_sha256']=dig(provider);g['retention_evidence_sha256']=dig(retention)
            review=json.dumps({'schema':'GDT_EXPANSION_INDEPENDENT_REVIEW_V1','decision':'APPROVED_PRIVATE_PRICE_AND_RETENTION','provider':g['provider'],'account_plan':g['account_plan'],'account_binding':g['account_binding'],'provider_entitlement_evidence_sha256':dig(provider),'retention_evidence_sha256':dig(retention),'scopes':g['scopes'],'valid_until_utc':g['valid_until_utc']}).encode()
            g['independent_review_evidence_sha256']=dig(review);graw=json.dumps(g).encode()
            policy=b.private(state/'rights')/rights.REGISTRY_NAME
            b.write(policy,json.dumps({'schema':'GDT_PRIVATE_EXPANSION_REGISTRATION_V1',**{k:base64.b64encode(x).decode() for k,x in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),(graw,provider,retention,review))}}).encode())
            self.assertEqual(f.run(s,crypto_price=True,registered_expansion=rights.validate_grant(graw,f.t))['actual_requests'],3)
            class TestPolicy:
                def names(self,name):return [name]
                def get(self,name):return policy.read_bytes()
            from src.collectors import hybrid_personal_crypto as crypto
            proof=rights.private_registration(TestPolicy(),datetime.now(timezone.utc))
            with closing(sqlite3.connect(s/v.DB)) as db:self.assertEqual(crypto.admitted_assets(db,proof,datetime.now(timezone.utc)),('G15',))

            p=s/'daily-runs.sqlite'
            with closing(sqlite3.connect(p)) as c:c.execute('CREATE TABLE sample (x INTEGER)');c.commit()
            p.chmod(0o600)
            summary='test.run-summary.json';b.write(s/summary,b.canonical({'day':'2026-12-30','status':'PRIVATE_DATA_ONLY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}))
            hashes={k:ps.digest(s/k) for k in (*v.EXPECTED_DBS,summary)}
            marker=s.parent/('day-2026-12-30-'+v.DB+'.json');b.write(marker,b.canonical({'directory':s.name,'sha256':hashes[v.DB],'databases':sorted(v.EXPECTED_DBS),'hashes':hashes}));pin=ps.digest(marker)
            env={**os.environ,'GDT_MAC_STATE':str(state),'GDT_PYTHON':sys.executable}
            result=subprocess.run(['bash',str(ROOT/'deploy/macos/scan.command'),'--backup-report','2026-12-30'],env=env,cwd=ROOT,capture_output=True,text=True,timeout=180)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr);r=json.loads(result.stdout)
            self.assertEqual(r['expansion'],'VALID_LOCAL_GRANT');self.assertEqual(r['expansion_assets_admitted'],['G15'])
            self.assertEqual(r['actual_scopes'],2);self.assertEqual(r['required_scopes'],26);self.assertEqual(r['formal_net_RR'],'UNKNOWN')
            self.assertEqual(r['market_API_calls'],0);self.assertEqual(r['Drive_calls'],0);self.assertEqual(ps.digest(marker),pin);self.assertEqual({k:ps.digest(s/k)for k in hashes},hashes)
