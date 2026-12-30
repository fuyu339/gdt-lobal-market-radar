"""Ordinary single-writer private backup. No live deployment or public output."""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib import request, parse, error
from zoneinfo import ZoneInfo
import argparse, fcntl, json, os, re, sqlite3, stat, tempfile, uuid, shutil

from deploy.macos.private_state import sqlite_snapshot, source, digest, fsync_dir
from . import hybrid_simple_drive_oauth as oauth

PREFIX = 'GDT-production-v1-'
CHUNK = 8 * 1024 * 1024
DBNAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.sqlite\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')
STAMP = re.compile(r'[0-9]{8}T[0-9]{12}Z\Z')
def need(ok, why):
    if not ok: raise ValueError(why)
def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def sha(b): return sha256(b).hexdigest()
def private(p):
    p=Path(p)
    need(p.is_absolute() and p.resolve()==p and not any(x.is_symlink() for x in (p,*p.parents)), 'PRIVATE_PATH')
    need(not any((x/'.git').is_file() or ((x/'.git').is_dir() and any((x/'.git').iterdir())) for x in (p,*p.parents)), 'PRIVATE_OUTSIDE_REPO')
    p.mkdir(mode=0o700,parents=True,exist_ok=True)
    s=p.stat()
    need(s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700,'PRIVATE_MODE')
    return p
def write(p,b):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f: f.write(b); f.flush(); os.fsync(f.fileno())
    fsync_dir(p.parent)
@contextmanager
def locked(state):
    p=state/'production.lock'
    fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600,'LOCK_MODE')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally: os.close(fd)

class LocalStore:
    """Private filesystem acceptance fixture, not proof of Drive execution."""
    def __init__(self,root): self.root=private(root)
    def names(self,prefix): return sorted(p.name for p in self.root.iterdir() if p.name.startswith(prefix))
    def get(self,name): return source(self.root/name).read_bytes()
    def put(self,name,raw):
        p=self.root/name
        if p.exists(): need(self.get(name)==raw,'IMMUTABLE_CONFLICT')
        else: write(p,raw)
    def put_text(self,name,raw):
        raw.decode('utf-8');self.put(name,raw)

