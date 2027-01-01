"""Reviewed history renewal, source availability and definitive gap lifecycle.

No network entry point. Same collector calls these helpers only after a valid
private report. Unknown transport attempts are terminal until external review.
UNTESTED reconstruction checkpoint; requires matching integration patches.
"""
from dataclasses import dataclass
import base64,json
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from . import hybrid_personal_history_preflight as pre
from . import hybrid_twelve_current as intake

RETAINED_PREFIX='GDT-production-v1-history-retained-'
AVAIL_PREFIX='GDT-production-v1-history-availability-'
UTC=timezone.utc

@dataclass(frozen=True)
class Registration:
    evidence:tuple
    grant:dict
    pin:str
    calendars:dict
    retained:dict
    availability:dict
    def __iter__(self):return iter((self.evidence,self.grant,self.pin,self.calendars))
    def __getitem__(self,n):return tuple(self)[n]
    def for_pin(self,pin):
        if pin==self.pin:return tuple(self)
        if pin not in self.retained:raise ValueError('HISTORY_READ_PRIOR_GRANT_REVIEW_REQUIRED')
        return self.retained[pin]

def _get(store,name):
    if store.names(name)!=[name]:raise ValueError('HISTORY_LIFECYCLE_EVIDENCE_MISSING')
    return store.get(name)

def registration(store,evidence,grant,pin,calendars,now,*,read_pack,read_calendars):
    retained={}
    for old_pin in grant.get('retained_history_grant_pins',()):
        old_evidence=read_pack(_get(store,RETAINED_PREFIX+old_pin+'.json'))
        old_start=pre.utc(json.loads(old_evidence[0])['valid_from_utc'])
        old,check=pre.verified_scopes(*old_evidence,now=old_start)
        if check!=old_pin or old_pin==pin or old_start>=pre.utc(grant['valid_from_utc']) or old['account_binding']!=grant['account_binding'] or old['account_salt']!=grant['account_salt'] or old['provider']!=grant['provider']:
            raise ValueError('HISTORY_RETAINED_GRANT_OR_ACCOUNT')
        old_cals=read_calendars(store,old,old_pin)
        for (asset,period),(zone,cal) in old_cals.items():
            before=old['scopes'][asset]['periods'][period]
            after=grant['scopes'].get(asset,{}).get('periods',{}).get(period)
            if after is None or not after['first']<=before['first']<=before['last']<=after['last'] or (asset,period) not in calendars:raise ValueError('HISTORY_RETAINED_RANGE_NOT_AUTHORIZED')
            new_zone,new_cal=calendars[asset,period]
            if zone!=new_zone or any(new_cal.get(l)!=v for l,v in cal.items()):raise ValueError('HISTORY_RETAINED_CALENDAR_CONFLICT')
        retained[old_pin]=(old_evidence,old,old_pin,old_cals)
    available={}
    from .hybrid_personal_history_executor import INTERVAL
    for (asset,period),(zone,cal) in calendars.items():
        w=grant['scopes'][asset]['periods'][period];h=w.get('source_availability_sha256')
        if h is None:continue
        raw=_get(store,AVAIL_PREFIX+h+'.json')
        if pre.digest(raw)!=h:raise ValueError('HISTORY_AVAILABILITY_HASH')
        r=json.loads(raw,object_pairs_hook=intake._unique)
        fields={'schema','provider','account_binding','asset','symbol','period','source_timezone','observed_at_utc','request','raw_response_b64','body_sha256','earliest_label'}
        args={'symbol':grant['scopes'][asset]['symbol'],'interval':INTERVAL[period]}
        if period=='H4':args['timezone']='UTC'
        if set(r)!=fields or (r['schema'],r['provider'],r['account_binding'],r['asset'],r['symbol'],r['period'],r['source_timezone'],r['request'])!=('GDT_REVIEWED_HISTORY_EARLIEST_V1',grant['provider'],grant['account_binding'],asset,args['symbol'],period,zone,args) or pre.utc(r['observed_at_utc'])>now:
            raise ValueError('HISTORY_AVAILABILITY_SCOPE')
        body=base64.b64decode(r['raw_response_b64'],validate=True)
        if pre.digest(body)!=r['body_sha256']:raise ValueError('HISTORY_AVAILABILITY_BODY_HASH')
        x=json.loads(body,object_pairs_hook=intake._unique)
        if x.get('status','ok')!='ok' or set(x)-{'status','datetime','unix_time'} or type(x.get('unix_time')) not in (int,str):raise ValueError('HISTORY_AVAILABILITY_RESPONSE')
        stamp=pre.label(period,r['earliest_label'])
        unix=int(x['unix_time']);native=datetime.fromtimestamp(unix,UTC).astimezone(ZoneInfo(zone))
        expected_label=native.strftime('%Y-%m-%d %H:%M:%S') if period=='H4' else native.date().isoformat()
        if expected_label!=r['earliest_label'] or x.get('datetime') not in (r['earliest_label'],r['earliest_label']+' 00:00:00') or stamp>now:raise ValueError('HISTORY_AVAILABILITY_LABEL')
        available[asset,period]={'earliest_label':r['earliest_label'],'receipt_sha256':h,'observed_at_utc':r['observed_at_utc']}
    return Registration(evidence,grant,pin,calendars,retained,available)

