"""Private folder-only immutable Drive custody prototype. No market authority.

Actual transport requires an independently approved OAuth supplier. The only
public operations are an exact synthetic contention probe and traversal from
an externally pinned chain anchor. No Drive-wide listing or sharing methods.
"""
import json,re,hashlib,urllib.request,urllib.error,urllib.parse,uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic

ROOT='https://www.googleapis.com'
MAX=2*1024*1024
FIELDS='id,parents,trashed,mimeType,version,shared,ownedByMe,capabilities(canAddChildren)'

def need(ok,msg):
    if not ok:raise PermissionError(msg)
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def fid(s):
    need(isinstance(s,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,200}',s),'DRIVE_ID')
    return s
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
class Drive:
    def __init__(self,token_supplier,folder_id,request=None):
        self.folder_id=fid(folder_id);self._token=token_supplier;self._request=request or self._https
    def _https(self,method,path,body=None,ctype=None):
        need(path.startswith(('/drive/v3/files/','/upload/drive/v3/files?')) and '://' not in path,'DRIVE_ROUTE')
        token=self._token();need(isinstance(token,str) and bool(token) and '\n' not in token and '\r' not in token,'DRIVE_BEARER')
        headers={'Authorization':'Bearer '+token,'Accept':'application/json'}
        if ctype:headers['Content-Type']=ctype
        try:
            req=urllib.request.Request(ROOT+path,data=body,headers=headers,method=method)
            with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as r:
                raw=r.read(MAX+1);need(len(raw)<=MAX,'DRIVE_SIZE');return r.status,raw
        except urllib.error.HTTPError as e:
            with e: return e.code,b''
        except (urllib.error.URLError,OSError):raise PermissionError('DRIVE_TRANSPORT_UNKNOWN_NO_RETRY') from None
    def _metadata(self,id):
        s,raw=self._request('GET','/drive/v3/files/'+fid(id)+'?fields='+urllib.parse.quote(FIELDS,safe=','))
        if s==404:return None
        need(s==200,'DRIVE_METADATA_UNKNOWN');m=json.loads(raw)
        need(m.get('id')==id and m.get('trashed') is False and m.get('shared') is False and m.get('ownedByMe') is True,'DRIVE_PRIVATE_LIVE')
        return m
    def folder(self):
        m=self._metadata(self.folder_id)
        need(m and m.get('mimeType')=='application/vnd.google-apps.folder'
             and m.get('capabilities',{}).get('canAddChildren') is True,'DRIVE_FOLDER_SCOPE')
        s,b=self._request('GET','/drive/v3/files/'+self.folder_id+'/permissions?fields=nextPageToken,permissions(type,role,deleted)&pageSize=100')
        need(s==200,'DRIVE_FOLDER_PERMISSIONS_UNKNOWN');perms=json.loads(b);entries=perms.get('permissions')
        need(not perms.get('nextPageToken') and type(entries)is list and len(entries)==1
             and entries[0].get('role')=='owner' and entries[0].get('type')=='user'
             and entries[0].get('deleted')is not True,'DRIVE_FOLDER_OWNER_ONLY')
    def _child(self,id):
        need(fid(id)!=self.folder_id,'DRIVE_CHILD_ID');a=self._metadata(id)
        if a is None:return None
        need(a.get('parents')==[self.folder_id] and a.get('mimeType')=='application/json','DRIVE_DIRECT_CHILD')
        s,b=self._request('GET','/drive/v3/files/'+id+'?alt=media')
        need(s==200 and len(b)<=MAX,'DRIVE_MEDIA_UNKNOWN')
        need(self._metadata(id)==a,'DRIVE_MEDIA_METADATA_RACE');return b
    def _generate(self):
        self.folder();s,b=self._request('GET','/drive/v3/files/generateIds?count=1&space=drive')
        need(s==200,'DRIVE_ID_GENERATION');ids=json.loads(b).get('ids')
        need(isinstance(ids,list) and len(ids)==1,'DRIVE_GENERATED_COUNT');return fid(ids[0])
    def _create(self,id,record):
        self.folder();need(fid(id)!=self.folder_id,'DRIVE_CREATE_ID');raw=canonical(record);need(len(raw)<=MAX,'DRIVE_SIZE')
        metadata={'id':id,'name':'GDT-immutable-'+id+'.json','parents':[self.folder_id],'mimeType':'application/json'}
        boundary='gdt'+uuid.uuid4().hex;sep=b'--'+boundary.encode()
        body=sep+b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'+canonical(metadata)+b'\r\n'+sep+b'\r\nContent-Type: application/json\r\n\r\n'+raw+b'\r\n'+sep+b'--\r\n'
        s,_=self._request('POST','/upload/drive/v3/files?uploadType=multipart&fields=id',body,'multipart/related; boundary='+boundary)
        if s==409:return {'status':'CONFLICT_NO_AUTHORITY','sha256':None}
        need(s in (200,201),'DRIVE_CREATE_OUTCOME_UNKNOWN')
        need(self._child(id)==raw,'DRIVE_CREATE_READBACK_UNKNOWN')
        return {'status':'CREATED_READBACK_ONLY','sha256':sha(raw)}

def decode_record(raw,id,folder_id):
    d=json.loads(raw);need(canonical(d)==raw,'DRIVE_CHAIN_CANONICAL')
    need(set(d)=={'schema','id','generation','previous_id','previous_sha256','next_id','payload','payload_sha256'} and d['schema']=='GDT_DRIVE_CHAIN_V1','DRIVE_CHAIN_SCHEMA')
    need(d['id']==fid(id) and type(d['generation'])is int and d['generation']>=0 and fid(d['next_id']) not in (id,folder_id),'DRIVE_CHAIN_ID')
    need(sha(canonical(d['payload']))==d['payload_sha256'],'DRIVE_CHAIN_PAYLOAD')
    if d['generation']==0:need(d['previous_id'] is None and d['previous_sha256'] is None,'DRIVE_CHAIN_GENESIS')
    else:need(fid(d['previous_id']) not in (id,d['next_id'],folder_id) and isinstance(d['previous_sha256'],str) and re.fullmatch('[0-9a-f]{64}',d['previous_sha256']),'DRIVE_CHAIN_PREVIOUS')
    return d

def resolve(drive,anchor_id,anchor_sha,max_steps=128):
    # A trusted independent pinned anchor is a caller prerequisite, not
    # a parameter exposed by a real runtime CLI. 404 is never permission.
    need(type(max_steps)is int and 1<=max_steps<=128 and isinstance(anchor_sha,str) and re.fullmatch('[0-9a-f]{64}',anchor_sha),'DRIVE_CHAIN_BOUND')
    drive.folder();raw=drive._child(anchor_id)
    need(raw is not None and sha(raw)==anchor_sha,'DRIVE_PINNED_ANCHOR_MISSING_OR_MUTATED')
    cur=decode_record(raw,anchor_id,drive.folder_id);visited={anchor_id}
    for _ in range(max_steps):
        nxt=cur['next_id'];need(nxt not in visited,'DRIVE_CHAIN_CYCLE');nr=drive._child(nxt)
        if nr is None:return {'status':'NEXT_SLOT_UNOBSERVED_NEVER_TRANSPORT_AUTHORITY','head':cur,'head_sha256':sha(raw),'next_id':nxt,'API_authorization':False}
        nd=decode_record(nr,nxt,drive.folder_id)
        need(nd['generation']==cur['generation']+1 and nd['previous_id']==cur['id'] and nd['previous_sha256']==sha(raw),'DRIVE_CHAIN_LINK')
        cur,raw=nd,nr;visited.add(nxt)
    raise PermissionError('DRIVE_CHAIN_BOUND_REACHED')

def candidate(drive,*,anchor_id,anchor_sha,payload):
    resolved=resolve(drive,anchor_id,anchor_sha);prev=resolved['head'];slot=resolved['next_id']
    nn=drive._generate();need(nn not in (drive.folder_id,prev['id'],slot,prev.get('previous_id')),'DRIVE_NEXT_ID_REUSE')
    return {'schema':'GDT_DRIVE_CHAIN_V1','id':slot,'generation':prev['generation']+1,'previous_id':prev['id'],
            'previous_sha256':resolved['head_sha256'],'next_id':nn,'payload':payload,'payload_sha256':sha(canonical(payload))}

def immutable_create_probe(drive,*,actual_synthetic_probe_authorized=False):
    need(actual_synthetic_probe_authorized is True,'DRIVE_PROBE_EXPLICIT_REVIEW_REQUIRED');drive.folder()
    slot=drive._generate();barrier=Barrier(2);payloads=[{'lane':'SYNTHETIC_ONLY','contender':i,'nonce':uuid.uuid4().hex}for i in (1,2)]
    start=monotonic()
    def worker(p):
        barrier.wait(timeout=10);return drive._create(slot,p)
    with ThreadPoolExecutor(max_workers=2)as ex:results=list(ex.map(worker,payloads))
    need(sorted(r['status']for r in results)==['CONFLICT_NO_AUTHORITY','CREATED_READBACK_ONLY'],'DRIVE_PROBE_NO_EXCLUSIVE_WINNER')
    winner=next(i for i,r in enumerate(results)if r['status']=='CREATED_READBACK_ONLY');b=drive._child(slot)
    need(b==canonical(payloads[winner])and sha(b)==results[winner]['sha256'],'DRIVE_PROBE_FINAL_READBACK')
    age=monotonic()-start
    return {'status':'SYNTHETIC_CONFLICT_OBSERVED_ONLY','winner_count':1,'conflict_count':1,'slot':slot,'winner_sha256':sha(b),
        'elapsed_seconds':age,'within_60s':age<=60,'actual_owner_authenticated':False,'API_authorization':False}
