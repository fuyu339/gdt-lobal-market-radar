import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.research_simplified import hybrid_simple_drive_oauth as auth,hybrid_simple_backup as b
from urllib.parse import urlsplit,parse_qs

class GenericDrive(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)
        self.folder='synthetic_folder_1'
        self.c={'schema':'GDT_DRIVE_FOLDER_OAUTH_V1','folder_id':self.folder,'scope':auth.SCOPE,'client_id':'fixture.apps.googleusercontent.com','client_secret':'synthetic','refresh_token':'synthetic','created_at_utc':'2026-12-30T00:00:00Z'}
        f=self.root/'gdt-drive-oauth.json';f.write_text(json.dumps(self.c));f.chmod(0o600)
    def test_owner_folder_pin_and_wrong_scope(self):
        self.assertEqual(auth.read_local(self.root,self.folder)['folder_id'],self.folder)
        with patch.object(auth,'scoped_token') as send:
            with self.assertRaisesRegex(ValueError,'DRIVE_FOLDER_PIN'):b.DriveStore(self.root,'other_folder')
            send.assert_not_called()
        self.c['scope']+=' https://www.googleapis.com/auth/drive'
        f=self.root/'gdt-drive-oauth.json';f.write_text(json.dumps(self.c))
        with self.assertRaisesRegex(ValueError,'DRIVE_OAUTH_SCOPE'):auth.read_local(self.root)
    def test_refresh_scope_and_acl(self):
        token=lambda **kw:dict(access_token='synthetic',expires_in=3600,token_type='Bearer',**kw)
        self.assertEqual(auth.scoped_token(self.c,lambda *a,**k:token(scope=auth.SCOPE)),'synthetic')
        with self.assertRaisesRegex(ValueError,'DRIVE_REFRESH_SCOPE'):auth.scoped_token(self.c,lambda *a,**k:token(scope='wrong'))
        def send(method,url,**kw):
            self.assertEqual(method,'GET');self.assertTrue(url.startswith(auth.BASE+'/'+self.folder))
            if '/permissions?' in url:return {'permissions':[{'type':'user','role':'owner'}]}
            return {'id':self.folder,'mimeType':'application/vnd.google-apps.folder','shared':False,'ownedByMe':True,'trashed':False,'capabilities':{'canAddChildren':True,'canListChildren':True}}
        auth.folder('synthetic',self.folder,send)
        def wrong(method,url,**kw):
            res=send(method,url,**kw)
            if '/permissions?' in url:res['permissions'].append({'type':'anyone','role':'reader'})
            return res
        with self.assertRaisesRegex(ValueError,'DRIVE_FOLDER_NOT_OWNER_ONLY'):auth.folder('synthetic',self.folder,wrong)
    def test_query_is_scoped_and_runtime_dedup(self):
        with patch.object(auth,'scoped_token',return_value='synthetic'),patch.object(auth,'folder'):
            d=b.DriveStore(self.root,self.folder)
        item={'name':b.PREFIX+'manifest-fixture','parents':[self.folder],'shared':False,'ownedByMe':True,'trashed':False,'id':'fixture_file'}
        def fake(method,url,*args):
            self.assertEqual(method,'GET')
            self.assertIn("'"+self.folder+"' in parents and trashed = false",parse_qs(urlsplit(url).query)['q'][0])
            return json.dumps({'files':[item]}).encode()
        with patch.object(d,'_request',side_effect=fake):self.assertEqual(d.names(b.PREFIX+'manifest-'),[item['name']])
        runtime=self.root/'runtime.zip';runtime.write_bytes(b'fixture');runtime.chmod(0o600)
        with patch.object(d,'_list',return_value=[{'id':'existing_file'}]),patch.object(d,'runtime_fetch') as fetch,patch.object(b.request,'build_opener') as send:
            result=d.runtime_upload(runtime,b.sha(b'fixture'),7,scratch=self.root)
            self.assertEqual(result['status'],'RUNTIME_ALREADY_EXISTS_VERIFIED');fetch.assert_called_once();send.assert_not_called()
    def test_new_runtime_streams_exact_multipart_and_readback(self):
        from types import SimpleNamespace
        with patch.object(auth,'scoped_token',return_value='synthetic'),patch.object(auth,'folder'):
            d=b.DriveStore(self.root,self.folder)
        runtime=self.root/'runtime.zip';runtime.write_bytes(b'fixture');runtime.chmod(0o600)
        response=SimpleNamespace(read=lambda n:b'{}')
        class Context:
            def __enter__(self):return response
            def __exit__(self,*args):pass
        def opened(req,timeout):
            self.assertEqual(req.full_url,auth.UPLOAD)
            payload=b''.join(req.data)
            self.assertEqual(len(payload),int(req.get_header('Content-length')))
            self.assertIn(b'"parents":["synthetic_folder_1"]',payload)
            self.assertIn(b'\r\nfixture\r\n--',payload)
            return Context()
        with patch.object(d,'_list',side_effect=[[],[{'id':'new_file'}]]),patch.object(d,'runtime_fetch') as fetch,patch.object(b.request,'build_opener',return_value=SimpleNamespace(open=opened)):
            result=d.runtime_upload(runtime,b.sha(b'fixture'),7,scratch=self.root)
            self.assertEqual(result['status'],'RUNTIME_UPLOAD_VERIFIED');fetch.assert_called_once()
