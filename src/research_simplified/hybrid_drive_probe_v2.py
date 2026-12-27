"""Staged synthetic Drive probe V2: persist both candidate pins BEFORE any POST.
Never grants market authority. V1 orphan is separately diagnosed read-only;
this V2 path never reuses, deletes or replays it. Start only after prior review
and explicit new approval. Interrupted V2 can recover exact pinned bytes and
a separate local observation receipt, not prove the original race or timing.
"""
import argparse,datetime as dt,json,os,re,stat,uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier,Lock
from time import monotonic
from .hybrid_drive_immutable import Drive,need,canonical,sha,fid,MAX
from .hybrid_drive_probe import private_dir,read_private,credential_record,refresh

SCHEMA='GDT_SYNTHETIC_DRIVE_ATTEMPT_V2'
ATTEMPT='gdt-drive-synthetic-attempt-v2.json'
RECEIPT='gdt-drive-synthetic-probe-receipt-v2.json'
RECOVERY_RECEIPT='gdt-drive-synthetic-recovery-receipt-v2.json'
RECOVERY_SCHEMA='GDT_SYNTHETIC_DRIVE_V2_RECOVERY_OBSERVATION_V1'
LIMIT=60
# Never print arbitrary exception text: only these fixed internal identifiers.
ERROR_CODES=frozenset(('V2_DIRECT_CHILD','V2_PIN_SCOPE','V2_RESERVATION_UTC','V2_PIN_COUNT','V2_NONCE',
    'V2_PIN_HASH','V2_NONCE_UNIQUE','V2_PRIVATE_MODE','V2_LOCAL_PIN_READBACK','V2_PIN_CANONICAL',
    'V2_OBSERVATION_MISSING_NO_REPLAY','V2_PIN_READBACK_MISMATCH','V2_RECOVERY_AUTHORIZATION',
    'V2_OBJECT_VERSION_UNKNOWN','V2_RECOVERY_RECEIPT_MISMATCH','V2_RECOVERY_RECEIPT_READBACK','V2_RECOVERY_PIN_MISSING_NO_REPLAY',
    'V2_NEW_PROBE_NOT_AUTHORIZED','V2_PRE_POST_PIN_READBACK','V2_PIN_PERSISTENCE_TOO_LATE',
    'V2_PRE_POST_TIME_OR_ROUTE','V2_PRE_POST_TIME','V2_NO_PROVED_EXCLUSIVE_WINNER','V2_FINAL_EXACT_READBACK',
    'V2_READBACK_TOO_LATE','V2_APPROVED_FOLDER','V2_PRIOR_UNKNOWN_REQUIRES_EXPLICIT_NEW_AUTH',
    'V2_ATTEMPT_EXISTS_RECOVER_ONLY','PRIVATE_SECRET_DIR_REQUIRED','PRIVATE_SECRET_FILE_REQUIRED',
    'CREDENTIAL_RECORD_SCOPE','CREDENTIAL_RECORD_SIZE','CREDENTIAL_VALUE_INVALID','CREDENTIAL_CLIENT_ID',
    'OAUTH_REFRESH_FAILED','OAUTH_REFRESH_SCOPE_OR_TOKEN_FAILED','DRIVE_ROUTE','DRIVE_BEARER','DRIVE_SIZE',
    'DRIVE_TRANSPORT_UNKNOWN_NO_RETRY','DRIVE_METADATA_UNKNOWN','DRIVE_PRIVATE_LIVE','DRIVE_FOLDER_SCOPE',
    'DRIVE_FOLDER_PERMISSIONS_UNKNOWN','DRIVE_FOLDER_OWNER_ONLY','DRIVE_CHILD_ID','DRIVE_DIRECT_CHILD',
    'DRIVE_MEDIA_UNKNOWN','DRIVE_MEDIA_METADATA_RACE','DRIVE_ID_GENERATION','DRIVE_GENERATED_COUNT',
    'DRIVE_CREATE_ID','DRIVE_CREATE_OUTCOME_UNKNOWN','DRIVE_CREATE_READBACK_UNKNOWN','DRIVE_ID',
    'DRIVE_OBSERVE_BOUND','DRIVE_EXPECTED_BYTES','DRIVE_CHILD_SIZE_METADATA','DRIVE_CHILD_MD5_METADATA',
    'DRIVE_CHILD_SHA256_METADATA','DRIVE_CHILD_REVISION_METADATA','DRIVE_CHILD_MD5_SIZE_MISMATCH',
    'DRIVE_CHILD_SHA256_MISMATCH','DRIVE_CHILD_PERMISSIONS_UNKNOWN','DRIVE_CHILD_OWNER_ONLY','V2_FINAL_VERSION_CHANGED','V2_CURRENT_READ_TOO_LATE'))
