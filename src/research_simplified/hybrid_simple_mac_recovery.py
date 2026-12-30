"""Mac-assisted immutable recovery candidate; deployment/dispatch separate.

Cloud receiver runs under the same native production concurrency group.
No remote mutation of existing objects. Unknown availability never corruption.
"""
from datetime import datetime,timezone
from pathlib import Path
import argparse,json,os,re,sqlite3,subprocess,tempfile
from contextlib import closing
from . import hybrid_simple_backup as b

PROPOSAL=b.PREFIX+'recovery-proposal-'
RECOVERY_CHUNK=b.PREFIX+'recovery-chunk-'
CORRUPT={'BACKUP_CHUNK_CORRUPT','BACKUP_HASH_MISMATCH','DRIVE_CHECKSUM','DRIVE_OBJECT_NOT_FOUND','MANIFEST_SEGMENT','MANIFEST_CHUNK_PREFIX'}

def inspect(store,database,required,scratch):
    """Inspect current published manifest and actual required DBs, not just metadata."""
    entry=b.latest(store,database)
    if entry is None:return {'state':'ABSENT','manifest':None,'valid':[]},None
    name,m=entry;valid=[]
    with tempfile.TemporaryDirectory(prefix='.inspect-',dir=scratch) as t:
        for db in required:
            if db not in m['databases']:continue
            p=Path(t)/db
            try:
                b.reconstruct(store,m,db,p)
                if b.integrity(p):valid.append(db)
            except FileNotFoundError:
                # Only LocalStore missing file model, real Drive uses exact
                # complete list and DRIVE_OBJECT_NOT_FOUND rather than HTTP I/O.
                if not isinstance(store,b.LocalStore):raise
            except ValueError as e:
                if len(e.args)!=1:raise
                if e.args[0] not in CORRUPT:
                    if not (isinstance(store,b.LocalStore) and e.args[0]=='PRIVATE_DATABASE_REQUIRED' and any(not (store.root/(m['files'][db].get('chunk_prefix',b.PREFIX+'chunk-')+k)).exists() for k,_ in m['files'][db]['segments'])):raise
            except sqlite3.DatabaseError as e:
                if getattr(e,'sqlite_errorcode',None) not in (sqlite3.SQLITE_CORRUPT,sqlite3.SQLITE_NOTADB):raise
    return {'state':'VALID' if set(valid)==set(required) else 'DAMAGED','manifest':name,'valid':valid},m

def local_snapshot(state,database,required):
    root=b.private(state/'backups')
    candidates=sorted(root.glob('day-*-'+database+'.json'),reverse=True)
    b.need(bool(candidates),'MAC_NO_VALID_BACKUP')
    # No fallback to a silently older generation on corrupt newest marker.
    marker=json.loads(b.source(candidates[0]).read_bytes())
    d=marker['directory']
    b.need(type(d)is str and re.fullmatch(r'snapshot-[0-9]{8}T[0-9]{12}Z',d),'MAC_MARKER_PATH')
    b.need(all(name in marker['databases'] and name in marker['hashes'] and b.HEX.fullmatch(marker['hashes'][name]) for name in required),'MAC_REQUIRED_DATABASES')
    files={}
    for name in required:
        p=root/d/name
        b.need(b.digest(b.source(p))==marker['hashes'][name] and b.integrity(p),'MAC_BACKUP_CORRUPT')
        files[name]=p
    return marker,files

def _files_for(path,store):
    h=b.sha256();n=0;segments=[]
    with b.source(path).open('rb') as f:
        while True:
            raw=f.read(b.CHUNK)
            if not raw:break
            k=b.sha(raw);store.put(RECOVERY_CHUNK+k,raw);segments.append([k,len(raw)]);n+=len(raw);h.update(raw)
    return {'bytes':n,'sha256':h.hexdigest(),'segments':segments,'chunk_prefix':RECOVERY_CHUNK}
