"""Offline promotion of preserved, licensed raw observations into private history.

Distinct immutable receipt and original debit. A reviewed native grant need not
have existed at acquisition; it MUST have existed at promotion. No V2 attempt
or network receipt is manufactured. A later reader must prove current access,
retain the prior native grant if renewed, and reparse original captured bytes.
"""
import json
from . import hybrid_personal_history_quarantine as rawpilot
from . import hybrid_personal_history_preflight as pre
from . import hybrid_twelve_current as intake
from . import hybrid_personal_history_executor as ex

canonical=rawpilot.canonical

def exists(q,name):
    return bool(q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())

def schema(q):
    q.execute("""CREATE TABLE IF NOT EXISTS history_quarantine_promotions(
      scope_id TEXT PRIMARY KEY REFERENCES history_quarantine_captures(scope_id),
      native_grant_sha256 TEXT NOT NULL, promoted_at_utc TEXT NOT NULL,
      receipt_json TEXT NOT NULL, receipt_sha256 TEXT NOT NULL)""")
    q.commit()

def proof(q,reg,sid,grant_pin,promoted_at,access_at):
    """Return exact rows + missing set + deterministic receipt, no writes."""
    _,current,current_pin,_=reg
    verified,verified_pin=pre.verified_scopes(*reg.evidence,now=access_at)
    if verified!=current or verified_pin!=current_pin:raise ValueError('PROMOTION_CURRENT_GRANT')
    if promoted_at>access_at:raise ValueError('PROMOTION_FUTURE_CLOCK')
    _,native,pin,cals=reg.for_pin(grant_pin)
    if not pre.utc(native['valid_from_utc'])<=promoted_at<pre.utc(native['valid_until_utc']):raise ValueError('PROMOTION_NATIVE_GRANT_CLOCK')
    # Inspect origin and exact current/native/legal permission before BLOB read.
    a=q.execute("SELECT asset,period,lower_label,upper_label,status,registration,grant_sha256,debit_id FROM history_quarantine_attempts WHERE scope_id=?",(sid,)).fetchone()
    if not a:raise ValueError('PROMOTION_ORIGIN_MISSING')
    asset,period,lo,hi,status,pack,old_pin,debit=a
    if status!='QUARANTINED' or period not in pre.PERIODS or (period in intake.MINIMUM and hi>=intake.MINIMUM[period]) or sid!=pre.digest(canonical([asset,period,lo,hi])):raise ValueError('PROMOTION_ORIGIN_SCOPE')
    d=q.execute('SELECT start_utc,kind,outcome FROM debits WHERE id=?',(debit,)).fetchone()
    if not d or d[1:]!=('/time_series','HTTP_200'):raise ValueError('PROMOTION_ORIGIN_DEBIT')
    attempted=pre.utc(d[0])
    old,oldcheck,_=rawpilot.parse_registration(pack,attempted)
    if oldcheck!=old_pin or (old['asset'],old['period'],old['first'],old['last'])!=(asset,period,lo,hi):raise ValueError('PROMOTION_ORIGIN_GRANT')
    if any((g['account_salt'],g['account_binding'])!=(old['account_salt'],old['account_binding']) for g in (native,current)):raise ValueError('PROMOTION_ACCOUNT')
    w=native['scopes'].get(asset,{}).get('periods',{}).get(period)
    cw=current['scopes'].get(asset,{}).get('periods',{}).get(period)
    if not w or not cw or not w['first']<=lo<=hi<=w['last'] or not cw['first']<=lo<=hi<=cw['last'] or w['max_rows_per_request']!=rawpilot.page_limit(old):raise ValueError('PROMOTION_NATIVE_SCOPE_OR_WIRE_LIMIT')
    if any(g['scopes'][asset]['symbol']!=old['symbol'] for g in (native,current)):raise ValueError('PROMOTION_SYMBOL')
    if rawpilot.overlap(q,'history_v2_attempts',old):raise ValueError('PROMOTION_V2_OVERLAP')
    if q.execute("SELECT 1 FROM history_quarantine_attempts WHERE asset=? AND period=? AND lower_label<=? AND upper_label>=? AND scope_id!=? LIMIT 1",(asset,period,hi,lo,sid)).fetchone():raise ValueError('PROMOTION_ORIGIN_OVERLAP')
    reviewed_exchange_zone=rawpilot.verify_metadata(q,old) if period=='H4' else None
    cap=q.execute('SELECT receipt_json,raw FROM history_quarantine_captures WHERE scope_id=?',(sid,)).fetchone()
    if not cap:raise ValueError('PROMOTION_RAW_MISSING')
    receipt=json.loads(cap[0],object_pairs_hook=intake._unique);raw=cap[1];received=pre.utc(receipt['received_at_utc'])
    if not attempted<=received<=promoted_at or received>=pre.utc(old['valid_until_utc']):raise ValueError('PROMOTION_ORIGIN_RECEIPT_CLOCK')
    rows=rawpilot.validate(raw,old,received)
    expected={'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_RECEIPT_V1','provider':pre.PROVIDER,'grant_sha256':old_pin,'request':rawpilot.args(old),'body_sha256':pre.digest(raw),'rows_sha256':pre.digest(canonical(rows)),'observed_labels':[x[0] for x in rows],'received_at_utc':received.isoformat(),'native_calendar':'NOT_VERIFIED','scientific_admission':False,'completeness':'NOT_VERIFIED'}
    if receipt!=expected:raise ValueError('PROMOTION_ORIGIN_RECEIPT')
    page={'asset':asset,'symbol':old['symbol'],'period':period,'lower_label':lo,'upper_label':hi,'reviewed_max_rows_per_request':rawpilot.page_limit(old),'grant_sha256':pin,'native_calendar_sha256':w['native_calendar_sha256']}
    checked,missing=ex._rows(raw,page,cals[asset,period],received,request=receipt['request'],reviewed_h4_exchange_zone=reviewed_exchange_zone)
    if checked!=rows:raise ValueError('PROMOTION_STRICT_ROW_PARITY')
    # Record reviewing grant separately; never backdate it to price acquisition.
    proof_receipt={'schema':'GDT_PRIVATE_HISTORY_QUARANTINE_PROMOTION_V1','provider':pre.PROVIDER,'source_scope_id':sid,'source_registration_sha256':pre.digest(pack),'source_grant_sha256':old_pin,'source_receipt_sha256':pre.digest(cap[0].encode()),'source_body_sha256':pre.digest(raw),'source_debit_id':debit,'source_attempted_at_utc':attempted.isoformat(),'source_received_at_utc':received.isoformat(),'native_review_grant_sha256':pin,'native_calendar_sha256':w['native_calendar_sha256'],'promoted_at_utc':promoted_at.isoformat(),'page':page,'request':receipt['request'],'rows_sha256':pre.digest(canonical(checked)),'missing_labels':missing,'formal_qualification':False,'full_target_market_coverage':'NOT_PROVED','actual_requests':0}
    return checked,missing,proof_receipt

