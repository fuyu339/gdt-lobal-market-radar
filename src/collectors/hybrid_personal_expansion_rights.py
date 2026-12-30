"""Private expansion permit transport. No real grant is registered in this candidate.
The reviewed digest registry must be populated only after independent review of
provider/account-specific price and retention rights, not metadata directory labels.
"""
import hashlib,hmac,json,re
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
    obj=json.loads(raw)
    fields={'schema','provider','account_plan','valid_from_utc','valid_until_utc','provider_entitlement_evidence_sha256','retention_evidence_sha256','independent_review_evidence_sha256','account_salt','account_binding','scopes','private_only'}
    if (set(obj)!=fields or obj['schema']!=SCHEMA or obj['provider']!=PROVIDER or obj['account_plan']!='basic'
        or obj['private_only'] is not True or not utc(obj['valid_from_utc'])<=now<utc(obj['valid_until_utc'])
        or any(not isinstance(obj[k],str) or not HEX.fullmatch(obj[k]) for k in ('provider_entitlement_evidence_sha256','retention_evidence_sha256','independent_review_evidence_sha256','account_salt','account_binding'))
        or not isinstance(obj['scopes'],dict) or not obj['scopes']):raise ValueError('EXPANSION_RIGHTS_INVALID')
    for a,s in obj['scopes'].items():
        if a not in ASSETS or s!={'symbol':ASSETS[a],'periods':['D1','H4'],'private_history':True}:raise ValueError('EXPANSION_RIGHTS_SCOPE')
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