class DriveStore:
    """Existing scoped OAuth, fixed private folder only, create/read/list no delete."""
    def __init__(self,credentials,expected_folder=None):
        c=oauth.read_local(Path(credentials),expected_folder)
        self.folder_id=c['folder_id']
        self.token=oauth.scoped_token(c)
        oauth.folder(self.token,self.folder_id)
    def _request(self,method,url,body=None,ctype=None,limit=CHUNK+1024*1024,timeout=120):
        headers={'Authorization':'Bearer '+self.token,'Accept':'application/json'}
        if ctype: headers['Content-Type']=ctype
        try:
            req=request.Request(url,data=body,headers=headers,method=method)
            with request.build_opener(request.ProxyHandler({}),oauth.NoRedirect()).open(req,timeout=timeout) as r:
                raw=r.read(limit+1);need(len(raw)<=limit,'DRIVE_RESPONSE_SIZE');return raw
        except error.HTTPError as e:
            with e:pass
            raise ValueError('DRIVE_HTTP_'+str(e.code)) from None
        except (error.URLError,OSError,TimeoutError): raise ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT') from None
    def storage_capacity(self):
        """Aggregate account storage headroom only; no user identity/files, no new OAuth scope.
        Official Drive v3 about.get supports existing drive.file scope.
        No quota observation is a write gate or permission to delete.
        """
        url='https://www.googleapis.com/drive/v3/about?'+parse.urlencode({'fields':'storageQuota(limit,usage)'})
        raw=self._request('GET',url,limit=4096,timeout=5)
        obj=json.loads(raw,object_pairs_hook=oauth._json_unique)
        need(type(obj) is dict and type(obj.get('storageQuota')) is dict,'DRIVE_CAPACITY_UNKNOWN')
        quota=obj['storageQuota']
        def number(x):
            if not isinstance(x,str) or re.fullmatch(r'[0-9]+',x) is None:raise ValueError('DRIVE_CAPACITY_UNKNOWN')
            return int(x)
        used=number(quota.get('usage'))
        if 'limit' not in quota:return {'status':'DRIVE_STORAGE_LIMIT_UNKNOWN','usage_bytes':used,'limit_bytes':None,'available_bytes':None}
        limit=number(quota['limit'])
        return {'status':'DRIVE_STORAGE_QUOTA_OBSERVED','usage_bytes':used,'limit_bytes':limit,'available_bytes':max(0,limit-used)}

    def _list(self,prefix,exact=False):
        need(re.fullmatch(r'[A-Za-z0-9_.-]+',prefix) and prefix.startswith(PREFIX),'DRIVE_NAME_SCOPE')
        rows=[];page=None
        while True:
            clause="name = '"+prefix+"'" if exact else "name contains '"+prefix+"'"
            q={'q':"'" + self.folder_id + "' in parents and trashed = false and "+clause,
               'fields':'nextPageToken,incompleteSearch,files(id,name,parents,trashed,shared,ownedByMe,size,sha256Checksum,mimeType)',
               'pageSize':1000,'spaces':'drive'}
            if page:q['pageToken']=page
            obj=json.loads(self._request('GET',oauth.BASE+'?'+parse.urlencode(q)))
            need(not obj.get('incompleteSearch'),'DRIVE_LIST_INCOMPLETE')
            for m in obj['files']:
                need(m['parents']==[self.folder_id] and m['shared'] is False and m['ownedByMe'] is True and m['trashed'] is False and oauth.validid(m['id']),'DRIVE_CHILD_SCOPE')
                if (m['name']==prefix if exact else m['name'].startswith(prefix)): rows.append(m)
            page=obj.get('nextPageToken')
            if not page:break
        need(len({m['name'] for m in rows})==len(rows),'DRIVE_DUPLICATE_NAME')
        return rows
    def names(self,prefix): return sorted(m['name'] for m in self._list(prefix))
    def get(self,name):
        rows=self._list(name,True);need(len(rows)==1,'DRIVE_OBJECT_NOT_FOUND')
        m=rows[0];raw=self._request('GET',oauth.BASE+'/'+m['id']+'?alt=media')
        need(len(raw)==int(m['size']) and (m.get('sha256Checksum') in (None,sha(raw))),'DRIVE_CHECKSUM')
        return raw
    def put(self,name,raw):
        return self._put(name,raw,'application/octet-stream')
    def put_text(self,name,raw):
        need(re.fullmatch(re.escape(PREFIX)+r'daily-view-[0-9]{4}-[0-9]{2}-[0-9]{2}\.zh\.txt',name),'DRIVE_PRIVATE_TEXT_SCOPE')
        raw.decode('utf-8')
        return self._put(name,raw,'text/plain')
    def _put(self,name,raw,mime):
        need(len(raw)<=CHUNK and name.startswith(PREFIX),'DRIVE_WRITE_SCOPE')
        rows=self._list(name,True)
        if rows:
            if mime=='text/plain':need(rows[0].get('mimeType')==mime,'PRIVATE_TEXT_MIME_CONFLICT')
            # Reuse only exact content-addressed private chunks when the
            # provider itself supplies matching size and SHA256. Avoid
            # downloading the same unchanged data for each later batch.
            # New writes and restore still read/verify every byte.
            k=sha(raw)
            if name in (PREFIX+'chunk-'+k,PREFIX+'recovery-chunk-'+k):
                m=rows[0];checksum=m.get('sha256Checksum')
                if checksum is not None:
                    need(checksum==k and int(m['size'])==len(raw),'IMMUTABLE_CONFLICT')
                    return
            need(self.get(name)==raw,'IMMUTABLE_CONFLICT');return
        boundary=uuid.uuid4().hex
        meta=canonical({'name':name,'parents':[self.folder_id],'mimeType':mime})
        b=boundary.encode()
        payload=b'--'+b+b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'+meta+b'\r\n--'+b+b'\r\nContent-Type: '+mime.encode('ascii')+b'\r\n\r\n'+raw+b'\r\n--'+b+b'--\r\n'
        self._request('POST','https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart',payload,'multipart/related; boundary='+boundary)
        if mime=='text/plain':
            text_rows=self._list(name,True);need(len(text_rows)==1 and text_rows[0].get('mimeType')==mime,'PRIVATE_TEXT_MIME_NOT_CONFIRMED')
        need(self.get(name)==raw,'DRIVE_WRITE_READBACK')

    def runtime_fetch(self,file_id,target,expected_sha256,expected_bytes):
        need(oauth.validid(file_id) and HEX.fullmatch(expected_sha256) and type(expected_bytes)is int and expected_bytes>0,'RUNTIME_PIN')
        target=Path(target);private(target.parent);need(not target.exists(),'RUNTIME_TARGET_EXISTS')
        q=oauth.BASE+'/'+file_id+'?'+parse.urlencode({'fields':'id,parents,trashed,shared,ownedByMe,size,sha256Checksum'})
        m=json.loads(self._request('GET',q))
        need(m.get('id')==file_id and m.get('parents')==[self.folder_id] and m.get('trashed') is False and m.get('shared') is False
             and m.get('ownedByMe') is True and int(m.get('size',-1))==expected_bytes and m.get('sha256Checksum') in (None,expected_sha256),'RUNTIME_SCOPE_OR_SIZE')
        with tempfile.TemporaryDirectory(prefix='.runtime-',dir=target.parent) as tmp:
            p=Path(tmp)/'runtime.zip';h=sha256();n=0
            try:
                req=request.Request(oauth.BASE+'/'+file_id+'?alt=media',headers={'Authorization':'Bearer '+self.token})
                fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'wb') as f,request.build_opener(request.ProxyHandler({}),oauth.NoRedirect()).open(req,timeout=120) as r:
                    while True:
                        raw=r.read(1024*1024)
                        if not raw:break
                        n+=len(raw);need(n<=expected_bytes,'RUNTIME_SIZE');h.update(raw);f.write(raw)
                    f.flush();os.fsync(f.fileno())
            except (error.URLError,OSError,TimeoutError):raise ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT') from None
            need(n==expected_bytes and h.hexdigest()==expected_sha256,'RUNTIME_HASH')
            os.link(p,target);p.unlink();fsync_dir(target.parent)
        return {'status':'RUNTIME_FETCH_OK','bytes':n,'sha256':expected_sha256}

    def runtime_upload(self,path,expected_sha256,expected_bytes,*,scratch):
        """One-time owner CLI: exact verified runtime, no overwrite or delete."""
        need(HEX.fullmatch(expected_sha256) and type(expected_bytes)is int and expected_bytes>0,'RUNTIME_PIN')
        path=Path(path);scratch=private(scratch)
        source(path)
        need(path.stat().st_size==expected_bytes and digest(path)==expected_sha256,'RUNTIME_SOURCE_PIN')
        name=PREFIX+'runtime-'+expected_sha256
        existing=self._list(name,True)
        if not existing:
            boundary=uuid.uuid4().hex.encode()
            meta=canonical({'name':name,'parents':[self.folder_id],'mimeType':'application/zip'})
            prefix=b'--'+boundary+b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'+meta+b'\r\n--'+boundary+b'\r\nContent-Type: application/zip\r\n\r\n'
            suffix=b'\r\n--'+boundary+b'--\r\n'
            h=sha256();n=0
            def payload():
                nonlocal n
                yield prefix
                with source(path).open('rb') as f:
                    while True:
                        raw=f.read(1024*1024)
                        if not raw:break
                        n+=len(raw);need(n<=expected_bytes,'RUNTIME_SOURCE_SIZE');h.update(raw);yield raw
                need(n==expected_bytes and h.hexdigest()==expected_sha256,'RUNTIME_SOURCE_CHANGED')
                yield suffix
            headers={'Authorization':'Bearer '+self.token,'Content-Type':'multipart/related; boundary='+boundary.decode(),
                     'Content-Length':str(len(prefix)+expected_bytes+len(suffix)),'Accept':'application/json'}
            try:
                req=request.Request(oauth.UPLOAD,data=payload(),headers=headers,method='POST')
                with request.build_opener(request.ProxyHandler({}),oauth.NoRedirect()).open(req,timeout=300) as r:
                    need(len(r.read(1024*1024+1))<=1024*1024,'DRIVE_UPLOAD_RECEIPT_SIZE')
            except error.HTTPError as e:
                with e:pass
                raise ValueError('DRIVE_HTTP_'+str(e.code)) from None
            except (error.URLError,OSError,TimeoutError):raise ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT') from None
        # Confirm exactly one object and read all bytes (also checks folder,
        # owner, size, and SHA), even on an existing dedup hit.
        rows=self._list(name,True);need(len(rows)==1,'RUNTIME_UPLOAD_NOT_CONFIRMED')
        file_id=rows[0]['id']
        with tempfile.TemporaryDirectory(prefix='.runtime-check-',dir=scratch) as tmp:
            self.runtime_fetch(file_id,Path(tmp)/'readback.zip',expected_sha256,expected_bytes)
        return {'status':'RUNTIME_ALREADY_EXISTS_VERIFIED' if existing else 'RUNTIME_UPLOAD_VERIFIED',
                'file_id':file_id,'bytes':expected_bytes,'sha256':expected_sha256}


