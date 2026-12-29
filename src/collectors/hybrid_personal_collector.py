"""Owner-authorized private personal production; separate from frozen science."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from hashlib import sha256
import contextlib,fcntl,json,os,sqlite3,ssl,urllib.request,urllib.error,urllib.parse
from . import hybrid_twelve_current as intake
from . import hybrid_twelve_owner as owner
from .windows_twelve_metadata_probe import usage

UTC=timezone.utc
PRIOR_UNKNOWN=110 # retain prior conservative debit; never infer recovered old ledger
ALLOWED=('G18','G19')
def now(): return datetime.now(UTC)
def _send(path,params,key):
    if path not in ('/api_usage','/time_series') or os.getenv('SSLKEYLOGFILE'):
        raise ValueError('PERSONAL_NETWORK_SCOPE_STOP')
    req=urllib.request.Request('https://api.twelvedata.com'+path+('?' +urllib.parse.urlencode(params) if params else ''),headers={'Authorization':'apikey '+intake._credential(key),'Accept':'application/json','User-Agent':'GDT-Personal-Private'})
    opener=urllib.request.build_opener(owner._NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(req,timeout=25) as r:
            if r.status!=200: raise ValueError('PERSONAL_HTTP_STOP')
            raw=r.read(intake.MAX_BYTES+1)
        if len(raw)>intake.MAX_BYTES or key.encode() in raw:raise ValueError('PERSONAL_RESPONSE_STOP')
        return raw,now()
    except (OSError,TimeoutError,urllib.error.URLError,urllib.error.HTTPError):
        raise ValueError('PERSONAL_NETWORK_OR_HTTP_STOP') from None

def plans(assets,stamp,latest=None):
    latest=latest or {}
    for asset in assets:
        for period in ('D1','H4'):
            if period=='D1':
                hi=(stamp.date()-timedelta(days=1)).isoformat()
                lo=max(intake.MINIMUM[period],(stamp.date()-timedelta(days=430)).isoformat())
            else:
                hi=(stamp-timedelta(hours=6)).replace(minute=0,second=0,microsecond=0).strftime(intake.H4_FMT)
                lo=max(intake.MINIMUM[period],(stamp-timedelta(days=116)).strftime(intake.H4_FMT))
            prior=latest.get((asset,period))
            if prior:
                # Only request new labels, no historical replay. Provider H4
                # phase is validated in intake; one second excludes last label.
                if period=='D1':lo=max(lo,(datetime.fromisoformat(prior)+timedelta(days=1)).date().isoformat())
                else:lo=max(lo,(datetime.strptime(prior,intake.H4_FMT)+timedelta(seconds=1)).strftime(intake.H4_FMT))
            if lo<=hi:yield intake.plan(asset,period,lo,hi,now=stamp)

@contextlib.contextmanager
def locked(path):
    if not path.exists():os.close(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600))
    owner._private_file(path)
    fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)

def collect(root,*,assets=ALLOWED,credential_getter,old_attempts=(),legacy_lock=None,max_price_requests=4,lock_path=None):
    """Only ordinary private current product, no scientific holdout or publication.
    Call inside single cloud owner. All requests counted before send; no retry
    on any unknown outcome. Existing exact snapshots aren't downloaded again.
    """
    root=owner._private_dir(root)
    if not assets or any(a not in ALLOWED for a in assets) or len(assets)!=len(set(assets)):
        raise ValueError('PERSONAL_NON_M5_SCOPE_STOP')
    if type(max_price_requests) is not int or not 0<=max_price_requests<=4:raise ValueError('PERSONAL_REQUEST_CAP')
    result={'schema':'GDT_PERSONAL_COLLECTION_SAFE_V1','status':'NOT_RUN','M5':'LOCKED','prior_unknown_debit_retained':PRIOR_UNKNOWN,'actual_requests':0,'confirmed_http_200':0,'pages':[]}
    started=now()
    with contextlib.ExitStack() as stack:
        lock_path=root/'production.lock' if lock_path is None else Path(lock_path)
        if lock_path not in (root/'production.lock',root.parent/'production.lock'):
            raise ValueError('PERSONAL_LOCK_SCOPE')
        stack.enter_context(locked(lock_path))
        if legacy_lock is not None: stack.enter_context(locked(Path(legacy_lock)))
        qpath=root/'personal-quota.sqlite'
        if not qpath.exists(): os.close(os.open(qpath,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600))
        owner._private_file(qpath)
        q=stack.enter_context(contextlib.closing(sqlite3.connect(qpath,timeout=5)))
        q.execute('PRAGMA synchronous=FULL')
        q.execute('CREATE TABLE IF NOT EXISTS debits(id INTEGER PRIMARY KEY,start_utc TEXT NOT NULL,kind TEXT NOT NULL,outcome TEXT NOT NULL)')
        q.commit()
        db=stack.enter_context(contextlib.closing(owner._open_database(root,False)))
        previous=list(old_attempts)
        provider_usage=None
        def request(path,params,key):
            t=now()
            stamps=previous+[datetime.fromisoformat(r[0]) for r in q.execute('SELECT start_utc FROM debits')]
            counts=intake.quota_decision(stamps,now=t)
            if counts['minute_reserved']>=7 or counts['rolling_24h_reserved']+PRIOR_UNKNOWN>=790:raise ValueError('PERSONAL_LOCAL_QUOTA_STOP')
            if provider_usage and (provider_usage['current_usage']+result['actual_requests']>=7 or provider_usage['daily_usage']+result['actual_requests']+PRIOR_UNKNOWN>=790):raise ValueError('PERSONAL_PROVIDER_QUOTA_STOP')
            cur=q.execute('INSERT INTO debits(start_utc,kind,outcome) VALUES(?,?,?)',(t.isoformat(),path,'ATTEMPTED'));q.commit()
            result['actual_requests']+=1
            raw,received=_send(path,params,key)
            q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',cur.lastrowid));q.commit()
            result['confirmed_http_200']+=1
            return raw,received
        try:
            key=credential_getter()
            raw,t=request('/api_usage',{},key)
            provider_usage=usage(json.loads(raw),t)
            result['usage']=provider_usage
            latest={(a,p):label for a,p,label in db.execute("SELECT a.asset,a.period,max(r.source_label) FROM attempts a JOIN rows r USING(scope_id) WHERE a.status='CAPTURED' GROUP BY a.asset,a.period")}
            for p in list(plans(assets,now(),latest))[:max_price_requests]:
                sid=owner._scope(p);req=p['request']
                if db.execute('SELECT 1 FROM attempts WHERE scope_id=?',(sid,)).fetchone():
                    result['pages'].append({'asset':p['asset'],'period':p['period'],'status':'EXISTING_SCOPE_NO_REPLAY'});continue
                with db:
                    db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',(sid,p['asset'],p['period'],req['start_date'],req['end_date'],p['plan_sha256'],now().isoformat(),sha256(sid.encode()).hexdigest(),'ATTEMPTED'))
                raw,t=request('/time_series',req,key)
                receipt,rows,bad=intake.validate_response(raw,p,t)
                if not rows:raise ValueError('PERSONAL_NO_VALID_ROWS')
                receipt.update(schema='GDT_PERSONAL_CAPTURE_V1',lane='PRIVATE_CURRENT_PRODUCT',scope_id=sid,request_plan=p,
                    accepted_rows_sha256=owner._digest(rows),invalid_labels_sha256=owner._digest(bad),
                    historical_scientific_use='FORBIDDEN',personal_scope='GDT_USER_20261230_PRIVATE_PERSONAL',
                    actual_network_verified=True,source_owner_registered=False)
                with db:
                    db.execute('INSERT INTO captures VALUES(?,?,?)',(sid,owner._json(receipt),raw))
                    db.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[(sid,*r) for r in rows])
                    db.executemany('INSERT INTO invalid_labels VALUES(?,?)',[(sid,v) for v in bad])
                    db.execute('UPDATE attempts SET status=? WHERE scope_id=?',('CAPTURED',sid))
                result['pages'].append({k:receipt[k] for k in ('asset','period','valid_rows','invalid_rows','source_rows','captured_at_utc','body_sha256')})
            result['status']='PERSONAL_CAPTURE_COMPLETE'
        except Exception as e:
            code=str(e) if isinstance(e,ValueError) else ''
            result['status']=code if code in {'PERSONAL_LOCAL_QUOTA_STOP','PERSONAL_PROVIDER_QUOTA_STOP','PERSONAL_NETWORK_SCOPE_STOP','PERSONAL_HTTP_STOP','PERSONAL_RESPONSE_STOP','PERSONAL_NETWORK_OR_HTTP_STOP','PROBE_PLAN_OR_QUOTA_UNVERIFIED','RESPONSE_STATUS_STOP','RESPONSE_ASSET_OR_INTERVAL_STOP','OUTPUT_TIMEZONE_CONFLICT','H4_SOURCE_PHASE_UNPROVED'} else 'PERSONAL_CAPTURE_STOP'
        finally:
            result['started_at_utc']=started.isoformat();result['finished_at_utc']=now().isoformat()
            result['db_integrity']=db.execute('PRAGMA quick_check').fetchone()[0]
    return result
