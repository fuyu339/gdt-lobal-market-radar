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
    if a not in ASSETS or not scope_ok(a,scope) or p not in ('D1','H4') or now.tzinfo is None:raise ValueError('CRYPTO_SCOPE')
    t=now.astimezone(UTC)-timedelta(minutes=2); step=timedelta(days=1) if p=='D1' else timedelta(hours=4)
    hi=t.replace(hour=0 if p=='D1' else t.hour//4*4,minute=0,second=0,microsecond=0)-step
    lo=hi-249*step;fmt='%Y-%m-%d' if p=='D1' else '%Y-%m-%d %H:%M:%S'
    return {'asset':a,'period':p,'clock':CLOCK,'params':{'symbol':ASSETS[a],'exchange':'Binance','interval':'1day' if p=='D1' else '4h','start_date':lo.strftime(fmt),'end_date':hi.strftime(fmt),'order':'ASC','outputsize':'251',**({'timezone':'UTC'} if p=='H4' else {})},'planned_at':now.isoformat()}

def validate(raw,p,captured,scope):
    from .hybrid_twelve_current import _unique
    rebuilt=incremental_plan(p['asset'],p['period'],datetime.fromisoformat(p['planned_at']),scope,p['prior_label']) if 'prior_label' in p else plan(p['asset'],p['period'],datetime.fromisoformat(p['planned_at']),scope)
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
    if 'prior_label' in p and (rows[0][0]!=q['start_date'] or rows[-1][0]!=q['end_date']):raise ValueError('CRYPTO_INCREMENTAL_PAGE_INCOMPLETE')
    return rows,sha256(raw).hexdigest()

def capture_crypto(request,gate,q,db,result,getkey,registered,now,observe_usage):
    from .hybrid_personal_expansion_rights import match_account,utc,HEX
    grant,pin=registered;pending=[]
    if not q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='expansion_metadata'").fetchone():
        result['status']='CRYPTO_NO_ADMITTED_OR_PENDING_SCOPE';return result
    db.execute("CREATE TABLE IF NOT EXISTS crypto_first_reads(asset TEXT,period TEXT,status TEXT,plan_json TEXT,raw BLOB,rows_json TEXT,raw_sha256 TEXT,grant_sha256 TEXT,captured_at TEXT,PRIMARY KEY(asset,period))")
    db.commit()
    for a in ASSETS:
        if not scope_ok(a,grant['scopes'].get(a)):continue
        # A review explicitly retaining an earlier first page is not consent
        # to recreate a missing prior capture.
        if grant['scopes'][a].get('prior_first_grant_sha256') is not None:continue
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
    rows,captured,hashes,blocked=_crypto_history(db,a,p,registered,analysis_at)
    grant,pin=registered
    if len(rows)<250:raise ValueError('CRYPTO_RAW_NORMALIZED_OR_WARMUP')
    all_rows=rows;rows=rows[-250:]
    idx=pd.DatetimeIndex([pd.Timestamp(r[0],tz='UTC') for r in rows]);frame=pd.DataFrame([tuple(map(float,r[1:]))+(True,) for r in rows],index=idx,columns=['open','high','low','close','is_closed'])
    wanted=plan(a,p,analysis_at,grant['scopes'][a])['params']['end_date']
    current=rows[-1][0]==wanted
    result={'asset':a,'period':p,'frame':frame,'frame_sha256':_frame_digest(frame)[1],'captured_at':captured.isoformat(),'scope_start':rows[0][0],'scope_upper':rows[-1][0],'invalid_labels':[],'receipt_sha256s':hashes,'price_texts':[x for r in rows for x in r[1:]],'personal_expansion':False,'crypto_source':CLOCK,'cutoff_diagnostic':{'status':'CRYPTO_UTC_CAPTURED_SNAPSHOT','nominal_status':'CRYPTO_UTC_NOMINAL_TAIL_BOUND' if current else 'CRYPTO_UTC_SNAPSHOT_STALE_OR_INCOMPLETE','source_nominal_latest_verified':current,'source_requestable_cutoff_verified':current,'incremental_history_blocked':blocked,'latest_market_verified':False}}
    if p=='D1':
        all_idx=pd.DatetimeIndex([pd.Timestamp(r[0],tz='UTC') for r in all_rows])
        result['verified_higher_frame']=pd.DataFrame([tuple(map(float,r[1:]))+(True,) for r in all_rows],index=all_idx,columns=['open','high','low','close','is_closed'])
    return result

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
    f=daily.get('verified_higher_frame',daily['frame']);last=execution['frame'].index[-1];end=last+timedelta(days=1 if execution['period']=='D1' else 0,hours=4 if execution['period']=='H4' else 0)
    upper=min(f.index[-1].date(),(end-timedelta(days=1)).date());f=f.loc[f.index.date<=upper]
    if not len(f):return {'status':'UTC_DAILY_UNAVAILABLE'}
    out={}
    for p in ('W1','MN'):
        suffix=_suffix(_groups(p,f.index[0].date(),upper,set(f.index.date),set()),WINDOWS[p]);g=_aggregate(f,suffix)
        out[p]={'source_kind':'DERIVED_BINANCE_COMPLETE_UTC_DAILY_GROUPS','trailing_complete_groups':len(g),'required_warmup':FORMAL_MINIMUM[p],'status':'UTC_GROUPS_AVAILABLE_CONTEXT_UNSCORED' if len(g)>=FORMAL_MINIMUM[p] else 'INSUFFICIENT_WARMUP','formal':None,'score_authority':False}
        if len(g):out[p]['frame_sha256']=_frame_digest(g)[1]
    return out

def incremental_scope(a,prior_first_grant_sha256=None):
    s={**scope_spec(a),'incremental':True}
    if prior_first_grant_sha256 is not None:s['prior_first_grant_sha256']=prior_first_grant_sha256
    return s

def scope_ok(a,s):
    if a not in ASSETS or not isinstance(s,dict):return False
    if s==scope_spec(a):return True
    prior=s.get('prior_first_grant_sha256')
    if prior is not None and (not isinstance(prior,str) or len(prior)!=64 or any(c not in '0123456789abcdef' for c in prior)):return False
    return s==incremental_scope(a,prior)

def incremental_plan(a,p,now,scope,prior_label):
    if not scope_ok(a,scope) or scope.get('incremental') is not True:raise ValueError('CRYPTO_INCREMENTAL_RIGHTS')
    first=plan(a,p,now,scope);fmt='%Y-%m-%d' if p=='D1' else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if p=='D1' else timedelta(hours=4)
    prior=datetime.strptime(prior_label,fmt).replace(tzinfo=UTC)
    if prior.strftime(fmt)!=prior_label or (p=='H4' and (prior.hour%4 or prior.minute or prior.second)):raise ValueError('CRYPTO_PRIOR_LABEL')
    lo=prior+step;hi=min(datetime.strptime(first['params']['end_date'],fmt).replace(tzinfo=UTC),lo+249*step)
    if lo>hi:return None
    first['params'].update(start_date=lo.strftime(fmt),end_date=hi.strftime(fmt));first['prior_label']=prior_label
    return first

def _crypto_history(db,a,p,registered,analysis_at):
    from .hybrid_personal_expansion_rights import utc,HEX
    if registered is None or a not in ASSETS or p not in ('D1','H4'):raise ValueError('CRYPTO_READ_NOT_REGISTERED')
    grant,pin=registered;scope=grant['scopes'].get(a)
    if not scope_ok(a,scope) or not HEX.fullmatch(pin) or not utc(grant['valid_from_utc'])<=analysis_at<utc(grant['valid_until_utc']):raise ValueError('CRYPTO_READ_NOT_REGISTERED')
    item=db.execute('SELECT status,plan_json,raw,rows_json,raw_sha256,grant_sha256,captured_at FROM crypto_first_reads WHERE asset=? AND period=?',(a,p)).fetchone()
    if not item or item[0]!='PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION':raise ValueError('CRYPTO_CAPTURE_MISSING')
    _,plan_json,raw,rows_json,h,stored_pin,cap=item;obj=json.loads(plan_json);captured=utc(cap)
    old=scope.get('prior_first_grant_sha256')
    if (stored_pin!=pin and (scope.get('incremental') is not True or stored_pin!=old)) or obj.get('asset')!=a or obj.get('period')!=p or captured>=utc(grant['valid_until_utc']) or captured>analysis_at or (stored_pin==pin and captured<utc(grant['valid_from_utc'])):raise ValueError('CRYPTO_CAPTURE_BINDING')
    rows,rawsha=validate(raw,obj,captured,scope)
    if rawsha!=h or [list(r) for r in rows]!=json.loads(rows_json):raise ValueError('CRYPTO_RAW_NORMALIZED_OR_WARMUP')
    # Never advance across a missing tail from an already attempted first page.
    hashes=[h];blocked=rows[-1][0]!=obj['params']['end_date']
    if db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='crypto_incremental_reads'").fetchone():
        for item in db.execute('SELECT status,plan_json,raw,rows_json,raw_sha256,grant_sha256,captured_at FROM crypto_incremental_reads WHERE asset=? AND period=? ORDER BY lower_label',(a,p)):
            status,plan_json,raw,rows_json,h,stored_pin,cap=item
            if blocked or status!='CAPTURED':blocked=True;break
            if scope.get('incremental') is not True:raise ValueError('CRYPTO_INCREMENTAL_GRANT_BINDING')
            bound=grant
            if stored_pin!=pin:
                prior=grant.get('_verified_retained_crypto_grants',{}).get(stored_pin)
                if prior is None or a not in prior[1]:raise ValueError('CRYPTO_INCREMENTAL_GRANT_BINDING')
                bound=prior[0]
            bound_scope=bound['scopes'][a]
            obj=json.loads(plan_json);newcap=utc(cap)
            if obj.get('asset')!=a or obj.get('period')!=p or obj.get('prior_label')!=rows[-1][0] or not captured<=newcap<=analysis_at or not utc(bound['valid_from_utc'])<=newcap<utc(bound['valid_until_utc']):raise ValueError('CRYPTO_INCREMENTAL_CHAIN')
            more,rawsha=validate(raw,obj,newcap,bound_scope)
            if rawsha!=h or [list(r) for r in more]!=json.loads(rows_json):raise ValueError('CRYPTO_RAW_NORMALIZED_OR_WARMUP')
            rows.extend(more);hashes.append(h);captured=newcap
    return rows,captured,hashes,blocked

def capture_incremental(request,gate,q,db,result,getkey,registered,now,observe_usage):
    from .hybrid_personal_expansion_rights import match_account,utc
    grant,pin=registered;pending=[]
    db.execute("CREATE TABLE IF NOT EXISTS crypto_incremental_reads(asset TEXT,period TEXT,lower_label TEXT,status TEXT,plan_json TEXT,raw BLOB,rows_json TEXT,raw_sha256 TEXT,grant_sha256 TEXT,captured_at TEXT,PRIMARY KEY(asset,period,lower_label))");db.commit()
    for a in ASSETS:
        scope=grant['scopes'].get(a)
        if not scope_ok(a,scope) or scope.get('incremental') is not True:continue
        for tf in ('D1','H4'):
            try:rows,_,_,blocked=_crypto_history(db,a,tf,registered,now())
            except (ValueError,TypeError,KeyError,__import__('sqlite3').Error):continue
            if blocked:continue
            p=incremental_plan(a,tf,now(),scope,rows[-1][0])
            if p is not None:pending.append((a,tf,rows[-1][0]))
    if not pending:result['status']='CRYPTO_NO_PENDING_INCREMENTAL';return result
    key=getkey();match_account(grant,key);raw,t=request('/api_usage',{},key);observe_usage(raw,t)
    for a,tf,prior in pending:
        clock=gate();scope=grant['scopes'][a]
        if not utc(grant['valid_from_utc'])<=clock<utc(grant['valid_until_utc']):raise ValueError('CRYPTO_RIGHTS_EXPIRED')
        p=incremental_plan(a,tf,clock,scope,prior)
        if p is None:continue
        lo=p['params']['start_date'];db.execute('INSERT INTO crypto_incremental_reads(asset,period,lower_label,status,plan_json,grant_sha256) VALUES(?,?,?,?,?,?)',(a,tf,lo,'ATTEMPTED',json.dumps(p),pin));db.commit()
        raw,t=request('/time_series',p['params'],key);rows,h=validate(raw,p,t,scope);db.execute("UPDATE crypto_incremental_reads SET status='CAPTURED',raw=?,rows_json=?,raw_sha256=?,captured_at=? WHERE asset=? AND period=? AND lower_label=?",(raw,json.dumps(rows),h,t.isoformat(),a,tf,lo));db.commit();result['pages'].append({'asset':a,'period':tf,'valid_rows':len(rows),'status':'CRYPTO_INCREMENTAL_CAPTURED'})
    result['expansion_assets']=list(admitted_assets(db,registered,now()))
    result['status']='CRYPTO_INCREMENTAL_CAPTURED';return result
