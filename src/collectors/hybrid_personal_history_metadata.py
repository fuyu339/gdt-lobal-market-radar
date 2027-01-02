"""Default-disabled, metadata-only history availability observations.
Called after the healthy daily private report; uses ordinary production lock,
quota ledger and durable publish/readback callback. Never grants price rights.
"""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from hashlib import sha256
from pathlib import Path
import base64,hmac,json,secrets,sqlite3,time
from . import hybrid_personal_collector as collector
from . import hybrid_personal_history_preflight as pre
from . import hybrid_personal_expansion_rights as rights
from . import hybrid_twelve_current as intake,hybrid_twelve_owner as owner
from .windows_twelve_metadata_probe import usage,symbol_metadata,_check_response

UTC=timezone.utc
INTERVAL={'MN':'1month','W1':'1week','D1':'1day','H4':'4h'}
STEPS=('directory','MN','W1','D1','H4')
# Metadata only: the remaining nine exact FX identities in the 69-asset
# production configuration. Do not extend pre.ASSETS or any price route.
ADDITIONAL_FX_METADATA={'G04':'EUR/USD','G05':'GBP/USD','G06':'AUD/USD',
    'G07':'NZD/USD','G08':'USD/JPY','G09':'USD/CHF','G10':'USD/CAD',
    'G17':'EUR/GBP','G30':'EUR/CAD'}

def metadata_assets():
    return {**pre.ASSETS,**ADDITIONAL_FX_METADATA}

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()

def routes(symbol):
    if symbol not in metadata_assets().values():return ()
    return (('/symbol_search',{'symbol':symbol,'show_plan':'true'}),
            *(('/earliest_timestamp',{'symbol':symbol,'interval':interval,**({'timezone':'UTC'} if p=='H4' else {})})
              for p,interval in INTERVAL.items()))

def allowed(path,params):
    return any((path,params) in routes(symbol) for symbol in metadata_assets().values())

def _reject_prices(value):
    if isinstance(value,dict):
        if set(value)&{'values','price','quote','open','high','low','close','volume','bid','ask'}:raise ValueError('HISTORY_METADATA_PRICE_FIELDS')
        for item in value.values():_reject_prices(item)
    elif isinstance(value,list):
        for item in value:_reject_prices(item)

def earliest_label(raw,period,received):
    _check_response(raw)
    if set(raw)-{'status','datetime','unix_time'}:raise ValueError('HISTORY_METADATA_RESPONSE_SHAPE')
    if raw.get('status') not in (None,'ok'):raise ValueError('HISTORY_METADATA_RESPONSE_SHAPE')
    value=raw['datetime'];unix=raw['unix_time']
    if type(unix) is str and unix.lstrip('-').isdigit():unix=int(unix)
    if type(unix) is not int:raise ValueError('HISTORY_METADATA_UNIX')
    if period=='H4':
        stamp=pre.label(period,value)
        if int(stamp.timestamp())!=unix:raise ValueError('HISTORY_METADATA_UTC')
        label=value
    else:
        # Native nonintraday labels are dates, not artificial UTC bars. The
        # returned Unix time is retained verbatim; no source calendar inferred.
        if type(value) is not str:raise ValueError('HISTORY_METADATA_LABEL')
        if len(value)==19:
            stamp=datetime.strptime(value,'%Y-%m-%d %H:%M:%S')
            if stamp.strftime('%Y-%m-%d %H:%M:%S')!=value or stamp.time()!=datetime.min.time():raise ValueError('HISTORY_METADATA_LABEL')
            value=value[:10]
        stamp=pre.label(period,value)
        if abs((stamp-datetime.fromtimestamp(unix,UTC)).total_seconds())>86400:raise ValueError('HISTORY_METADATA_UNIX')
        label=value
    if stamp>received:raise ValueError('HISTORY_METADATA_FUTURE')
    return label