def files_for(p,store):
    segments=[];h=sha256();size=0
    with source(p).open('rb') as f:
        while True:
            raw=f.read(CHUNK)
            if not raw:break
            k=sha(raw);store.put(PREFIX+'chunk-'+k,raw)
            segments.append([k,len(raw)]);size+=len(raw);h.update(raw)
    return {'bytes':size,'sha256':h.hexdigest(),'segments':segments}
def publish_locked(state,store,database,report_files=(),extra_databases=()):
    need(DBNAME.fullmatch(database),'DB_NAME')
    with tempfile.TemporaryDirectory(prefix='.backup-',dir=state) as tmp:
        p=Path(tmp)/database
        sqlite_snapshot(state/'data'/database,p)
        files={database:files_for(p,store)}
        for other in extra_databases:
            need(DBNAME.fullmatch(other) and other not in files,'DB_NAME')
            q=Path(tmp)/other;sqlite_snapshot(state/'data'/other,q);files[other]=files_for(q,store)
        for report in report_files:
            report=Path(report);need(report.is_absolute() and report.resolve()==report and report.is_relative_to(state/'reports') and report.name not in files,'REPORT_SCOPE')
            files[report.name]=files_for(report,store)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        m={'schema':'GDT_SIMPLE_BACKUP_V1','created':stamp,'database':database,'databases':[database,*extra_databases],'files':files}
        raw=canonical(m);name=PREFIX+'manifest-'+stamp+'-'+sha(raw)
        store.put(name,raw)
        return {'status':'PRIVATE_BACKUP_OK','manifest':name,'files':len(files),'bytes':sum(x['bytes'] for x in files.values())}
