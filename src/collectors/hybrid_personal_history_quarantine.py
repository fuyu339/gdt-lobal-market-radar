"""Single-page D1 private raw historical pilot. No calendar or scientific admission.

Only an independently reviewed private price/retention registration plus actual
same-account directory and earliest receipts permits a request. A hash binds
the review; it does not itself establish legal truth. This module issues no
registration, has no CLI or standalone collector, and is off by default.
"""
import base64,json,sqlite3,time
from contextlib import closing
from datetime import timedelta,timezone,datetime
from decimal import Decimal
from pathlib import Path
from . import hybrid_personal_history_preflight as pre
from . import hybrid_personal_history_metadata as metadata
from . import hybrid_personal_collector as collector
from . import hybrid_personal_expansion_rights as rights
from . import hybrid_twelve_current as intake,hybrid_twelve_owner as owner
from .windows_twelve_metadata_probe import usage,symbol_metadata

REGISTRY='GDT-production-v1-private-history-quarantine-registration.json'
SCHEMA='GDT_PRIVATE_HISTORY_QUARANTINE_GRANT_V1'
UTC=timezone.utc
canonical=metadata.canonical

def registered(store,now):
    names=store.names(REGISTRY)
    if not names:return None
    if names!=[REGISTRY]:raise ValueError('QUARANTINE_REGISTRY_AMBIGUOUS')
    return parse_registration(store.get(REGISTRY),now)

def parse_registration(packed,now):
    if not 0<len(packed)<=1024*1024:raise ValueError('QUARANTINE_REGISTRY_SIZE')
    p=json.loads(packed,object_pairs_hook=intake._unique)
    keys=('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64')
    if set(p)!=set(keys)|{'schema'} or p['schema']!='GDT_PRIVATE_HISTORY_QUARANTINE_REGISTRATION_V1':raise ValueError('QUARANTINE_REGISTRY_SHAPE')
    raw,provider,retention,review=tuple(base64.b64decode(p[k],validate=True) for k in keys)
    if not all(0<len(x)<=256*1024 for x in (raw,provider,retention,review)):raise ValueError('QUARANTINE_EVIDENCE_SIZE')
    g=json.loads(raw,object_pairs_hook=intake._unique)
    fields={'schema','provider','account_plan','account_salt','account_binding','valid_from_utc','valid_until_utc','provider_evidence_sha256','retention_evidence_sha256','review_sha256','private_only','asset','symbol','period','first','last','directory_body_sha256','earliest_body_sha256'}
    if set(g)!=fields or (g['schema'],g['provider'],g['account_plan'],g['private_only'],g['period'])!=(SCHEMA,pre.PROVIDER,'basic',True,'D1') or g['asset'] not in pre.CURRENT or g['symbol']!=pre.CURRENT[g['asset']]:raise ValueError('QUARANTINE_SCOPE')
    if any(not isinstance(g[k],str) or not pre.HEX.fullmatch(g[k]) for k in ('account_salt','account_binding','provider_evidence_sha256','retention_evidence_sha256','review_sha256','directory_body_sha256','earliest_body_sha256')):raise ValueError('QUARANTINE_PIN')
    if (pre.digest(provider),pre.digest(retention),pre.digest(review))!=(g['provider_evidence_sha256'],g['retention_evidence_sha256'],g['review_sha256']):raise ValueError('QUARANTINE_EVIDENCE_BINDING')
    expected={k:v for k,v in g.items() if k not in ('schema','review_sha256')}
    expected.update(schema='GDT_PRIVATE_HISTORY_QUARANTINE_REVIEW_V1',decision='APPROVED_PRIVATE_RAW_D1_ONLY_NO_SCIENTIFIC_ADMISSION')
    if json.loads(review,object_pairs_hook=intake._unique)!=expected:raise ValueError('QUARANTINE_REVIEW_SCOPE')
    if not rights.utc(g['valid_from_utc'])<=now<rights.utc(g['valid_until_utc']):raise ValueError('QUARANTINE_GRANT_EXPIRED')
    lo,hi=pre.label('D1',g['first']),pre.label('D1',g['last'])
    if not 1<=(hi-lo).days<=30 or g['last']>=intake.MINIMUM['D1'] or lo<now.astimezone(UTC)-timedelta(days=3660) or hi+timedelta(days=2)>now:raise ValueError('QUARANTINE_RANGE')
    return g,pre.digest(raw),packed