def reuse_v1_identity_metadata(q,binding):
    """Reuse exact verified directory/D1/H4 observations, not price rights.

    Existing V1 expansion metadata needs only this restricted identity and
    earliest-label proof. Never overwrite previously attempted V1 metadata.
    """
    from .windows_twelve_metadata_probe import earliest
    q.execute('CREATE TABLE IF NOT EXISTS expansion_metadata(asset TEXT PRIMARY KEY,batch TEXT NOT NULL,status TEXT NOT NULL,started_utc TEXT NOT NULL,receipt TEXT)')
    added=0
    for batch,items in collector.EXPANSION_BATCHES.items():
        for asset,symbol in items:
            if q.execute('SELECT 1 FROM expansion_metadata WHERE asset=?',(asset,)).fetchone():continue
            rows={s:(status,t,raw) for s,status,t,raw in q.execute("SELECT step,status,observed_at_utc,receipt_json FROM history_metadata_steps WHERE asset=? AND step IN ('directory','D1','H4')",(asset,))}
            if set(rows)!=set(('directory','D1','H4')) or rows['directory'][0]!='BASIC_DIRECTORY_OBSERVED' or any(rows[p][0]!='EARLIEST_METADATA_OBSERVED' for p in ('D1','H4')):continue
            proof={'asset':asset,'symbol':symbol,'price_entitlement':'NOT_VERIFIED','price_reads':'NOT_RUN'}
            for i,s in enumerate(('directory','D1','H4')):
                status,t,raw=rows[s];r=json.loads(raw,object_pairs_hook=intake._unique);body=base64.b64decode(r['raw_response_b64'],validate=True)
                expected=routes(symbol)[STEPS.index(s)][1]
                if (r['schema'],r['account_binding'],r['asset'],r['symbol'],r['period'],r['request'],r['body_sha256'],r['price_rights_review'])!=('GDT_PRIVATE_HISTORY_METADATA_OBSERVATION_V1',binding,asset,symbol,s,expected,pre.digest(body),'NOT_VERIFIED'):raise ValueError('HISTORY_METADATA_V1_REUSE_SCOPE')
                parsed=json.loads(body,object_pairs_hook=intake._unique);_reject_prices(parsed)
                proof['directory' if s=='directory' else s]=symbol_metadata(parsed,symbol) if s=='directory' else earliest(parsed,INTERVAL[s])
                proof[f'receipt_{i}']={'sha256':r['body_sha256'],'received_at_utc':r['observed_at_utc']}
            proof['status']='METADATA_COMPLETE_PRICE_RIGHTS_UNVERIFIED';proof['derived_from_review_only_history_metadata']=True
            with q:q.execute('INSERT INTO expansion_metadata VALUES(?,?,?,?,?)',(asset,batch,proof['status'],rows['directory'][1],canonical(proof).decode()))
            added+=1
    q.commit();return added