def stage(state,store,database,extra_databases,*,no_active_job):
    """Mac stage only after verified actual damage or absence and native idle check."""
    required=[database,*extra_databases]
    b.need(len(set(required))==len(required) and all(b.DBNAME.fullmatch(db) for db in required),'DB_NAME')
    with b.locked(state):
        observed,_=inspect(store,database,required,state)
        if observed['state']=='VALID':return {'status':'VALID_CLOUD_DATA_NOT_STAGED'}
        b.need(no_active_job() is True,'CLOUD_JOB_ACTIVE_OR_UNKNOWN')
        marker,files=local_snapshot(state,database,required)
        # Repeat the exact cloud observation before uploading. A new valid
        # generation wins; normal data is never changed by staging anyway.
        current,_=inspect(store,database,required,state)
        if current['state']=='VALID':return {'status':'VALID_CLOUD_DATA_NOT_STAGED'}
        b.need(observed==current and no_active_job() is True,'CLOUD_STATE_CHANGED_OR_BUSY')
        m={'schema':'GDT_MAC_RECOVERY_PROPOSAL_V1','observed':observed,
           'source_manifest':marker['manifest'],'database':database,'databases':required,
           'files':{k:_files_for(v,store) for k,v in files.items()}}
        b.need(all(spec['sha256']==marker['hashes'][k] for k,spec in m['files'].items()),'MAC_BACKUP_CHANGED')
        b.need(no_active_job() is True,'CLOUD_JOB_ACTIVE_OR_UNKNOWN')
        raw=b.canonical(m);name=PROPOSAL+b.sha(raw)
        store.put(name,raw)
        return {'status':'MAC_RECOVERY_STAGED','proposal':name}

