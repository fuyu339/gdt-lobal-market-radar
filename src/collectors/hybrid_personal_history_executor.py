"""Default-disabled native four-period history collection in the existing cloud lane.

A *separate*, independently reviewed private history grant and native calendar
are mandatory. These observations are not admitted to V1 strategy/core or M5.
The caller holds the ordinary daily lock and passes the existing production
backup publisher. Persist intent/debit *before* network; preserve unknowns.
"""
from contextlib import closing
from dataclasses import dataclass
from types import MappingProxyType
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import base64,json,sqlite3,time
from . import hybrid_personal_history_preflight as pre
from . import hybrid_personal_collector as collector
from . import hybrid_personal_expansion_rights as rights
from . import hybrid_twelve_current as intake,hybrid_twelve_owner as owner
from .windows_twelve_metadata_probe import usage

UTC=timezone.utc
REGISTRY='GDT-production-v1-history-range-registration.json'
CALENDAR_PREFIX='GDT-production-v1-native-history-calendar-'
INTERVAL={'MN':'1month','W1':'1week','D1':'1day','H4':'4h'}

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':')).encode()

def _pack_evidence(raw):
    obj=json.loads(raw,object_pairs_hook=intake._unique)
    names=('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64')
    if set(obj)!=set(names)|{'schema'} or obj['schema']!='GDT_PRIVATE_HISTORY_RANGE_REGISTRATION_V1':raise ValueError('HISTORY_REGISTRY_SHAPE')
    return tuple(base64.b64decode(obj[k],validate=True) for k in names)

@dataclass(frozen=True)
class _PinnedCalendar:
    zone:str
    labels:object
    asset:str
    symbol:str
    period:str
    grant_pin:str
    calendar_pin:str
    first:str
    last:str
    page_limit:int
    # Preserve the existing unpacking/indexing contract for lifecycle/readers.
    def __iter__(self):return iter((self.zone,self.labels))
    def __getitem__(self,n):return (self.zone,self.labels)[n]

def _calendars(store,grant,grant_pin):
    calendars={}
    for asset,scope in grant['scopes'].items():
        for period,w in scope['periods'].items():
            h=w['native_calendar_sha256'];name=CALENDAR_PREFIX+h+'.json'
            if store.names(name)!=[name]:raise ValueError('HISTORY_NATIVE_CALENDAR_MISSING')
            raw=store.get(name)
            if len(raw)>8*1024*1024 or pre.digest(raw)!=h:raise ValueError('HISTORY_NATIVE_CALENDAR_HASH')
            x=json.loads(raw,object_pairs_hook=intake._unique)
            if set(x)!={'schema','provider','asset','symbol','period','timezone','labels'} or (x['schema'],x['provider'],x['asset'],x['symbol'],x['period'])!=('GDT_NATIVE_HISTORY_CALENDAR_V1',pre.PROVIDER,asset,scope['symbol'],period) or not isinstance(x['labels'],list) or not x['labels']:
                raise ValueError('HISTORY_NATIVE_CALENDAR_SCOPE')
            # H4 UTC; high-period native source label semantics explicitly
            # pinned by evidence; request UTC by default for subday only.
            if not isinstance(x['timezone'],str) or not x['timezone'] or (period=='H4' and x['timezone']!='UTC'):raise ValueError('HISTORY_NATIVE_CALENDAR_ZONE')
            expected={};prev=None;prev_close=None
            for item in x['labels']:
                if set(item)!={'label','closed_at_utc'}:raise ValueError('HISTORY_NATIVE_CALENDAR_ROW')
                l=item['label'];t=pre.label(period,l);close=pre.utc(item['closed_at_utc'])
                if not w['first']<=l<=w['last'] or (prev is not None and l<=prev) or close<=t or (prev_close is not None and close<=prev_close):raise ValueError('HISTORY_NATIVE_CALENDAR_ORDER')
                expected[l]=close;prev=l;prev_close=close
            if min(expected)!=w['first'] or max(expected)!=w['last']:raise ValueError('HISTORY_NATIVE_CALENDAR_BOUNDS')
            calendars[asset,period]=_PinnedCalendar(x['timezone'],MappingProxyType(expected),asset,scope['symbol'],period,grant_pin,h,w['first'],w['last'],w['max_rows_per_request'])
    return calendars

