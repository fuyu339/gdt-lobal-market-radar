import unittest,threading
from src.research_simplified.hybrid_drive_immutable import canonical,sha,resolve,candidate,immutable_create_probe,Drive
class FakeDrive:
    def __init__(self):self.data={};self.counter=0;self.mu=threading.Lock();self.reads=[];self.folder_id='synthetic-folder'
    def folder(self):pass
    def _generate(self):
        with self.mu:self.counter+=1;return 'gen'+str(self.counter)
    def _child(self,id):
        with self.mu:self.reads.append(id);return self.data.get(id)
    def _create(self,id,payload):
        with self.mu:
            if id in self.data:return {'status':'CONFLICT_NO_AUTHORITY','sha256':None}
            raw=canonical(payload);self.data[id]=raw
            return {'status':'CREATED_READBACK_ONLY','sha256':sha(raw)}
class ChainTest(unittest.TestCase):
    def setup_chain(self):
        d=FakeDrive();g=d._generate();n=d._generate();p={'synthetic':True}
        rec=dict(schema='GDT_DRIVE_CHAIN_V1',id=g,generation=0,previous_id=None,previous_sha256=None,next_id=n,payload=p,payload_sha256=sha(canonical(p)))
        d.data[g]=canonical(rec);return d,g,sha(d.data[g]),n
    def test_resolve_and_append(self):
        d,g,h,n=self.setup_chain();r=resolve(d,g,h);self.assertFalse(r['API_authorization']);self.assertEqual(d.reads,[g,n])
        p=candidate(d,anchor_id=g,anchor_sha=h,payload={'synthetic':1});d._create(n,p)
        r=resolve(d,g,h);self.assertEqual(r['head']['generation'],1);self.assertFalse(r['API_authorization'])
    def test_mutated_anchor(self):
        d,g,h,n=self.setup_chain();d.data[g]+=b' ';self.assertRaises(PermissionError,resolve,d,g,h)
    def test_wrong_previous(self):
        d,g,h,n=self.setup_chain();p=candidate(d,anchor_id=g,anchor_sha=h,payload={'synthetic':1});p['previous_sha256']='0'*64;d._create(n,p);self.assertRaises(PermissionError,resolve,d,g,h)
    def test_probe_one_winner(self):
        d=FakeDrive();r=immutable_create_probe(d,actual_synthetic_probe_authorized=True);self.assertEqual((r['winner_count'],r['conflict_count']),(1,1));self.assertFalse(r['API_authorization'])
    def test_probe_both_success_denied(self):
        class Broken(FakeDrive):
            def _create(self,id,payload):return {'status':'CREATED_READBACK_ONLY','sha256':sha(canonical(payload))}
        self.assertRaises(PermissionError,immutable_create_probe,Broken(),actual_synthetic_probe_authorized=True)
    def test_outside_parent_cannot_read_content(self):
        seen=[]
        def req(method,path,*a):
            seen.append(path);return 200,canonical(dict(id='bad',parents=['other'],trashed=False,shared=False,ownedByMe=True,mimeType='application/json',version='1'))
        d=Drive(lambda:'no-real-token','synthetic-folder',req)
        self.assertRaises(PermissionError,d._child,'bad');self.assertEqual(len(seen),1);self.assertNotIn('alt=media',seen[0])

class RestIntegration(unittest.TestCase):
    def test_actual_adapter_two_thread_conflict_over_mock_http(self):
        import json,urllib.parse,email
        class FakeREST:
            def __init__(self):self.mu=threading.Lock();self.data={};self.n=0
            def __call__(self,method,path,body=None,ctype=None):
                u=urllib.parse.urlsplit(path);name=u.path.rsplit('/',1)[-1]
                with self.mu:
                    if name=='generateIds':
                        self.n+=1;return 200,canonical({'ids':['generated'+str(self.n)]})
                    if name=='permissions':return 200,canonical({'permissions':[{'type':'user','role':'owner'}]})
                    if method=='POST':
                        msg=email.message_from_bytes(('Content-Type: '+ctype+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+body)
                        parts=msg.get_payload();m=json.loads(parts[0].get_payload(decode=True));raw=parts[1].get_payload(decode=True)
                        assert m['parents']==['synthetic-folder']
                        if m['id']in self.data:return 409,b''
                        self.data[m['id']]=raw;return 200,canonical({'id':m['id']})
                    if name=='synthetic-folder':
                        return 200,canonical({'id':name,'mimeType':'application/vnd.google-apps.folder','ownedByMe':True,'shared':False,'trashed':False,'capabilities':{'canAddChildren':True}})
                    if name in self.data:
                        if u.query=='alt=media':return 200,self.data[name]
                        return 200,canonical({'id':name,'mimeType':'application/json','ownedByMe':True,'shared':False,'trashed':False,'parents':['synthetic-folder'],'version':'1'})
                    return 404,b''
        d=Drive(lambda:'never-used','synthetic-folder',FakeREST())
        r=immutable_create_probe(d,actual_synthetic_probe_authorized=True)
        self.assertEqual((r['winner_count'],r['conflict_count']),(1,1))
        self.assertFalse(r['API_authorization']);self.assertTrue(r['within_60s'])