def _record_missing_manifest_quota_gap(dest,proposal,source_manifest,*,at):
    """Only complete personal production backups, never a substitute for
    the lost quota ledger. Keep known debits and explicitly retain the gap.
    The ordinary collector must obtain a verified provider usage response
    before new price requests. No extra account credential or public record.
    """
    required={'current-product.sqlite','personal-quota.sqlite','daily-runs.sqlite'}
    b.need({p.name for p in dest.iterdir()}==required,'MISSING_MANIFEST_RECOVERY_SCOPE')
    prefix=b.PREFIX+'manifest-'
    b.need(type(source_manifest)is str and source_manifest.startswith(prefix),'RECOVERY_SOURCE_MANIFEST')
    stamp=source_manifest[len(prefix):].split('-',1)
    b.need(len(stamp)==2 and b.STAMP.fullmatch(stamp[0]) and b.HEX.fullmatch(stamp[1]),'RECOVERY_SOURCE_MANIFEST')
    source_at=datetime.strptime(stamp[0],'%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc)
    b.need(source_at<=at,'RECOVERY_SOURCE_MANIFEST_FUTURE')
    with closing(sqlite3.connect((dest/'current-product.sqlite').as_uri()+'?mode=ro',uri=True)) as market:
        b.need(dict(market.execute('SELECT k,v FROM identity'))=={'schema':'GDT_HYBRID_PRIVATE_CUSTODY_V1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'},'RECOVERY_MARKET_IDENTITY')
        b.need(market.execute('SELECT count(*) FROM captures').fetchone()[0]>0,'RECOVERY_MARKET_EMPTY')
    with closing(sqlite3.connect((dest/'daily-runs.sqlite').as_uri()+'?mode=ro',uri=True)) as runs:
        runs.execute('SELECT day,status FROM runs LIMIT 1').fetchall()
    with closing(sqlite3.connect(dest/'personal-quota.sqlite')) as q:
        q.execute('PRAGMA synchronous=FULL')
        known=q.execute('SELECT id,start_utc,kind,outcome FROM debits ORDER BY id').fetchall()
        b.need(all(datetime.fromisoformat(v[1]).tzinfo is not None and datetime.fromisoformat(v[1])<=at for v in known),'RECOVERY_QUOTA_CLOCK')
        with q:
            q.execute('CREATE TABLE IF NOT EXISTS quota_recovery_gap(proposal TEXT PRIMARY KEY,source_manifest TEXT NOT NULL,recorded_utc TEXT NOT NULL,known_debits INTEGER NOT NULL,state TEXT NOT NULL,verified_receipt TEXT)')
            q.execute('INSERT INTO quota_recovery_gap VALUES(?,?,?,?,?,NULL)',(proposal,source_manifest,at.isoformat(),len(known),'AWAITING_PROVIDER_USAGE'))
        b.need(q.execute('SELECT id,start_utc,kind,outcome FROM debits ORDER BY id').fetchall()==known,'RECOVERY_KNOWN_DEBITS_CHANGED')

def receive(state,store,proposal,database,extra_databases):
    """Cloud-only, caller's workflow shares native production concurrency group.
    Preserve current valid DBs. Never roll back quota or day ledger to older
    bytes: damaged secondary requires exact latest-manifest hash match.
    """
    required=[database,*extra_databases]
    b.need(len(set(required))==len(required) and all(b.DBNAME.fullmatch(db) for db in required),'DB_NAME')
    b.need(type(proposal)is str and proposal.startswith(PROPOSAL) and b.HEX.fullmatch(proposal[len(PROPOSAL):]),'RECOVERY_PROPOSAL_NAME')
    with b.locked(state):
        # Receiver is a fresh cloud job; refuse any existing local DB.
        data=b.private(state/'data')
        b.need(not any((data/db).exists() for db in required),'EXISTING_LOCAL_REQUIRES_NORMAL_RECOVERY')
        current,current_m=inspect(store,database,required,state)
        if current['state']=='VALID':return {'status':'VALID_CLOUD_DATA_NOT_OVERWRITTEN'}
        raw=store.get(proposal);m=json.loads(raw)
        b.need(proposal==PROPOSAL+b.sha(raw) and m['schema']=='GDT_MAC_RECOVERY_PROPOSAL_V1'
               and m['database']==database and m['databases']==required and set(m['files'])==set(required),'RECOVERY_PROPOSAL_INVALID')
        b.need(current==m['observed'],'CLOUD_STATE_CHANGED')
        # When the entire production manifest is conclusively absent, recover
        # the checked personal backup without pretending that lost quota
        # history was restored. Other domains and known damaged secondary
        # ledgers continue to require exact digest parity.
        missing=current_m is None
        if missing:
            b.need(current['state']=='ABSENT' and required==['current-product.sqlite','personal-quota.sqlite','daily-runs.sqlite'],'PROVIDER_QUOTA_REVERIFICATION_REQUIRED')
        result_files={}
        with tempfile.TemporaryDirectory(prefix='.recover-',dir=state) as tmp:
            for db in required:
                if db in current['valid']:
                    chosen=current_m['files'][db]
                else:
                    chosen=m['files'][db]
                    b.need(chosen.get('chunk_prefix')==RECOVERY_CHUNK,'RECOVERY_CHUNK_PREFIX')
                    if db!=database and not missing:
                        b.need(db in current_m['files'] and chosen['sha256']==current_m['files'][db]['sha256'],'PROVIDER_QUOTA_REVERIFICATION_REQUIRED')
                p=Path(tmp)/db
                b.reconstruct(store,{'files':{db:chosen}},db,p)
                b.need(b.integrity(p),'RECOVERY_DB_INTEGRITY')
                result_files[db]=chosen
            if missing:
                _record_missing_manifest_quota_gap(Path(tmp),proposal,m['source_manifest'],at=datetime.now(timezone.utc))
                q=Path(tmp)/'personal-quota.sqlite'
                b.need(b.integrity(q),'RECOVERY_QUOTA_INTEGRITY')
                result_files['personal-quota.sqlite']=b.files_for(q,store)
            # Reconfirm current manifest before committing the new immutable
            # recovery manifest; production framework holds native group.
            second,_=inspect(store,database,required,state)
            b.need(second==current,'CLOUD_STATE_CHANGED')
            stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            manifest={'schema':'GDT_SIMPLE_BACKUP_V1','created':stamp,'database':database,'databases':required,
                      'files':result_files,'recovered_from':proposal}
            if missing:manifest['quota_history_gap']='UNRECONSTRUCTED_REQUIRES_PROVIDER_USAGE'
            payload=b.canonical(manifest);name=b.PREFIX+'manifest-'+stamp+'-'+b.sha(payload)
            store.put(name,payload)
        return {'status':'CLOUD_RECOVERY_COMMITTED','manifest':name,'quota_rollback':None if missing else False,'quota_history_gap':missing}

def receive_latest(state,store,database,extra_databases):
    """Resolve candidate privately: public workflow input carries only a boolean.
    Never expose the private proposal name or manifest hash in hosted logs.
    Caller must run in the normal production concurrency group.
    """
    required=[database,*extra_databases]
    current,_=inspect(store,database,required,state)
    if current['state']=='VALID':
        return {'status':'VALID_CLOUD_DATA_NOT_OVERWRITTEN'}
    candidates=[]
    for name in store.names(PROPOSAL):
        b.need(name.startswith(PROPOSAL) and b.HEX.fullmatch(name[len(PROPOSAL):]),'RECOVERY_PROPOSAL_NAME')
        raw=store.get(name);obj=json.loads(raw)
        b.need(name==PROPOSAL+b.sha(raw) and obj.get('schema')=='GDT_MAC_RECOVERY_PROPOSAL_V1','RECOVERY_PROPOSAL_INVALID')
        if obj.get('database')!=database or obj.get('databases')!=required or obj.get('observed')!=current:
            continue
        source_manifest=obj.get('source_manifest')
        b.need(type(source_manifest)is str and source_manifest.startswith(b.PREFIX+'manifest-'),'RECOVERY_SOURCE_MANIFEST')
        candidates.append((source_manifest,name))
    b.need(bool(candidates),'NO_MATCHING_PRIVATE_RECOVERY_PROPOSAL')
    candidates.sort(reverse=True)
    b.need(len(candidates)==1 or candidates[0][0]!=candidates[1][0],'AMBIGUOUS_RECOVERY_PROPOSAL')
    return receive(state,store,candidates[0][1],database,extra_databases)

def cloud_receive_and_run(state,store,credential_getter,*,run_daily=None):
    """Same cloud job commits a verified recovery then re-runs ordinary daily.
    If newer valid cloud data wins, daily idempotence remains in force.
    """
    from . import hybrid_personal_daily as d
    state=b.private(state)
    received=receive_latest(state,store,d.DATA,d.EXTRA)
    if run_daily is None:run_daily=d.run_expanded
    result=run_daily(state,store,credential_getter)
    return {'status':result['status'],'recovery_status':received['status'],'M5':'LOCKED',
            'publication':'BLOCKED_PRIVATE_ONLY'}

def idle_native(repository,workflow,*,gh_executable="gh"):
    """Read-only native job status; errors/unknown abort. Never dispatch."""
    b.need(type(repository)is str and re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repository),'REPO_NAME')
    b.need(type(workflow)is str and re.fullmatch(r'[A-Za-z0-9_.-]+\.yml',workflow),'WORKFLOW_NAME')
    for status in ('queued','in_progress','requested','waiting','pending'):
        r=subprocess.run([gh_executable,'api',f'repos/{repository}/actions/workflows/{workflow}/runs?status={status}&per_page=1'],capture_output=True,timeout=30)
        b.need(r.returncode==0,'CLOUD_JOB_STATUS_UNKNOWN')
        obj=json.loads(r.stdout)
        b.need(type(obj.get('total_count'))is int and obj['total_count']>=0,'CLOUD_JOB_STATUS_UNKNOWN')
        if obj['total_count']>0:return False
    return True