def safe(status,**kw):return {'status':status,'API_authorization':False,'market_API_calls':0,'actual_market':False,'M5':'LOCKED','formal_trade_eligible':False,**kw}
def _record(i,nonce):return {'lane':'SYNTHETIC_ONLY','probe_version':2,'contender':i,'nonce':nonce}
def make_pin(folder,slot,now):
    need(fid(slot)!=fid(folder),'V2_DIRECT_CHILD')
    entries=[]
    for i in (1,2):
        nonce=uuid.uuid4().hex
        entries.append({'nonce':nonce,'sha256':sha(canonical(_record(i,nonce)))})
    return {'schema':SCHEMA,'folder_id':folder,'slot':slot,'reserved_at_utc':now,
            'contenders':entries,'API_authorization':False,'M5':'LOCKED'}

def verify_pin(pin,folder):
    need(type(pin)is dict and set(pin)=={'schema','folder_id','slot','reserved_at_utc','contenders','API_authorization','M5'}
        and pin['schema']==SCHEMA and pin['folder_id']==folder and fid(pin['slot'])!=folder
        and pin['M5']=='LOCKED' and pin['API_authorization'] is False,'V2_PIN_SCOPE')
    t=dt.datetime.fromisoformat(pin['reserved_at_utc'])
    need(t.utcoffset()==dt.timedelta(0),'V2_RESERVATION_UTC')
    entries=pin['contenders'];need(type(entries)is list and len(entries)==2,'V2_PIN_COUNT')
    records=[]
    for i,x in enumerate(entries,1):
        need(type(x)is dict and set(x)=={'nonce','sha256'} and isinstance(x['nonce'],str)
             and re.fullmatch('[0-9a-f]{32}',x['nonce']),'V2_NONCE')
        r=_record(i,x['nonce'])
        need(x['sha256']==sha(canonical(r)),'V2_PIN_HASH')
        records.append(r)
    need(entries[0]['nonce']!=entries[1]['nonce'],'V2_NONCE_UNIQUE')
    return records

def _save_new_private(path,record):
    # path must be a child of private_dir(); O_EXCL refuses even partial prior pin.
    raw=canonical(record);fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as f:
        need(stat.S_IMODE(os.fstat(f.fileno()).st_mode)==0o600,'V2_PRIVATE_MODE')
        f.write(raw);f.flush();os.fsync(f.fileno())
    dd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(dd)
    finally:os.close(dd)
    need(read_private(path)==raw,'V2_LOCAL_PIN_READBACK')

def _load_pin(path):
    raw=read_private(path);pin=json.loads(raw)
    need(canonical(pin)==raw,'V2_PIN_CANONICAL')
    return pin

def _matching(drive,pin,*,check):
    records=verify_pin(pin,drive.folder_id);slot=fid(pin['slot'])
    check();drive.folder();check()
    raw,version,diagnostic=drive._observe_child(slot,check=check,expected=tuple(canonical(r)for r in records))
    matches=[i for i,r in enumerate(records) if raw==canonical(r) and sha(raw)==pin['contenders'][i]['sha256']]
    need(len(matches)==1,'V2_PIN_READBACK_MISMATCH')
    return matches[0],version,diagnostic