def publish(state,store,database,report_files=(),extra_databases=()):
    with locked(state):return publish_locked(state,store,database,report_files,extra_databases)
def latest(store,database):
    # Names contain UTC sortable generation and exact manifest hash; avoid
    # fetching all historical manifests on every daily backup.
    for name in sorted(store.names(PREFIX+'manifest-'),reverse=True):
        raw=store.get(name);m=json.loads(raw)
        need(m['schema']=='GDT_SIMPLE_BACKUP_V1' and STAMP.fullmatch(m['created']) and name==PREFIX+'manifest-'+m['created']+'-'+sha(raw),'MANIFEST_INVALID')
        need(type(m.get('databases')) is list and m['databases'] and m['database']==m['databases'][0] and len(set(m['databases']))==len(m['databases']) and all(DBNAME.fullmatch(db) and db in m['files'] for db in m['databases']),'MANIFEST_DATABASES')
        if m['database']==database:return name,m
    return None
def reconstruct(store,m,key,p):
    spec=m['files'][key];h=sha256();n=0
    chunk_prefix=spec.get('chunk_prefix',PREFIX+'chunk-')
    need(chunk_prefix in (PREFIX+'chunk-',PREFIX+'recovery-chunk-'),'MANIFEST_CHUNK_PREFIX')
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:
        for k,size in spec['segments']:
            need(HEX.fullmatch(k) and type(size)is int and 0<size<=CHUNK,'MANIFEST_SEGMENT')
            b=store.get(chunk_prefix+k)
            need(len(b)==size and sha(b)==k,'BACKUP_CHUNK_CORRUPT')
            n+=len(b);h.update(b);f.write(b)
        f.flush();os.fsync(f.fileno())
    need(n==spec['bytes'] and h.hexdigest()==spec['sha256'],'BACKUP_HASH_MISMATCH')
