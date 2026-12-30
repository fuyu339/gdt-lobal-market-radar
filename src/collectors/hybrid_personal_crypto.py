"""Private first read for exact Binance USDT spot, separate from the FX lane.
Directory availability is not actual account price permission or scan admission.
"""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from hashlib import sha256
import json
from .hybrid_personal_catalog import directory_candidates
ASSETS=dict(directory_candidates()); CLOCK='TWELVE_BINANCE_SPOT_UTC_V1'; UTC=timezone.utc

def scope_spec(a):
    return {'symbol':ASSETS[a],'periods':['D1','H4'],'private_history':True,'exchange':'Binance','currency':'USDT','product':'SPOT','calendar':CLOCK,'max_lookback_bars':250}

def plan(a,p,now,scope):
    if a not in ASSETS or scope!=scope_spec(a) or p not in ('D1','H4') or now.tzinfo is None:raise ValueError('CRYPTO_SCOPE')
    t=now.astimezone(UTC)-timedelta(minutes=2); step=timedelta(days=1) if p=='D1' else timedelta(hours=4)
    hi=t.replace(hour=0 if p=='D1' else t.hour//4*4,minute=0,second=0,microsecond=0)-step
    lo=hi-249*step;fmt='%Y-%m-%d' if p=='D1' else '%Y-%m-%d %H:%M:%S'
    return {'asset':a,'period':p,'clock':CLOCK,'params':{'symbol':ASSETS[a],'exchange':'Binance','interval':'1day' if p=='D1' else '4h','start_date':lo.strftime(fmt),'end_date':hi.strftime(fmt),'order':'ASC','outputsize':'251',**({'timezone':'UTC'} if p=='H4' else {})},'planned_at':now.isoformat()}

def validate(raw,p,captured,scope):
    from .hybrid_twelve_current import _unique
    rebuilt=plan(p['asset'],p['period'],datetime.fromisoformat(p['planned_at']),scope)
    if rebuilt!=p or captured.tzinfo is None or captured<datetime.fromisoformat(p['planned_at']):raise ValueError('CRYPTO_PLAN_BINDING')
    obj=json.loads(raw,object_pairs_hook=_unique);meta=obj.get('meta',{});q=p['params']
    # Official API meta uses exchange_timezone; accept the explicit UTC
    # request/response alias only when no supplied clock conflicts.
    clocks=[meta[k] for k in ('timezone','exchange_timezone') if k in meta]
    if not clocks or any(c not in ('UTC','Etc/UTC') for c in clocks):raise ValueError('CRYPTO_SOURCE_IDENTITY')
    if obj.get('status')!='ok' or meta.get('symbol')!=q['symbol'] or meta.get('interval')!=q['interval'] or str(meta.get('exchange','')).casefold()!='binance' or str(meta.get('type','')).casefold()!='digital currency':raise ValueError('CRYPTO_SOURCE_IDENTITY')
    vals=obj.get('values');fmt='%Y-%m-%d' if p['period']=='D1' else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if p['period']=='D1' else timedelta(hours=4)
    if not isinstance(vals,list) or not 1<=len(vals)<=250:raise ValueError('CRYPTO_ROWS')
    rows=[];prior=None
    for r in vals:
        label=r['datetime'];t=datetime.strptime(label,fmt).replace(tzinfo=UTC)
        if t.strftime(fmt)!=label or not q['start_date']<=label<=q['end_date'] or t+step>captured-timedelta(minutes=2) or (p['period']=='H4' and (t.hour%4 or t.minute or t.second)) or (prior is not None and t-prior!=step):raise ValueError('CRYPTO_LABEL_SEQUENCE')
        prices=tuple(str(r[k]) for k in ('open','high','low','close'));o,h,l,c=map(Decimal,prices)
        if not all(x.is_finite() and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:raise ValueError('CRYPTO_OHLC')
        rows.append((label,*prices));prior=t
    return rows,sha256(raw).hexdigest()

def capture_crypto(request,gate,q,db,result,getkey,registered,now,observe_usage):
    from .hybrid_personal_expansion_rights import match_account,utc,HEX
    grant,pin=registered;pending=[]
    if not q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='expansion_metadata'").fetchone():
        result['status']='CRYPTO_NO_ADMITTED_OR_PENDING_SCOPE';return result
    db.execute("CREATE TABLE IF NOT EXISTS crypto_first_reads(asset TEXT,period TEXT,status TEXT,plan_json TEXT,raw BLOB,rows_json TEXT,raw_sha256 TEXT,grant_sha256 TEXT,captured_at TEXT,PRIMARY KEY(asset,period))")
    db.commit()
    for a in ASSETS:
        if grant['scopes'].get(a)!=scope_spec(a):continue
        row=q.execute('SELECT status,receipt FROM expansion_metadata WHERE asset=? AND batch=?',(a,'catalog')).fetchone()
        if not row or row[0]!='CATALOG_DIRECTORY_CANDIDATE_PRICE_NOT_RUN':continue
        proof=json.loads(row[1]); d=proof.get('directory',{})
        ref=proof.get('receipt_1',{}).get('sha256')
        if proof.get('asset')!=a or proof.get('symbol')!=ASSETS[a] or d.get('binance_pair_reference_verified') is not True or not isinstance(ref,str) or not HEX.fullmatch(ref):continue
        for tf in ('D1','H4'):
            if not db.execute('SELECT 1 FROM crypto_first_reads WHERE asset=? AND period=?',(a,tf)).fetchone():pending.append((a,tf))
    if not pending:result['status']='CRYPTO_NO_ADMITTED_OR_PENDING_SCOPE';return result
    key=getkey();match_account(grant,key)
    raw,t=request('/api_usage',{},key);observe_usage(raw,t)
    for a,tf in pending:
        clock=gate()
        if not utc(grant['valid_from_utc'])<=clock<utc(grant['valid_until_utc']):raise ValueError('CRYPTO_RIGHTS_EXPIRED')
        p=plan(a,tf,clock,grant['scopes'][a]);db.execute('INSERT INTO crypto_first_reads(asset,period,status,plan_json,grant_sha256) VALUES(?,?,?,?,?)',(a,tf,'ATTEMPTED',json.dumps(p),pin));db.commit()
        raw,t=request('/time_series',p['params'],key);rows,h=validate(raw,p,t,grant['scopes'][a]);db.execute("UPDATE crypto_first_reads SET status='PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION',raw=?,rows_json=?,raw_sha256=?,captured_at=? WHERE asset=? AND period=?",(raw,json.dumps(rows),h,t.isoformat(),a,tf));db.commit()
        result['pages'].append({'asset':a,'period':tf,'valid_rows':len(rows),'status':'PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION'})
    result['status']='PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION';return result
