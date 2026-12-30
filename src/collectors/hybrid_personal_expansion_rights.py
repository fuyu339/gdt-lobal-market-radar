"""Private expansion permit transport. No real grant is registered in this candidate.
The reviewed digest registry must be populated only after independent review of
provider/account-specific price and retention rights, not metadata directory labels.
"""
import base64,hashlib,hmac,json,re,sqlite3
from datetime import datetime,timezone
from pathlib import Path
from . import hybrid_twelve_owner as owner

# Intentionally empty in the public candidate. Never accept a command-line pin
# or a self-declared Basic directory as sufficient authorization.
REVIEWED_RIGHTS_SHA256=frozenset()
SCHEMA='GDT_PRIVATE_EXPANSION_RIGHTS_V1'
PROVIDER='TWELVE_DATA_BASIC_COMPOSITE_PRIVATE'
ASSETS={'G31':'GBP/CAD','G32':'GBP/CHF','G33':'CAD/CHF','G34':'AUD/CAD',
        'G35':'NZD/CAD','G36':'AUD/CHF','G37':'NZD/CHF'}
HEX=re.compile(r'[0-9a-f]{64}')
RETAINED_FIELDS={'retained_fx_grants','retained_crypto_grants'}


def digest(raw):return hashlib.sha256(raw).hexdigest()
def utc(s):
    t=datetime.fromisoformat(s)
    if t.tzinfo is None:raise ValueError('EXPANSION_RIGHTS_CLOCK')
    return t.astimezone(timezone.utc)


def load(path,now):
    if not REVIEWED_RIGHTS_SHA256 or path is None:raise ValueError('EXPANSION_RIGHTS_UNREGISTERED')
    path=Path(path);owner._private_dir(path.parent);owner._private_file(path)
    if path.stat().st_size>32768:raise ValueError('EXPANSION_RIGHTS_SIZE')
    raw=path.read_bytes();pin=digest(raw)
    if pin not in REVIEWED_RIGHTS_SHA256:raise ValueError('EXPANSION_RIGHTS_UNREGISTERED')
    grant,pin=validate_grant(raw,now)
    if RETAINED_FIELDS & grant.keys():raise ValueError('EXPANSION_RETAINED_REQUIRES_REGISTRATION')
    return grant,pin

def validate_grant(raw,now):
    pin=digest(raw);obj=json.loads(raw)
    fields={'schema','provider','account_plan','valid_from_utc','valid_until_utc','provider_entitlement_evidence_sha256','retention_evidence_sha256','independent_review_evidence_sha256','account_salt','account_binding','scopes','private_only'}
    if (not fields<=set(obj) or not set(obj)<=fields|RETAINED_FIELDS or obj['schema']!=SCHEMA or obj['provider']!=PROVIDER or obj['account_plan']!='basic'
        or obj['private_only'] is not True or not utc(obj['valid_from_utc'])<=now<utc(obj['valid_until_utc'])
        or any(not isinstance(obj[k],str) or not HEX.fullmatch(obj[k]) for k in ('provider_entitlement_evidence_sha256','retention_evidence_sha256','independent_review_evidence_sha256','account_salt','account_binding'))
        or not isinstance(obj['scopes'],dict) or not obj['scopes']):raise ValueError('EXPANSION_RIGHTS_INVALID')
    from . import hybrid_personal_crypto as crypto
    for a,s in obj['scopes'].items():
        if a in crypto.ASSETS:
            if not crypto.scope_ok(a,s):raise ValueError('EXPANSION_CRYPTO_RIGHTS_SCOPE')
            continue
        if a not in ASSETS or s!={'symbol':ASSETS[a],'periods':['D1','H4'],'private_history':True}:raise ValueError('EXPANSION_RIGHTS_SCOPE')
    retained_keys=set()
    for field in RETAINED_FIELDS & obj.keys():
        refs=obj[field]
        allowed=ASSETS if field=='retained_fx_grants' else crypto.ASSETS
        if (not isinstance(refs,dict) or not refs or len(refs)>64 or any(not HEX.fullmatch(k) or not isinstance(v,list) or not v or any(not isinstance(a,str) or a not in allowed or a not in obj['scopes'] for a in v) or len(set(v))!=len(v) for k,v in refs.items())):raise ValueError('EXPANSION_RETAINED_SCOPE')
        if field=='retained_crypto_grants' and any(obj['scopes'][a].get('incremental') is not True or obj['scopes'][a].get('prior_first_grant_sha256') is None for assets in refs.values() for a in assets):raise ValueError('EXPANSION_RETAINED_SCOPE')
        retained_keys.update(refs)
    if len(retained_keys)>64:raise ValueError('EXPANSION_RETAINED_SCOPE')
    return obj,pin


