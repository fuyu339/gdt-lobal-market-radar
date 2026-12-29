"""Private custody seed marker: public logic, no embedded research pins.

Trust boundary is the owner's private SQLite snapshot and private Drive.
The source-side reviewed exporter verifies original pinned captures before
writing this marker. This verifies integrity of the admitted private source,
not scientific eligibility, a historical clock, or a new market observation.
"""
from hashlib import sha256
import json,re
from . import hybrid_twelve_owner as owner,hybrid_twelve_current as intake
HEX=re.compile(r'[0-9a-f]{64}\Z')
SCHEMA='GDT_PERSONAL_RETAINED_SEED_AUTHORITY_V1'
ALLOWED=frozenset(f'G{i}' for i in range(20,30))
SQL='SELECT scope_id,asset,period,source_db_sha256,receipt_sha256,body_sha256 FROM retained_imports ORDER BY scope_id'

def registry(db):
    rows=db.execute(SQL).fetchall()
    if not rows or len(rows)>100 or any(len(x)!=6 or x[1] not in ALLOWED or x[2] not in ('D1','H4')
                        or not all(type(v)is str and HEX.fullmatch(v) for v in (x[0],*x[3:])) for x in rows):
        raise ValueError('RETAINED_SEED_REGISTRY_SCOPE')
    if len({x[0]for x in rows})!=len(rows):raise ValueError('RETAINED_SEED_REGISTRY_DUPLICATE')
    return rows

def marker(rows):
    return {'schema':SCHEMA,'M5':'LOCKED','lane':'PRIVATE_CURRENT_PRODUCT','publication':'BLOCKED_PRIVATE_ONLY',
            'historical_science':'FORBIDDEN','source_review':'OWNER_PRIVATE_ORIGINAL_CAPTURE_REVIEW',
            'registry_count':len(rows),'registry_sha256':owner._digest(rows)}

def stamp_verified_export(db,review):
    """Only source exporter: callback must verify all actual archived pins.
    No data or proof hashes are returned to public stdout.
    """
    rows=registry(db)
    for sid,a,p,source,pin,body in rows:
        item=db.execute('SELECT receipt_json,original_response FROM captures WHERE scope_id=?',(sid,)).fetchone()
        if item is None:raise ValueError('RETAINED_SEED_CAPTURE_MISSING')
        r=json.loads(item[0],object_pairs_hook=intake._unique)
        if owner._digest(r)!=pin or sha256(item[1]).hexdigest()!=body or review(db,a,p,sid,r) is not True:
            raise ValueError('RETAINED_SEED_SOURCE_NOT_REVIEWED')
    m=marker(rows)
    db.execute('CREATE TABLE IF NOT EXISTS retained_seed_authority (k TEXT PRIMARY KEY,v TEXT NOT NULL)')
    current=dict(db.execute('SELECT k,v FROM retained_seed_authority'))
    value=owner._json(m)
    if current and current!={'authority':value}:raise ValueError('RETAINED_SEED_AUTHORITY_CHANGED')
    if not current:db.execute('INSERT INTO retained_seed_authority VALUES(?,?)',('authority',value))
    return {'status':'PRIVATE_RETAINED_SEED_MARKED','verified_pages':len(rows)}

def admitted_seed(db,asset,period,sid,receipt):
    """Generic read path for source-reviewed retained data only."""
    if (asset not in ALLOWED or period not in ('D1','H4')
        or receipt.get('schema')!='GDT_HYBRID_CAPTURE_OWNER_V1'
        or receipt.get('lane')!='PRIVATE_CURRENT_PRODUCT'
        or receipt.get('M5')!='LOCKED' or receipt.get('publication')!='BLOCKED_PRIVATE_ONLY'
        or receipt.get('historical_scientific_use')!='FORBIDDEN'
        or receipt.get('historical_publication_at') is not None
        or receipt.get('actual_network_verified') is not True or receipt.get('source_owner_registered') is not True
        or not all(type(receipt.get(k))is str and HEX.fullmatch(receipt[k])
                   for k in ('rights_receipt_sha256','account_lease_receipt_sha256','canonical_reservation_sha256','body_sha256'))
        or (receipt.get('scope_id'),receipt.get('asset'),receipt.get('period'))!=(sid,asset,period)):
        return False
    tables={x[0]for x in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('retained_imports','retained_seed_authority')")}
    if tables!={'retained_imports','retained_seed_authority'}:return False
    try:
        rows=registry(db)
        authority=dict(db.execute('SELECT k,v FROM retained_seed_authority'))
        if authority!={'authority':owner._json(marker(rows))}:return False
        return any(x[0]==sid and x[1:3]==(asset,period) and x[4:]==(owner._digest(receipt),receipt['body_sha256']) for x in rows)
    except (ValueError,TypeError,KeyError):return False
