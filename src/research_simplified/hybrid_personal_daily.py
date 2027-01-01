"""Ordinary private daily candidate. No remote activation or public publication."""
from contextlib import contextmanager,closing
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import argparse,fcntl,json,os,sqlite3,stat,uuid,tempfile,shutil,time,resource,sys
from . import hybrid_simple_backup as backup
from . import hybrid_personal_core as core
from . import hybrid_phase_segmented_archive_v2 as segments
from src.collectors import hybrid_personal_collector as collector
from src.collectors.hybrid_twelve_current import _cloud_secret
UTC=timezone.utc
ADELAIDE=ZoneInfo('Australia/Adelaide')
DATA='current-product.sqlite'
EXTRA=('personal-quota.sqlite','daily-runs.sqlite')
ASSETS=('G18','G19')

def schedule_eligible(now,schedule):
    """Select exactly one of the summer/winter UTC schedules; delayed runs allowed."""
    if now.tzinfo is None:raise ValueError('CLOCK_REQUIRED')
    local=now.astimezone(ADELAIDE)
    start=local.replace(hour=8,minute=0,second=0,microsecond=0).astimezone(UTC)
    return schedule==f'{start.minute} {start.hour} * * *'
# Adelaide offsets have a half-hour component. Nominal 08:00 local is 21:30/22:30 UTC.
def _stamp(now):return now.astimezone(ADELAIDE).date().isoformat()

@contextmanager
def daily_lock(state):
    fd=os.open(state/'daily.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1:
            raise ValueError('DAILY_LOCK_MODE')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)

def _day_db(data):
    p=data/EXTRA[-1]
    if not p.exists():os.close(os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600))
    backup.source(p)
    db=sqlite3.connect(p,timeout=5)
    db.execute('PRAGMA synchronous=FULL')
    db.execute('CREATE TABLE IF NOT EXISTS runs(day TEXT PRIMARY KEY,status TEXT NOT NULL)')
    db.commit()
    return db

def _set(data,day,status):
    with closing(_day_db(data)) as db:
        with db:db.execute('INSERT INTO runs VALUES(?,?) ON CONFLICT(day) DO UPDATE SET status=excluded.status',(day,status))

def _get(data,day):
    with closing(_day_db(data)) as db:
        row=db.execute('SELECT status FROM runs WHERE day=?',(day,)).fetchone()
        return None if row is None else row[0]

def archive_for_backup(output,report):
    """Preserve original receipt and exact V2 logical file reconstruction in backup."""
    destination=output.with_name(output.name+'-v2')
    pin=report['private_report_receipt_sha256']
    result=segments.archive(output,destination,source_receipt_sha256=pin,synthetic=False,**({'compress':True} if os.getenv('GDT_PRIVATE_REPORT_COMPRESS')=='true' else {}))
    verified=segments.verified_files(destination,manifest_sha256=result['manifest_sha256'],source_receipt_sha256=pin,synthetic=False)
    files=[x['path'] for x in verified]
    external=output.with_name(output.name+'-v2-pin.json')
    backup.write(external,backup.canonical({'schema':'GDT_PERSONAL_DAILY_V2_BACKUP_PIN','manifest_sha256':result['manifest_sha256'],'source_receipt_sha256':pin,'segment_count':result['segment_count']}))
    return files+[external]

def restore_v2_from_snapshot(snapshot,destination):
    """After Mac/host local backup pull: materialize bounded files in private directory."""
    snapshot=backup.private(Path(snapshot));destination=Path(destination)
    if destination.exists() or destination.parent.resolve()!=destination.parent:raise ValueError('V2_RESTORE_DESTINATION')
    pins=list(snapshot.glob('*-v2-pin.json'))
    if len(pins)!=1:raise ValueError('V2_RESTORE_PIN_COUNT')
    pin=json.loads(backup.source(pins[0]).read_bytes())
    if pin.get('schema')!='GDT_PERSONAL_DAILY_V2_BACKUP_PIN' or type(pin.get('segment_count')) is not int or not 1<=pin['segment_count']<=512:raise ValueError('V2_RESTORE_PIN')
    destination.mkdir(mode=0o700)
    for name in ('manifest.json',*(f'{i:04d}.seg' for i in range(pin['segment_count']))):
        part=backup.source(snapshot/name)
        if part.stat().st_size>segments.SEGMENT:raise ValueError('V2_RESTORE_PHYSICAL_LIMIT')
        raw=part.read_bytes()
        if len(raw)>segments.SEGMENT:raise ValueError('V2_RESTORE_PHYSICAL_LIMIT')
        backup.write(destination/name,raw)
    return segments.verify(destination,manifest_sha256=pin['manifest_sha256'],source_receipt_sha256=pin['source_receipt_sha256'],synthetic=False)