def match_account(grant,key):
    observed=hmac.new(key.encode(),bytes.fromhex(grant['account_salt']),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(observed,grant['account_binding']):raise ValueError('EXPANSION_RIGHTS_ACCOUNT_MISMATCH')


def metadata_window(q,asset,batch):
    try:row=q.execute('SELECT status,receipt FROM expansion_metadata WHERE asset=? AND batch=?',(asset,batch)).fetchone()
    except Exception:return None
    if not row or row[0]!='METADATA_COMPLETE_PRICE_RIGHTS_UNVERIFIED':return None
    p=json.loads(row[1]);valid=(p.get('asset')==asset and p.get('symbol')==ASSETS[asset] and p.get('directory',{}).get('minimum_plan')=='BASIC_DIRECTORY' and p.get('price_entitlement')=='NOT_VERIFIED' and p.get('price_reads')=='NOT_RUN' and all(isinstance(p.get(k,{}).get('sha256'),str) and HEX.fullmatch(p[k]['sha256']) for k in ('receipt_0','receipt_1','receipt_2')) and all(p.get(period,{}).get('earliest_label') for period in ('D1','H4')))

    if not valid:return None
    from .hybrid_twelve_current import _label,H4_FMT
    try:
        d=p['D1']['earliest_label'][:10];h=p['H4']['earliest_label']
        _label('D1',d);_label('H4',h)
        return {'D1':d,'H4':h}
    except (ValueError,TypeError,KeyError):return None

# Owner-authorized registration in the existing dedicated private folder. No
# public repository pins, new Secrets or implicit metadata entitlement.
REGISTRY_NAME='GDT-production-v1-expansion-policy.json'
def private_registration(store,now):
    """Registration is an explicit operator act after independent review.
    Validate evidence bytes and reviewer decision binding; do not infer its
    substantive legal truth from hashes. Only owner-controlled private storage
    can contain this package, and absent/invalid packages admit no expansion.
    """
    names=store.names(REGISTRY_NAME)
    if not names:return None
    if names!=[REGISTRY_NAME]:raise ValueError('EXPANSION_REGISTRATION_AMBIGUOUS')
    raw=store.get(REGISTRY_NAME)
    if len(raw)>1024*1024:raise ValueError('EXPANSION_REGISTRATION_SIZE')
    obj=json.loads(raw)
    fields={'schema','grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'}
    if set(obj) not in (fields,fields|{'prior_grants_b64'}) or obj['schema']!='GDT_PRIVATE_EXPANSION_REGISTRATION_V1':raise ValueError('EXPANSION_REGISTRATION_SHAPE')
    grant_raw,provider,retention,review_raw=[base64.b64decode(obj[k],validate=True) for k in ('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64')]
    grant,pin=validate_grant(grant_raw,now)
    if not provider or not retention or len(grant_raw)>32768:raise ValueError('EXPANSION_EVIDENCE_MISSING')
    if (digest(provider),digest(retention),digest(review_raw))!=(grant['provider_entitlement_evidence_sha256'],grant['retention_evidence_sha256'],grant['independent_review_evidence_sha256']):raise ValueError('EXPANSION_EVIDENCE_BINDING')
    review=json.loads(review_raw)
    wanted={'schema':'GDT_EXPANSION_INDEPENDENT_REVIEW_V1','decision':'APPROVED_PRIVATE_PRICE_AND_RETENTION','provider':grant['provider'],'account_plan':grant['account_plan'],'account_binding':grant['account_binding'],'provider_entitlement_evidence_sha256':digest(provider),'retention_evidence_sha256':digest(retention),'scopes':grant['scopes'],'valid_until_utc':grant['valid_until_utc']}
    retained={field:grant[field] for field in RETAINED_FIELDS & grant.keys()}
    wanted.update(retained)
    if review!=wanted:raise ValueError('EXPANSION_REVIEW_BINDING')
    if ('prior_grants_b64' in obj)!=bool(retained):raise ValueError('EXPANSION_RETAINED_EVIDENCE')
    if retained:
        all_keys={k for refs in retained.values() for k in refs}
        if not isinstance(obj['prior_grants_b64'],dict) or set(obj['prior_grants_b64'])!=all_keys:raise ValueError('EXPANSION_RETAINED_EVIDENCE')
        prior_verified={}
        for old_pin in all_keys:
            old_raw=base64.b64decode(obj['prior_grants_b64'][old_pin],validate=True)
            if not 0<len(old_raw)<=32768 or digest(old_raw)!=old_pin or old_pin==pin:raise ValueError('EXPANSION_RETAINED_GRANT_PIN')
            old_obj=json.loads(old_raw)
            old,_=validate_grant(old_raw,utc(old_obj['valid_from_utc']))
            if (old['account_binding']!=grant['account_binding'] or old['account_salt']!=grant['account_salt'] or
                utc(old['valid_from_utc'])>=utc(old['valid_until_utc']) or utc(old['valid_from_utc'])>=utc(grant['valid_from_utc'])):raise ValueError('EXPANSION_RETAINED_ACCOUNT_SCOPE')
            prior_verified[old_pin]=old
        for field,refs in retained.items():
            verified={}
            for old_pin,assets in refs.items():
                old=prior_verified[old_pin]
                if field=='retained_fx_grants':
                    if any(old['scopes'].get(a)!=grant['scopes'][a] for a in assets):raise ValueError('EXPANSION_RETAINED_ACCOUNT_SCOPE')
                else:
                    from . import hybrid_personal_crypto as crypto
                    for a in assets:
                        old_scope=old['scopes'].get(a)
                        # Both scopes must be fixed Binance/USDT/UTC/D1/H4 with
                        # incremental permission. The original first-page root
                        # is immutable: either old grant itself collected it or
                        # an earlier explicitly retained first grant did.
                        if (not crypto.scope_ok(a,old_scope) or old_scope.get('incremental') is not True or
                            old_scope.get('prior_first_grant_sha256',old_pin)!=grant['scopes'][a]['prior_first_grant_sha256']):raise ValueError('EXPANSION_RETAINED_ACCOUNT_SCOPE')
                verified[old_pin]=(old,tuple(assets))
            # Runtime-only actual verified grant bytes, never recursive refs.
            grant['_verified_'+field]=verified
    return grant,pin

def capture_binding(registered,asset,period,receipt):
    """A current grant covers new captures; an explicit current reauthorization
    can also admit exact prior FX capture-grant bytes in their original window.
    Never permits a request under an expired grant or infers a prior grant."""
    grant,pin=registered
    if asset not in ASSETS or asset not in grant['scopes'] or period not in ('D1','H4'):return False
    old_pin=receipt.get('expansion_rights_sha256')
    if old_pin==pin:bound=grant
    else:
        retained=grant.get('_verified_retained_fx_grants',{}).get(old_pin)
        if retained is None or asset not in retained[1]:return False
        bound=retained[0]
    return (receipt.get('expansion_provider_entitlement_sha256')==bound['provider_entitlement_evidence_sha256']
            and receipt.get('private_only') is True and receipt.get('request_plan',{}).get('personal_expansion') is True
            and utc(bound['valid_from_utc'])<=utc(receipt['captured_at_utc'])<utc(bound['valid_until_utc']))


def admitted_assets(db,q,registered):
    """Require both actual first-read captures with raw parity before daily admission."""
    if registered is None:return ()
    from . import hybrid_twelve_current as intake
    grant,pin=registered
    admitted=[]
    for asset in grant['scopes']:
        if asset not in ASSETS:continue
        batch='1' if asset in ('G31','G32','G33') else ('2' if asset in ('G34','G35') else '3')
        try:
            if metadata_window(q,asset,batch) is None:continue
            for period in ('D1','H4'):
                captured=db.execute("SELECT a.scope_id,c.receipt_json,c.original_response FROM attempts a JOIN captures c USING(scope_id) WHERE a.asset=? AND a.period=? AND a.status='CAPTURED'",(asset,period)).fetchall()
                if not captured:raise ValueError('EXPANSION_FIRST_CAPTURE_MISSING')
                for sid,receipt,raw in captured:
                    r=json.loads(receipt);plan=r['request_plan']
                    if not capture_binding(registered,asset,period,r) or r['asset']!=asset or r['period']!=period or r['scope_id']!=sid or r.get('body_sha256')!=digest(raw) or r.get('actual_network_verified') is not True or r.get('personal_scope')!='GDT_USER_20261230_PRIVATE_PERSONAL':raise ValueError('EXPANSION_CAPTURE_BINDING')
                    _,rows,bad=intake.validate_response(raw,plan,utc(r['captured_at_utc']))
                    if not rows or rows!=db.execute("SELECT source_label,o,h,l,c FROM rows WHERE scope_id=? ORDER BY source_label",(sid,)).fetchall() or bad!=[x[0] for x in db.execute("SELECT source_label FROM invalid_labels WHERE scope_id=? ORDER BY source_label",(sid,))]:raise ValueError('EXPANSION_CAPTURE_PARITY')
            admitted.append(asset)
        except (ValueError,TypeError,KeyError,sqlite3.Error):continue
    return tuple(admitted)


def prepare_registration(grant_path,provider_path,retention_path,review_path,output,*,now=None,prior_grant_paths=()):
    """Offline package only. Requires an already independently approved grant.

    Never obtains approval, creates a reviewer attestation, accesses a secret,
    or uploads a file. Check actual substantive rights independently first.
    """
    import os
    paths=list(map(Path,(grant_path,provider_path,retention_path,review_path)))
    evidence=[]
    for p in paths:
        owner._private_dir(p.parent);owner._private_file(p)
        if not 0<p.stat().st_size<=1024*1024:raise ValueError('EXPANSION_EVIDENCE_SIZE')
        evidence.append(p.read_bytes())
    payload={'schema':'GDT_PRIVATE_EXPANSION_REGISTRATION_V1',**{k:base64.b64encode(v).decode() for k,v in zip(('grant_b64','provider_evidence_b64','retention_evidence_b64','review_evidence_b64'),evidence)}}
    if prior_grant_paths:
        priors={}
        for p in map(Path,prior_grant_paths):
            owner._private_dir(p.parent);owner._private_file(p)
            if not 0<p.stat().st_size<=32768:raise ValueError('EXPANSION_RETAINED_EVIDENCE')
            old_raw=p.read_bytes();old_pin=digest(old_raw)
            if old_pin in priors:raise ValueError('EXPANSION_RETAINED_EVIDENCE')
            priors[old_pin]=base64.b64encode(old_raw).decode()
        payload['prior_grants_b64']=priors
    raw=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    class ReadOnlyPackage:
        def names(self,name):return [name]
        def get(self,name):return raw
    private_registration(ReadOnlyPackage(),now or datetime.now(timezone.utc))
    target=Path(output);owner._private_dir(target.parent)
    if target.name!=REGISTRY_NAME:raise ValueError('EXPANSION_REGISTRATION_NAME')
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    return {'status':'PRIVATE_REGISTRATION_PACKAGE_READY_OFFLINE','authorization_created':False,'uploaded':False,'market_API_calls':0}


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description='Offline packing of previously reviewed legitimate private rights only.')
    for name in ('grant','provider-evidence','retention-evidence','review-evidence','output'):p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--prior-fx-grant','--prior-crypto-grant',action='append',type=Path,default=[])
    a=p.parse_args()
    try:
        print(json.dumps(prepare_registration(a.grant,a.provider_evidence,a.retention_evidence,a.review_evidence,a.output,prior_grant_paths=a.prior_fx_grant)))
    except (ValueError,TypeError,KeyError,OSError):
        print(json.dumps({'status':'PRIVATE_REGISTRATION_PACKAGE_BLOCKED','uploaded':False}));raise SystemExit(3)