def dispatch_recovery(repository,workflow,*,gh_executable="gh"):
    """One ordinary native dispatch, with no private identifiers in inputs."""
    b.need(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repository)
           and re.fullmatch(r'[A-Za-z0-9_.-]+\.yml',workflow),'WORKFLOW_NAME')
    result=subprocess.run([gh_executable,'workflow','run',workflow,'--repo',repository,'--ref','main',
                           '-f','recover_private=true','-f','initial_seed=false'],
                          capture_output=True,timeout=30)
    b.need(result.returncode==0,'RECOVERY_DISPATCH_UNKNOWN')
    return True

def normal_daily_failed(repository,workflow,*,gh_executable="gh"):
    """Definite failure/timeout in today's latest substantive main daily job.

    Skip the inactive seasonal schedule; never treat manual cancellation,
    unavailable API, or an unknown job as a restart authorization.
    """
    b.need(type(repository)is str and re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repository)
           and type(workflow)is str and re.fullmatch(r'[A-Za-z0-9_.-]+\.yml',workflow),'WORKFLOW_NAME')
    def get(route):
        r=subprocess.run([gh_executable,'api',route],capture_output=True,timeout=30)
        b.need(r.returncode==0,'CLOUD_JOB_STATUS_UNKNOWN')
        return json.loads(r.stdout)
    runs=get(f'repos/{repository}/actions/workflows/{workflow}/runs?branch=main&status=completed&per_page=10')
    b.need(type(runs.get('workflow_runs'))is list,'CLOUD_JOB_STATUS_UNKNOWN')
    for run in runs['workflow_runs']:
        b.need(type(run.get('id'))is int and run.get('head_branch')=='main'
               and run.get('status')=='completed','CLOUD_JOB_STATUS_UNKNOWN')
        started=datetime.fromisoformat(run['created_at'].replace('Z','+00:00')).astimezone(b.ZoneInfo('Australia/Adelaide')).date().isoformat()
        if started!=b.day():return False
        jobs=get(f"repos/{repository}/actions/runs/{run['id']}/jobs?per_page=100")
        b.need(type(jobs.get('jobs'))is list and jobs.get('total_count')==len(jobs['jobs']),'CLOUD_JOB_STATUS_UNKNOWN')
        private=[j for j in jobs['jobs'] if j.get('name')=='private']
        b.need(len(private)==1,'CLOUD_JOB_STATUS_UNKNOWN')
        j=private[0];conclusion=j.get('conclusion')
        steps=[x for x in j.get('steps',[]) if x.get('name')=='Run private daily scan and backup']
        if conclusion=='skipped' or (conclusion=='success' and len(steps)==1 and steps[0].get('conclusion')=='skipped'):
            continue
        if conclusion in ('failure','timed_out'):return True
        if conclusion in ('success','cancelled','neutral','action_required'):return False
        raise ValueError('CLOUD_JOB_STATUS_UNKNOWN')
    return False