def schema(q):
    q.executescript('''CREATE TABLE IF NOT EXISTS history_v2_availability(receipt_id TEXT PRIMARY KEY,source_receipt_sha TEXT NOT NULL,asset TEXT NOT NULL,period TEXT NOT NULL,grant_sha TEXT NOT NULL,earliest_label TEXT NOT NULL,observed_at_utc TEXT NOT NULL,status TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS history_v2_retries(asset TEXT NOT NULL,period TEXT NOT NULL,source_label TEXT NOT NULL,parent_scope_id TEXT NOT NULL REFERENCES history_v2_attempts(scope_id),retry_id TEXT PRIMARY KEY,plan_json TEXT NOT NULL,status TEXT NOT NULL,attempted_at_utc TEXT NOT NULL,debit_id INTEGER NOT NULL REFERENCES debits(id),UNIQUE(asset,period,source_label));
    CREATE TABLE IF NOT EXISTS history_v2_retry_captures(retry_id TEXT PRIMARY KEY REFERENCES history_v2_retries(retry_id),receipt_json TEXT NOT NULL,raw BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS history_v2_retry_rows(retry_id TEXT PRIMARY KEY REFERENCES history_v2_retry_captures(retry_id),source_label TEXT NOT NULL,o TEXT NOT NULL,h TEXT NOT NULL,l TEXT NOT NULL,c TEXT NOT NULL);''')

def available_exclusions(q,reg):
    exclusions=[];added=0
    for (asset,period),a in reg.availability.items():
        cal=reg.calendars[asset,period][1]
        unavailable=[l for l in cal if l<a['earliest_label']]
        if not unavailable:continue
        row_id=pre.digest((reg.pin+':'+a['receipt_sha256']).encode())
        row=(row_id,a['receipt_sha256'],asset,period,reg.pin,a['earliest_label'],a['observed_at_utc'],'SOURCE_UNAVAILABLE_AS_OF_REVIEWED_EARLIEST')
        before=q.execute('SELECT * FROM history_v2_availability WHERE receipt_id=?',(row_id,)).fetchone()
        if before is None:
            with q:q.execute('INSERT INTO history_v2_availability VALUES(?,?,?,?,?,?,?,?)',row);added+=1
        elif before!=row:raise ValueError('HISTORY_AVAILABILITY_LEDGER_CONFLICT')
        exclusions.append({'asset':asset,'period':period,'lower_label':min(unavailable),'upper_label':max(unavailable)})
    return exclusions,added

def request_args(page):
    from .hybrid_personal_history_executor import INTERVAL
    x={'symbol':page['symbol'],'interval':INTERVAL[page['period']],'start_date':page['lower_label'],'end_date':page['upper_label'],'outputsize':str(page['reviewed_max_rows_per_request']),'order':'ASC'}
    if page['period']=='H4':x['timezone']='UTC'
    return x

