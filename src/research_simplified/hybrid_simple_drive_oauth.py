"""Generic native Google Drive OAuth scoped to the owner's supplied folder.

No account or folder constants, no authorization or credential creation.
"""
import json, os, re, stat
from pathlib import Path
from urllib import request, parse, error

BASE = 'https://www.googleapis.com/drive/v3/files'
TOKEN = 'https://oauth2.googleapis.com/token'
UPLOAD = 'https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart'
SCOPE = 'https://www.googleapis.com/auth/drive.file'
LIMIT = 256 * 1024
def need(ok, code):
    if not ok: raise ValueError(code)
def validid(value):
    return type(value) is str and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,200}', value))
class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def _json_unique(pairs):
    obj={}
    for k,v in pairs:
        need(k not in obj,'DRIVE_JSON_DUPLICATE_KEY');obj[k]=v
    return obj
def read_local(root,expected_folder=None):
    p=Path(root)
    need(p.is_absolute() and p.resolve()==p and not any(x.is_symlink() for x in (p,*p.parents)),'DRIVE_CREDENTIAL_PATH')
    st=p.stat()
    need(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700,'DRIVE_CREDENTIAL_DIRECTORY')
    fd=os.open(p/'gdt-drive-oauth.json',os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600 and 0<st.st_size<=LIMIT,'DRIVE_CREDENTIAL_FILE')
        c=json.loads(f.read(LIMIT+1),object_pairs_hook=_json_unique)
    need(type(c)is dict and set(c)=={'schema','folder_id','scope','client_id','client_secret','refresh_token','created_at_utc'} and c['schema']=='GDT_DRIVE_FOLDER_OAUTH_V1','DRIVE_CREDENTIAL_SCHEMA')
    need(validid(c['folder_id']) and (expected_folder is None or validid(expected_folder) and expected_folder==c['folder_id']),'DRIVE_FOLDER_PIN')
    need(type(c['scope']) is str and c['scope'].split()==[SCOPE],'DRIVE_OAUTH_SCOPE')
    for k in ('client_id','client_secret','refresh_token'):
        v=c[k];need(type(v)is str and 0<len(v)<8192 and all(ord(ch)>=32 for ch in v),'DRIVE_CREDENTIAL_FIELD')
    need(c['client_id'].endswith('.apps.googleusercontent.com'),'DRIVE_CREDENTIAL_CLIENT')
    return c
def _request_json(method,url,*,data=None,token=None):
    h={'Accept':'application/json'}
    if url==TOKEN:h['Content-Type']='application/x-www-form-urlencoded'
    if token:h['Authorization']='Bearer '+token
    try:
        req=request.Request(url,data=data,headers=h,method=method)
        with request.build_opener(request.ProxyHandler({}),NoRedirect()).open(req,timeout=30) as response:
            raw=response.read(LIMIT+1);need(len(raw)<=LIMIT,'DRIVE_OAUTH_RESPONSE_SIZE')
            return json.loads(raw,object_pairs_hook=_json_unique)
    except error.HTTPError as e:
        with e:pass
        raise ValueError('DRIVE_HTTP_'+str(e.code)) from None
    except (error.URLError,OSError,TimeoutError):raise ValueError('DRIVE_UNAVAILABLE_NOT_CORRUPT') from None
def scoped_token(c,send=_request_json):
    data=parse.urlencode({'client_id':c['client_id'],'client_secret':c['client_secret'],'refresh_token':c['refresh_token'],'grant_type':'refresh_token'}).encode()
    t=send('POST',TOKEN,data=data)
    token=t.get('access_token')
    need(type(token)is str and 0<len(token)<8192 and all(ord(ch)>=32 for ch in token)
         and type(t.get('expires_in'))is int and t['expires_in']>0
         and type(t.get('token_type'))is str and t['token_type'].lower()=='bearer','DRIVE_TOKEN_FIELDS')
    # OAuth refresh may omit scope when unchanged. Stored grant is pinned;
    # any explicitly returned scope must agree.
    need('scope' not in t or type(t['scope'])is str and t['scope'].split()==[SCOPE],'DRIVE_REFRESH_SCOPE')
    return token
def folder(token,folder_id,send=_request_json):
    need(validid(folder_id),'DRIVE_FOLDER_ID')
    q={'fields':'id,mimeType,trashed,shared,ownedByMe,capabilities(canListChildren,canAddChildren)'}
    m=send('GET',BASE+'/'+folder_id+'?'+parse.urlencode(q),token=token)
    need(m.get('id')==folder_id and m.get('mimeType')=='application/vnd.google-apps.folder' and m.get('trashed') is False and m.get('shared') is False
         and m.get('ownedByMe') is True and m.get('capabilities',{}).get('canListChildren') is True and m.get('capabilities',{}).get('canAddChildren') is True,'DRIVE_FOLDER_NOT_PRIVATE_OWNER')
    acl=send('GET',BASE+'/'+folder_id+'/permissions?'+parse.urlencode({'fields':'nextPageToken,permissions(type,role,deleted)','pageSize':100}),token=token)
    rows=acl.get('permissions')
    need(type(rows)is list and len(rows)==1 and not acl.get('nextPageToken') and rows[0].get('role')=='owner' and rows[0].get('type')=='user' and rows[0].get('deleted') is not True,'DRIVE_FOLDER_NOT_OWNER_ONLY')