def dispatch_normal(repository,workflow,*,gh_executable="gh"):
    """Restart the normal daily entry only; never seed or recover."""
    b.need(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repository)
           and re.fullmatch(r'[A-Za-z0-9_.-]+\.yml',workflow),'WORKFLOW_NAME')
    r=subprocess.run([gh_executable,'workflow','run',workflow,'--repo',repository,'--ref','main',
                      '-f','recover_private=false','-f','initial_seed=false'],capture_output=True,timeout=30)
    b.need(r.returncode==0,'NORMAL_RESTART_UNKNOWN');return True

def metadata_damage(store,database,required):
    """Cheap same-day health probe: manifest + exact cloud chunk metadata.
    Never repeats a completed local backup's data download; suspicious
    metadata must be independently read and checked before recovery.
    """
    entry=b.latest(store,database)
    if entry is None:return True
    _,m=entry
    for db in required:
        if db not in m['databases']:return True
        spec=m['files'][db];prefix=spec.get('chunk_prefix',b.PREFIX+'chunk-')
        b.need(prefix in (b.PREFIX+'chunk-',RECOVERY_CHUNK),'MANIFEST_CHUNK_PREFIX')
        for k,size in spec['segments']:
            b.need(b.HEX.fullmatch(k) and type(size)is int and 0<size<=b.CHUNK,'MANIFEST_SEGMENT')
            if isinstance(store,b.DriveStore):
                rows=store._list(prefix+k,True)
                if not rows:return True
                item=rows[0]
                if int(item['size'])!=size or item.get('sha256Checksum') not in (None,k):return True
            elif isinstance(store,b.LocalStore):
                path=store.root/(prefix+k)
                if not path.exists() or path.stat().st_size!=size:return True
            else:raise ValueError('CLOUD_METADATA_STATUS_UNKNOWN')
    return False

def _normal_restart(state,*,no_active_job,restart):
    b.need(no_active_job() is True,'CLOUD_JOB_ACTIVE_OR_UNKNOWN')
    with b.locked(state):
        receipts=b.private(state/'recovery-dispatch')
        mark=receipts/('normal-'+b.day()+'.intent')
        if mark.exists():return {'status':'NORMAL_RESTART_ALREADY_REQUESTED_OR_UNKNOWN'}
        b.write(mark,b.canonical({'schema':'GDT_MAC_NORMAL_RESTART_INTENT_V1',
                                  'created':datetime.now(timezone.utc).isoformat()}))
        b.need(restart() is True,'NORMAL_RESTART_UNKNOWN')
        return {'status':'MAC_NORMAL_RESTART_ACCEPTED'}