def partial_parent(q,reg,sid,*,as_of):
    """Revalidate a definitive partial/empty page under retained or current rights."""
    from . import hybrid_personal_history_executor as ex
    a=q.execute('SELECT asset,period,lower_label,upper_label,status,plan_json,attempted_at_utc,debit_id FROM history_v2_attempts WHERE scope_id=?',(sid,)).fetchone()
    if not a or a[4]!='CAPTURED_PARTIAL':raise ValueError('HISTORY_RETRY_PARENT_NOT_DEFINITIVE')
    asset,p,lo,hi,_,pj,t,did=a;page=json.loads(pj,object_pairs_hook=intake._unique)
    _,old,pin,cals=reg.for_pin(page['grant_sha256']);w=old['scopes'][asset]['periods'][p]
    wanted={'asset':asset,'symbol':old['scopes'][asset]['symbol'],'period':p,'lower_label':lo,'upper_label':hi,'reviewed_max_rows_per_request':w['max_rows_per_request'],'grant_sha256':pin,'native_calendar_sha256':w['native_calendar_sha256'],'executable':False}
    if page!=wanted or not w['first']<=lo<=hi<=w['last'] or (p in intake.MINIMUM and hi>=intake.MINIMUM[p]) or sid!=pre.digest(ex.canonical({k:v for k,v in page.items() if k not in ('grant_sha256','executable')})):raise ValueError('HISTORY_RETRY_PARENT_PLAN')
    if q.execute('SELECT start_utc,kind,outcome FROM debits WHERE id=?',(did,)).fetchone()!=(t,'/time_series','HTTP_200'):raise ValueError('HISTORY_RETRY_PARENT_DEBIT')
    cap=q.execute('SELECT receipt_json,raw FROM history_v2_captures WHERE scope_id=?',(sid,)).fetchone()
    if cap is None:raise ValueError('HISTORY_RETRY_PARENT_CAPTURE')
    r=json.loads(cap[0],object_pairs_hook=intake._unique);received=pre.utc(r['received_at_utc'])
    if not pre.utc(old['valid_from_utc'])<=pre.utc(t)<=received<pre.utc(old['valid_until_utc']) or received>as_of or r.get('page')!=page or r.get('request')!=request_args(page) or r.get('body_sha256')!=pre.digest(cap[1]) or r.get('actual_current_market_qualification') is not False or (r.get('schema'),r.get('provider'),r.get('adapter_status'))!=('GDT_PRIVATE_NATIVE_HISTORY_RECEIPT_V1',pre.PROVIDER,'REGISTERED_PRIVATE_NATIVE_HISTORY_CAPTURE'):raise ValueError('HISTORY_RETRY_PARENT_RECEIPT')
    rows,missing=ex._rows(cap[1],page,cals[asset,p],received,request=r['request'],allow_empty=True)
    if not missing or r['missing_labels']!=missing or r['rows_sha256']!=pre.digest(ex.canonical(rows)) or rows!=q.execute('SELECT source_label,o,h,l,c FROM history_v2_rows WHERE scope_id=? ORDER BY source_label',(sid,)).fetchall():raise ValueError('HISTORY_RETRY_PARENT_PARITY')
    return asset,p,missing,pre.digest(cap[0].encode())

def retry_candidates(q,reg,*,as_of):
    """One retry per definitely missing closed label, never per unknown page."""
    candidates=[]
    for sid,asset,p in q.execute("SELECT scope_id,asset,period FROM history_v2_attempts WHERE status='CAPTURED_PARTIAL' ORDER BY asset,period,lower_label").fetchall():
        if (asset,p) not in reg.calendars:continue
        asset,p,missing,parent_pin=partial_parent(q,reg,sid,as_of=as_of)
        w=reg.grant['scopes'][asset]['periods'][p];cal=reg.calendars[asset,p][1];earliest=reg.availability.get((asset,p),{}).get('earliest_label',w['first'])
        for label in missing:
            if label<earliest or not w['first']<=label<=w['last'] or cal.get(label,as_of)>as_of-timedelta(minutes=2):continue
            if q.execute('SELECT 1 FROM history_v2_retries WHERE asset=? AND period=? AND source_label=?',(asset,p,label)).fetchone():continue
            if q.execute('SELECT 1 FROM history_v2_rows r JOIN history_v2_attempts a USING(scope_id) WHERE a.asset=? AND a.period=? AND r.source_label=?',(asset,p,label)).fetchone():raise ValueError('HISTORY_RETRY_ALREADY_HAVE_ROW')
            page={'asset':asset,'symbol':reg.grant['scopes'][asset]['symbol'],'period':p,'lower_label':label,'upper_label':label,'reviewed_max_rows_per_request':w['max_rows_per_request'],'grant_sha256':reg.pin,'native_calendar_sha256':w['native_calendar_sha256'],'executable':False}
            candidates.append((sid,parent_pin,page))
    return candidates

