"""Owner-authorized private personal production; separate from frozen science."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from hashlib import sha256
import contextlib,fcntl,json,math,os,sqlite3,socket,ssl,time,urllib.request,urllib.error,urllib.parse
from . import hybrid_twelve_current as intake
from . import hybrid_twelve_owner as owner
from . import hybrid_personal_catalog as catalog
from .windows_twelve_metadata_probe import usage,symbol_metadata,earliest

UTC=timezone.utc
PRIOR_UNKNOWN=110 # retain prior conservative debit; never infer recovered old ledger
DEFAULT_ASSETS=('G18','G19')
# Same reviewed native non-M5 roster; newly imported custody proofs allow incremental only.
ALLOWED=tuple(f'G{i}' for i in range(18,30))
# Metadata-only registry: deliberately not added to intake.ASSETS/ALLOWED.
EXPANSION_BATCHES={
    '1':(('G31','GBP/CAD'),('G32','GBP/CHF'),('G33','CAD/CHF')),
    '2':(('G34','AUD/CAD'),('G35','NZD/CAD')),
    '3':(('G36','AUD/CHF'),('G37','NZD/CHF'))}
CATALOG_DIRECTORY=dict(catalog.directory_candidates())
INDEX_DIRECTORY=dict(catalog.index_directory_candidates())
ETF_DIRECTORY={a:(symbol,mic) for a,symbol,mic in catalog.etf_directory_candidates()}
_ETF_ITEMS=tuple((a,sm[0]) for a,sm in ETF_DIRECTORY.items())
ETF_METADATA_BATCHES={'etf-'+str(i//3+1):_ETF_ITEMS[i:i+3] for i in range(0,len(_ETF_ITEMS),3)}
METADATA_BATCHES={**EXPANSION_BATCHES,'catalog':tuple(CATALOG_DIRECTORY.items()),'index-catalog':tuple(INDEX_DIRECTORY.items()),**ETF_METADATA_BATCHES}
def _metadata_routes(symbol):
    search=('/symbol_search',{'symbol':symbol,'show_plan':'true'})
    if symbol in {v[0] for v in ETF_DIRECTORY.values()}:return (('/symbol_search',{'symbol':symbol,'show_plan':'true','outputsize':'120'}),)
    if symbol in INDEX_DIRECTORY.values():return (search,)
    if symbol in CATALOG_DIRECTORY.values():return (search,('/cryptocurrencies',{'symbol':symbol,'exchange':'Binance'}))
    return (search,
            ('/earliest_timestamp',{'symbol':symbol,'interval':'1day'}),
            ('/earliest_timestamp',{'symbol':symbol,'interval':'4h','timezone':'UTC'}))
def _metadata_route_allowed(path,params):
    from . import hybrid_personal_history_metadata as history_metadata
    return history_metadata.allowed(path,params) or any((path,params) in _metadata_routes(s) for group in METADATA_BATCHES.values() for _,s in group)

def now(): return datetime.now(UTC)

class _NetworkStop(ValueError):
    def __init__(self, diagnostic):
        super().__init__('PERSONAL_NETWORK_OR_HTTP_STOP')
        self.diagnostic = diagnostic

def _network_diagnostic(exc):
    # Never retain exception text, URL, headers, body, or credentials.
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        return ({'category': 'HTTP_STATUS', 'status_code': code}
                if type(code) is int and 100 <= code <= 599
                else {'category': 'HTTP_STATUS_UNKNOWN'})
    if isinstance(exc, urllib.error.URLError):
        exc = exc.reason
    for kind, category in ((ssl.SSLCertVerificationError,'TLS_CERTIFICATE'),
                           (ssl.SSLError,'TLS'),(socket.gaierror,'DNS'),
                           (TimeoutError,'TIMEOUT'),(ConnectionError,'CONNECTION'),
                           (OSError,'IO')):
        if isinstance(exc,kind): return {'category':category}
    return {'category':'TRANSPORT_UNKNOWN'}
# Explicit, narrowly scoped provider rejections only. The production HTTP 400
# body was not available; no guess about that historical response is made.
# Unknown text, authentication, permission, rate limits and all other failures
# remain terminal. No message/body/URL is stored or sent to any log.
_LOCAL_DATE_MESSAGES={
    'invalid date':'DATE',
    'invalid date format':'DATE',
    'invalid start_date':'START_DATE',
    'invalid end_date':'END_DATE',
    'start_date must be before end_date':'DATE_RANGE',
    'start_date must be less than end_date':'DATE_RANGE',
    'start_date must be earlier than end_date':'DATE_RANGE',
}
def _local_date_rejection(exc,path,params):
    if not isinstance(exc,urllib.error.HTTPError) or exc.code!=400 or path!='/time_series':
        return None
    if params.get('interval') not in ('1day','4h'):return None
    try:
        raw=exc.read(2049)
        if not isinstance(raw,bytes) or not 0<len(raw)<=2048:return None
        body=json.loads(raw,object_pairs_hook=intake._unique)
        if (not isinstance(body,dict) or set(body)!= {'status','code','message'}
                or body['status']!='error' or type(body['code']) is not int or body['code']!=400
                or not isinstance(body['message'],str)):return None
        category=_LOCAL_DATE_MESSAGES.get(body['message'].strip().casefold())
        if category=='DATE' and not ('date' in params or ('start_date' in params and 'end_date' in params)):return None
        if category=='START_DATE' and 'start_date' not in params:return None
        if category=='END_DATE' and 'end_date' not in params:return None
        if category=='DATE_RANGE' and not ('start_date' in params and 'end_date' in params):return None
        return category
    except Exception:
        return None

def _send(path,params,key):
    if (path not in ('/api_usage','/time_series') and not _metadata_route_allowed(path,params)) or os.getenv('SSLKEYLOGFILE'):
        raise ValueError('PERSONAL_NETWORK_SCOPE_STOP')
    # A singleton D1 logical interval is an exact trading-day query, not a
    # zero-length datetime range. Twelve Data documents the date parameter
    # for that exact day. Keep the caller's original bounds/plan hash and
    # response validation unchanged; only encode the equivalent wire query.
    if (path=='/time_series' and params.get('interval')=='1day'
            and params.get('start_date')==params.get('end_date')
            and isinstance(params.get('start_date'),str)
            and len(params['start_date'])==10 and 'date' not in params):
        label=params['start_date']
        if datetime.fromisoformat(label).date().isoformat()!=label:
            raise ValueError('PERSONAL_NETWORK_SCOPE_STOP')
        params={k:v for k,v in params.items() if k not in ('start_date','end_date')}
        params['date']=label
    req=urllib.request.Request('https://api.twelvedata.com'+path+('?' +urllib.parse.urlencode(params) if params else ''),headers={'Authorization':'apikey '+intake._credential(key),'Accept':'application/json','User-Agent':'GDT-Personal-Private'})
    opener=urllib.request.build_opener(owner._NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(req,timeout=25) as r:
            if r.status!=200: raise ValueError('PERSONAL_HTTP_STOP')
            raw=r.read(intake.MAX_BYTES+1)
        if len(raw)>intake.MAX_BYTES or key.encode() in raw:raise ValueError('PERSONAL_RESPONSE_STOP')
        return raw,now()
    except (OSError,TimeoutError,urllib.error.URLError,urllib.error.HTTPError) as exc:
        diagnostic=_network_diagnostic(exc)
        local=_local_date_rejection(exc,path,params)
        if local is not None:diagnostic['local_parameter']=local
        if isinstance(exc,urllib.error.HTTPError):
            try:exc.close()
            except Exception:pass
        raise _NetworkStop(diagnostic) from None

def plans(assets,stamp,latest=None,*,personal_expansion=False):
    from src.research_simplified.hybrid_source_tail import expected_label
    latest=latest or {}
    for asset in assets:
        for period in ('D1','H4'):
            if period=='D1':
                hi=expected_label(period,stamp,requestable=True)
                lo=max(intake.MINIMUM[period],(stamp.date()-timedelta(days=430)).isoformat())
            else:
                # Use the existing intake completion and two-minute delay
                # guard, not an unrelated fixed six-hour lag. Returned
                # missing/invalid labels remain gaps and never imply completion.
                hi=expected_label(period,stamp,requestable=True)
                lo=max(intake.MINIMUM[period],(stamp-timedelta(days=116)).strftime(intake.H4_FMT))
            prior=latest.get((asset,period))
            if prior:
                # Only request new labels, no historical replay. Provider H4
                # phase is validated in intake; one second excludes last label.
                if period=='D1':lo=max(lo,(datetime.fromisoformat(prior)+timedelta(days=1)).date().isoformat())
                else:lo=max(lo,(datetime.strptime(prior,intake.H4_FMT)+timedelta(seconds=1)).strftime(intake.H4_FMT))
            if lo<=hi:yield intake.plan(asset,period,lo,hi,now=stamp,personal_expansion=personal_expansion)

@contextlib.contextmanager
def locked(path):
    if not path.exists():os.close(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600))
    owner._private_file(path)
    fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)

def collect(root,*,assets=DEFAULT_ASSETS,credential_getter,old_attempts=(),legacy_lock=None,max_price_requests=4,lock_path=None,_batch=False,max_wait_seconds=240,metadata_batch=None,price_batch=None,expansion_rights=None,registered_expansion=None,metadata_assets=None,crypto_price=False,crypto_incremental=False,history_backfill=False):
    """Only ordinary private current product, no scientific holdout or publication.
    Call inside single cloud owner. All requests counted before send; no retry
    on any unknown outcome. Existing exact snapshots aren't downloaded again.
    """
    if crypto_incremental and not crypto_price:raise ValueError('CRYPTO_SCOPE')
    if history_backfill and (not _batch or crypto_price or metadata_batch is not None or price_batch is not None):raise ValueError('HISTORY_BACKFILL_SCOPE')
    if crypto_price and (registered_expansion is None or metadata_batch is not None or price_batch is not None or not _batch):raise ValueError('CRYPTO_SCOPE')
    root=owner._private_dir(root)
    if not assets or any(a not in ALLOWED for a in assets) or len(assets)!=len(set(assets)):
        raise ValueError('PERSONAL_NON_M5_SCOPE_STOP')
    if type(max_price_requests) is not int or not 0<=max_price_requests<=((38 if registered_expansion is not None else 24) if _batch else 4):raise ValueError('PERSONAL_REQUEST_CAP')
    # Only the default registered ordinary FX daily batch may derive a
    # longer finite wait from its actually admitted pending request count.
    # An explicit caller limit, history, first-read and crypto modes retain
    # their original 240-second upper bound.
    auto_daily_wait=(_batch and max_wait_seconds is None and registered_expansion is not None and metadata_batch is None and price_batch is None and not crypto_price and not history_backfill)
    if _batch and not auto_daily_wait and (type(max_wait_seconds) is not int or not 0<=max_wait_seconds<=240):raise ValueError('PERSONAL_BATCH_SCOPE')
    if auto_daily_wait:max_wait_seconds=240
    if metadata_batch is not None and (not _batch or metadata_batch not in METADATA_BATCHES):raise ValueError('PERSONAL_METADATA_SCOPE')
    if metadata_assets is not None and (metadata_batch is None or not metadata_assets or not set(metadata_assets)<=set(a for a,_ in METADATA_BATCHES[metadata_batch])):raise ValueError('PERSONAL_METADATA_SCOPE')
    if price_batch is not None and (not _batch or metadata_batch is not None or price_batch not in EXPANSION_BATCHES):raise ValueError('PERSONAL_EXPANSION_SCOPE')
    if price_batch is not None or registered_expansion is not None:
        from . import hybrid_personal_expansion_rights as rights
        if registered_expansion is not None:
            if not _batch or metadata_batch is not None:raise ValueError('PERSONAL_EXPANSION_SCOPE')
            grant,grant_pin=registered_expansion
        else:grant,grant_pin=rights.load(expansion_rights,now())
    result={'schema':'GDT_PERSONAL_COLLECTION_SAFE_V1','status':'NOT_RUN','M5':'LOCKED','prior_unknown_debit_retained':PRIOR_UNKNOWN,'actual_requests':0,'confirmed_http_200':0,'pages':[],'batch_groups':[],'quota_wait_seconds':0,'deferred_pages':0}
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
        if metadata_batch is not None:
            q.execute('CREATE TABLE IF NOT EXISTS expansion_metadata(asset TEXT PRIMARY KEY,batch TEXT NOT NULL,status TEXT NOT NULL,started_utc TEXT NOT NULL,receipt TEXT)')
        q.commit()
        has_gap=q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quota_recovery_gap'").fetchone() is not None
        awaiting_gap=has_gap and q.execute("SELECT 1 FROM quota_recovery_gap WHERE state='AWAITING_PROVIDER_USAGE'").fetchone() is not None
        if has_gap:
            result['quota_history_gap']='UNRECONSTRUCTED_HISTORY_PRESERVED'
            result['quota_recovery_state']='AWAITING_PROVIDER_USAGE' if awaiting_gap else 'PROVIDER_USAGE_REVERIFIED'
        db=stack.enter_context(contextlib.closing(owner._open_database(root,False)))
        previous=list(old_attempts)
        provider_usage=None
        provider_seen_at=None
        def gate():
            # One finite wait budget per whole batch. Both local rolling minute
            # and provider observed usage are conservatively applied.
            while True:
                t=now()
                stamps=previous+[datetime.fromisoformat(r[0]) for r in q.execute('SELECT start_utc FROM debits')]
                counts=intake.quota_decision(stamps,now=t)
                if counts['rolling_24h_reserved']+PRIOR_UNKNOWN>=790:raise ValueError('PERSONAL_LOCAL_QUOTA_STOP')
                if provider_usage and provider_usage['daily_usage']+result['actual_requests']+PRIOR_UNKNOWN>=790:raise ValueError('PERSONAL_PROVIDER_QUOTA_STOP')
                remaining=0.0
                if counts['minute_reserved']>=7:
                    recent=sorted(x for x in stamps if x>t-timedelta(seconds=60))
                    remaining=max(remaining,(recent[-7]+timedelta(seconds=60.1)-t).total_seconds())
                if provider_usage and t < provider_seen_at+timedelta(seconds=60.1) and provider_usage['current_usage']+result['actual_requests']>=7:
                    remaining=max(remaining,(provider_seen_at+timedelta(seconds=60.1)-t).total_seconds())
                if remaining<=0:return t
                if not _batch or result['quota_wait_seconds']+remaining>max_wait_seconds:
                    raise ValueError('PERSONAL_MINUTE_QUOTA_DEFER' if _batch else 'PERSONAL_LOCAL_QUOTA_STOP')
                result['quota_wait_seconds']+=remaining
                time.sleep(remaining)
        def request(path,params,key):
            if awaiting_gap and path!='/api_usage' and provider_usage is None:raise ValueError('RECOVERY_PROVIDER_USAGE_REQUIRED')
            t=gate()
            if (price_batch is not None or registered_expansion is not None) and path=='/time_series' and (params.get('symbol') in rights.ASSETS.values() or crypto_price) and not rights.utc(grant['valid_from_utc'])<=t<rights.utc(grant['valid_until_utc']):raise ValueError('EXPANSION_RIGHTS_EXPIRED')
            cur=q.execute('INSERT INTO debits(start_utc,kind,outcome) VALUES(?,?,?)',(t.isoformat(),path,'ATTEMPTED'));q.commit()
            result['actual_requests']+=1
            try: raw,received=_send(path,params,key)
            except _NetworkStop as exc:
                result['network_diagnostic']={**exc.diagnostic,'phase':'API_USAGE' if path=='/api_usage' else 'PRICE' if path=='/time_series' else 'METADATA'}
                raise
            q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',cur.lastrowid));q.commit()
            result['confirmed_http_200']+=1
            return raw,received
        def metadata_pending():
            if metadata_batch is None:return []
            return [(a,s) for a,s in METADATA_BATCHES[metadata_batch] if (metadata_assets is None or a in metadata_assets) and not q.execute('SELECT 1 FROM expansion_metadata WHERE asset=?',(a,)).fetchone()]
        def capture_metadata(key,targets):
            # Same ordinary writer, same debit gate and credential. No new
            # asset OHLC allowed, even when directory/earliest are verified.
            summary=[]
            for asset,symbol in targets:
                try:gate()
                except ValueError:
                    summary.append({'asset':asset,'status':'DEFERRED_NO_REQUEST'});break
                q.execute('INSERT INTO expansion_metadata VALUES(?,?,?,?,NULL)',(asset,metadata_batch,'ATTEMPTED_UNKNOWN',now().isoformat()));q.commit()
                proof={'asset':asset,'symbol':symbol,'price_entitlement':'NOT_VERIFIED','price_reads':'NOT_RUN'}
                try:
                    for i,(path,params) in enumerate(_metadata_routes(symbol)):
                        raw,received=request(path,params,key)
                        parsed=json.loads(raw,object_pairs_hook=intake._unique)
                        if i==0 and asset in ETF_DIRECTORY:
                            from .windows_twelve_metadata_probe import _check_response
                            _check_response(parsed)
                            if parsed.get('status')!='ok' or not isinstance(parsed.get('data'),list):raise ValueError('ETF_DIRECTORY_UNVERIFIED')
                            exact=[r for r in parsed['data'] if isinstance(r,dict) and r.get('symbol')==symbol]
                            if any(any(k in r for k in ('values','price','quote','open','high','low','close')) for r in exact):raise ValueError('PROBE_METADATA_RESPONSE_BLOCKED')
                            mic=ETF_DIRECTORY[asset][1]
                            matches=[r for r in exact if r.get('mic_code')==mic and r.get('instrument_type')=='ETF' and r.get('currency')=='CNY' and r.get('exchange_timezone')=='Asia/Shanghai']
                            identity=len(matches)==1
                            access=matches[0].get('access',{}) if identity else {}
                            observed=str(access.get('plan','')).casefold() if isinstance(access,dict) else ''
                            proof['directory']={'exact_match_count':len(exact),'venue_identity_match_count':len(matches),'mic':mic,'instrument_type':'ETF','currency':'CNY','exchange_timezone':'Asia/Shanghai','identity_verified':identity,'symbol_plan_metadata':'BASIC_DIRECTORY_CONFLICT_EXCHANGE_PRO_PLUS' if observed=='basic' else 'HIGHER_OR_UNKNOWN_PLAN','exchange_public_minimum':'PRO_PLUS','price_entitlement':'NOT_VERIFIED'}
                            proof['status']='ETF_DIRECTORY_IDENTITY_VERIFIED_PRICE_NOT_RUN' if identity else 'ETF_DIRECTORY_UNVERIFIED_PRICE_NOT_RUN'
                            proof['receipt_0']={'sha256':sha256(raw).hexdigest(),'received_at_utc':received.isoformat()}
                            break
                        elif i==0 and asset in INDEX_DIRECTORY:
                            from .windows_twelve_metadata_probe import _check_response
                            _check_response(parsed)
                            if not isinstance(parsed.get('data'),list):raise ValueError('INDEX_DIRECTORY_UNVERIFIED')
                            exact=[r for r in parsed['data'] if isinstance(r,dict) and r.get('symbol')==symbol]
                            if any(any(k in r for k in ('values','price','quote','open','high','low','close')) for r in exact):raise ValueError('PROBE_METADATA_RESPONSE_BLOCKED')
                            proof['directory']={'exact_match_count':len(exact),'index_type_candidate':len(exact)==1 and str(exact[0].get('instrument_type',exact[0].get('type',''))).casefold()=='index','source_identity':'UNVERIFIED','price_entitlement':'NOT_VERIFIED'}
                            proof['receipt_0']={'sha256':sha256(raw).hexdigest(),'received_at_utc':received.isoformat()}
                            proof['status']='INDEX_DIRECTORY_CANDIDATE_PRICE_NOT_RUN'
                            break
                        elif i==0 and asset in CATALOG_DIRECTORY:
                            # Multiple or missing exact rows are retained as an
                            # ambiguous directory candidate, not a market match.
                            from .windows_twelve_metadata_probe import _check_response
                            _check_response(parsed)
                            if parsed.get('status')!='ok' or not isinstance(parsed.get('data'),list):raise ValueError('CATALOG_DIRECTORY_UNVERIFIED')
                            matches=[row for row in parsed['data'] if isinstance(row,dict) and row.get('symbol')==symbol]
                            if any(any(k in row for k in ('values','price','quote','open','high','low','close')) for row in matches):raise ValueError('PROBE_METADATA_RESPONSE_BLOCKED')
                            proof['directory']={'exact_match_count':len(matches),'source_identity':'UNVERIFIED','provider_exchange_candidate':'BINANCE' if len(matches)==1 and str(matches[0].get('exchange','')).upper()=='BINANCE' else 'UNVERIFIED','minimum_plan':'BASIC_DIRECTORY_CANDIDATE' if len(matches)==1 and isinstance(matches[0].get('access'),dict) and str(matches[0]['access'].get('plan','')).lower()=='basic' else 'HIGHER_OR_UNKNOWN_PLAN'}
                            proof['status']='CATALOG_DIRECTORY_CANDIDATE_PRICE_NOT_RUN'
                            proof['receipt_0']={'sha256':sha256(raw).hexdigest(),'received_at_utc':received.isoformat()}
                            continue
                        elif asset in CATALOG_DIRECTORY:
                            from .windows_twelve_metadata_probe import _check_response
                            _check_response(parsed)
                            data=parsed.get('data')
                            if not isinstance(data,list):raise ValueError('CATALOG_REFERENCE_UNVERIFIED')
                            exact=[r for r in data if isinstance(r,dict) and r.get('symbol')==symbol]
                            if any(any(k in r for k in ('values','price','quote','open','high','low','close')) for r in exact):raise ValueError('PROBE_METADATA_RESPONSE_BLOCKED')
                            proof['directory']['binance_pair_reference_verified']=len(exact)==1 and isinstance(exact[0].get('available_exchanges'),list) and any(isinstance(x,str) and x.casefold()=='binance' for x in exact[0]['available_exchanges'])
                            proof['receipt_1']={'sha256':sha256(raw).hexdigest(),'received_at_utc':received.isoformat()}
                            proof['status']='CATALOG_DIRECTORY_CANDIDATE_PRICE_NOT_RUN'
                            break
                        elif i==0:
                            proof['directory']=symbol_metadata(parsed,symbol)
                            if proof['directory']['minimum_plan']!='BASIC_DIRECTORY':
                                proof['status']='HIGHER_OR_UNKNOWN_PLAN';break
                        else:
                            proof['D1' if i==1 else 'H4']=earliest(parsed,params['interval'])
                        proof[f'receipt_{i}']={'sha256':sha256(raw).hexdigest(),'received_at_utc':received.isoformat()}
                    else:
                        proof['status']='METADATA_COMPLETE_PRICE_RIGHTS_UNVERIFIED'
                    q.execute('UPDATE expansion_metadata SET status=?,receipt=? WHERE asset=?',(proof['status'],owner._json(proof),asset));q.commit()
                    summary.append({'asset':asset,'status':proof['status']})
                except Exception:
                    # Preserve unknown reservation + debit; never repeat this asset.
                    summary.append({'asset':asset,'status':'ATTEMPTED_UNKNOWN_NO_REPLAY'});break
            return summary
        def observe_crypto_usage(raw,t):
            nonlocal provider_usage,provider_seen_at
            provider_usage=usage(json.loads(raw),t);provider_seen_at=now()
            result['usage']=provider_usage
            return provider_usage
        try:
            if crypto_price:
                from .hybrid_personal_crypto import capture_crypto,capture_incremental
                fn=capture_incremental if crypto_incremental else capture_crypto
                return fn(request,gate,q,db,result,credential_getter,registered_expansion,now,observe_crypto_usage)
            latest={(a,p):label for a,p,label in db.execute("SELECT a.asset,a.period,max(r.source_label) FROM attempts a JOIN rows r USING(scope_id) WHERE a.status='CAPTURED' GROUP BY a.asset,a.period")}
            # Disjoint pairs and exact unattempted new ranges only. Skip prior
            # captures/uncertain attempts before consuming any price allowance.
            groups=[] if metadata_batch is not None else ([tuple(assets[i:i+2]) for i in range(0,len(assets),2)] if _batch else [tuple(assets)])
            pending=[];key=None;windows={};daily_targets=()
            if registered_expansion is not None and price_batch is None:
                daily_targets=rights.admitted_assets(db,q,registered_expansion)
                from . import hybrid_personal_crypto as crypto
                crypto_targets=crypto.admitted_assets(db,registered_expansion,now())
                if daily_targets or crypto_targets:
                    key=credential_getter()
                    try:rights.match_account(grant,key)
                    except ValueError:daily_targets=();crypto_targets=()
                result['expansion_assets']=list(daily_targets)+list(crypto_targets)
                result['expansion_unadmitted']=sorted(set(rights.ASSETS)-set(daily_targets))
                for batch,items in EXPANSION_BATCHES.items():
                    group=tuple(a for a,_ in items if a in daily_targets)
                    if group:
                        windows.update({a:rights.metadata_window(q,a,batch) for a in group})
                        groups.append(group)
            if price_batch is not None:
                windows={a:rights.metadata_window(q,a,price_batch) for a,_ in EXPANSION_BATCHES[price_batch] if a in grant['scopes']}
                targets=tuple(a for a,w in windows.items() if w is not None)
                if not targets:
                    result['status']='EXPANSION_NO_VERIFIED_SCOPE';return result
                groups=[targets]
            stamp=now()
            for group in groups:
                selected=[]
                expansion_group=price_batch is not None or any(a in daily_targets for a in group)
                if history_backfill:
                    from .hybrid_personal_history_gap import gap_plans
                    group_plans=gap_plans(db,group,latest,stamp,personal_expansion=expansion_group,windows=windows)
                else:group_plans=plans(group,stamp,latest,personal_expansion=expansion_group)
                for p in group_plans:
                    if expansion_group:
                        lower=max(p['request']['start_date'],windows[p['asset']][p['period']]);upper=p['request']['end_date']
                        if lower>upper:continue
                        p=intake.plan(p['asset'],p['period'],lower,upper,now=stamp,personal_expansion=True)
                    if price_batch is not None and db.execute('SELECT 1 FROM attempts WHERE asset=? AND period=?',(p['asset'],p['period'])).fetchone():
                        result['pages'].append({'asset':p['asset'],'period':p['period'],'status':'EXISTING_SCOPE_NO_REPLAY'});continue
                    # Preserve every previously attempted range (including unknown
                    # transport and successful-but-truncated responses). A new
                    # daily upper label never authorizes repeating the old
                    # requested interval. An unattempted incremental tail is
                    # still eligible; the separate history-gap planner covers
                    # wholly unattempted older intervals.
                    req=p['request'];lower=req['start_date'];upper=req['end_date']
                    overlaps=list(db.execute(
                        'SELECT upper_label,status FROM attempts WHERE asset=? AND period=? AND lower_label<=? AND upper_label>=?',
                        (p['asset'],p['period'],upper,lower)))
                    if overlaps:
                        uncertain=any(status=='ATTEMPTED' for _,status in overlaps)
                        result['pages'].append({'asset':p['asset'],'period':p['period'],
                            'status':'SOURCE_PRIOR_UNKNOWN_WINDOW_NO_REPLAY' if uncertain else 'SOURCE_WINDOW_ALREADY_ATTEMPTED_LABEL_MISSING'})
                        attempted_upper=max(label for label,_ in overlaps)
                        if attempted_upper>=upper:continue
                        if p['period']=='D1':lower=(datetime.fromisoformat(attempted_upper)+timedelta(days=1)).date().isoformat()
                        else:lower=(datetime.strptime(attempted_upper,intake.H4_FMT)+timedelta(seconds=1)).strftime(intake.H4_FMT)
                        p=intake.plan(p['asset'],p['period'],lower,upper,now=stamp,personal_expansion=expansion_group)
                    selected.append(p)
                if selected:result['batch_groups'].append({'assets':list(group),'planned_pages':len(selected)})
                pending.extend(selected)
            if price_batch is not None:max_price_requests=min(max_price_requests,2*len(EXPANSION_BATCHES[price_batch]))
            result['deferred_pages']=max(0,len(pending)-max_price_requests)
            pending=pending[:max_price_requests]
            if auto_daily_wait and daily_targets:
                # Include the single usage request. One 60.1s window per
                # seven requests includes an initial already-full minute.
                # 38 prices + one query => six windows, at most 361 seconds.
                # Actual provider/local credit checks and earlier ordinary
                # assets' priority remain unchanged.
                max_wait_seconds=max(240,math.ceil(math.ceil((len(pending)+1)/7)*60.1))
            if history_backfill and not pending:
                result['status']='HISTORY_NO_UNATTEMPTED_GAP';return result
            metadata_targets=metadata_pending()
            if not pending and not metadata_targets and not awaiting_gap:
                result['status']='EXPANSION_FIRST_READ_NO_REPLAY' if price_batch is not None else ('METADATA_NO_REPLAY' if metadata_batch is not None else ('PERSONAL_CAPTURE_PARTIAL' if any(x.get('status') in ('SOURCE_WINDOW_ALREADY_ATTEMPTED_LABEL_MISSING','SOURCE_PRIOR_UNKNOWN_WINDOW_NO_REPLAY') for x in result['pages']) else 'PERSONAL_CAPTURE_COMPLETE'))
                return result
            if key is None:key=credential_getter()
            if price_batch is not None:rights.match_account(grant,key)
            raw,t=request('/api_usage',{},key)
            provider_usage=usage(json.loads(raw),t)
            provider_seen_at=now()
            result['usage']=provider_usage
            if awaiting_gap:
                # The provider confirms today's quota, not lost historical
                # scope identities. Preserve the gap record permanently.
                with q:
                    q.execute("UPDATE quota_recovery_gap SET state='PROVIDER_USAGE_REVERIFIED',verified_receipt=? WHERE state='AWAITING_PROVIDER_USAGE'",(owner._json(provider_usage),))
                result['quota_recovery_state']='PROVIDER_USAGE_REVERIFIED'
            if metadata_batch is not None:
                result['expansion_metadata']={'batch':metadata_batch,'price_reads':'NOT_RUN','status_by_asset':capture_metadata(key,metadata_targets)}
                result['status']='METADATA_PASS_RECORDED'
                return result
            for idx,p in enumerate(pending):
                sid=owner._scope(p);req=p['request']
                if p.get('personal_expansion') is True and not rights.utc(grant['valid_from_utc'])<=now()<rights.utc(grant['valid_until_utc']):raise ValueError('EXPANSION_RIGHTS_EXPIRED')
                # Do not mark a never-sent scope on a known quota defer.
                t=gate()
                if p.get('personal_expansion') is True and not rights.utc(grant['valid_from_utc'])<=t<rights.utc(grant['valid_until_utc']):raise ValueError('EXPANSION_RIGHTS_EXPIRED')
                with db:
                    db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',(sid,p['asset'],p['period'],req['start_date'],req['end_date'],p['plan_sha256'],now().isoformat(),sha256(sid.encode()).hexdigest(),'ATTEMPTED'))
                try:raw,t=request('/time_series',req,key)
                except _NetworkStop as exc:
                    diagnostic=exc.diagnostic
                    if (not _batch or diagnostic.get('category')!='HTTP_STATUS'
                            or diagnostic.get('status_code')!=400
                            or diagnostic.get('local_parameter') not in set(_LOCAL_DATE_MESSAGES.values())):
                        raise
                    # Keep both debit and request scope ATTEMPTED. Never retry
                    # even a definitive local error; only unrelated queued pages
                    # may continue, each through the same quota/rights gate.
                    result['pages'].append({'asset':p['asset'],'period':p['period'],
                        'status':'HTTP400_LOCAL_PARAMETER_NO_REPLAY',
                        'network_diagnostic':{**diagnostic,'phase':'PRICE'}})
                    continue
                try:
                    receipt,rows,bad=intake.validate_response(raw,p,t)
                    if not rows:raise ValueError('PERSONAL_NO_VALID_ROWS')
                except ValueError as exc:
                    # Only a valid provider JSON success bound to the requested
                    # instrument/interval may be isolated. Auth/quota/status,
                    # bad metadata, malformed JSON and network errors stop run.
                    payload=json.loads(raw)
                    meta=payload.get('meta') if isinstance(payload,dict) else None
                    local_codes={'EMPTY_OR_TRUNCATED_PAGE_STOP','ROW_SHAPE_STOP','LABEL_SCOPE_STOP','LABEL_TYPE','DAILY_LABEL_FORMAT','H4_LABEL_FORMAT','FUTURE_DAILY_LABEL_STOP','UNFINISHED_H4_STOP','H4_SOURCE_PHASE_UNPROVED','LABEL_DUPLICATE_OR_ORDER_STOP','PERSONAL_NO_VALID_ROWS'}
                    code=str(exc)
                    if not _batch or code not in local_codes or payload.get('status')!='ok' or not isinstance(meta,dict) or meta.get('symbol')!=req['symbol'] or meta.get('interval')!=req['interval']:
                        raise
                    with db:db.execute('UPDATE attempts SET status=? WHERE scope_id=?',('REJECTED_PROVIDER_DATA',sid))
                    result['pages'].append({'asset':p['asset'],'period':p['period'],'status':code})
                    continue
                receipt.update(schema='GDT_PERSONAL_CAPTURE_V1',lane='PRIVATE_CURRENT_PRODUCT',scope_id=sid,request_plan=p,
                    accepted_rows_sha256=owner._digest(rows),invalid_labels_sha256=owner._digest(bad),
                    historical_scientific_use='FORBIDDEN',personal_scope='GDT_USER_20261230_PRIVATE_PERSONAL',
                    actual_network_verified=True,source_owner_registered=False)
                if p.get('personal_expansion') is True:
                    receipt.update(expansion_rights_sha256=grant_pin,expansion_provider_entitlement_sha256=grant['provider_entitlement_evidence_sha256'],private_only=True)
                with db:
                    db.execute('INSERT INTO captures VALUES(?,?,?)',(sid,owner._json(receipt),raw))
                    db.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[(sid,*r) for r in rows])
                    db.executemany('INSERT INTO invalid_labels VALUES(?,?)',[(sid,v) for v in bad])
                    db.execute('UPDATE attempts SET status=? WHERE scope_id=?',('CAPTURED',sid))
                result['pages'].append({k:receipt[k] for k in ('asset','period','valid_rows','invalid_rows','source_rows','captured_at_utc','body_sha256')})
            result['status']='PERSONAL_CAPTURE_PARTIAL' if any(x.get('status') not in (None,'EXISTING_SCOPE_NO_REPLAY') for x in result['pages']) or (_batch and result['deferred_pages']) else 'PERSONAL_CAPTURE_COMPLETE'
        except Exception as e:
            if _batch and 'pending' in locals():
                result['deferred_pages']+=sum(not db.execute('SELECT 1 FROM attempts WHERE scope_id=?',(owner._scope(p),)).fetchone() for p in pending)
            code=str(e) if isinstance(e,ValueError) else ''
            result['status']=code if code in {'PERSONAL_MINUTE_QUOTA_DEFER','PERSONAL_LOCAL_QUOTA_STOP','PERSONAL_PROVIDER_QUOTA_STOP','PERSONAL_NETWORK_SCOPE_STOP','PERSONAL_HTTP_STOP','PERSONAL_RESPONSE_STOP','PERSONAL_NETWORK_OR_HTTP_STOP','PROBE_PLAN_OR_QUOTA_UNVERIFIED','RESPONSE_STATUS_STOP','RESPONSE_ASSET_OR_INTERVAL_STOP','OUTPUT_TIMEZONE_CONFLICT','H4_SOURCE_PHASE_UNPROVED','EXPANSION_RIGHTS_ACCOUNT_MISMATCH','EXPANSION_RIGHTS_EXPIRED','RECOVERY_PROVIDER_USAGE_REQUIRED'} else 'PERSONAL_CAPTURE_STOP'
        finally:
            result['started_at_utc']=started.isoformat();result['finished_at_utc']=now().isoformat()
            result['db_integrity']=db.execute('PRAGMA quick_check').fetchone()[0]
    return result


def collect_batches(root,*,assets=ALLOWED,credential_getter,old_attempts=(),legacy_lock=None,lock_path=None,max_wait_seconds=None,metadata_batch=None,price_batch=None,expansion_rights=None,registered_expansion=None,metadata_assets=None,crypto_price=False,crypto_incremental=False,history_backfill=False):
    """Candidate daily collector for the twelve approved non-M5 assets.
    One writer, one usage probe if work exists, disjoint groups of up to two
    assets/four pages, at most 24 ordinary or 38 registered FX price requests.
    Normal wait is at most four minutes; default registered daily can derive
    up to 361 seconds from actual pending scopes. No failed/unknown retry.
    """
    if max_wait_seconds is None and not (registered_expansion is not None and metadata_batch is None and price_batch is None and not crypto_price and not history_backfill):
        max_wait_seconds=240
    return collect(root,assets=assets,credential_getter=credential_getter,
        old_attempts=old_attempts,legacy_lock=legacy_lock,lock_path=lock_path,
        max_price_requests=2*len(assets)+(14 if registered_expansion is not None and price_batch is None else 0),_batch=True,max_wait_seconds=max_wait_seconds,metadata_batch=metadata_batch,price_batch=price_batch,expansion_rights=expansion_rights,registered_expansion=registered_expansion,metadata_assets=metadata_assets,crypto_price=crypto_price,crypto_incremental=crypto_incremental,history_backfill=history_backfill)