def recover(drive,pin,*,authorized=False,record_observation=None,clock=monotonic,check=None):
    """Read-only observation under one fresh CURRENT deadline, never historic.

    Even after interruption no original success, race, or sixty-second
    conclusion is inferred. A caller can also supply a stricter enclosing
    deadline check (e.g. an already-started hosted/Mac readback).
    """
    need(authorized is True,'V2_RECOVERY_AUTHORIZATION')
    start=clock()
    def deadline():
        if check is not None:check()
        need(0<=clock()-start<=LIMIT,'V2_CURRENT_READ_TOO_LATE')
    # Guard every GET (including folder/ACL), and its returned time.
    def request(method,path,body=None,ctype=None):
        need(method=='GET' and body is None and ctype is None,'V2_PRE_POST_TIME_OR_ROUTE')
        deadline();out=drive._request(method,path,body,ctype);deadline();return out
    guarded=Drive(drive._token,drive.folder_id,request)
    winner,version,diagnostic=_matching(guarded,pin,check=deadline)
    receipt={'schema':RECOVERY_SCHEMA,'folder_id':drive.folder_id,'slot':pin['slot'],
             'pin_sha256':sha(canonical(pin)),'winner_sha256':pin['contenders'][winner]['sha256'],
             'object_version':version,'byte_exact':True,'contention_proved':False,
             'within_60s':None,'API_authorization':False,'M5':'LOCKED'}
    state='NOT_REQUESTED'
    deadline()
    if record_observation is not None:state=record_observation(receipt)
    deadline()
    return safe('SYNTHETIC_V2_PIN_READBACK_ONLY',byte_exact=True,version_verified=True,
                object_version=version,contention_proved=False,within_60s=None,
                recovery_receipt_status=state,drive_write_calls=0,no_replay=True,
                **diagnostic)

def _save_recovery_observation(path,receipt):
    # Never overwrite: an existing observation may be independently verified
    # on restart. Mutation, corrupt/partial receipt or version drift blocks.
    try:
        _save_new_private(path,receipt)
    except FileExistsError:
        need(read_private(path)==canonical(receipt),'V2_RECOVERY_RECEIPT_MISMATCH')
        return 'EXISTING_BYTE_EXACT'
    need(read_private(path)==canonical(receipt),'V2_RECOVERY_RECEIPT_READBACK')
    return 'CREATED_LOCAL_ONLY'

def execute(drive,save_pin,load_pin,*,authorized=False,clock=monotonic,check=None):
    need(authorized is True,'V2_NEW_PROBE_NOT_AUTHORIZED')
    start=clock()
    def deadline(code='V2_PRE_POST_TIME'):
        if check is not None:check()
        need(0<=clock()-start<=LIMIT,code)
    # One original reservation window covers generation, local pin, both
    # creates and ALL subsequent GET retries. No per-read timer reset.
    lock=Lock();sent=0;slot=None
    def request(method,path,body=None,ctype=None):
        nonlocal sent
        deadline()
        if method=='POST':
            with lock:
                need(path.startswith('/upload/drive/v3/files?') and sent<2 and slot is not None,'V2_PRE_POST_TIME_OR_ROUTE')
                deadline();sent+=1
        else:need(method=='GET' and body is None and ctype is None,'V2_PRE_POST_TIME_OR_ROUTE')
        deadline()
        out=drive._request(method,path,body,ctype)
        deadline('V2_READBACK_TOO_LATE')
        return out
    guarded=Drive(drive._token,drive.folder_id,request)
    guarded.folder();slot=guarded._generate()
    deadline()
    pin=make_pin(drive.folder_id,slot,dt.datetime.now(dt.timezone.utc).isoformat())
    records=verify_pin(pin,drive.folder_id)
    save_pin(pin)
    need(canonical(load_pin())==canonical(pin),'V2_PRE_POST_PIN_READBACK')
    deadline('V2_PIN_PERSISTENCE_TOO_LATE')
    barrier=Barrier(2)
    def readback(child,raw):
        return guarded._observe_child(child,check=deadline,expected=(raw,))
    def worker(r):
        barrier.wait(timeout=10)
        return guarded._create(slot,r,readback=readback)
    with ThreadPoolExecutor(max_workers=2)as executor:
        results=list(executor.map(worker,records))
    need(sent==2 and sorted(x['status'] for x in results)==[
        'CONFLICT_NO_AUTHORITY','CREATED_READBACK_ONLY'],'V2_NO_PROVED_EXCLUSIVE_WINNER')
    winner=next(i for i,r in enumerate(results)if r['status']=='CREATED_READBACK_ONLY')
    need(results[winner]['sha256']==pin['contenders'][winner]['sha256'],'V2_FINAL_EXACT_READBACK')
    deadline('V2_READBACK_TOO_LATE')
    observed,version,diagnostic=_matching(guarded,pin,check=lambda:deadline('V2_READBACK_TOO_LATE'))
    need(observed==winner,'V2_FINAL_EXACT_READBACK')
    need(results[winner]['object_version']==version,'V2_FINAL_VERSION_CHANGED')
    initial=results[winner]['readback_diagnostic']
    for k in ('read_attempts','visibility_retries','metadata_race_retries'):diagnostic[k]+=initial[k]
    diagnostic['provider_sha256_verified']=(diagnostic['provider_sha256_verified']
                                           and initial['provider_sha256_verified'])
    elapsed=clock()-start;deadline('V2_READBACK_TOO_LATE')
    receipt={'schema':'GDT_SYNTHETIC_DRIVE_PROBE_RECEIPT_V1','folder_id':drive.folder_id,
             'slot':slot,'winner_sha256':pin['contenders'][winner]['sha256']}
    return safe('SYNTHETIC_V2_CONFLICT_OBSERVED_ONLY',winner_count=1,conflict_count=1,
                byte_exact=True,version_verified=True,object_version=version,contention_proved=True,
                drive_write_calls=sent,elapsed_seconds=elapsed,within_60s=True,no_replay=True,
                **diagnostic),receipt