def verify_metadata(q,g):
    if q.execute('SELECT salt,binding FROM history_metadata_account WHERE singleton=1').fetchone()!=(g['account_salt'],g['account_binding']):raise ValueError('QUARANTINE_METADATA_ACCOUNT')
    for step,status,pin in (('directory','BASIC_DIRECTORY_OBSERVED',g['directory_body_sha256']),('D1','EARLIEST_METADATA_OBSERVED',g['earliest_body_sha256'])):
        observed=q.execute('SELECT status,receipt_json,debit_id FROM history_metadata_steps WHERE asset=? AND step=?',(g['asset'],step)).fetchone()
        if not observed or observed[0]!=status or q.execute('SELECT outcome FROM debits WHERE id=?',(observed[2],)).fetchone()!=('HTTP_200',):raise ValueError('QUARANTINE_METADATA_STATUS')
        r=json.loads(observed[1],object_pairs_hook=intake._unique);raw=base64.b64decode(r['raw_response_b64'],validate=True)
        if (r['schema'],r['provider'],r['account_binding'],r['asset'],r['symbol'],r['period'],r['body_sha256'],pre.digest(raw),r['request'])!=('GDT_PRIVATE_HISTORY_METADATA_OBSERVATION_V1',pre.PROVIDER,g['account_binding'],g['asset'],g['symbol'],step,pin,pin,metadata.routes(g['symbol'])[metadata.STEPS.index(step)][1]):raise ValueError('QUARANTINE_METADATA_BINDING')
        parsed=json.loads(raw,object_pairs_hook=intake._unique)
        if step=='directory':
            if symbol_metadata(parsed,g['symbol'])['minimum_plan']!='BASIC_DIRECTORY':raise ValueError('QUARANTINE_METADATA_PLAN')
            matches=[x for x in parsed['data'] if isinstance(x,dict) and x.get('symbol')==g['symbol']]
            if matches[0].get('exchange_timezone')!='Australia/Sydney':raise ValueError('QUARANTINE_METADATA_NATIVE_ZONE')
        elif metadata.earliest_label(parsed,'D1',rights.utc(r['observed_at_utc']))>g['first']:raise ValueError('QUARANTINE_BEFORE_EARLIEST')

def schema(q):
    q.executescript("""CREATE TABLE IF NOT EXISTS history_quarantine_attempts(scope_id TEXT PRIMARY KEY,asset TEXT NOT NULL,period TEXT NOT NULL,lower_label TEXT NOT NULL,upper_label TEXT NOT NULL,status TEXT NOT NULL,registration BLOB NOT NULL,grant_sha256 TEXT NOT NULL,debit_id INTEGER NOT NULL REFERENCES debits(id));
CREATE TABLE IF NOT EXISTS history_quarantine_captures(scope_id TEXT PRIMARY KEY REFERENCES history_quarantine_attempts(scope_id),receipt_json TEXT NOT NULL,raw BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS history_quarantine_usage(debit_id INTEGER PRIMARY KEY REFERENCES debits(id),receipt_json TEXT NOT NULL,raw BLOB NOT NULL);""")

def exclusions(q):
    if not q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='history_quarantine_attempts'").fetchone():return []
    return [dict(zip(('asset','period','lower_label','upper_label'),r)) for r in q.execute('SELECT asset,period,lower_label,upper_label FROM history_quarantine_attempts')]

def overlap(c,table,g):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():return False
    return bool(c.execute(f"SELECT 1 FROM {table} WHERE asset=? AND period='D1' AND lower_label<=? AND upper_label>=? LIMIT 1",(g['asset'],g['last'],g['first'])).fetchone())