def promote_pending(q,reg,*,now):
    """Ordinary strict after-report writer; no new authorization or calls."""
    if not exists(q,'history_quarantine_attempts'):return 0
    schema(q);n=0
    for sid,asset,period,lo,hi in q.execute("SELECT scope_id,asset,period,lower_label,upper_label FROM history_quarantine_attempts WHERE status='QUARANTINED' ORDER BY scope_id").fetchall():
        if q.execute('SELECT 1 FROM history_quarantine_promotions WHERE scope_id=?',(sid,)).fetchone():continue
        w=reg.grant['scopes'].get(asset,{}).get('periods',{}).get(period)
        if not w or not w['first']<=lo<=hi<=w['last']:continue
        pack,at=q.execute('SELECT a.registration,d.start_utc FROM history_quarantine_attempts a JOIN debits d ON a.debit_id=d.id WHERE a.scope_id=?',(sid,)).fetchone()
        old,_,_=rawpilot.parse_registration(pack,pre.utc(at))
        if w['max_rows_per_request']!=rawpilot.page_limit(old):continue
        t=now()
        rows,missing,receipt=proof(q,reg,sid,reg.pin,t,t)
        payload=canonical(receipt)
        with q:q.execute('INSERT INTO history_quarantine_promotions VALUES(?,?,?,?,?)',(sid,reg.pin,t.isoformat(),payload.decode(),pre.digest(payload)))
        n+=len(rows)
    return n