def error_code(exc):
    if isinstance(exc,PermissionError) and len(exc.args)==1 and type(exc.args[0])is str and exc.args[0] in ERROR_CODES:
        return exc.args[0]
    if isinstance(exc,FileExistsError):return 'V2_LOCAL_FILE_ALREADY_EXISTS'
    if isinstance(exc,TimeoutError):return 'V2_TIMEOUT_UNKNOWN_NO_REPLAY'
    return 'V2_UNEXPECTED_FIXED_FAILURE'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--start-new-v2',action='store_true')
    mode.add_argument('--recover-only',action='store_true')
    p.add_argument('--authorize-synthetic-probe-v2',action='store_true',required=True)
    p.add_argument('--ack-v1-orphan-unknown-reviewed',action='store_true')
    a=p.parse_args()
    stage='LOCAL_CREDENTIAL'
    try:
        root=private_dir();path=root/ATTEMPT;c=credential_record(read_private(root/'gdt-drive-oauth.json'))
        need(c['folder_id']==fid(os.environ.pop('GDT_DRIVE_EXPECTED_FOLDER_ID','')),'V2_APPROVED_FOLDER')
        if a.start_new_v2:
            stage='PRIOR_UNKNOWN_GATE'
            need(a.ack_v1_orphan_unknown_reviewed,'V2_PRIOR_UNKNOWN_REQUIRES_EXPLICIT_NEW_AUTH')
            need(not any(os.path.lexists(q) for q in (path,root/RECEIPT,root/RECOVERY_RECEIPT)),'V2_ATTEMPT_EXISTS_RECOVER_ONLY')
        load=lambda:_load_pin(path)
        if a.recover_only:
            stage='LOCAL_RECOVERY_PIN'
            need(os.path.lexists(path),'V2_RECOVERY_PIN_MISSING_NO_REPLAY')
            existing_pin=load();verify_pin(existing_pin,c['folder_id'])
        stage='OAUTH_REFRESH';token=refresh(c);drive=Drive(lambda:token,c['folder_id'])
        if a.recover_only:
            stage='EXACT_PIN_READBACK'
            def record_observation(receipt):
                nonlocal stage
                stage='LOCAL_RECOVERY_OBSERVATION_SAVE'
                return _save_recovery_observation(root/RECOVERY_RECEIPT,receipt)
            result=recover(drive,existing_pin,authorized=True,record_observation=record_observation)
        else:
            stage='EXCLUSIVE_SYNTHETIC_CREATE'
            result,receipt=execute(drive,lambda pin:_save_new_private(path,pin),load,authorized=True)
            stage='LOCAL_RESULT_SAVE';_save_new_private(root/RECEIPT,receipt)
        print(json.dumps(result,sort_keys=True));return 0
    except Exception as e:
        print(json.dumps(safe('DRIVE_SYNTHETIC_V2_BLOCKED_OR_UNKNOWN_NO_REPLAY',stage=stage,error_code=error_code(e)),sort_keys=True))
        return 3
if __name__=='__main__':raise SystemExit(main())