def _readable_committed_view(store,day,*,expected_manifest=None,local_file=None,allow_legacy=False):
    from .hybrid_private_daily_view import publish_committed_view
    try:
        entry=backup.latest(store,DATA)
        if entry is None or (expected_manifest is not None and entry[0]!=expected_manifest):
            return {'status':'PRIVATE_DAILY_VIEW_COMMITTED_MANIFEST_UNKNOWN'}
        result=publish_committed_view(store,entry[1],day,local_file=local_file)
        if allow_legacy and result.get('status')=='PRIVATE_DAILY_VIEW_NOT_AVAILABLE_IN_COMMITTED_BACKUP':
            from .hybrid_legacy_daily_view import publish_legacy_same_day_view
            return publish_legacy_same_day_view(store,entry[0],entry[1],day)
        return result
    except (ValueError,OSError,sqlite3.Error,KeyError,TypeError,AttributeError):
        return {'status':'PRIVATE_DAILY_VIEW_UNAVAILABLE_BACKUP_PRESERVED'}

def _resume_committed_expansion(state,store,data,reports,day,hydrate,credential_getter,registered,capture):
    """Only pending metadata/authorized first reads; reuse exact committed report."""
    from .hybrid_personal_expansion_after_report import advance
    entry=backup.latest(store,DATA)
    if entry is None or (hydrate.get('manifest') is not None and entry[0]!=hydrate['manifest']):
        raise ValueError('RESUME_GENERATION_CHANGED')
    name,manifest=entry
    if manifest.get('recovered_from') or manifest['databases']!=[DATA,*EXTRA]:
        raise ValueError('RESUME_HEALTHY_REPORT_REQUIRED')
    existing=[k for k in manifest['files'] if k not in manifest['databases']]
    summaries=[k for k in existing if k.endswith('.run-summary.json')]
    if len(summaries)!=1 or len(existing)<2:
        raise ValueError('RESUME_HEALTHY_REPORT_REQUIRED')
    with tempfile.TemporaryDirectory(prefix='resume-report-',dir=reports) as tmp:
        saved=Path(tmp);files=[]
        for key in existing:
            if Path(key).name!=key or key in ('.','..'):raise ValueError('RESUME_REPORT_NAME')
            target=saved/key;backup.reconstruct(store,manifest,key,target);files.append(target)
        summary=json.loads(backup.source(saved/summaries[0]).read_bytes())
        if (summary.get('day'),summary.get('status'),summary.get('M5'),summary.get('publication'))!=(day,'PRIVATE_REPORT_READY','LOCKED','BLOCKED_PRIVATE_ONLY'):
            raise ValueError('RESUME_WRONG_REPORT')
        # A reused local state may not match the independently persisted DB.
        if hydrate['status']=='EXISTING_DB_VALID':
            with backup.locked(state):
                for db in (DATA,*EXTRA):
                    remote=saved/('remote-'+db);backup.reconstruct(store,manifest,db,remote)
                    with closing(sqlite3.connect(remote.as_uri()+'?mode=ro',uri=True)) as left,closing(sqlite3.connect((data/db).as_uri()+'?mode=ro',uri=True)) as right:
                        from itertools import zip_longest
                        if any(a!=b for a,b in zip_longest(left.iterdump(),right.iterdump())):
                            raise ValueError('RESUME_LOCAL_GENERATION_UNCERTAIN')
        if backup.latest(store,DATA)[0]!=name:raise ValueError('RESUME_GENERATION_CHANGED')
        return advance(state,store,data,files,credential_getter,registered,capture,database=DATA,extra_databases=EXTRA)