def read_retry_rows(q,reg,asset,period,*,as_of,clock):
    """Prove retry lineage and original receipt/normalized parity, no writes."""
    from . import hybrid_personal_history_executor as ex
    if not q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='history_v2_retries'").fetchone():return {},{},(),()
    rows={};statuses={};pins=[];captures=[]
    for label,parent,rid,pj,status,t,did in q.execute('SELECT source_label,parent_scope_id,retry_id,plan_json,status,attempted_at_utc,debit_id FROM history_v2_retries WHERE asset=? AND period=? ORDER BY source_label',(asset,period)).fetchall():
        page=json.loads(pj,object_pairs_hook=intake._unique);_,old,pin,cals=reg.for_pin(page['grant_sha256']);w=old['scopes'][asset]['periods'][period]
        wanted={'asset':asset,'symbol':old['scopes'][asset]['symbol'],'period':period,'lower_label':label,'upper_label':label,'reviewed_max_rows_per_request':w['max_rows_per_request'],'grant_sha256':pin,'native_calendar_sha256':w['native_calendar_sha256'],'executable':False}
        stamp=pre.utc(t)
        if page!=wanted or not w['first']<=label<=w['last'] or not pre.utc(old['valid_from_utc'])<=stamp<pre.utc(old['valid_until_utc']) or stamp>as_of:raise ValueError('HISTORY_RETRY_READ_PLAN')
        statuses[label]=status
        if status not in ('CAPTURED','UNAVAILABLE_CONFIRMED_EMPTY_AFTER_RETRY'):continue
        if not pre.utc(reg.grant['valid_from_utc'])<=clock()<pre.utc(reg.grant['valid_until_utc']):raise ValueError('HISTORY_GRANT_EXPIRED')
        pa,pp,missing,parent_pin=partial_parent(q,reg,parent,as_of=as_of)
        if (pa,pp)!=(asset,period) or label not in missing or rid!=pre.digest(ex.canonical({'parent_scope_id':parent,'parent_receipt_sha256':parent_pin,'page':page})):raise ValueError('HISTORY_RETRY_READ_PARENT')
        if q.execute('SELECT start_utc,kind,outcome FROM debits WHERE id=?',(did,)).fetchone()!=(t,'/time_series','HTTP_200'):raise ValueError('HISTORY_RETRY_READ_DEBIT')
        cap=q.execute('SELECT receipt_json,raw FROM history_v2_retry_captures WHERE retry_id=?',(rid,)).fetchone()
        if cap is None:raise ValueError('HISTORY_RETRY_READ_CAPTURE')
        r=json.loads(cap[0],object_pairs_hook=intake._unique);received=pre.utc(r['received_at_utc'])
        if not stamp<=received<=as_of or received>=pre.utc(old['valid_until_utc']) or (r.get('schema'),r.get('provider'),r.get('parent_scope_id'),r.get('parent_receipt_sha256'),r.get('page'),r.get('request'),r.get('body_sha256'),r.get('actual_current_market_qualification'))!=('GDT_PRIVATE_NATIVE_HISTORY_RETRY_RECEIPT_V1',pre.PROVIDER,parent,parent_pin,page,request_args(page),pre.digest(cap[1]),False):raise ValueError('HISTORY_RETRY_READ_RECEIPT')
        accepted,gaps=ex._rows(cap[1],page,cals[asset,period],received,request=r['request'],allow_empty=True)
        actual=q.execute('SELECT source_label,o,h,l,c FROM history_v2_retry_rows WHERE retry_id=?',(rid,)).fetchall()
        if accepted!=actual or r.get('rows_sha256')!=pre.digest(ex.canonical(accepted)) or r.get('missing_labels')!=gaps or status!=('CAPTURED' if accepted else 'UNAVAILABLE_CONFIRMED_EMPTY_AFTER_RETRY'):raise ValueError('HISTORY_RETRY_READ_PARITY')
        if accepted:rows[label]=accepted[0][1:];pins.append(pre.digest(cap[0].encode()));captures.append(received)
    return rows,statuses,tuple(pins),tuple(captures)