def integrity(p):
    source(p)
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=10)) as db:
        return db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
def day():return datetime.now(ZoneInfo('Australia/Adelaide')).date().isoformat()
def _local_snapshot_matches(root,hashes,databases):
    """False only for demonstrated missing/corrupt content; unknown I/O raises."""
    need(type(hashes) is dict and hashes and all(type(k) is str and Path(k).name==k and k not in ('.','..') and type(v) is str and HEX.fullmatch(v) for k,v in hashes.items())
         and type(databases) is list and databases and all(type(k) is str and DBNAME.fullmatch(k) and k in hashes for k in databases),'LOCAL_BACKUP_MARKER')
    try: st=root.lstat()
    except FileNotFoundError: return False
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700,'LOCAL_BACKUP_DIRECTORY')
    for k,v in hashes.items():
        p=root/k
        try:p.lstat()
        except FileNotFoundError:return False
        if digest(source(p))!=v:return False
    for k in databases:
        try:
            if not integrity(root/k):return False
        except sqlite3.DatabaseError as e:
            if getattr(e,'sqlite_errorcode',None) in (sqlite3.SQLITE_CORRUPT,sqlite3.SQLITE_NOTADB):return False
            raise
    return True

def _personal_report_ready(root,marker,day_label):
    # The Mac check date is not the cloud report's logical date. A login
    # before 08:00 can back up yesterday's generation. A valid partial
    # snapshot also cannot suppress the later completed report.
    summaries=[k for k in marker['hashes'] if k.endswith('.run-summary.json')]
    if len(summaries)!=1:return False
    report=json.loads(source(root/summaries[0]).read_bytes())
    return (report.get('day')==day_label and report.get('status')=='PRIVATE_REPORT_READY'
            and report.get('M5')=='LOCKED' and report.get('publication')=='BLOCKED_PRIVATE_ONLY')

