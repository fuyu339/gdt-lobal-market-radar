"""Explicit synthetic-only private Drive read/write/race/restart operator.

Never prints credentials, the private folder/file IDs, or raw contents. No
market transport. Live execution is user-authorized and still not runtime
authority. All Google operations use the named folder in the OAuth record.
"""
import argparse,datetime,json,os,stat,sys,urllib.request,urllib.parse
from pathlib import Path
from hashlib import sha256
from .hybrid_drive_immutable import Drive,NoRedirect,immutable_create_probe,need,canonical,fid

SCOPE='https://www.googleapis.com/auth/drive.file'
SCHEMA='GDT_DRIVE_FOLDER_OAUTH_V1'
TOKEN_URL='https://oauth2.googleapis.com/token'
REPO='fuyu339/gdt-lobal-market-radar'
LIMIT=64*1024

def private_dir():
    p=Path.home().resolve()/'GDT-Radar'/'runtime'/'secrets'
    need(p.is_dir() and p.resolve()==p and p.stat().st_uid==os.getuid() and stat.S_IMODE(p.stat().st_mode)==0o700,'PRIVATE_SECRET_DIR_REQUIRED')
    return p

def read_private(p):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode)and s.st_uid==os.getuid()and stat.S_IMODE(s.st_mode)==0o600 and s.st_size<=LIMIT,'PRIVATE_SECRET_FILE_REQUIRED')
        with os.fdopen(fd,'rb',closefd=False)as f:return f.read(LIMIT+1)
    finally:os.close(fd)

def credential_record(raw):
    need(type(raw)is bytes and len(raw)<=LIMIT,'CREDENTIAL_RECORD_SIZE')
    c=json.loads(raw)
    need(type(c)is dict and set(c)=={'schema','folder_id','scope','client_id','client_secret','refresh_token','created_at_utc'}
        and c['schema']==SCHEMA and c['scope']==SCOPE,'CREDENTIAL_RECORD_SCOPE')
    fid(c['folder_id'])
    for name in ('client_id','client_secret','refresh_token'):
        v=c[name];need(isinstance(v,str)and 0<len(v)<8192 and not any(ord(x)<32 for x in v),'CREDENTIAL_VALUE_INVALID')
    need(c['client_id'].endswith('.apps.googleusercontent.com'),'CREDENTIAL_CLIENT_ID')
    return c

def refresh(c,request=None):
    """Fixed OAuth token endpoint; refresh token never goes to Drive or logs."""
    data=urllib.parse.urlencode({'client_id':c['client_id'],'client_secret':c['client_secret'],
        'refresh_token':c['refresh_token'],'grant_type':'refresh_token'}).encode()
    def fetch(body):
        try:
            q=urllib.request.Request(TOKEN_URL,data=body,headers={'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json'},method='POST')
            with urllib.request.build_opener(NoRedirect()).open(q,timeout=20)as r:
                need(r.status==200,'OAUTH_REFRESH_FAILED');return json.loads(r.read(LIMIT+1))
        except Exception:raise PermissionError('OAUTH_REFRESH_FAILED')from None
    response=(request or fetch)(data)
    need(type(response)is dict and response.get('token_type')=='Bearer'
        and response.get('scope')==SCOPE and type(response.get('expires_in'))is int and response['expires_in']>=60
        and isinstance(response.get('access_token'),str)and 0<len(response['access_token'])<8192,'OAUTH_REFRESH_SCOPE_OR_TOKEN_FAILED')
    return response['access_token']

def execute(c,*,recovery=None,authorized=False,request=None,token_request=None):
    need(authorized is True,'EXPLICIT_SYNTHETIC_PROBE_REQUIRED')
    token=refresh(c,token_request);drive=Drive(lambda:token,c['folder_id'],request)
    if recovery is not None:
        need(set(recovery)=={'schema','folder_id','slot','winner_sha256'}and recovery['schema']=='GDT_SYNTHETIC_DRIVE_PROBE_RECEIPT_V1'
            and recovery['folder_id']==c['folder_id'],'RECOVERY_PIN_SCOPE')
        drive.folder();raw=drive._child(fid(recovery['slot']))
        need(raw is not None and sha256(raw).hexdigest()==recovery['winner_sha256'],'RECOVERY_PIN_MISSING_OR_MUTATED')
        record=json.loads(raw);need(record.get('lane')=='SYNTHETIC_ONLY','RECOVERY_SYNTHETIC_ONLY')
        return {'status':'SYNTHETIC_DRIVE_RESTART_READBACK_OK','byte_exact':True,'API_authorization':False,'market_API_calls':0},None
    r=immutable_create_probe(drive,actual_synthetic_probe_authorized=True)
    receipt={'schema':'GDT_SYNTHETIC_DRIVE_PROBE_RECEIPT_V1','folder_id':c['folder_id'],'slot':r.pop('slot'),'winner_sha256':r['winner_sha256']}
    return {**r,'market_API_calls':0,'actual_market':False},receipt

def _save_receipt(path,receipt):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as f:f.write(canonical(receipt));f.flush();os.fsync(f.fileno())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True);mode.add_argument('--local',action='store_true');mode.add_argument('--ci',action='store_true')
    p.add_argument('--authorize-synthetic-probe',action='store_true',required=True)
    p.add_argument('--recover',action='store_true')
    a=p.parse_args()
    try:
        if a.local:
            root=private_dir();c=credential_record(read_private(root/'gdt-drive-oauth.json'))
            receipt_path=root/'gdt-drive-synthetic-probe-receipt.json'
            if not a.recover:need(not receipt_path.exists(),'EXISTING_RECEIPT_USE_RECOVER_NO_REPLAY')
            recovery=json.loads(read_private(receipt_path))if a.recover else None
        else:
            need(os.environ.get('GITHUB_REPOSITORY')==REPO and os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and os.environ.get('GITHUB_ACTOR')==REPO.split('/')[0],'CI_OWNER_MANUAL_REQUIRED')
            c=credential_record(os.environ.pop('GDT_DRIVE_OAUTH_JSON','').encode())
            # For an independent later workflow the user may set this synthetic
            # receipt privately. Never read arbitrary submitted IDs.
            recovery=json.loads(os.environ.pop('GDT_DRIVE_SYNTHETIC_RECEIPT_JSON',''))if a.recover else None
        need(c['folder_id']==fid(os.environ.pop('GDT_DRIVE_EXPECTED_FOLDER_ID','')),'APPROVED_FOLDER_PIN_MISMATCH')
        result,receipt=execute(c,recovery=recovery,authorized=a.authorize_synthetic_probe)
        if a.local and receipt is not None:_save_receipt(receipt_path,receipt)
        # No file ID, folder ID, access token or secret in stdout.
        print(json.dumps({**result,'M5':'LOCKED','formal_trade_eligible':False},sort_keys=True))
        return 0 if result.get('within_60s',True)else 3
    except Exception:
        print(json.dumps({'status':'DRIVE_SYNTHETIC_PROBE_BLOCKED_OR_UNKNOWN','API_authorization':False,'market_API_calls':0,'M5':'LOCKED'}))
        return 3
if __name__=='__main__':raise SystemExit(main())