def args(g):
    return {'symbol':g['symbol'],'interval':'1day','start_date':g['first'],'end_date':g['last'],'outputsize':'32','order':'ASC'}

def validate(raw,g,received):
    if type(raw)is not bytes or not 0<len(raw)<=intake.MAX_BYTES:raise ValueError('QUARANTINE_BODY')
    p=json.loads(raw,object_pairs_hook=intake._unique,parse_float=str,parse_int=str);m=p['meta'];values=p['values']
    if p['status']!='ok' or (m['symbol'],m['interval'],m.get('type'))!=(g['symbol'],'1day','Physical Currency') or any(m[k]!='Australia/Sydney' for k in ('timezone','exchange_timezone') if k in m) or not isinstance(values,list) or not 1<=len(values)<32:raise ValueError('QUARANTINE_RESPONSE_SCOPE')
    rows=[];prior=None
    for item in values:
        label=item['datetime'];t=pre.label('D1',label)
        if not g['first']<=label<=g['last'] or t+timedelta(days=2)>received or (prior is not None and label<=prior):raise ValueError('QUARANTINE_RESPONSE_LABEL')
        s=tuple(str(item[k]) for k in ('open','high','low','close'));o,h,l,c=map(Decimal,s)
        if any(len(k)>=40 for k in s) or not all(v.is_finite() and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:raise ValueError('QUARANTINE_RESPONSE_OHLC')
        rows.append((label,*s));prior=label
    return rows

def execute_after_report(root,store,credential_getter,*,lock_path,publish_intent,enabled=False,now=collector.now,send=collector._send,sleep=time.sleep,monotonic=time.monotonic,max_seconds=600,reserve_credits=30):
    r={'status':'QUARANTINE_DISABLED','actual_requests':0,'confirmed_http_200':0,'quarantined_rows':0,'new_rows':0,'native_calendar':'NOT_VERIFIED','scientific_admission':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    if enabled is not True:return r
    reg=registered(store,now())
    if reg is None:return {**r,'status':'QUARANTINE_NO_REVIEWED_REGISTRATION'}
    g,pin,packed=reg
    if not callable(publish_intent) or type(max_seconds)is not int or not 120<=max_seconds<=5400 or type(reserve_credits)is not int or reserve_credits<30:raise ValueError('QUARANTINE_EXECUTION_BOUNDS')
    root=owner._private_dir(Path(root));lock_path=Path(lock_path)
    if lock_path not in (root/'production.lock',root.parent/'production.lock'):raise ValueError('QUARANTINE_LOCK_SCOPE')
    owner._private_file(root/'personal-quota.sqlite');owner._private_file(root/'current-product.sqlite')
    start=monotonic();epoch=now().astimezone(UTC).date()
    with collector.locked(lock_path),closing(sqlite3.connect(root/'personal-quota.sqlite',timeout=5)) as q,closing(sqlite3.connect((root/'current-product.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        q.execute('PRAGMA synchronous=FULL');q.execute('PRAGMA foreign_keys=ON');schema(q)
        def checkpoint():
            x=publish_intent()
            if not isinstance(x,dict) or x.get('status')!='PRIVATE_BACKUP_OK' or not x.get('manifest'):raise ValueError('QUARANTINE_CHECKPOINT')
        def current():
            t=now();return t.astimezone(UTC).date()==epoch and rights.utc(g['valid_from_utc'])<=t<rights.utc(g['valid_until_utc']) and max_seconds-(monotonic()-start)>=30
        def gate(m=None):
            while current():
                t=now();stamps=[datetime.fromisoformat(x[0]) for x in q.execute('SELECT start_utc FROM debits')]
                c=intake.quota_decision(stamps,now=t)
                if c['rolling_24h_reserved']+collector.PRIOR_UNKNOWN+reserve_credits+1>=790 or (m and m['daily_usage']+r['actual_requests']+collector.PRIOR_UNKNOWN+reserve_credits+1>=790):raise ValueError('QUARANTINE_QUOTA_STOP')
                recent=sorted(x for x in stamps if x>t-timedelta(seconds=60))
                wait=max(0,(recent[-7]+timedelta(seconds=60.1)-t).total_seconds()) if len(recent)>=7 else 0
                if m and m['current_usage']+r['actual_requests']>=7:wait=max(wait,max(0,(pre.utc(m['usage_timestamp_utc'])+timedelta(seconds=60.1)-t).total_seconds()))
                if not wait:return t
                if max_seconds-(monotonic()-start)<wait+30:break
                sleep(wait)
            raise ValueError('QUARANTINE_DEFER')
        def debit(t,path):return q.execute('INSERT INTO debits(start_utc,kind,outcome) VALUES(?,?,?)',(t.isoformat(),path,'ATTEMPTED')).lastrowid
        try:
            if overlap(db,'attempts',g) or overlap(q,'history_v2_attempts',g) or overlap(q,'history_quarantine_attempts',g):return {**r,'status':'QUARANTINE_OVERLAP_NO_REPLAY'}
            verify_metadata(q,g);key=credential_getter();rights.match_account(g,key)
            t=gate()
            with q:uid=debit(t,'/api_usage')
            checkpoint()
            if not current():raise ValueError('QUARANTINE_DEFER')
            r['actual_requests']+=1;raw,received=send('/api_usage',{},key)
            if type(raw)is not bytes or not 0<len(raw)<=intake.MAX_BYTES or key.encode() in raw:raise ValueError('QUARANTINE_USAGE_BODY')
            m=usage(json.loads(raw,object_pairs_hook=intake._unique),received)
            if pre.utc(m['usage_timestamp_utc']).date()!=epoch:raise ValueError('QUARANTINE_USAGE_EPOCH')
            meter_receipt={'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_USAGE_V1','grant_sha256':pin,'body_sha256':pre.digest(raw),'received_at_utc':received.isoformat(),'usage':m}
            with q:
                q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',uid))
                q.execute('INSERT INTO history_quarantine_usage VALUES(?,?,?)',(uid,canonical(meter_receipt).decode(),raw))
            r['confirmed_http_200']+=1;checkpoint();r['usage']=m
            t=gate(m);sid=pre.digest(canonical([g['asset'],'D1',g['first'],g['last']]))
            with q:
                rid=debit(t,'/time_series')
                q.execute('INSERT INTO history_quarantine_attempts VALUES(?,?,?,?,?,?,?,?,?)',(sid,g['asset'],'D1',g['first'],g['last'],'ATTEMPTED_UNKNOWN',packed,pin,rid))
            checkpoint()
            if not current():raise ValueError('QUARANTINE_DEFER')
            r['actual_requests']+=1;raw,received=send('/time_series',args(g),key)
            r['confirmed_http_200']+=1
            try:
                if key.encode() in raw:raise ValueError('QUARANTINE_SECRET_IN_BODY')
                rows=validate(raw,g,received)
            except (ValueError,KeyError,TypeError,ArithmeticError):
                with q:
                    q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',rid))
                    q.execute('UPDATE history_quarantine_attempts SET status=? WHERE scope_id=?',('REJECTED_PROVIDER_DATA',sid))
                checkpoint();return {**r,'status':'QUARANTINE_REJECTED_PROVIDER_DATA'}
            receipt={'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_RECEIPT_V1','provider':pre.PROVIDER,'grant_sha256':pin,'request':args(g),'body_sha256':pre.digest(raw),'rows_sha256':pre.digest(canonical(rows)),'observed_labels':[v[0] for v in rows],'received_at_utc':received.isoformat(),'native_calendar':'NOT_VERIFIED','scientific_admission':False,'completeness':'NOT_VERIFIED'}
            with q:
                q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',rid))
                q.execute('INSERT INTO history_quarantine_captures VALUES(?,?,?)',(sid,canonical(receipt).decode(),raw))
                q.execute('UPDATE history_quarantine_attempts SET status=? WHERE scope_id=?',('QUARANTINED',sid))
            checkpoint();r.update(status='QUARANTINE_CAPTURED_PRIVATE_ONLY',quarantined_rows=len(rows))
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError,RuntimeError):r['status']='QUARANTINE_STOP_PRESERVE_ATTEMPTS'
    return r

def review_existing_with_native_calendar(q,store,scope_id,now):
    """Offline strict verification of previously quarantined bytes only.

    No price transport, promotion, archive mutation, formal A, or current
    qualification. Still requires existing independently reviewed native grant
    and calendar; report missing labels, never manufacture observations.
    """
    from . import hybrid_personal_history_executor as strict
    r=q.execute("SELECT a.status,a.registration,a.grant_sha256,a.asset,a.period,a.lower_label,a.upper_label,c.receipt_json,c.raw,d.start_utc,d.outcome FROM history_quarantine_attempts a JOIN history_quarantine_captures c USING(scope_id) JOIN debits d ON a.debit_id=d.id WHERE scope_id=?",(scope_id,)).fetchone()
    if not r:raise ValueError('QUARANTINE_CAPTURE_MISSING')
    status,pack,pin,asset,period,lo,hi,receipt_json,raw,attempted,outcome=r
    old,old_pin,_=parse_registration(pack,rights.utc(attempted))
    receipt=json.loads(receipt_json,object_pairs_hook=intake._unique)
    received=rights.utc(receipt['received_at_utc'])
    if not rights.utc(attempted)<=received<=now:raise ValueError('QUARANTINE_RECEIPT_CLOCK')
    rows=validate(raw,old,received)
    if (status,outcome,pin,asset,period,lo,hi)!=('QUARANTINED','HTTP_200',old_pin,old['asset'],'D1',old['first'],old['last']) or scope_id!=pre.digest(canonical([asset,period,lo,hi])):raise ValueError('QUARANTINE_ARCHIVE_BINDING')
    if receipt!={'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_RECEIPT_V1','provider':pre.PROVIDER,'grant_sha256':pin,'request':args(old),'body_sha256':pre.digest(raw),'rows_sha256':pre.digest(canonical(rows)),'observed_labels':[v[0] for v in rows],'received_at_utc':received.isoformat(),'native_calendar':'NOT_VERIFIED','scientific_admission':False,'completeness':'NOT_VERIFIED'}:raise ValueError('QUARANTINE_RECEIPT_PARITY')
    reg=strict._registered(store,now)
    if reg is None:raise ValueError('QUARANTINE_NATIVE_REVIEW_MISSING')
    _,g,gpin,calendars=reg
    if (g['account_salt'],g['account_binding'])!=(old['account_salt'],old['account_binding']):raise ValueError('QUARANTINE_NATIVE_ACCOUNT')
    w=g['scopes'].get(asset,{}).get('periods',{}).get(period)
    if not w or not w['first']<=lo<=hi<=w['last'] or w['max_rows_per_request']!=32:raise ValueError('QUARANTINE_NATIVE_SCOPE_OR_EXACT_WIRE_LIMIT')
    page={'asset':asset,'symbol':old['symbol'],'period':period,'lower_label':lo,'upper_label':hi,'reviewed_max_rows_per_request':32,'grant_sha256':gpin,'native_calendar_sha256':w['native_calendar_sha256']}
    checked,missing=strict._rows(raw,page,calendars[asset,period],received,request=receipt['request'])
    if checked!=rows:raise ValueError('QUARANTINE_STRICT_ROW_PARITY')
    return {'status':'QUARANTINE_NATIVE_REVIEW_READBACK_ONLY','scope_id':scope_id,'native_grant_sha256':gpin,'body_sha256':pre.digest(raw),'valid_rows':len(checked),'missing_labels':missing,'scientific_admission':False,'production_promotion':'NOT_RUN','actual_requests':0}
