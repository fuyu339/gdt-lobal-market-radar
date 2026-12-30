"""Existing approved attributed Treasury reference lane, opt-in only.
G02/G03 are single official par yields, never fabricated OHLC or rankings.
"""
import json,math,sqlite3
from datetime import datetime,timedelta,timezone
from pathlib import Path
from contextlib import closing
from zoneinfo import ZoneInfo
from . import hybrid_twelve_owner as owner,hybrid_personal_collector as collector
from src.production.data.entitlements import evaluate,load_matrix
from src.production.data.sources import treasury_probe,fetch
UTC=timezone.utc
ASSETS=('G02','G03');SOURCE='treasury_daily_reference'
ATTRIBUTION='U.S. Department of the Treasury — Daily Treasury Par Yield Curve Rates'

def _safe_fetch(url,iid,source):
    return fetch(url,iid,source,timeout=5,retries=0)

def _target(now):
    local=now.astimezone(ZoneInfo('America/New_York')).date()
    day=local-timedelta(days=1)
    while day.weekday()>=5:day-=timedelta(days=1)
    return local,day.strftime('%Y%m')

def _summary(db,status,cutoff):
    rows=[]
    for a in ASSETS:
        count=db.execute('SELECT count(*) FROM personal_treasury_reference WHERE asset=?',(a,)).fetchone()[0]
        latest=db.execute('SELECT day,value FROM personal_treasury_reference WHERE asset=? ORDER BY day DESC LIMIT 1',(a,)).fetchone()
        rows.append({'asset':a,'observations':count,'latest':{'date':latest[0],'value_percent':latest[1]} if latest else None,'ohlc':'NOT_RUN','strategy':'NOT_RUN_REFERENCE_ONLY','formal_trade_eligible':None})
    return {'status':status,'source':SOURCE,'attribution':ATTRIBUTION,'kind':'REFERENCE_ONLY','as_of_new_york_exclusive_date':cutoff.isoformat(),'assets':rows,'actual_market_ohlc':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}

def run(root,now=None,*,lock_path,fetcher=_safe_fetch):
    now=now or datetime.now(UTC)
    if now.tzinfo is None:raise ValueError('TREASURY_REFERENCE_CLOCK')
    root=owner._private_dir(Path(root));lock_path=Path(lock_path)
    if lock_path not in (root/'production.lock',root.parent/'production.lock'):raise ValueError('PERSONAL_LOCK_SCOPE')
    cutoff,month=_target(now)
    matrix=load_matrix()
    if not all(evaluate(matrix,a,SOURCE,'PRIVATE_DAILY_RADAR',data_kind='REFERENCE_ONLY',attribution=True,automatic_acquisition=True)['allowed'] for a in ASSETS):return {'status':'TREASURY_REFERENCE_RIGHTS_BLOCKED','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','actual_market_ohlc':False}
    with collector.locked(lock_path),closing(owner._open_database(root,False)) as db:
        db.executescript("""CREATE TABLE IF NOT EXISTS personal_treasury_reference_attempts(cutoff TEXT PRIMARY KEY,month TEXT,status TEXT,receipt_sha256 TEXT,captured_utc TEXT);
        CREATE TABLE IF NOT EXISTS personal_treasury_reference(asset TEXT,day TEXT,value REAL,source TEXT,receipt_sha256 TEXT,PRIMARY KEY(asset,day));""")
        if db.execute('SELECT 1 FROM personal_treasury_reference_attempts WHERE cutoff=?',(cutoff.isoformat(),)).fetchone():return _summary(db,'REFERENCE_ALREADY_ATTEMPTED_NO_REPLAY',cutoff)
        db.execute('INSERT INTO personal_treasury_reference_attempts VALUES(?,?,?,NULL,NULL)',(cutoff.isoformat(),month,'ATTEMPTED'));db.commit()
        try:
            result,refs=treasury_probe([{'instrument_id':a} for a in ASSETS],now,month=month,fetcher=fetcher)
            logs=[result[a]['source_log'][0] for a in ASSETS]
            if any(log['status']!='REFERENCE_ONLY' for log in logs):raise ValueError('TREASURY_REFERENCE_RESPONSE')
            hashes={log.get('sha256') for log in logs}
            if len(hashes)!=1:raise ValueError('TREASURY_REFERENCE_RECEIPT')
            receipt=next(iter(hashes))
            if not isinstance(receipt,str) or len(receipt)!=64 or any(c not in '0123456789abcdef' for c in receipt):raise ValueError('TREASURY_REFERENCE_RECEIPT')
            seen=set();new=0
            with db:
                for r in refs:
                    a,day,v=r['instrument_id'],r['trade_date'],r['value']
                    if a not in ASSETS or r['source_id']!=SOURCE or not day.startswith(month[:4]+'-'+month[4:]) or day>=cutoff.isoformat() or not math.isfinite(v) or (a,day) in seen:raise ValueError('TREASURY_REFERENCE_ROW')
                    seen.add((a,day))
                    existing=db.execute('SELECT value FROM personal_treasury_reference WHERE asset=? AND day=?',(a,day)).fetchone()
                    if existing and existing[0]!=v:raise ValueError('TREASURY_REFERENCE_REVISION_REVIEW')
                    if not existing:
                        db.execute('INSERT INTO personal_treasury_reference VALUES(?,?,?,?,?)',(a,day,v,SOURCE,receipt));new+=1
                db.execute("UPDATE personal_treasury_reference_attempts SET status='CAPTURED_REFERENCE_ONLY',receipt_sha256=?,captured_utc=? WHERE cutoff=?",(receipt,datetime.now(UTC).isoformat(),cutoff.isoformat()))
            return {**_summary(db,'REFERENCE_CAPTURED_ONLY',cutoff),'new_reference_rows':new}
        except (ValueError,TypeError,KeyError,OSError,sqlite3.Error):
            return _summary(db,'REFERENCE_ATTEMPT_UNKNOWN_NO_REPLAY',cutoff)