def execute_after_report(root,credential_getter,*,lock_path,publish_intent,enabled=False,
                         now=collector.now,send=collector._send,sleep=time.sleep,
                         monotonic=time.monotonic,reserve_credits=30,max_seconds=600):
    result={'status':'HISTORY_METADATA_DISABLED','actual_requests':0,'confirmed_http_200':0,
            'new_metadata':0,'price_requests':0,'new_rows':0,'price_entitlement':'NOT_VERIFIED',
            'retention_rights':'NOT_VERIFIED','native_calendar':'NOT_VERIFIED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    if enabled is not True:return result
    if not callable(publish_intent) or type(max_seconds)is not int or not 60<=max_seconds<=5400 or type(reserve_credits)is not int or reserve_credits<30:raise ValueError('HISTORY_METADATA_BOUNDS')
    root=owner._private_dir(Path(root));lock_path=Path(lock_path)
    if lock_path not in (root/'production.lock',root.parent/'production.lock'):raise ValueError('HISTORY_METADATA_LOCK')
    owner._private_file(root/'personal-quota.sqlite')
    start=monotonic();epoch=now().astimezone(UTC).date()
    with collector.locked(lock_path),closing(sqlite3.connect(root/'personal-quota.sqlite',timeout=5)) as q:
        q.execute('PRAGMA synchronous=FULL');q.execute('PRAGMA foreign_keys=ON')
        q.executescript('''CREATE TABLE IF NOT EXISTS history_metadata_account(singleton INTEGER PRIMARY KEY CHECK(singleton=1),salt TEXT NOT NULL,binding TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS history_metadata_usage(debit_id INTEGER PRIMARY KEY REFERENCES debits(id),receipt_json TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS history_metadata_steps(asset TEXT NOT NULL,step TEXT NOT NULL,status TEXT NOT NULL,request_json TEXT NOT NULL,observed_at_utc TEXT NOT NULL,debit_id INTEGER NOT NULL REFERENCES debits(id),receipt_json TEXT,PRIMARY KEY(asset,step));''')
        def checkpoint():
            x=publish_intent()
            if not isinstance(x,dict) or x.get('status')!='PRIVATE_BACKUP_OK' or not x.get('manifest'):raise ValueError('HISTORY_METADATA_CHECKPOINT')
        def pending():
            statuses={(a,s):v for a,s,v in q.execute('SELECT asset,step,status FROM history_metadata_steps')}
            for asset,symbol in metadata_assets().items():
                if (asset,'directory') not in statuses:yield asset,symbol,'directory'
                elif statuses[asset,'directory']!='BASIC_DIRECTORY_OBSERVED':continue
                else:
                    for period in INTERVAL:
                        if (asset,period) not in statuses:yield asset,symbol,period
        if next(pending(),None) is None:
            binding=q.execute('SELECT binding FROM history_metadata_account WHERE singleton=1').fetchone()
            if binding and reuse_v1_identity_metadata(q,binding[0]):checkpoint()
            return {**result,'status':'HISTORY_METADATA_NO_PENDING'}
        def left():return max(0,int(max_seconds-(monotonic()-start)))
        def current():return now().astimezone(UTC).date()==epoch and left()>=30
        def gate(meter=None):
            while True:
                if not current():raise ValueError('HISTORY_METADATA_TIME_DEFER')
                t=now();stamps=[datetime.fromisoformat(x[0]) for x in q.execute('SELECT start_utc FROM debits')]
                c=intake.quota_decision(stamps,now=t)
                if c['rolling_24h_reserved']+collector.PRIOR_UNKNOWN+reserve_credits>=790:raise ValueError('HISTORY_METADATA_LOCAL_QUOTA_STOP')
                if meter and meter['daily_usage']+result['actual_requests']+collector.PRIOR_UNKNOWN+reserve_credits>=790:raise ValueError('HISTORY_METADATA_PROVIDER_QUOTA_STOP')
                recent=sorted(x for x in stamps if x>t-timedelta(seconds=60))
                wait=max(0,(recent[-7]+timedelta(seconds=60.1)-t).total_seconds()) if len(recent)>=7 else 0
                if meter and meter['current_usage']+result['actual_requests']>=7:
                    wait=max(wait,max(0,(pre.utc(meter['usage_timestamp_utc'])+timedelta(seconds=60.1)-t).total_seconds()))
                if not wait:return t
                if left()<wait+30:raise ValueError('HISTORY_METADATA_MINUTE_DEFER')
                sleep(wait)
        def debit(t,kind):return q.execute('INSERT INTO debits(start_utc,kind,outcome) VALUES(?,?,?)',(t.isoformat(),kind,'ATTEMPTED')).lastrowid
        try:
            t=gate();key=credential_getter();old=q.execute('SELECT salt,binding FROM history_metadata_account WHERE singleton=1').fetchone()
            salt=old[0] if old else secrets.token_hex(32);binding=hmac.new(key.encode(),bytes.fromhex(salt),sha256).hexdigest()
            if old and not hmac.compare_digest(binding,old[1]):raise ValueError('HISTORY_METADATA_ACCOUNT_MISMATCH')
            with q:
                if not old:q.execute('INSERT INTO history_metadata_account VALUES(1,?,?)',(salt,binding))
                uid=debit(t,'/api_usage')
            checkpoint()
            if not current():raise ValueError('HISTORY_METADATA_TIME_DEFER')
            result['actual_requests']+=1;raw,received=send('/api_usage',{},key)
            if type(raw)is not bytes or not 0<len(raw)<=intake.MAX_BYTES or key.encode() in raw:raise ValueError('HISTORY_METADATA_USAGE_BODY')
            parsed=json.loads(raw,object_pairs_hook=intake._unique);_reject_prices(parsed)
            meter=usage(parsed,received)
            if pre.utc(meter['usage_timestamp_utc']).date()!=epoch:raise ValueError('HISTORY_METADATA_USAGE_EPOCH')
            usage_receipt={'schema':'GDT_PRIVATE_HISTORY_METADATA_USAGE_V1','account_binding':binding,'observed_at_utc':received.isoformat(),'body_sha256':pre.digest(raw),'raw_response_b64':base64.b64encode(raw).decode(),'usage':meter}
            usage_pin=pre.digest(canonical(usage_receipt))
            with q:
                q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',uid))
                q.execute('INSERT INTO history_metadata_usage VALUES(?,?)',(uid,canonical(usage_receipt).decode()))
            result['confirmed_http_200']+=1;checkpoint();result['usage']=meter
            while (step:=next(pending(),None)) is not None:
                asset,symbol,which=step
                path,params=routes(symbol)[STEPS.index(which)]
                t=gate(meter)
                with q:
                    rid=debit(t,path)
                    q.execute('INSERT INTO history_metadata_steps VALUES(?,?,?,?,?,?,NULL)',(asset,which,'ATTEMPTED_UNKNOWN',canonical(params).decode(),t.isoformat(),rid))
                checkpoint()
                if not current():raise ValueError('HISTORY_METADATA_TIME_DEFER')
                result['actual_requests']+=1;raw,received=send(path,params,key)
                result['confirmed_http_200']+=1
                with q:q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',rid))
                try:
                    if type(raw)is not bytes or not 0<len(raw)<=intake.MAX_BYTES or key.encode() in raw:raise ValueError('HISTORY_METADATA_BODY')
                    parsed=json.loads(raw,object_pairs_hook=intake._unique);_reject_prices(parsed)
                    if which=='directory':
                        meta=symbol_metadata(parsed,symbol)
                        status='BASIC_DIRECTORY_OBSERVED' if meta['minimum_plan']=='BASIC_DIRECTORY' else 'HIGHER_OR_UNKNOWN_PLAN'
                        label=None
                    else:
                        label=earliest_label(parsed,which,received);status='EARLIEST_METADATA_OBSERVED'
                except (ValueError,KeyError,TypeError,RuntimeError,OverflowError):
                    with q:q.execute('UPDATE history_metadata_steps SET status=? WHERE asset=? AND step=?',('REJECTED_METADATA',asset,which))
                    checkpoint();continue
                receipt={'schema':'GDT_PRIVATE_HISTORY_METADATA_OBSERVATION_V1','provider':pre.PROVIDER,
                         'account_binding':binding,'asset':asset,'symbol':symbol,'period':which,
                         'source_timezone':'UTC' if which=='H4' else 'NATIVE_UNVERIFIED',
                         'observed_at_utc':received.isoformat(),'request':params,'raw_response_b64':base64.b64encode(raw).decode(),
                         'body_sha256':pre.digest(raw),'earliest_label':label,'account_plan':'basic','usage_receipt_sha256':usage_pin,
                         'calendar_review':'NOT_VERIFIED','price_rights_review':'NOT_VERIFIED','retention_review':'NOT_VERIFIED'}
                with q:q.execute('UPDATE history_metadata_steps SET status=?,receipt_json=? WHERE asset=? AND step=?',(status,canonical(receipt).decode(),asset,which))
                checkpoint();result['new_metadata']+=1
            if reuse_v1_identity_metadata(q,binding):checkpoint()
            result['status']='HISTORY_METADATA_BATCH_COMPLETE'
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError,RuntimeError):result['status']='HISTORY_METADATA_STOP_PRESERVE_ATTEMPTS'
    return result
