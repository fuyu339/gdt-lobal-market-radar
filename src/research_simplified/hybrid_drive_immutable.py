"""Private folder-only immutable Drive custody prototype. No market authority.

Actual transport requires an independently approved OAuth supplier. The only
public operations are an exact synthetic contention probe and traversal from
an externally pinned chain anchor. No Drive-wide listing or sharing methods.
"""
import json,re,hashlib,urllib.request,urllib.error,urllib.parse,uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic,sleep

ROOT='https://www.googleapis.com'
MAX=2*1024*1024
FIELDS='id,parents,trashed,mimeType,version,shared,ownedByMe,capabilities(canAddChildren)'
# V2 exact content observation omits caller capabilities (not file identity)
# and requests server checksums plus the version that covers all file changes.
CHILD_FIELDS='id,name,parents,trashed,mimeType,version,shared,ownedByMe,size,md5Checksum,sha256Checksum,headRevisionId'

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
    def _observe_child(self,id,*,check,expected=None,attempts=3):
        """Exact private V2 observation with bounded GET-only visibility retry.

        A changed version or inconclusive GET discards the whole bracket. We
        do not regard nonmatching bytes as a winner; neither a retry nor a
        stable current bracket proves the historic commit/contest.
        """
        need(fid(id)!=self.folder_id,'DRIVE_CHILD_ID')
        need(callable(check) and type(attempts)is int and 1<=attempts<=3,'DRIVE_OBSERVE_BOUND')
        if expected is not None:
            need(type(expected) is tuple and len(expected) in (1,2)
                 and all(type(x)is bytes and 0<len(x)<=MAX for x in expected),'DRIVE_EXPECTED_BYTES')
        target='/drive/v3/files/'+id
        meta_path=target+'?fields='+urllib.parse.quote(CHILD_FIELDS,safe=',')
        def get(path):
            check()
            status,raw=self._request('GET',path)
            check()
            return status,raw
        def metadata():
            status,raw=get(meta_path)
            if status==404:return None
            need(status==200 and len(raw)<=MAX,'DRIVE_METADATA_UNKNOWN')
            m=json.loads(raw)
            need(type(m)is dict and m.get('id')==id and m.get('name')=='GDT-immutable-'+id+'.json'
                 and m.get('trashed')is False and m.get('shared')is False and m.get('ownedByMe')is True,
                 'DRIVE_PRIVATE_LIVE')
            need(m.get('parents')==[self.folder_id] and m.get('mimeType')=='application/json','DRIVE_DIRECT_CHILD')
            version=m.get('version');need(type(version)is str and re.fullmatch(r'[1-9][0-9]{0,18}',version),'V2_OBJECT_VERSION_UNKNOWN')
            size=m.get('size');md5=m.get('md5Checksum');digest=m.get('sha256Checksum')
            need(type(size)is str and re.fullmatch(r'(0|[1-9][0-9]{0,15})',size) and 0<int(size)<=MAX,
                 'DRIVE_CHILD_SIZE_METADATA')
            need(type(md5)is str and re.fullmatch('[0-9a-f]{32}',md5),'DRIVE_CHILD_MD5_METADATA')
            need(digest is None or (type(digest)is str and re.fullmatch('[0-9a-f]{64}',digest)),
                 'DRIVE_CHILD_SHA256_METADATA')
            revision=m.get('headRevisionId')
            need(revision is None or (type(revision)is str and 0<len(revision)<=200),'DRIVE_CHILD_REVISION_METADATA')
            # Exact requested immutable/security/content state; no response
            # capability or unrelated transient response field is authority.
            return (id,m['name'],tuple(m['parents']),m['mimeType'],m['trashed'],m['shared'],m['ownedByMe'],version,int(size),md5,digest,revision)
        counts={'read_attempts':0,'visibility_retries':0,'metadata_race_retries':0}
        last='V2_OBSERVATION_MISSING_NO_REPLAY'
        for n in range(attempts):
            counts['read_attempts']+=1
            before=metadata()
            if before is None:
                last='V2_OBSERVATION_MISSING_NO_REPLAY';counts['visibility_retries']+=int(n+1<attempts)
            else:
                status,acl_raw=get(target+'/permissions?fields=nextPageToken,permissions(type,role,deleted)&pageSize=100')
                if status==404:
                    last='V2_OBSERVATION_MISSING_NO_REPLAY';counts['visibility_retries']+=int(n+1<attempts)
                    if n+1<attempts:
                        check();sleep((0.15,0.35)[n]);check();continue
                    raise PermissionError(last)
                need(status==200 and len(acl_raw)<=MAX,'DRIVE_CHILD_PERMISSIONS_UNKNOWN')
                acl=json.loads(acl_raw);entries=acl.get('permissions')
                need(not acl.get('nextPageToken') and type(entries)is list and len(entries)==1
                     and type(entries[0])is dict and entries[0].get('role')=='owner' and entries[0].get('type')=='user'
                     and entries[0].get('deleted')is not True,'DRIVE_CHILD_OWNER_ONLY')
                status,raw=get(target+'?alt=media')
                if status==404:
                    last='V2_OBSERVATION_MISSING_NO_REPLAY';counts['visibility_retries']+=int(n+1<attempts)
                else:
                    need(status==200 and len(raw)<=MAX,'DRIVE_MEDIA_UNKNOWN')
                    # Pinned byte mismatch is not a transient metadata error.
                    # Fail closed immediately rather than hunt for a match.
                    if expected is not None:need(raw in expected,'V2_PIN_READBACK_MISMATCH')
                    after=metadata()
                    if after!=before:
                        last='DRIVE_MEDIA_METADATA_RACE';counts['metadata_race_retries']+=int(n+1<attempts)
                    else:
                        need(len(raw)==before[8] and hashlib.md5(raw,usedforsecurity=False).hexdigest()==before[9],
                             'DRIVE_CHILD_MD5_SIZE_MISMATCH')
                        need(before[10] is None or sha(raw)==before[10],'DRIVE_CHILD_SHA256_MISMATCH')
                        check()
                        return raw,before[7],dict(counts,provider_md5_verified=True,private_child_owner_only=True,
                                                 provider_sha256_verified=before[10] is not None)
            if n+1<attempts:
                check();sleep((0.15,0.35)[n]);check()
        raise PermissionError(last)
    def _generate(self):
        self.folder();s,b=self._request('GET','/drive/v3/files/generateIds?count=1&space=drive')
        need(s==200,'DRIVE_ID_GENERATION');ids=json.loads(b).get('ids')
        need(isinstance(ids,list) and len(ids)==1,'DRIVE_GENERATED_COUNT');return fid(ids[0])
    def _create(self,id,record,*,readback=None):
        self.folder();need(fid(id)!=self.folder_id,'DRIVE_CREATE_ID');raw=canonical(record);need(len(raw)<=MAX,'DRIVE_SIZE')
        metadata={'id':id,'name':'GDT-immutable-'+id+'.json','parents':[self.folder_id],'mimeType':'application/json'}
        boundary='gdt'+uuid.uuid4().hex;sep=b'--'+boundary.encode()
        body=sep+b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'+canonical(metadata)+b'\r\n'+sep+b'\r\nContent-Type: application/json\r\n\r\n'+raw+b'\r\n'+sep+b'--\r\n'
        s,_=self._request('POST','/upload/drive/v3/files?uploadType=multipart&fields=id',body,'multipart/related; boundary='+boundary)
        if s==409:return {'status':'CONFLICT_NO_AUTHORITY','sha256':None}
        need(s in (200,201),'DRIVE_CREATE_OUTCOME_UNKNOWN')
        if readback is None:
            need(self._child(id)==raw,'DRIVE_CREATE_READBACK_UNKNOWN')
            return {'status':'CREATED_READBACK_ONLY','sha256':sha(raw)}
        observed,version,diagnostic=readback(id,raw)
        need(observed==raw,'DRIVE_CREATE_READBACK_UNKNOWN')
        return {'status':'CREATED_READBACK_ONLY','sha256':sha(raw),'object_version':version,'readback_diagnostic':diagnostic}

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
