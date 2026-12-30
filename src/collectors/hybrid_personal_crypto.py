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

def load_source(db,a,p,registered,analysis_at):
    """Independent read-only UTC admission of actual retained first pages.
    Both complete windows required; source is not the composite FX provider.
    """
    import pandas as pd
    from .hybrid_personal_expansion_rights import utc,HEX
    from src.research_simplified.hybrid_current_kernel import _frame_digest
    if registered is None or a not in ASSETS or p not in ('D1','H4'):raise ValueError('CRYPTO_READ_NOT_REGISTERED')
    grant,pin=registered
    if grant['scopes'].get(a)!=scope_spec(a) or not HEX.fullmatch(pin) or not utc(grant['valid_from_utc'])<=analysis_at<utc(grant['valid_until_utc']):raise ValueError('CRYPTO_READ_NOT_REGISTERED')
    item=db.execute('SELECT status,plan_json,raw,rows_json,raw_sha256,grant_sha256,captured_at FROM crypto_first_reads WHERE asset=? AND period=?',(a,p)).fetchone()
    if not item or item[0]!='PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION':raise ValueError('CRYPTO_CAPTURE_MISSING')
    status,plan_json,raw,rows_json,h,stored_pin,cap=item;plan_obj=json.loads(plan_json);captured=utc(cap)
    if stored_pin!=pin or plan_obj.get('asset')!=a or plan_obj.get('period')!=p or not utc(grant['valid_from_utc'])<=captured<utc(grant['valid_until_utc']) or captured>analysis_at:raise ValueError('CRYPTO_CAPTURE_BINDING')
    rows,raw_sha=validate(raw,plan_obj,captured,grant['scopes'][a])
    if raw_sha!=h or [list(r) for r in rows]!=json.loads(rows_json) or len(rows)!=250:raise ValueError('CRYPTO_RAW_NORMALIZED_OR_WARMUP')
    idx=pd.DatetimeIndex([pd.Timestamp(r[0],tz='UTC') for r in rows]);frame=pd.DataFrame([tuple(map(float,r[1:]))+(True,) for r in rows],index=idx,columns=['open','high','low','close','is_closed'])
    wanted=plan(a,p,analysis_at,grant['scopes'][a])['params']['end_date']
    current=rows[-1][0]==wanted
    return {'asset':a,'period':p,'frame':frame,'frame_sha256':_frame_digest(frame)[1],'captured_at':captured.isoformat(),'scope_start':rows[0][0],'scope_upper':rows[-1][0],'invalid_labels':[],'receipt_sha256s':[h],'price_texts':[x for r in rows for x in r[1:]],'personal_expansion':False,'crypto_source':CLOCK,'cutoff_diagnostic':{'status':'CRYPTO_UTC_CAPTURED_SNAPSHOT','nominal_status':'CRYPTO_UTC_NOMINAL_TAIL_BOUND' if current else 'CRYPTO_UTC_SNAPSHOT_STALE_OR_INCOMPLETE','source_nominal_latest_verified':current,'source_requestable_cutoff_verified':current,'latest_market_verified':False}}

def admitted_assets(db,registered,now):
    if registered is None:return ()
    out=[]
    for a in ASSETS:
        try:
            for p in ('D1','H4'):load_source(db,a,p,registered,now)
            out.append(a)
        except (ValueError,TypeError,KeyError,__import__('sqlite3').Error):continue
    return tuple(out)

def utc_higher(daily,execution):
    from src.research_simplified.hybrid_higher_context import _groups,_suffix,_aggregate,WINDOWS,FORMAL_MINIMUM
    from src.research_simplified.hybrid_current_kernel import _frame_digest
    # Neutral Gregorian completed UTC groups, never FX calendar or score authority.
    if daily is None or daily.get('crypto_source')!=CLOCK:return {'status':'UTC_DAILY_UNAVAILABLE'}
    f=daily['frame'];last=execution['frame'].index[-1];end=last+timedelta(days=1 if execution['period']=='D1' else 0,hours=4 if execution['period']=='H4' else 0)
    upper=min(f.index[-1].date(),(end-timedelta(days=1)).date());f=f.loc[f.index.date<=upper]
    if not len(f):return {'status':'UTC_DAILY_UNAVAILABLE'}
    out={}
    for p in ('W1','MN'):
        suffix=_suffix(_groups(p,f.index[0].date(),upper,set(f.index.date),set()),WINDOWS[p]);g=_aggregate(f,suffix)
        out[p]={'source_kind':'DERIVED_BINANCE_COMPLETE_UTC_DAILY_GROUPS','trailing_complete_groups':len(g),'required_warmup':FORMAL_MINIMUM[p],'status':'UTC_GROUPS_AVAILABLE_CONTEXT_UNSCORED' if len(g)>=FORMAL_MINIMUM[p] else 'INSUFFICIENT_WARMUP','formal':None,'score_authority':False}
        if len(g):out[p]['frame_sha256']=_frame_digest(g)[1]
    return out