def pull(state,store,database):
    """Mac daily backup; repair proven local damage only from verified cloud bytes."""
    need(DBNAME.fullmatch(database),'DB_NAME')
    with locked(state):
        backup=private(state/'backups'); day_label=day(); marker=backup/('day-'+day_label+'-'+database+'.json')
        damaged_marker=False; prior=None;prior_ready=False
        if marker.exists():
            m=json.loads(source(marker).read_bytes())
            need(type(m.get('directory')) is str and m['directory'].startswith('snapshot-') and STAMP.fullmatch(m['directory'][9:]),'LOCAL_BACKUP_MARKER')
            if _local_snapshot_matches(backup/m['directory'],m['hashes'],m['databases']):
                if database!='current-product.sqlite':return {'status':'ALREADY_BACKED_UP_TODAY'}
                # A complete report does not freeze its data generation:
                # same-day legitimate post-report collection can publish
                # a newer manifest while report bytes stay unchanged.
                prior_ready=_personal_report_ready(backup/m['directory'],m,day_label)
                need(type(m.get('manifest')) is str and m['manifest'].startswith(PREFIX+'manifest-'+m['directory'][9:]+'-')
                     and HEX.fullmatch(m['manifest'].rsplit('-',1)[-1]),'LOCAL_BACKUP_MARKER')
                prior=m
            else:
                damaged_marker=True
        entry=latest(store,database);need(entry is not None,'NO_CLOUD_BACKUP')
        name,m=entry
        if prior is not None:
            if name==prior['manifest']:
                return {'status':'ALREADY_BACKED_UP_TODAY' if prior_ready else 'MAC_BACKUP_AWAITING_CURRENT_REPORT'}
            # A temporarily stale remote listing is not loss or permission to
            # point the local day marker at an older generation.
            need(m['created']>prior['directory'][9:],'CLOUD_GENERATION_REGRESSED_OR_CONFLICT')
        hashes={k:v['sha256'] for k,v in m['files'].items()}
        with tempfile.TemporaryDirectory(prefix='.download-',dir=backup) as tmp:
            root=Path(tmp)
            for key in m['files']:
                need(Path(key).name==key and key not in ('.','..'),'MANIFEST_FILENAME')
                # A previously verified local generation may supply an
                # identical unchanged file. Copy, not symlink/hardlink;
                # recheck exact new manifest size and hash before promotion.
                if prior is not None and prior['hashes'].get(key)==hashes[key]:
                    old=source(backup/prior['directory']/key);new_file=root/key
                    shutil.copyfile(old,new_file);new_file.chmod(0o600)
                    need(new_file.stat().st_size==m['files'][key]['bytes'] and digest(source(new_file))==hashes[key],'LOCAL_REUSE_HASH_MISMATCH')
                    with new_file.open('r+b') as local:os.fsync(local.fileno())
                else:reconstruct(store,m,key,root/key)
            need(all(integrity(root/db) for db in m['databases']),'RESTORE_DB_INTEGRITY')
            target=backup/('snapshot-'+m['created'])
            damaged_target=False
            if target.exists():
                damaged_target=not _local_snapshot_matches(target,hashes,m['databases'])
                if damaged_target:
                    # An untracked conflict is not evidence of a corrupt backup.
                    # Only isolate a generation already pinned by a local marker
                    # that names the exact cloud manifest and expected full hashes.
                    def pins(p):
                        q=json.loads(source(p).read_bytes())
                        return q.get('directory')==target.name and q.get('manifest')==name and q.get('hashes')==hashes and q.get('databases')==m['databases']
                    need(any(pins(p) for p in backup.glob('day-*-'+database+'.json')),'EXISTING_LOCAL_CONFLICT')
            # Full immutable cloud readback and integrity checks precede any
            # local mutation. Preserve evidence under the same private root.
            if damaged_target or damaged_marker:
                quarantine=private(backup/'quarantine')
                preserved=Path(tempfile.mkdtemp(prefix='local-damage-',dir=quarantine))
                if damaged_target:os.rename(target,preserved/target.name)
                if damaged_marker:os.rename(marker,preserved/marker.name)
                fsync_dir(preserved);fsync_dir(quarantine);fsync_dir(backup)
            if not target.exists():
                os.rename(root,target);fsync_dir(backup)
            raw=canonical({'directory':target.name,'sha256':m['files'][database]['sha256'],'hashes':hashes,'databases':m['databases'],'manifest':name})
            if prior is not None:
                # Keep the original immutable daily generation and receipt.
                # A process interruption before atomic marker replace still
                # leaves the prior valid local receipt usable.
                history=private(backup/'day-marker-history')
                old=source(marker).read_bytes()
                old_path=history/(marker.stem+'-'+sha(old)+'.json')
                if not old_path.exists():write(old_path,old)
                else:need(source(old_path).read_bytes()==old,'LOCAL_BACKUP_MARKER_HISTORY')
                pending=backup/('.marker-'+uuid.uuid4().hex)
                try:
                    write(pending,raw)
                    os.replace(pending,marker);fsync_dir(backup)
                finally:
                    if pending.exists():pending.unlink()
            else:write(marker,raw)
        return {'status':'MAC_DAILY_BACKUP_OK','manifest':name}