def _registered(store,now):
    from . import hybrid_personal_history_lifecycle as life
    matches=store.names(REGISTRY)
    if not matches:return None
    if matches!=[REGISTRY]:raise ValueError('HISTORY_REGISTRY_AMBIGUOUS')
    evidence=_pack_evidence(store.get(REGISTRY));grant,pin=pre.verified_scopes(*evidence,now=now)
    calendars=_calendars(store,grant,pin)
    return life.registration(store,evidence,grant,pin,calendars,now,read_pack=_pack_evidence,read_calendars=_calendars)

def _rows(raw,page,calendar,received,*,request,allow_empty=False,reviewed_h4_exchange_zone=None):
    """Verify exact reviewed provider native labels/close times and finite OHLC."""
    if type(raw)is not bytes or not 0<len(raw)<=intake.MAX_BYTES:raise ValueError('HISTORY_BODY')
    from .hybrid_personal_history_lifecycle import request_args
    if (not isinstance(calendar,_PinnedCalendar)
            or (page['asset'],page['symbol'],page['period'],page['grant_sha256'],page['native_calendar_sha256'],page['reviewed_max_rows_per_request'])
            !=(calendar.asset,calendar.symbol,calendar.period,calendar.grant_pin,calendar.calendar_pin,calendar.page_limit)
            or pre.ASSETS.get(page['asset'])!=page['symbol']
            or not calendar.first<=page['lower_label']<=page['upper_label']<=calendar.last
            or request!=request_args(page)):
        raise ValueError('HISTORY_RESPONSE_SCOPE')
    zone,expected=calendar;x=json.loads(raw,object_pairs_hook=intake._unique,parse_float=str,parse_int=str)
    if not isinstance(x,dict):raise ValueError('HISTORY_RESPONSE_SCOPE')
    meta=x.get('meta',{});values=x.get('values')
    if (not isinstance(meta,dict) or x.get('status')!='ok'
            or (meta.get('symbol'),meta.get('interval'))!=(page['symbol'],INTERVAL[page['period']])
            or ('type' in meta and meta['type']!='Physical Currency')
            or not isinstance(values,list) or not (0 if allow_empty else 1)<=len(values)<page['reviewed_max_rows_per_request']):
        raise ValueError('HISTORY_RESPONSE_SCOPE')
    zones=[meta[k] for k in ('timezone','exchange_timezone') if k in meta]
    if page['period']=='H4':
        # Pinned native UTC calendar and the exact UTC transport request are
        # still mandatory. A distinct explicit Sydney exchange timezone may
        # only be accepted on the independently verified original directory
        # evidence path (e.g. raw quarantine promotion).
        if request.get('timezone')!='UTC' or not pre.h4_response_zones(meta,output_zone=zone,reviewed_exchange_zone=reviewed_h4_exchange_zone):raise ValueError('HISTORY_RESPONSE_SCOPE')
    elif zones:
        # Explicit conflicting/null values never use omission fallback.
        if any(v!=zone for v in zones):raise ValueError('HISTORY_RESPONSE_SCOPE')
    elif (meta.get('type')!='Physical Currency'
          or zone!=('UTC' if page['period']=='H4' else 'Australia/Sydney')):
        # Observed Twelve Data FX payloads can omit both zone fields. Only the
        # exact reviewed FX query and native calendar may resolve the omission.
        # This does not prove source rights, calendar truth, market freshness,
        # or formal scientific admission; unexpected metadata fails closed.
        raise ValueError('HISTORY_RESPONSE_SCOPE')
    accepted=[];prior=None
    for row in values:
        label=row['datetime'];pre.label(page['period'],label)
        if not page['lower_label']<=label<=page['upper_label'] or label not in expected or expected[label]>received-timedelta(minutes=2) or (prior is not None and label<=prior):raise ValueError('HISTORY_RESPONSE_LABEL')
        s=tuple(str(row[k]) for k in ('open','high','low','close'));o,h,l,c=map(Decimal,s)
        if any(len(k)>=40 for k in s) or not all(v.is_finite() and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:raise ValueError('HISTORY_RESPONSE_OHLC')
        accepted.append((label,*s));prior=label
    target={k for k,v in expected.items() if page['lower_label']<=k<=page['upper_label'] and v<=received-timedelta(minutes=2)}
    return accepted,sorted(target-{a[0] for a in accepted})

def verify_archive(q,registered,*,access_at=None):
    """Read-only archive hash/rows parity for current reviewed registration.

    Unknown attempts remain untouched. This is not formal market qualification,
    current retained data entitlement after an expiry, or V1 core admission.
    """
    _,_,pin,calendars=registered;observed=0
    for sid,plan_json,status,receipt_json,raw in q.execute("SELECT a.scope_id,a.plan_json,a.status,c.receipt_json,c.raw FROM history_v2_attempts a JOIN history_v2_captures c USING(scope_id)"):
        page=json.loads(plan_json,object_pairs_hook=intake._unique);receipt=json.loads(receipt_json,object_pairs_hook=intake._unique)
        _,_,_,original_cals=registered.for_pin(page['grant_sha256'])
        if receipt['page']!=page or receipt['body_sha256']!=pre.digest(raw):raise ValueError('HISTORY_ARCHIVE_BINDING')
        rows,missing=_rows(raw,page,original_cals[page['asset'],page['period']],pre.utc(receipt['received_at_utc']),request=receipt['request'],allow_empty=True)
        if receipt['rows_sha256']!=pre.digest(canonical(rows)) or receipt['missing_labels']!=missing or status!=('CAPTURED_PARTIAL' if missing else 'CAPTURED'):raise ValueError('HISTORY_ARCHIVE_ROW_PIN')
        if rows!=q.execute('SELECT source_label,o,h,l,c FROM history_v2_rows WHERE scope_id=? ORDER BY source_label',(sid,)).fetchall():raise ValueError('HISTORY_ARCHIVE_ROW_PARITY')
        observed+=len(rows)
    from . import hybrid_personal_history_quarantine_promotion as promotion
    return observed+promotion.verify_archive(q,registered,access_at=access_at)

def execute_after_report(root,store,credential_getter,*,lock_path,publish_intent,enabled=False,now=collector.now,send=collector._send,sleep=time.sleep,monotonic=time.monotonic,reserve_credits=30,max_seconds=600):
    """Only ordinary after-report caller may enable; no second collection entry.

    `publish_intent` persists/readbacks existing private backup generation with
    unchanged healthy report under the already-held production lock. A failed
    persistence stops before market request. Transport unknown is never replayed.
    """
    result={'status':'HISTORY_V2_DISABLED','actual_requests':0,'confirmed_http_200':0,'new_rows':0,'pages':[],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    if enabled is not True:return result
    if not callable(publish_intent) or type(max_seconds)is not int or not 60<=max_seconds<=5400 or type(reserve_credits)is not int or reserve_credits<30:raise ValueError('HISTORY_EXECUTION_BOUNDS')
    reg=_registered(store,now())
    if reg is None:return {**result,'status':'HISTORY_V2_NO_REVIEWED_REGISTRATION'}
    evidence,grant,pin,calendars=reg
    root=owner._private_dir(Path(root));lock_path=Path(lock_path)
    if lock_path not in (root/'production.lock',root.parent/'production.lock'):raise ValueError('HISTORY_LOCK_SCOPE')
    owner._private_file(root/'personal-quota.sqlite');owner._private_file(root/'current-product.sqlite')
    start=monotonic();epoch=now().astimezone(UTC).date();result['status']='HISTORY_V2_BLOCKED'
    with collector.locked(lock_path),closing(sqlite3.connect(root/'personal-quota.sqlite',timeout=5)) as q,closing(sqlite3.connect((root/'current-product.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        owner._private_file(root/'personal-quota.sqlite');q.execute('PRAGMA synchronous=FULL');q.execute('PRAGMA foreign_keys=ON')
        q.executescript('''CREATE TABLE IF NOT EXISTS history_v2_attempts(scope_id TEXT PRIMARY KEY,asset TEXT NOT NULL,period TEXT NOT NULL,lower_label TEXT NOT NULL,upper_label TEXT NOT NULL,status TEXT NOT NULL,plan_json TEXT NOT NULL,attempted_at_utc TEXT NOT NULL,debit_id INTEGER NOT NULL REFERENCES debits(id));
        CREATE TABLE IF NOT EXISTS history_v2_captures(scope_id TEXT PRIMARY KEY REFERENCES history_v2_attempts(scope_id),receipt_json TEXT NOT NULL,raw BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS history_v2_rows(scope_id TEXT NOT NULL REFERENCES history_v2_captures(scope_id),source_label TEXT NOT NULL,o TEXT NOT NULL,h TEXT NOT NULL,l TEXT NOT NULL,c TEXT NOT NULL,PRIMARY KEY(scope_id,source_label));''')
        from . import hybrid_personal_history_lifecycle as life
        life.schema(q)
        # Same existing rolling account ledger, including unknown prior debits.
        def counts():return intake.quota_decision([datetime.fromisoformat(x[0]) for x in q.execute('SELECT start_utc FROM debits')],now=now())
        def time_left():return max(0,int(max_seconds-(monotonic()-start)))
        def current():
            t=now();return t.astimezone(UTC).date()==epoch and rights.utc(grant['valid_from_utc'])<=t<rights.utc(grant['valid_until_utc']) and time_left()>=30
        def gate(meter=None):
            if not current():raise ValueError('HISTORY_TIME_OR_RIGHTS_DEFER')
            while True:
                c=counts();t=now()
                if c['rolling_24h_reserved']+collector.PRIOR_UNKNOWN+reserve_credits>=790:raise ValueError('HISTORY_LOCAL_QUOTA_STOP')
                if meter and meter['daily_usage']+result['actual_requests']+collector.PRIOR_UNKNOWN+reserve_credits>=790:raise ValueError('HISTORY_PROVIDER_QUOTA_STOP')
                recent=sorted(datetime.fromisoformat(x[0]) for x in q.execute('SELECT start_utc FROM debits') if datetime.fromisoformat(x[0])>t-timedelta(seconds=60))
                wait=max(0,(recent[-7]+timedelta(seconds=60.1)-t).total_seconds()) if len(recent)>=7 else 0
                if meter and meter['current_usage']+result['actual_requests']>=7:wait=max(wait, max(0,(pre.utc(meter['usage_timestamp_utc'])+timedelta(seconds=60.1)-t).total_seconds()))
                if wait==0:return t
                if time_left()<wait+30:raise ValueError('HISTORY_MINUTE_QUOTA_DEFER')
                sleep(wait)
                if not current():raise ValueError('HISTORY_TIME_OR_RIGHTS_DEFER')
        def debit(t,kind):return q.execute('INSERT INTO debits(start_utc,kind,outcome) VALUES(?,?,?)',(t.isoformat(),kind,'ATTEMPTED')).lastrowid
        def checkpoint():
            x=publish_intent()
            if not isinstance(x,dict) or x.get('status')!='PRIVATE_BACKUP_OK' or not x.get('manifest'):raise ValueError('HISTORY_PRIVATE_CHECKPOINT_UNVERIFIED')
        try:
            if life.snapshot_registration(q,root/'personal-quota.sqlite',store,reg,now=now()):checkpoint()
            from . import hybrid_personal_history_quarantine_promotion as promotion
            n=promotion.promote_pending(q,reg,now=now)
            if n:checkpoint();result['promoted_quarantine_rows']=n
        except (ValueError,OSError,sqlite3.Error):return {**result,'status':'HISTORY_V2_STOP_PRESERVE_ATTEMPTS'}
        # Native source coverage limited to explicitly reviewed range. Skip
        # existing attempted V1 scopes and every earlier V2 attempt, irrespective
        # of outcome, including interrupted durable intent.
        attempts=[dict(zip(('asset','period','lower_label','upper_label'),r)) for c,table in ((db,'attempts'),(q,'history_v2_attempts')) for r in c.execute(f'SELECT asset,period,lower_label,upper_label FROM {table}')]
        from .hybrid_personal_history_quarantine import exclusions as quarantine_exclusions
        attempts.extend(quarantine_exclusions(q))
        availability,availability_added=life.available_exclusions(q,reg)
        attempts.extend(availability)
        if availability_added:
            try:checkpoint()
            except (ValueError,OSError,sqlite3.Error):return {**result,'status':'HISTORY_V2_STOP_PRESERVE_ATTEMPTS'}
        result['source_unavailable_ranges']=len(availability)
        # Exclude only for planning, not durable attempt ledger. V1's valid
        # scope and future/not-closed labels remain separate ordinary work.
        for (asset,period),(_,cal) in calendars.items():
            w=grant['scopes'][asset]['periods'][period]
            excluded=[l for l,v in cal.items() if v>now()-timedelta(minutes=2) or (period in intake.MINIMUM and l>=intake.MINIMUM[period])]
            if excluded:attempts.append({'asset':asset,'period':period,'lower_label':min(excluded),'upper_label':w['last']})
        def eligible_labels(page):
            # D1/H4 V2 historical lane is strictly earlier than the V1 absolute
            # intake floor: no future V1 gap/first-read can re-download it.
            return [l for l,v in calendars[page['asset'],page['period']][1].items() if page['lower_label']<=l<=page['upper_label'] and v<=now()-timedelta(minutes=2) and (page['period'] not in intake.MINIMUM or l<intake.MINIMUM[page['period']])]
        def pending(meter):
            p=pre.plan(*evidence,attempts=attempts,now=now(),local_rolling_reserved=counts()['rolling_24h_reserved'],provider_daily_used=meter['daily_usage'],reserve_credits=reserve_credits,remaining_seconds=time_left(),provider_usage_observed_at=meter['usage_timestamp_utc'],priority_years=7)
            p['pages']=[x for x in p['pages'] if eligible_labels(x)]
            return p
        # Exact previously missing labels only; new partial captures become
        # eligible on a later batch, never replay transport-unknown attempts.
        retries=life.retry_candidates(q,reg,as_of=now())
        # Only a non-executable existence precheck; zero is not actual meter.
        precheck=pending({'daily_usage':0,'usage_timestamp_utc':now().isoformat()})
        if not precheck['pages'] and (not retries or min(precheck['price_credit_budget'],precheck['time_credit_budget'])<=0):return {**result,'status':'HISTORY_V2_NO_PENDING_OR_BUDGET'}
        key=credential_getter();rights.match_account(grant,key)
        try:
            t=gate()
            with q:uid=debit(t,'/api_usage')
            checkpoint()
            if not current():raise ValueError('HISTORY_TIME_OR_RIGHTS_DEFER')
            result['actual_requests']+=1
            raw,received=send('/api_usage',{},key)
            meter=usage(json.loads(raw,object_pairs_hook=intake._unique),received)
            if pre.utc(meter['usage_timestamp_utc']).date()!=epoch:raise ValueError('HISTORY_USAGE_EPOCH')
            with q:q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',uid))
            result['confirmed_http_200']+=1;checkpoint();result['usage']=meter
            P=pending(meter);result['deferred_pages']=P['deferred_pages']
            # Recent seven years first, then older approved history. A retry
            # is a singleton with a revalidated partial parent, distinct from
            # generic overlapping range planning and bounded to ten per batch.
            cutoff=now().astimezone(UTC)
            try:cutoff=cutoff.replace(year=cutoff.year-7)
            except ValueError:cutoff=cutoff.replace(year=cutoff.year-7,day=28)
            retries.sort(key=lambda x:pre.pre_label_before_priority(x[2],cutoff))
            retry_work=[('retry',x) for x in retries[:10]]
            normal_work=[('normal',(None,None,x)) for x in P['pages']]
            work=sorted(normal_work+retry_work,key=lambda x:(pre.pre_label_before_priority(x[1][2],cutoff),x[0]=='retry'))[:min(P['price_credit_budget'],P['time_credit_budget'])]
            for mode,(parent,parent_pin,page) in work:
                cal=calendars[page['asset'],page['period']];eligible=eligible_labels(page)
                if not eligible:continue
                page={**page,'lower_label':min(eligible),'upper_label':max(eligible)}
                t=gate(meter)
                if mode=='retry':
                    label=page['lower_label']
                    if page['upper_label']!=label or label not in life.partial_parent(q,reg,parent,as_of=now())[2]:raise ValueError('HISTORY_RETRY_LABEL_NOT_DEFINITIVE')
                    retry_id=pre.digest(canonical({'parent_scope_id':parent,'parent_receipt_sha256':parent_pin,'page':page}))
                    with q:
                        rid=debit(t,'/time_series')
                        q.execute('INSERT INTO history_v2_retries VALUES(?,?,?,?,?,?,?,?,?)',(page['asset'],page['period'],label,parent,retry_id,canonical(page).decode(),'ATTEMPTED_UNKNOWN',t.isoformat(),rid))
                    checkpoint()
                    if not current():raise ValueError('HISTORY_TIME_OR_RIGHTS_DEFER')
                    args=life.request_args(page);result['actual_requests']+=1;raw,received=send('/time_series',args,key);result['confirmed_http_200']+=1
                    with q:q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',rid))
                    try:rows,missing=_rows(raw,page,cal,received,request=args,allow_empty=True)
                    except (ValueError,KeyError,TypeError,ArithmeticError):
                        with q:q.execute('UPDATE history_v2_retries SET status=? WHERE retry_id=?',('REJECTED_PROVIDER_DATA',retry_id))
                        checkpoint();continue
                    status='CAPTURED' if rows else 'UNAVAILABLE_CONFIRMED_EMPTY_AFTER_RETRY'
                    receipt={'schema':'GDT_PRIVATE_NATIVE_HISTORY_RETRY_RECEIPT_V1','provider':pre.PROVIDER,'parent_scope_id':parent,'parent_receipt_sha256':parent_pin,'page':page,'request':args,'body_sha256':pre.digest(raw),'rows_sha256':pre.digest(canonical(rows)),'missing_labels':missing,'received_at_utc':received.isoformat(),'actual_current_market_qualification':False}
                    with q:
                        q.execute('INSERT INTO history_v2_retry_captures VALUES(?,?,?)',(retry_id,canonical(receipt).decode(),raw))
                        if rows:q.execute('INSERT INTO history_v2_retry_rows VALUES(?,?,?,?,?,?)',(retry_id,*rows[0]))
                        q.execute('UPDATE history_v2_retries SET status=? WHERE retry_id=?',(status,retry_id))
                    checkpoint();result['new_rows']+=len(rows);result['pages'].append({'asset':page['asset'],'period':page['period'],'valid_rows':len(rows),'missing_rows':len(missing),'retry_status':status});continue
                # Request exact native approved bounds only. Durable attempt
                # and same debit transaction precedes the private checkpoint.
                sig=pre.digest(canonical({k:v for k,v in page.items() if k not in ('grant_sha256','executable')}))
                with q:
                    rid=debit(t,'/time_series')
                    q.execute('INSERT INTO history_v2_attempts VALUES(?,?,?,?,?,?,?,?,?)',(sig,page['asset'],page['period'],page['lower_label'],page['upper_label'],'ATTEMPTED_UNKNOWN',canonical(page).decode(),t.isoformat(),rid))
                checkpoint()
                if not current():raise ValueError('HISTORY_TIME_OR_RIGHTS_DEFER')
                args={'symbol':page['symbol'],'interval':INTERVAL[page['period']],'start_date':page['lower_label'],'end_date':page['upper_label'],'outputsize':str(page['reviewed_max_rows_per_request']),'order':'ASC'}
                if page['period']=='H4':args['timezone']='UTC'
                result['actual_requests']+=1;raw,received=send('/time_series',args,key)
                result['confirmed_http_200']+=1
                with q:q.execute('UPDATE debits SET outcome=? WHERE id=?',('HTTP_200',rid))
                try:rows,missing=_rows(raw,page,cal,received,request=args,allow_empty=True)
                except (ValueError,KeyError,TypeError,ArithmeticError):
                    with q:q.execute('UPDATE history_v2_attempts SET status=? WHERE scope_id=?',('REJECTED_PROVIDER_DATA',sig))
                    checkpoint();result['status']='HISTORY_V2_REJECTED_PAGE';return result
                receipt={'schema':'GDT_PRIVATE_NATIVE_HISTORY_RECEIPT_V1','provider':pre.PROVIDER,'page':page,'request':args,'body_sha256':pre.digest(raw),'rows_sha256':pre.digest(canonical(rows)),'missing_labels':missing,'received_at_utc':received.isoformat(),'actual_current_market_qualification':False,'adapter_status':'REGISTERED_PRIVATE_NATIVE_HISTORY_CAPTURE'}
                with q:
                    q.execute('INSERT INTO history_v2_captures VALUES(?,?,?)',(sig,canonical(receipt).decode(),raw))
                    q.executemany('INSERT INTO history_v2_rows VALUES(?,?,?,?,?,?)',[(sig,*r) for r in rows]);q.execute('UPDATE history_v2_attempts SET status=? WHERE scope_id=?',('CAPTURED_PARTIAL' if missing else 'CAPTURED',sig))
                checkpoint();result['new_rows']+=len(rows);result['pages'].append({'asset':page['asset'],'period':page['period'],'valid_rows':len(rows),'missing_rows':len(missing)})
            result['status']='HISTORY_V2_BATCH_COMPLETE'
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError,RuntimeError):result['status']='HISTORY_V2_STOP_PRESERVE_ATTEMPTS'
    return result