def run(state,store,credential_getter,*,allow_new=False,now=None,capture=collector.collect,scan=core.run,archive_report=archive_for_backup,assets=ASSETS,enable_registered_expansion=False,advance_registered_expansion=False,report_committed=None,private_mail=None,enable_treasury_reference=False,core_workers=1):
    """Hydrate, collect, calculate and backup once, preserving quota on partial failure.

    Only GitHub's single production concurrency group may call cloud mode.
    Local daily lock covers this sequence; shared production.lock covers DB mutations.
    """
    if type(core_workers)is not int or core_workers not in (1,2):raise ValueError("PERSONAL_CORE_WORKERS")
    now=now or datetime.now(UTC)
    if advance_registered_expansion or enable_registered_expansion:
        original_getter=credential_getter
        cached=[]
        def credential_getter():
            if not cached:cached.append(original_getter())
            return cached[0]
    state=backup.private(Path(state));data=backup.private(state/'data');reports=backup.private(state/'reports')
    day=_stamp(now)
    result={'status':'NOT_RUN','day':day,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','capture':None,'report':None,'backup':None}
    with daily_lock(state):
        hydrate_started=time.perf_counter()
        disk_before=shutil.disk_usage(state).free
        h=backup.hydrate(state,store,DATA,extra_databases=EXTRA)
        hydrated=time.perf_counter()
        result['hydrate']=h['status']
        if h['status']=='NO_BACKUP_NEW_DATABASE' and not allow_new:raise ValueError('INITIAL_STATE_REQUIRES_EXPLICIT_SEED')
        # Do not mark complete before existing persisted data has been recovered.
        registered=None;capture_opts={}
        if enable_registered_expansion:
            from src.collectors import hybrid_personal_expansion_rights as rights
            try:
                registered=rights.private_registration(store,now)
                result['expansion_registration']='REGISTERED' if registered else 'UNREGISTERED'
            except (ValueError,OSError,KeyError,TypeError):
                result['expansion_registration']='BLOCKED_INVALID_OR_UNAVAILABLE'
            if registered is not None:capture_opts['registered_expansion']=registered
        if h['status'] in ('CLOUD_HYDRATE_OK','EXISTING_DB_VALID') and not h.get('recovered_without_report') and _get(data,day)=='READY_WITH_REPORT':
            result['status']='ALREADY_COMPLETE_CLOUD_BACKUP'
            result['daily_view']=_readable_committed_view(store,day,expected_manifest=h.get('manifest'),allow_legacy=True)
            if private_mail is not None:
                try:result['private_mail']=private_mail(day)
                except Exception:result['private_mail']=['MAIL_BLOCKED_REPORT_PRESERVED']
            if advance_registered_expansion:
                try:result['after_report_expansion']=_resume_committed_expansion(state,store,data,reports,day,h,credential_getter,registered,capture)
                except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):result['after_report_expansion']={'status':'OPTIONAL_EXPANSION_BLOCKED_REPORT_PRESERVED'}
            return result
        capture_started=time.perf_counter()
        outcome=capture(data,assets=assets,credential_getter=credential_getter,lock_path=state/'production.lock',**capture_opts)
        captured=time.perf_counter()
        admitted=tuple(outcome.get('expansion_assets',())) if registered else ()
        if registered is not None and outcome['status'] in ('PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL') and any(scope.get('incremental') is True for scope in registered[0]['scopes'].values()):
            # Existing FX daily first, then registered previously captured
            # crypto UTC increment. First new crypto pages remain after-report.
            try:
                cr=capture(data,assets=assets,credential_getter=credential_getter,lock_path=state/'production.lock',registered_expansion=registered,crypto_price=True,crypto_incremental=True)
                result['crypto_incremental']={k:cr.get(k) for k in ('status','actual_requests','confirmed_http_200')}
                if cr['status']=='CRYPTO_INCREMENTAL_CAPTURED':admitted=tuple(dict.fromkeys((*admitted,*cr.get('expansion_assets',()))))
            except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):result['crypto_incremental']={'status':'BLOCKED_PREVIOUS_SNAPSHOT_RETAINED'}

        if enable_registered_expansion:
            from src.collectors import hybrid_personal_expansion_rights as rights
            result['expansion_coverage']={'admitted':list(admitted),'not_run':sorted(set(rights.ASSETS)-set(admitted))}
            from src.collectors.hybrid_personal_catalog import coverage
            try:
                with closing(sqlite3.connect((data/EXTRA[0]).as_uri()+'?mode=ro',uri=True)) as q:
                    present=q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='expansion_metadata'").fetchone()
                    metadata=dict(q.execute('SELECT asset,status FROM expansion_metadata')) if present else {}
            except sqlite3.Error:metadata={}
            result['catalog_coverage']=coverage(tuple(assets)+admitted,metadata)
            from src.collectors.hybrid_personal_crypto import ASSETS as CRYPTO_ASSETS
            # Private data status only, never promote a UTC source to FX.
            with closing(sqlite3.connect((data/DATA).as_uri()+'?mode=ro',uri=True)) as db:
                present=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crypto_first_reads'").fetchone()
                result['crypto_first_read_pending_admission']=[{'asset':a,'period':p,'status':s,'valid_rows':len(json.loads(rows)) if rows is not None else 0,'admitted_for_current_scan':a in admitted} for a,p,s,rows in db.execute('SELECT asset,period,status,rows_json FROM crypto_first_reads ORDER BY asset,period') if a in CRYPTO_ASSETS] if present else []

        if enable_treasury_reference and outcome['status'] in ('PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL'):
            # Existing Treasury source matrix permits attributed reference
            # only. Optional fixed 5s request, never core gate or ranks.
            try:
                from src.collectors import hybrid_personal_treasury_reference as treasury
                result['reference_context']=treasury.run(data,now,lock_path=state/'production.lock')
            except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):
                result['reference_context']={'status':'REFERENCE_UNAVAILABLE_REPORT_PRESERVED','actual_market_ohlc':False}
        scan_assets=tuple(assets)+admitted
        result['capture']={k:outcome.get(k) for k in ('status','actual_requests','confirmed_http_200','db_integrity','deferred_pages')}
        result['capture'].update({k:outcome[k] for k in ('quota_history_gap','quota_recovery_state','network_diagnostic') if k in outcome})
        result['capture']['scope_statuses']=[{k:page.get(k) for k in ('asset','period','status')} for page in outcome.get('pages',())]
        if not (data/DATA).exists() or not (data/EXTRA[0]).exists():
            raise ValueError('CAPTURE_STATE_MISSING')
        # Status DB is also backed up. A report failure must not discard completed capture/debits.
        output=reports/(day+'-'+uuid.uuid4().hex)
        report_files=[];compact_view=None
        scan_started=time.perf_counter();scan_elapsed=None;archive_elapsed=None
        try:
            scan_opts={'registered_expansion':registered} if admitted else {}
            # The actual default production callable accepts the immutable
            # run-day independently of its later analysis time. Legacy
            # injected test/research callables keep their existing ABI.
            if scan is core.run:
                scan_opts['report_day']=day
                if enable_registered_expansion and os.getenv('GDT_ENABLE_HISTORY_V2')=='true':scan_opts['private_history_store']=store
            if core_workers==2:scan_opts['workers']=2
            from .hybrid_private_broker_context import load_store
            broker_clock=datetime.now(UTC);bc=load_store(store,now=broker_clock)
            result['broker_reference_status']=bc[0]
            if bc[0]!='OWNER_BROKER_CONTEXT_MISSING':scan_opts.update(broker_context=bc,analysis_at=broker_clock)
            if result.get('reference_context',{}).get('kind')=='REFERENCE_ONLY':scan_opts['reference_context']=result['reference_context']
            from .hybrid_personal_formal_v2 import stage_store
            with stage_store(state,store) as (formal_status,formal_directory):
                if formal_status!='FORMAL_V2_EVIDENCE_NOT_REGISTERED':
                    scan_opts.update(formal_v2_input_status=formal_status,formal_v2_directory=formal_directory)
                if formal_directory is not None:
                    # Existing private daily-runs SQLite already participates
                    # in the ordinary backup. A missing/corrupt checkpoint may
                    # block formal A, never the ordinary B report.
                    try:
                        with closing(_day_db(data)):pass
                        scan_opts['formal_state_db']=data/EXTRA[-1]
                    except (ValueError,OSError,sqlite3.Error):pass
                d=scan(data,scan_assets,output,**scan_opts)
            scan_elapsed=time.perf_counter()-scan_started
            result['report']={k:d.get(k) for k in ('status','total_candidates','total_paired','displayed_assets_by_model','formal_net_RR','actual_latest_market_verified','private_report_receipt_sha256','errors','formal_gap_summary','runtime_metrics')}
            ready=d.get('status')=='PRIVATE_PERSONAL_REPORT_WRITTEN'
            if ready:
                archive_started=time.perf_counter();report_files=archive_report(output,d);archive_elapsed=time.perf_counter()-archive_started
                prepared=d.get('daily_view')or{}
                result['daily_view']={'status':prepared.get('status','PRIVATE_VIEW_NOT_PREPARED')}
                if prepared.get('status')=='PRIVATE_VIEW_PREPARED':
                    from .hybrid_private_daily_view import SUFFIX,MAX_BYTES
                    view=output.with_name(output.name+SUFFIX)
                    try:
                        raw=backup.source(view).read_bytes()
                        if (view.name!=prepared['file'] or not 0<len(raw)<=MAX_BYTES or len(raw)!=prepared['bytes']
                                or backup.sha(raw)!=prepared['sha256']):raise ValueError('PRIVATE_VIEW_LOCAL_PIN')
                        report_files.append(view);compact_view=view
                    except (ValueError,OSError,KeyError,TypeError):
                        result['daily_view']={'status':'PRIVATE_VIEW_LOCAL_PIN_UNVERIFIED'}
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):
            ready=False
        # Private-only ordinary metrics: no new guard, no extra remote operation.
        result['runtime_measurements']={'hydrate_seconds':hydrated-hydrate_started,'daily_capture_seconds':captured-capture_started,'scan_and_report_seconds':scan_elapsed,'archive_and_verify_seconds':archive_elapsed,'peak_process_RSS_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=='darwin' else 1024),'disk_free_before_bytes':disk_before,'disk_free_before_publish_bytes':shutil.disk_usage(state).free,'local_db_bytes':sum((data/name).stat().st_size for name in (DATA,*EXTRA) if (data/name).is_file()),'archive_physical_file_bytes':sum(p.stat().st_size for p in report_files),'recorded_before_publish_utc':datetime.now(UTC).isoformat()}
        # Optional aggregate Drive quota read only, no account names or file
        # content. Brief timeout; a failed observation never blocks a report.
        measure=getattr(store,'storage_capacity',None)
        if callable(measure):
            try:result['runtime_measurements']['drive_storage_capacity']=measure()
            except (ValueError,OSError,TypeError,KeyError):result['runtime_measurements']['drive_storage_capacity']={'status':'DRIVE_STORAGE_CAPACITY_UNKNOWN'}
        # Detailed diagnostic is private backup content, never public Actions stdout.
        summary=reports/(output.name+'.run-summary.json')
        backup.write(summary,backup.canonical({**result,'status':'PRIVATE_REPORT_READY' if ready else 'PRIVATE_DATA_ONLY'}))
        report_files.append(summary)
        with backup.locked(state):
            _set(data,day,'READY_WITH_REPORT' if ready else 'PARTIAL_DATA_ONLY')
            try:
                publish_started=time.perf_counter()
                result['backup']=backup.publish_locked(state,store,DATA,report_files,extra_databases=EXTRA)
                result['backup']['measured_publish_seconds']=time.perf_counter()-publish_started
            except BaseException:
                _set(data,day,'BACKUP_FAILED')
                raise
        result['status']='PRIVATE_DAILY_COMPLETE' if ready else 'PRIVATE_DATA_SAVED_REPORT_NOT_RUN'
        if ready:
            # Original complete V2 backup is committed first. A failure of
            # the readable private object never invalidates the report.
            result['daily_view']=_readable_committed_view(store,day,expected_manifest=result['backup']['manifest'],local_file=compact_view)
        if ready and report_committed is not None:report_committed()
        if ready and private_mail is not None:
            try:result['private_mail']=private_mail(day)
            except Exception:result['private_mail']=['MAIL_BLOCKED_REPORT_PRESERVED']
        # Advance the optional roster only AFTER the healthy report is backed
        # up. Existing report/score/day DB are kept byte-identical. A failed
        # optional stage cannot invalidate the report.
        if ready and advance_registered_expansion:
            from .hybrid_personal_expansion_after_report import advance
            try:result['after_report_expansion']=advance(state,store,data,report_files,credential_getter,registered,capture,database=DATA,extra_databases=EXTRA)
            except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):result['after_report_expansion']={'status':'OPTIONAL_EXPANSION_BLOCKED_REPORT_PRESERVED'}
        return result

