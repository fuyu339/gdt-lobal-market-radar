import email,json,threading,unittest,urllib.parse,tempfile,os,sys,io,hashlib
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path
from src.research_simplified import hybrid_drive_immutable as d, hybrid_drive_probe_v2 as p

class FakeREST:
    def __init__(self):
        self.mu=threading.Lock();self.data={};self.posts=0;self.pin=None;self.saved=False;self.now=0
        self.before=False;self.after=False;self.delay_prepost=False;self.bad_read=False
        self.version="1";self.version_race=False
        self.version_race_once=False;self.metadata_extra=False;self.metadata_misses=0
        self.media_misses=0;self.checksum_bad=False;self.size_bad=False;self.sha_bad=False
        self.late_media=False;self.media_count=0;self.metadata_count=0;self.bad_identity=False;self.bad_child_acl=False
    def __call__(self,method,path,body=None,ctype=None):
        u=urllib.parse.urlsplit(path);name=u.path.rsplit('/',1)[-1]
        with self.mu:
            if name=='generateIds':return 200,d.canonical({'ids':['generated-v2']})
            if name=='permissions':
                if self.saved and self.delay_prepost:self.now=61
                return 200,d.canonical({'permissions':[{'type':'user','role':'reader' if 'generated-v2/permissions' in path and self.bad_child_acl else 'owner'}]})
            if method=='POST':
                assert self.saved and self.pin is not None
                self.posts+=1
                msg=email.message_from_bytes(('Content-Type: '+ctype+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+body)
                parts=msg.get_payload();m=json.loads(parts[0].get_payload(decode=True));raw=parts[1].get_payload(decode=True)
                assert m['parents']==['synthetic-folder'] and m['id']==self.pin['slot']
                assert d.sha(raw) in [v['sha256']for v in self.pin['contenders']]
                if self.before:raise PermissionError('UNCERTAIN_BEFORE')
                if m['id']in self.data:return 409,b''
                self.data[m['id']]=raw
                if self.after:raise PermissionError('UNCERTAIN_AFTER')
                return 200,d.canonical({'id':m['id']})
            if name=='synthetic-folder':
                return 200,d.canonical({'id':name,'mimeType':'application/vnd.google-apps.folder','ownedByMe':True,'shared':False,'trashed':False,'capabilities':{'canAddChildren':True}})
            if name in self.data:
                if u.query=='alt=media':
                    self.media_count+=1
                    if self.media_misses:
                        self.media_misses-=1;return 404,b''
                    if self.late_media:self.now=61
                    if self.version_race or self.version_race_once:
                        self.version=str(int(self.version)+1);self.version_race_once=False
                    return 200,self.data[name]+(b' ' if self.bad_read else b'')
                self.metadata_count+=1
                if self.metadata_misses:
                    self.metadata_misses-=1;return 404,b''
                raw=self.data[name]
                m={'id':name,'name':'GDT-immutable-'+name+'.json','mimeType':'application/json','ownedByMe':True,
                   'shared':self.bad_identity,'trashed':False,'parents':['synthetic-folder'],
                   'size':str(len(raw)+(1 if self.size_bad else 0)),
                   'md5Checksum':'0'*32 if self.checksum_bad else hashlib.md5(raw,usedforsecurity=False).hexdigest(),
                   'sha256Checksum':'0'*64 if self.sha_bad else d.sha(raw),'headRevisionId':'synthetic-revision'}
                if self.version is not None:m['version']=self.version
                if self.metadata_extra:m['capabilities']={'transient_mock':self.metadata_count}
                return 200,d.canonical(m)
            return 404,b''
    def save(self,pin):
        assert self.pin is None
        self.pin=json.loads(d.canonical(pin));self.saved=True
    def load(self):return self.pin

class ProbeV2(unittest.TestCase):
    def fixture(self):
        f=FakeREST();return f,d.Drive(lambda:'not-real-token','synthetic-folder',f)
    def run_probe(self,f,drive,save=None,load=None):
        return p.execute(drive,save or f.save,load or f.load,authorized=True,clock=lambda:f.now)
    def test_pin_precedes_two_posts_and_readonly_restart(self):
        f,drive=self.fixture();result,receipt=self.run_probe(f,drive)
        self.assertEqual((f.posts,len(f.data),result['winner_count'],result['conflict_count']),(2,1,1,1))
        self.assertTrue(result['byte_exact']);self.assertFalse(result['API_authorization'])
        self.assertTrue(result['version_verified']);self.assertTrue(result['contention_proved'])
        self.assertEqual(result['object_version'],'1');self.assertEqual(result['drive_write_calls'],2)
        self.assertNotIn('slot',result);self.assertNotIn('folder_id',result);self.assertNotIn('nonce',result)
        restarted=d.Drive(lambda:'not-real-token','synthetic-folder',f)
        recovered=p.recover(restarted,f.pin,authorized=True)
        self.assertFalse(recovered['contention_proved']);self.assertEqual(f.posts,2)
        self.assertIn(receipt['winner_sha256'],[i['sha256']for i in f.pin['contenders']])
    def test_crash_before_post_or_pin_not_saved(self):
        f,drive=self.fixture()
        def fail(pin):raise PermissionError('LOCAL_PIN_NOT_DURABLE')
        with self.assertRaises(PermissionError):self.run_probe(f,drive,save=fail)
        self.assertEqual(f.posts,0)
        f,drive=self.fixture()
        with self.assertRaises(PermissionError):self.run_probe(f,drive,load=lambda:{})
        self.assertTrue(f.saved);self.assertEqual(f.posts,0)
    def test_pin_delay_and_actual_post_preflight_delay(self):
        f,drive=self.fixture()
        def late(pin):f.save(pin);f.now=61
        with self.assertRaises(PermissionError):self.run_probe(f,drive,save=late)
        self.assertTrue(f.saved);self.assertEqual(f.posts,0)
        f,drive=self.fixture();f.delay_prepost=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        self.assertTrue(f.saved);self.assertEqual(f.posts,0)
    def test_unknown_before_no_recovery_or_replay(self):
        f,drive=self.fixture();f.before=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        self.assertTrue(f.saved);n=f.posts
        with self.assertRaises(PermissionError):p.recover(drive,f.pin,authorized=True)
        self.assertEqual(f.posts,n);self.assertEqual(f.data,{})
    def test_unknown_after_recover_without_claiming_conflict(self):
        f,drive=self.fixture();f.after=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        self.assertTrue(f.saved);n=f.posts
        result=p.recover(drive,f.pin,authorized=True)
        self.assertTrue(result['byte_exact']);self.assertFalse(result['contention_proved'])
        self.assertEqual(f.posts,n);self.assertEqual(len(f.data),1)
    def test_recovery_writes_separate_local_receipt_and_is_idempotent(self):
        f,drive=self.fixture();f.after=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        n=f.posts
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);path=root/p.RECOVERY_RECEIPT
            result=p.recover(drive,f.pin,authorized=True,
                             record_observation=lambda r:p._save_recovery_observation(path,r))
            self.assertEqual(result['recovery_receipt_status'],'CREATED_LOCAL_ONLY')
            self.assertTrue(result['version_verified']);self.assertEqual(result['object_version'],'1')
            self.assertEqual(result['drive_write_calls'],0);self.assertFalse(result['contention_proved'])
            self.assertIsNone(result['within_60s']);self.assertFalse((root/p.RECEIPT).exists())
            raw=path.read_bytes();r=p._load_pin(path)
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            self.assertEqual(r['schema'],p.RECOVERY_SCHEMA)
            self.assertEqual(r['pin_sha256'],d.sha(d.canonical(f.pin)))
            self.assertEqual(r['winner_sha256'],d.sha(next(iter(f.data.values()))))
            result=p.recover(d.Drive(lambda:'not-real-token','synthetic-folder',f),f.pin,authorized=True,
                             record_observation=lambda r:p._save_recovery_observation(path,r))
            self.assertEqual(result['recovery_receipt_status'],'EXISTING_BYTE_EXACT')
            f.version='2'
            with self.assertRaisesRegex(PermissionError,'V2_RECOVERY_RECEIPT_MISMATCH'):
                p.recover(drive,f.pin,authorized=True,record_observation=lambda r:p._save_recovery_observation(path,r))
            self.assertEqual(path.read_bytes(),raw)
        self.assertEqual(f.posts,n)
    def test_missing_or_mutating_version_recovery_blocks(self):
        f,drive=self.fixture();f.after=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        n=f.posts;f.version=None
        with self.assertRaisesRegex(PermissionError,'V2_OBJECT_VERSION_UNKNOWN'):p.recover(drive,f.pin,authorized=True)
        f.version='1';f.version_race=True
        with self.assertRaisesRegex(PermissionError,'DRIVE_MEDIA_METADATA_RACE'):p.recover(drive,f.pin,authorized=True)
        self.assertEqual(f.posts,n)
    def test_post_readback_over_60s_stays_unproved_after_recovery(self):
        f,drive=self.fixture();matching=p._matching
        def delayed(*a,**kw):
            f.now=61
            return matching(*a,**kw)
        with patch.object(p,'_matching',side_effect=delayed):
            with self.assertRaisesRegex(PermissionError,'V2_READBACK_TOO_LATE'):self.run_probe(f,drive)
        self.assertEqual(f.posts,2);self.assertEqual(len(f.data),1)
        r=p.recover(drive,f.pin,authorized=True)
        self.assertIsNone(r['within_60s']);self.assertFalse(r['contention_proved'])
        self.assertEqual(f.posts,2)
    def test_transient_version_change_during_first_read_recovers_with_original_deadline(self):
        f,drive=self.fixture();f.version_race_once=True
        result,_=self.run_probe(f,drive)
        self.assertTrue(result['contention_proved']);self.assertEqual(f.posts,2)
        self.assertEqual(result['object_version'],'2');self.assertEqual(len(f.data),1)
        self.assertGreaterEqual(f.media_count,3)
        self.assertEqual(result['metadata_race_retries'],1);self.assertEqual(result['read_attempts'],3)
        self.assertTrue(result['provider_md5_verified']);self.assertTrue(result['provider_sha256_verified'])
    def test_transient_visibility_only_get_retries(self):
        f,drive=self.fixture();f.metadata_misses=1;f.media_misses=1
        result,_=self.run_probe(f,drive)
        self.assertTrue(result['contention_proved']);self.assertEqual(f.posts,2)
        self.assertEqual(len(f.data),1)
    def test_irrelevant_metadata_extra_not_file_identity(self):
        f,drive=self.fixture();f.metadata_extra=True
        result,_=self.run_probe(f,drive)
        self.assertTrue(result['contention_proved']);self.assertEqual(f.posts,2)
        self.assertEqual(result['object_version'],'1')
    def test_recovery_read_race_stays_unknown_historic_and_no_new_post(self):
        f,drive=self.fixture();f.after=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        n=f.posts;f.version_race_once=True
        result=p.recover(drive,f.pin,authorized=True,clock=lambda:f.now)
        self.assertEqual(result['object_version'],'2')
        self.assertEqual(result['metadata_race_retries'],1)
        self.assertEqual(result['read_attempts'],2)
        self.assertIsNone(result['within_60s']);self.assertFalse(result['contention_proved'])
        self.assertEqual(f.posts,n)
    def test_each_get_and_return_obeys_original_deadline(self):
        f,drive=self.fixture();f.late_media=True
        with self.assertRaisesRegex(PermissionError,'V2_READBACK_TOO_LATE|V2_PRE_POST_TIME'):self.run_probe(f,drive)
        n=f.posts;self.assertEqual(len(f.data),1)
        self.assertEqual(f.media_count,1)
        f.now=0
        with self.assertRaisesRegex(PermissionError,'V2_CURRENT_READ_TOO_LATE'):p.recover(drive,f.pin,authorized=True,clock=lambda:f.now)
        self.assertEqual(f.posts,n)
    def test_stable_metadata_checksum_size_and_private_identity_mismatch_fail_closed(self):
        for attr,error in [('checksum_bad','DRIVE_CHILD_MD5_SIZE_MISMATCH'),('size_bad','DRIVE_CHILD_MD5_SIZE_MISMATCH'),
                           ('sha_bad','DRIVE_CHILD_SHA256_MISMATCH'),('bad_identity','DRIVE_PRIVATE_LIVE'),('bad_child_acl','DRIVE_CHILD_OWNER_ONLY')]:
            with self.subTest(attr=attr):
                f,drive=self.fixture();f.after=True
                with self.assertRaises(PermissionError):self.run_probe(f,drive)
                n=f.posts;setattr(f,attr,True)
                with self.assertRaisesRegex(PermissionError,error):p.recover(drive,f.pin,authorized=True,clock=lambda:f.now)
                self.assertEqual(f.posts,n)
    def test_tampered_bytes_during_version_race_fail_without_searching_for_match(self):
        f,drive=self.fixture();f.after=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        n=f.posts;f.bad_read=True;f.version_race=True
        with self.assertRaisesRegex(PermissionError,'V2_PIN_READBACK_MISMATCH'):p.recover(drive,f.pin,authorized=True)
        self.assertEqual(f.media_count,1);self.assertEqual(f.posts,n)
    def test_bad_readback_and_wrong_pin(self):
        f,drive=self.fixture();f.bad_read=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        self.assertTrue(f.saved);n=f.posts
        with self.assertRaises(PermissionError):p.recover(drive,f.pin,authorized=True)
        f.bad_read=False
        with self.assertRaises(PermissionError):p.recover(drive,{**f.pin,'folder_id':'wrong'},authorized=True)
        self.assertEqual(f.posts,n)
    def test_no_authorization_no_requests(self):
        f,drive=self.fixture()
        with self.assertRaises(PermissionError):p.execute(drive,f.save,f.load)
        self.assertEqual(f.posts,0);self.assertFalse(f.saved)
    def test_cli_recovery_missing_pin_stops_before_oauth(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);out=io.StringIO()
            with patch.object(p,'private_dir',return_value=root),patch.object(p,'read_private',return_value=b'{}'),                 patch.object(p,'credential_record',return_value={'folder_id':'synthetic-folder'}),                 patch.object(p,'refresh') as refresh,patch.dict(os.environ,{'GDT_DRIVE_EXPECTED_FOLDER_ID':'synthetic-folder'}),                 patch.object(sys,'argv',['probe','--recover-only','--authorize-synthetic-probe-v2']),redirect_stdout(out):
                self.assertEqual(p.main(),3)
            refresh.assert_not_called()
            self.assertEqual(json.loads(out.getvalue())['error_code'],'V2_RECOVERY_PIN_MISSING_NO_REPLAY')
    def test_cli_recovery_after_remote_write_has_no_drive_write_and_safe_receipt(self):
        f,drive=self.fixture();f.after=True
        with self.assertRaises(PermissionError):self.run_probe(f,drive)
        n=f.posts
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);out=io.StringIO()
            p._save_new_private(root/p.ATTEMPT,f.pin)
            p._save_new_private(root/'gdt-drive-oauth.json',
                {'schema':'GDT_DRIVE_FOLDER_OAUTH_V1','folder_id':'synthetic-folder',
                 'scope':'https://www.googleapis.com/auth/drive.file',
                 'client_id':'fake.apps.googleusercontent.com','client_secret':'synthetic-test-secret',
                 'refresh_token':'synthetic-test-refresh-token','created_at_utc':'2026-12-27T01:00:00+00:00'})
            with patch.object(p,'private_dir',return_value=root),patch.object(p,'refresh',return_value='fake-access'),                 patch.object(p,'Drive',return_value=drive),patch.dict(os.environ,{'GDT_DRIVE_EXPECTED_FOLDER_ID':'synthetic-folder'}),                 patch.object(sys,'argv',['probe','--recover-only','--authorize-synthetic-probe-v2']),redirect_stdout(out):
                self.assertEqual(p.main(),0)
            report=json.loads(out.getvalue())
            self.assertEqual(report['recovery_receipt_status'],'CREATED_LOCAL_ONLY')
            self.assertEqual(report['drive_write_calls'],0)
            self.assertFalse(report['API_authorization']);self.assertIsNone(report['within_60s'])
            self.assertEqual(p._load_pin(root/p.RECOVERY_RECEIPT)['schema'],p.RECOVERY_SCHEMA)
            self.assertFalse((root/p.RECEIPT).exists())
            for forbidden in ('synthetic-folder','generated-v2','synthetic-test-secret','synthetic-test-refresh-token','fake-access'):
                self.assertNotIn(forbidden,out.getvalue())
        self.assertEqual(f.posts,n)
    def test_actual_filesystem_exclusive_pin(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'attempt.json';record={'synthetic':1}
            p._save_new_private(path,record)
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            self.assertEqual(p._load_pin(path),record)
            with self.assertRaises(FileExistsError):p._save_new_private(path,{'synthetic':2})
            self.assertEqual(p._load_pin(path),record)
    def test_error_whitelist_no_raw_exception(self):
        self.assertEqual(p.error_code(PermissionError('DRIVE_MEDIA_UNKNOWN')),'DRIVE_MEDIA_UNKNOWN')
        self.assertEqual(p.error_code(PermissionError('do-not-print-any-credential')),'V2_UNEXPECTED_FIXED_FAILURE')