def hydrate_locked(state,store,database,extra_databases=()):
    """Cloud fresh-runner hydrate only missing DB. Valid DB untouched; unreadable blocked."""
    need(DBNAME.fullmatch(database),'DB_NAME')
    data=private(state/'data');dest=data/database
    required=[database,*extra_databases]
    need(len(set(required))==len(required) and all(DBNAME.fullmatch(db) for db in required),'DB_NAME')
    present=[(data/db).exists() for db in required]
    need(not any(present) or all(present),'RESTORE_MIXED_GENERATION')
    if dest.exists():
        need(all(integrity(data/db) for db in required),'EXISTING_DB_INVALID_REQUIRES_RECOVERY')
        return {'status':'EXISTING_DB_VALID'}
    entry=latest(store,database)
    if entry is None:return {'status':'NO_BACKUP_NEW_DATABASE'}
    name,m=entry
    need(all(db in m['databases'] for db in required),'REQUIRED_BACKUP_DATABASE_MISSING')
    with tempfile.TemporaryDirectory(prefix='.hydrate-',dir=data) as tmp:
        root=Path(tmp)
        for db in m['databases']:
            need(DBNAME.fullmatch(db) and not (data/db).exists(),'RESTORE_MIXED_GENERATION')
            p=root/db;reconstruct(store,m,db,p);need(integrity(p),'RESTORE_DB_INTEGRITY')
        for db in m['databases']:
            p=root/db;os.link(p,data/db);p.unlink()
        fsync_dir(data)
    return {'status':'CLOUD_HYDRATE_OK','manifest':name,'recovered_without_report':bool(m.get('recovered_from'))}
def hydrate(state,store,database,extra_databases=()):
    with locked(state):return hydrate_locked(state,store,database,extra_databases)
def recover(state,store,database):
    """Cloud receiver only. Existing valid data wins; unknown I/O never corruption.
    Keep corrupt original under quarantine. Only same/later cloud manifest read.
    """
    need(DBNAME.fullmatch(database),'DB_NAME')
    with locked(state):
        data=private(state/'data');dest=data/database
        if not dest.exists():return hydrate_locked(state,store,database)
        try:
            if integrity(dest):return {'status':'VALID_CLOUD_DATA_NOT_OVERWRITTEN'}
        except sqlite3.DatabaseError as e:
            # SQLITE_CORRUPT / SQLITE_NOTADB, not busy, I/O or permissions.
            if getattr(e,'sqlite_errorcode',None) not in (sqlite3.SQLITE_CORRUPT,sqlite3.SQLITE_NOTADB):raise
        entry=latest(store,database);need(entry is not None,'NO_CLOUD_BACKUP')
        name,m=entry
        # No automatic quota rollback: secondary databases must remain valid.
        need(all(integrity(data/x) for x in m['databases'] if x!=database),'SECONDARY_DATABASE_REQUIRES_REVIEW')
        need(not any(Path(str(dest)+suffix).exists() for suffix in ('-wal','-shm','-journal')),'LIVE_OR_UNCHECKPOINTED_DATABASE')
        with tempfile.TemporaryDirectory(prefix='.recover-',dir=data) as tmp:
            p=Path(tmp)/database;reconstruct(store,m,database,p);need(integrity(p),'RESTORE_DB_INTEGRITY')
            quarantine=private(state/'quarantine')/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+database)
            os.link(dest,quarantine);fsync_dir(quarantine.parent)
            os.replace(p,dest);fsync_dir(data)
        return {'status':'CLOUD_CORRUPTION_RESTORED','manifest':name}

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['publish','pull','hydrate','recover']);p.add_argument('--state',required=True,type=Path);p.add_argument('--database',required=True);p.add_argument('--credentials',required=True,type=Path);p.add_argument('--expected-folder');p.add_argument('--report',action='append',default=[],type=Path);p.add_argument('--extra-database',action='append',default=[])
    a=p.parse_args()
    try:
        state=private(a.state);private(state/'data');private(state/'reports')
        s=DriveStore(a.credentials,a.expected_folder)
        fn={'publish':publish,'pull':pull,'hydrate':hydrate,'recover':recover}[a.command]
        print(json.dumps(fn(state,s,a.database,*([a.report,a.extra_database] if a.command=='publish' else [a.extra_database] if a.command=='hydrate' else [])),sort_keys=True))
    except Exception as e:
        # Only internal fixed codes, never provider content or paths.
        code=e.args[0] if type(e)is ValueError and len(e.args)==1 and isinstance(e.args[0],str) and re.fullmatch(r'[A-Z0-9_]+',e.args[0]) else 'PRIVATE_BACKUP_BLOCKED'
        print(json.dumps({'status':'BLOCKED','reason':code}));return 3
    return 0
if __name__=='__main__':raise SystemExit(main())