def run_expanded(state,store,credential_getter,**kwargs):
    """Private twelve-asset extension; no remote workflow activation here."""
    return run(state,store,credential_getter,assets=collector.ALLOWED,capture=collector.collect_batches,enable_registered_expansion=True,advance_registered_expansion=True,**kwargs)

def run_metadata(state,store,credential_getter,*,batch,capture=collector.collect_batches,price_rights=None,registered_price=False):
    """Manual bounded discovery; never replaces or recomputes a healthy report."""
    if batch not in collector.EXPANSION_BATCHES:raise ValueError('METADATA_BATCH_SCOPE')
    if price_rights is not None:
        from src.collectors.hybrid_personal_expansion_rights import load
        load(price_rights,datetime.now(UTC))
    state=backup.private(Path(state));data=backup.private(state/'data');reports=backup.private(state/'reports')
    with daily_lock(state):
        h=backup.hydrate(state,store,DATA,extra_databases=EXTRA)
        registered=None
        if registered_price:
            from src.collectors import hybrid_personal_expansion_rights as rights
            registered=rights.private_registration(store,datetime.now(UTC))
            if registered is None:raise ValueError('EXPANSION_RIGHTS_UNREGISTERED')
        if h['status']!='CLOUD_HYDRATE_OK' or h.get('recovered_without_report'):
            raise ValueError('METADATA_HEALTHY_EXISTING_BACKUP_REQUIRED')
        entry=backup.latest(store,DATA)
        if entry is None or entry[0]!=h['manifest']:raise ValueError('METADATA_GENERATION_CHANGED')
        _,manifest=entry
        existing=[k for k in manifest['files'] if k not in manifest['databases']]
        if not existing:raise ValueError('METADATA_EXISTING_REPORT_REQUIRED')
        # Verify every existing private report object before consuming quota.
        # The next manifest preserves the same logical bytes, names and day DB.
        saved=backup.private(reports/('metadata-preserve-'+uuid.uuid4().hex))
        files=[]
        for name in existing:
            if Path(name).name!=name or name in ('.','..'):raise ValueError('METADATA_REPORT_NAME')
            target=saved/name
            backup.reconstruct(store,manifest,name,target);files.append(target)
        kwargs=({'price_batch':batch,'registered_expansion':registered} if registered_price else ({'metadata_batch':batch} if price_rights is None else {'price_batch':batch,'expansion_rights':price_rights}))
        outcome=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,
                        lock_path=state/'production.lock',**kwargs)
        if outcome['actual_requests'] or outcome['status'] not in ('METADATA_NO_REPLAY','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE'):
            with backup.locked(state):
                if backup.latest(store,DATA)[0]!=h['manifest']:raise ValueError('METADATA_GENERATION_CHANGED')
                backup.publish_locked(state,store,DATA,files,extra_databases=EXTRA)
        # Detailed metadata results are private in personal-quota.sqlite.
        return {'status':outcome['status'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}


def _hosted_report_committed():
    # Public boundary: report bytes already published and independently read
    # back to the existing PRIVATE store. The Actions log provides timestamp.
    print(json.dumps({'status':'PRIVATE_REPORT_COMMITTED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'},sort_keys=True),flush=True)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state',required=True,type=Path);p.add_argument('--credentials',required=True,type=Path)
    p.add_argument('--registered-price',action='store_true');p.add_argument('--price-batch',choices=tuple(collector.EXPANSION_BATCHES));p.add_argument('--expansion-rights',type=Path);p.add_argument('--metadata-batch',choices=tuple(collector.EXPANSION_BATCHES));p.add_argument('--schedule');p.add_argument('--manual',action='store_true');p.add_argument('--allow-new',action='store_true');p.add_argument('--expanded-private',action='store_true');p.add_argument('--recover-private',action='store_true');p.add_argument('--treasury-reference',action='store_true');p.add_argument('--core-workers',type=int,choices=(1,2),default=1)
    a=p.parse_args(argv)
    try:
        if not a.manual and not schedule_eligible(datetime.now(UTC),a.schedule):
            print(json.dumps({'status':'OTHER_SEASON_SKIP','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}));return 0
        if a.core_workers==2 and (not a.expanded_private or a.metadata_batch is not None or a.price_batch is not None):raise ValueError('PERSONAL_CORE_WORKERS_DAILY_ONLY')
        if a.treasury_reference and (not a.expanded_private or a.metadata_batch is not None or a.price_batch is not None or a.recover_private):raise ValueError('TREASURY_REFERENCE_DAILY_ONLY')
        if a.recover_private and (not a.manual or a.allow_new):raise ValueError('RECOVERY_NOT_INITIAL_SEED')
        if a.metadata_batch is not None and (not a.manual or a.allow_new or a.recover_private):raise ValueError('METADATA_MANUAL_EXISTING_ONLY')
        if a.price_batch is not None:
            if (a.expansion_rights is None)==(not a.registered_price) or a.metadata_batch is not None or not a.manual or a.allow_new or a.recover_private:raise ValueError('EXPANSION_MANUAL_EXISTING_ONLY')
            from src.collectors.hybrid_personal_expansion_rights import load
            if a.expansion_rights is not None:load(a.expansion_rights,datetime.now(UTC))
        elif a.expansion_rights is not None or a.registered_price:raise ValueError('EXPANSION_MANUAL_EXISTING_ONLY')
        store=backup.DriveStore(a.credentials)
        from .hybrid_private_daily_mail import hosted_hook
        private_mail=hosted_hook(store,os.environ)
        if a.price_batch is not None:
            r=run_metadata(a.state,store,_cloud_secret,batch=a.price_batch,price_rights=a.expansion_rights,registered_price=a.registered_price)
        elif a.metadata_batch is not None:
            r=run_metadata(a.state,store,_cloud_secret,batch=a.metadata_batch)
        elif a.recover_private:
            from .hybrid_simple_mac_recovery import cloud_receive_and_run
            fn=run_expanded if a.expanded_private else run
            if a.core_workers==2:
                from functools import partial
                fn=partial(fn,core_workers=2)
            r=cloud_receive_and_run(a.state,store,_cloud_secret,run_daily=fn)
        else:
            r=(run_expanded(a.state,store,_cloud_secret,allow_new=a.allow_new,report_committed=_hosted_report_committed,private_mail=private_mail,**({'enable_treasury_reference':True} if a.treasury_reference else {}),**({'core_workers':2} if a.core_workers==2 else {})) if a.expanded_private else run(a.state,store,_cloud_secret,allow_new=a.allow_new))
        # Hosted public repository logs reveal only generic execution status.
        # The detailed aggregate/report stays in the private Drive manifest.
        print(json.dumps({'status':r['status'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'},sort_keys=True));return 0 if r['status'] in ('PRIVATE_DAILY_COMPLETE','ALREADY_COMPLETE_CLOUD_BACKUP','METADATA_PASS_RECORDED','METADATA_NO_REPLAY','PERSONAL_CAPTURE_COMPLETE','EXPANSION_FIRST_READ_NO_REPLAY') else 3
    except Exception as e:
        print(json.dumps({'status':'BLOCKED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}));return 3
if __name__=='__main__':raise SystemExit(main())