class BackupRegistrationStore:
    """Read-only scoped registry objects retained with the private quota backup."""
    def __init__(self,path,head=None):
        from pathlib import Path
        from .hybrid_twelve_owner import _private_file
        self.path=Path(path);_private_file(self.path);self.head=head
    def _query(self,sql,args=()):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)) as q:
            q.execute('PRAGMA query_only=ON')
            has=q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='history_v2_registration_head'").fetchone()
            if not has:return []
            g=self.head
            if g is None:
                row=q.execute('SELECT grant_sha FROM history_v2_registration_head WHERE singleton=1').fetchone()
                if row is None:return []
                g=row[0]
            return q.execute(sql,(g,*args)).fetchall()
    def names(self,prefix):return sorted(n for n, in self._query('SELECT object_name FROM history_v2_registration_objects WHERE grant_sha=?') if n.startswith(prefix))
    def get(self,name):
        rows=self._query('SELECT body,body_sha256 FROM history_v2_registration_objects WHERE grant_sha=? AND object_name=?',(name,))
        if len(rows)!=1 or pre.digest(rows[0][0])!=rows[0][1]:raise ValueError('HISTORY_BACKUP_REGISTRATION_READBACK')
        return rows[0][0]

def snapshot_registration(q,path,store,reg,*,now):
    """Store only pinned private grant/calendar/availability bytes, never key.

    A complete generation is validated from the same SQLite before head
    selection. Older generations remain; no deletion. Ordinary backup then
    copies this database for Mac offline read. Missing/expired rights block.
    """
    from . import hybrid_personal_history_executor as ex
    q.executescript('''CREATE TABLE IF NOT EXISTS history_v2_registration_objects(grant_sha TEXT NOT NULL,object_name TEXT NOT NULL,body BLOB NOT NULL,body_sha256 TEXT NOT NULL,PRIMARY KEY(grant_sha,object_name));
    CREATE TABLE IF NOT EXISTS history_v2_registration_head(singleton INTEGER PRIMARY KEY CHECK(singleton=1),grant_sha TEXT NOT NULL);''')
    old=q.execute('SELECT grant_sha FROM history_v2_registration_head WHERE singleton=1').fetchone()
    if old==(reg.pin,):
        check=ex._registered(BackupRegistrationStore(path),now)
        if check is None or check.pin!=reg.pin:raise ValueError('HISTORY_BACKUP_REGISTRY_PIN')
        return False
    names={ex.REGISTRY};grants=[reg.grant]
    for pin,(_,grant,_,_) in reg.retained.items():names.add(RETAINED_PREFIX+pin+'.json');grants.append(grant)
    for grant in grants:
        for scope in grant['scopes'].values():
            for w in scope['periods'].values():
                names.add(ex.CALENDAR_PREFIX+w['native_calendar_sha256']+'.json')
                if w.get('source_availability_sha256') is not None:names.add(AVAIL_PREFIX+w['source_availability_sha256']+'.json')
    objects=[(reg.pin,n,_get(store,n)) for n in sorted(names)]
    with q:
        for g,n,raw in objects:
            previous=q.execute('SELECT body,body_sha256 FROM history_v2_registration_objects WHERE grant_sha=? AND object_name=?',(g,n)).fetchone()
            if previous is not None and previous!=(raw,pre.digest(raw)):raise ValueError('HISTORY_BACKUP_REGISTRY_CONFLICT')
            if previous is None:q.execute('INSERT INTO history_v2_registration_objects VALUES(?,?,?,?)',(g,n,raw,pre.digest(raw)))
    check=ex._registered(BackupRegistrationStore(path,head=reg.pin),now)
    if check is None or check.pin!=reg.pin:raise ValueError('HISTORY_BACKUP_REGISTRY_PIN')
    with q:q.execute('INSERT INTO history_v2_registration_head VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET grant_sha=excluded.grant_sha',(reg.pin,))
    return True