def read_promoted(q,reg,asset,period,*,analysis_at,clock):
    """Reprove every visible promoted receipt before returning historical rows."""
    if not exists(q,'history_quarantine_promotions'):return {},set(),(),(),()
    if q.execute('SELECT 1 FROM history_quarantine_promotions p LEFT JOIN history_quarantine_attempts a USING(scope_id) WHERE a.scope_id IS NULL LIMIT 1').fetchone():raise ValueError('PROMOTION_ORPHAN')
    rows={};gaps=set();pins=[];captures=[];attempts=[]
    for sid,gpin,promoted,payload,h in q.execute("SELECT p.scope_id,p.native_grant_sha256,p.promoted_at_utc,p.receipt_json,p.receipt_sha256 FROM history_quarantine_promotions p JOIN history_quarantine_attempts a USING(scope_id) WHERE a.asset=? AND a.period=? ORDER BY a.lower_label",(asset,period)).fetchall():
        t=pre.utc(promoted);access=clock()
        if t>access:raise ValueError('PROMOTION_FUTURE_CLOCK')
        if t>analysis_at:continue # do not backdate admission into a historical as-of
        accepted,missing,receipt=proof(q,reg,sid,gpin,t,access)
        if pre.utc(receipt['source_received_at_utc'])>analysis_at:raise ValueError('PROMOTION_ANALYSIS_CLOCK')
        if payload!=canonical(receipt).decode() or h!=pre.digest(payload.encode()):raise ValueError('PROMOTION_RECEIPT_PARITY')
        for label,*ohlc in accepted:
            if label in rows:raise ValueError('PROMOTION_ROW_OVERLAP')
            rows[label]=tuple(ohlc)
        gaps.update(missing);pins.append(h);captures.append(pre.utc(receipt['source_received_at_utc']))
        p=receipt['page'];attempts.append((p['lower_label'],p['upper_label'],'CAPTURED_PARTIAL' if missing else 'CAPTURED'))
    return rows,gaps,tuple(pins),tuple(captures),tuple(attempts)

def verify_archive(q,reg,*,access_at):
    if not exists(q,'history_quarantine_promotions'):return 0
    if access_at is None or access_at.tzinfo is None:raise ValueError('PROMOTION_ARCHIVE_ACCESS_CLOCK_REQUIRED')
    if q.execute('SELECT 1 FROM history_quarantine_promotions p LEFT JOIN history_quarantine_attempts a USING(scope_id) WHERE a.scope_id IS NULL LIMIT 1').fetchone():raise ValueError('PROMOTION_ORPHAN')
    count=0
    for asset,period in q.execute('SELECT DISTINCT a.asset,a.period FROM history_quarantine_promotions p JOIN history_quarantine_attempts a USING(scope_id)').fetchall():
        n=q.execute('SELECT COUNT(*) FROM history_quarantine_promotions p JOIN history_quarantine_attempts a USING(scope_id) WHERE a.asset=? AND a.period=?',(asset,period)).fetchone()[0]
        rows,gaps,pins,captures,attempts=read_promoted(q,reg,asset,period,analysis_at=access_at,clock=lambda:access_at)
        if len(pins)!=n:raise ValueError('PROMOTION_ARCHIVE_FUTURE_RECEIPT')
        count+=len(rows)
    return count