def mac_backup_or_assist(state,store,database,extra_databases,*,no_active_job,dispatch,normal_failed=lambda:False,restart=None):
    """One daily local backup; native failure -> normal restart if DB valid.
    Recovery staging only follows independently verified damage/absence.
    Unknown transport or native job state never triggers either action.
    """
    state=b.private(state);backup=None
    try:
        backup=b.pull(state,store,database)
    except (ValueError,FileNotFoundError,sqlite3.DatabaseError):
        pass
    failed=normal_failed()
    b.need(type(failed)is bool,'CLOUD_JOB_STATUS_UNKNOWN')
    suspicious=backup is None or (backup['status'] in ('ALREADY_BACKED_UP_TODAY','MAC_BACKUP_AWAITING_CURRENT_REPORT') and metadata_damage(store,database,[database,*extra_databases]))
    if not suspicious and not failed:return backup
    # Normal job status by itself is never proof of corrupted cloud DB.
    observed,_=inspect(store,database,[database,*extra_databases],state)
    if observed['state']=='VALID':
        if failed:
            b.need(callable(restart),'NORMAL_RESTART_CALLBACK_REQUIRED')
            return _normal_restart(state,no_active_job=no_active_job,restart=restart)
        return backup or {'status':'VALID_CLOUD_DATA_NOT_STAGED'}
    out=stage(state,store,database,extra_databases,no_active_job=no_active_job)
    if out['status']!='MAC_RECOVERY_STAGED':return out
    with b.locked(state):
        b.need(no_active_job() is True,'CLOUD_JOB_ACTIVE_OR_UNKNOWN')
        receipts=b.private(state/'recovery-dispatch')
        name=out['proposal']
        b.need(name.startswith(PROPOSAL) and b.HEX.fullmatch(name[len(PROPOSAL):]),'RECOVERY_PROPOSAL_NAME')
        mark=receipts/(name+'.intent')
        if mark.exists():return {'status':'RECOVERY_ALREADY_REQUESTED_OR_UNKNOWN'}
        b.write(mark,b.canonical({'schema':'GDT_MAC_RECOVERY_DISPATCH_INTENT_V1',
                                  'created':datetime.now(timezone.utc).isoformat()}))
        b.need(dispatch() is True,'RECOVERY_DISPATCH_UNKNOWN')
        return {'status':'MAC_RECOVERY_DISPATCH_ACCEPTED'}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['stage','receive','assist']);p.add_argument('--state',required=True,type=Path);p.add_argument('--credentials',required=True,type=Path);p.add_argument('--expected-folder',required=True)
    p.add_argument('--database',required=True);p.add_argument('--extra-database',action='append',default=[]);p.add_argument('--repo');p.add_argument('--workflow');p.add_argument('--proposal');p.add_argument('--gh',type=Path)
    a=p.parse_args()
    try:
        state=b.private(a.state);store=b.DriveStore(a.credentials,a.expected_folder)
        if a.mode in ('stage','assist') and a.gh is not None:
            b.need(a.gh.is_absolute() and a.gh.is_file() and os.access(a.gh,os.X_OK),'GH_EXECUTABLE_REQUIRED')
        gh=str(a.gh) if a.gh is not None else 'gh'
        if a.mode=='stage':out=stage(state,store,a.database,a.extra_database,no_active_job=lambda:idle_native(a.repo,a.workflow,gh_executable=gh))
        elif a.mode=='assist':
            out=mac_backup_or_assist(state,store,a.database,a.extra_database,
                 no_active_job=lambda:idle_native(a.repo,a.workflow,gh_executable=gh),
                 dispatch=lambda:dispatch_recovery(a.repo,a.workflow,gh_executable=gh),
                 normal_failed=lambda:normal_daily_failed(a.repo,a.workflow,gh_executable=gh),
                 restart=lambda:dispatch_normal(a.repo,a.workflow,gh_executable=gh))
        else:out=receive(state,store,a.proposal,a.database,a.extra_database)
        print(json.dumps({'status':out['status']} if a.mode=='assist' else out,sort_keys=True));return 0
    except Exception as e:
        code=e.args[0] if type(e)is ValueError and len(e.args)==1 and type(e.args[0])is str and re.fullmatch(r'[A-Z0-9_]+',e.args[0]) else 'RECOVERY_BLOCKED'
        print(json.dumps({'status':'BLOCKED','reason':code}));return 3
if __name__=='__main__':raise SystemExit(main())
