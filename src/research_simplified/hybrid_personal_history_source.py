"""Read-only private V2 historical inventory and disjoint prefix preparation.

The current V1 strategy path is unchanged. The optional core inventory seam
verifies old history separately; no historical publication, score or A-board
entitlement follows from a successful history read. Native W1/MN deliberately
remain distinct from D1-derived formal context.
"""
from datetime import datetime,timezone
import json, sqlite3, math
import pandas as pd
from src.collectors import hybrid_personal_history_executor as ex
from src.collectors import hybrid_personal_history_preflight as pre
from src.collectors import hybrid_twelve_current as intake
from .hybrid_current_kernel import _frame_digest

UTC=timezone.utc

def _years_before(t,n):
    try:return t.replace(year=t.year-n)
    except ValueError:return t.replace(year=t.year-n,day=28)

def _query(page):
    args={'symbol':page['symbol'],'interval':ex.INTERVAL[page['period']],'start_date':page['lower_label'],'end_date':page['upper_label'],'outputsize':str(page['reviewed_max_rows_per_request']),'order':'ASC'}
    if page['period']=='H4':args['timezone']='UTC'
    return args

def _target_coverage(period,expected,observed,analysis_at,scope_first=None,terminal=()):
    out={}
    for years in (7,10):
        begin=_years_before(analysis_at.astimezone(UTC),years).replace(hour=0,minute=0,second=0,microsecond=0)
        start=pre.format_label(period,begin);needed={x for x in expected if x>=start};available=needed&observed
        terminal_missing=(needed-available)&set(terminal);unresolved=needed-available-terminal_missing
        out[str(years)]={'target_start':start,'reviewed_expected':len(needed),'reviewed_present':len(available),'reviewed_missing':len(needed-available),'reviewed_terminal_unavailable':len(terminal_missing),'unresolved_missing':len(unresolved),'scope_reaches_target_start':scope_first is not None and scope_first<=start,'status':'REVIEWED_LABELS_COMPLETE_ONLY' if needed and needed==available else ('REVIEWED_SCOPE_RESOLVED_WITH_UNAVAILABLE' if needed and not unresolved else 'REVIEWED_LABELS_INCOMPLETE'),'full_target_market_coverage':'NOT_PROVED'}
    return out

class HistorySource:
    """Open exact independently reviewed grant/calendars at real access clock."""
    def __init__(self,store,*,access_at,clock=lambda:datetime.now(UTC)):
        if access_at.tzinfo is None:raise ValueError('HISTORY_ACCESS_CLOCK')
        self.access_at=access_at;self.clock=clock
        self.registration=ex._registered(store,access_at)

    def load(self,q,asset,period,*,analysis_at):
        access_at=self.clock()
        if access_at.tzinfo is None or access_at<self.access_at or analysis_at.tzinfo is None or analysis_at>access_at:raise ValueError('HISTORY_ANALYSIS_CLOCK')
        if self.registration is None:return {'status':'HISTORY_READ_NOT_REGISTERED','asset':asset,'period':period}
        evidence,grant,pin,calendars=self.registration
        # Independently bind original grant and current access, not a supplied
        # historical analysis clock that would permit reading expired rights.
        checked,fp=pre.verified_scopes(*evidence,now=access_at)
        if checked!=grant or fp!=pin:raise ValueError('HISTORY_READ_GRANT_BINDING')
        if (asset,period) not in calendars:return {'status':'HISTORY_READ_OUTSIDE_REVIEWED_SCOPE','asset':asset,'period':period}
        zone,expected=calendars[asset,period];w=grant['scopes'][asset]['periods'][period]
        if not q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='history_v2_attempts'").fetchone():return {'status':'HISTORY_READ_NO_CAPTURE','asset':asset,'period':period}
        accepted={};receipts=[];captures=[];missing=set();observed_attempts=[]
        attempts=q.execute('SELECT scope_id,lower_label,upper_label,status,plan_json,attempted_at_utc,debit_id FROM history_v2_attempts WHERE asset=? AND period=? ORDER BY lower_label',(asset,period)).fetchall()
        last=None
        for sid,lo,hi,status,planjson,attempted,debit in attempts:
            # Inspect non-price metadata first; on wrong/expired prior grants
            # do not retrieve their response BLOB or normalized prices.
            page=json.loads(planjson,object_pairs_hook=intake._unique)
            _,original,original_pin,original_cals=self.registration.for_pin(page.get('grant_sha256'))
            ow=original['scopes'][asset]['periods'][period]
            original_calendar=original_cals[asset,period]
            a,b=pre.label(period,lo),pre.label(period,hi)
            if a>b or (last is not None and a<=last):raise ValueError('HISTORY_READ_ATTEMPT_OVERLAP')
            last=b;observed_attempts.append((lo,hi,status))
            wanted={'asset':asset,'symbol':grant['scopes'][asset]['symbol'],'period':period,'lower_label':lo,'upper_label':hi,'reviewed_max_rows_per_request':ow['max_rows_per_request'],'grant_sha256':original_pin,'native_calendar_sha256':ow['native_calendar_sha256'],'executable':False}
            if page!=wanted or not ow['first']<=lo<=hi<=ow['last'] or not w['first']<=lo<=hi<=w['last'] or (period in intake.MINIMUM and hi>=intake.MINIMUM[period]):raise ValueError('HISTORY_READ_SCOPE')
            if sid!=pre.digest(ex.canonical({k:v for k,v in page.items() if k not in ('grant_sha256','executable')})):raise ValueError('HISTORY_READ_PLAN_PIN')
            t=pre.utc(attempted)
            if not pre.utc(original['valid_from_utc'])<=t<pre.utc(original['valid_until_utc']) or t>analysis_at:raise ValueError('HISTORY_READ_ATTEMPT_CLOCK')
            if status not in ('CAPTURED','CAPTURED_PARTIAL'):
                # Unknown or rejected attempts remain visible and cannot be
                # silently turned into accepted observations.
                continue
            entry=q.execute('SELECT start_utc,kind,outcome FROM debits WHERE id=?',(debit,)).fetchone()
            if entry!=(attempted,'/time_series','HTTP_200'):raise ValueError('HISTORY_READ_DEBIT')
            if not pre.utc(grant['valid_from_utc'])<=self.clock()<pre.utc(grant['valid_until_utc']):raise ValueError('HISTORY_GRANT_EXPIRED')
            cap=q.execute('SELECT receipt_json,raw FROM history_v2_captures WHERE scope_id=?',(sid,)).fetchone()
            if cap is None:raise ValueError('HISTORY_READ_CAPTURE_MISSING')
            r=json.loads(cap[0],object_pairs_hook=intake._unique);raw=cap[1];received=pre.utc(r['received_at_utc'])
            if not t<=received<=analysis_at or received>=pre.utc(original['valid_until_utc']):raise ValueError('HISTORY_READ_CAPTURE_CLOCK')
            if (r.get('schema'),r.get('provider'),r.get('page'),r.get('request'),r.get('body_sha256'),r.get('actual_current_market_qualification'),r.get('adapter_status'))!=('GDT_PRIVATE_NATIVE_HISTORY_RECEIPT_V1',pre.PROVIDER,page,_query(page),pre.digest(raw),False,'REGISTERED_PRIVATE_NATIVE_HISTORY_CAPTURE'):
                raise ValueError('HISTORY_READ_RECEIPT_BINDING')
            rows,gaps=ex._rows(raw,page,original_calendar,received,request=r['request'],allow_empty=True)
            if r.get('rows_sha256')!=pre.digest(ex.canonical(rows)) or r.get('missing_labels')!=gaps or status!=('CAPTURED_PARTIAL' if gaps else 'CAPTURED') or rows!=q.execute('SELECT source_label,o,h,l,c FROM history_v2_rows WHERE scope_id=? ORDER BY source_label',(sid,)).fetchall():raise ValueError('HISTORY_READ_ROW_PARITY')
            for row in rows:
                if row[0] in accepted:raise ValueError('HISTORY_READ_ROW_OVERLAP')
                accepted[row[0]]=row[1:]
            missing.update(gaps);captures.append(received);receipts.append(pre.digest(cap[0].encode()))
        from src.collectors import hybrid_personal_history_quarantine_promotion as promotion
        pr,pg,pp,pc,pa=promotion.read_promoted(q,self.registration,asset,period,analysis_at=analysis_at,clock=self.clock)
        if set(accepted)&set(pr):raise ValueError('HISTORY_PROMOTED_ROW_OVERLAP')
        accepted.update(pr);missing.update(pg);receipts.extend(pp);captures.extend(pc);observed_attempts.extend(pa)
        from src.collectors import hybrid_personal_history_lifecycle as life
        retry_rows,retry_status,retry_pins,retry_captures=life.read_retry_rows(q,self.registration,asset,period,as_of=analysis_at,clock=self.clock)
        if set(accepted)&set(retry_rows):raise ValueError('HISTORY_READ_RETRY_DUPLICATE_ROW')
        accepted.update(retry_rows);receipts.extend(retry_pins);captures.extend(retry_captures);missing.difference_update(retry_rows)
        earliest=self.registration.availability.get((asset,period),{}).get('earliest_label')
        labels=sorted(accepted);expected_closed={l for l,v in expected.items() if v<=analysis_at}
        terminal={l for l in expected_closed if earliest and l<earliest}|{l for l,s in retry_status.items() if s=='UNAVAILABLE_CONFIRMED_EMPTY_AFTER_RETRY'}
        numeric=[tuple(map(float,accepted[l]))+(True,) for l in labels]
        if any(not all(math.isfinite(x) for x in row[:4]) for row in numeric):raise ValueError('HISTORY_READ_NONFINITE_FLOAT')
        frame=pd.DataFrame(numeric,index=pd.DatetimeIndex([pre.label(period,l) for l in labels],tz=UTC),columns=['open','high','low','close','is_closed'])
        # Exact price text digest supports >10000 historical observations
        # without weakening frozen current-frame admission caps.
        pin_rows=pre.digest(ex.canonical([[l,*accepted[l]] for l in labels]))
        return {'status':'HISTORY_READ_VERIFIED_PARTIAL' if labels else 'HISTORY_READ_NO_CAPTURE','asset':asset,'period':period,'frame':frame,'price_texts':accepted,'row_sha256':pin_rows,'receipt_sha256s':tuple(receipts),'capture_at':max(captures).isoformat() if captures else None,'available_rows':len(labels),'promoted_quarantine_rows':len(pr),'first_label':labels[0] if labels else None,'last_label':labels[-1] if labels else None,'reviewed_closed_labels':expected_closed,'reviewed_terminal_labels':terminal,'analysis_at':analysis_at.isoformat(),'reviewed_scope_first':w['first'],'target_reviewed_coverage':_target_coverage(period,expected_closed,set(labels),analysis_at,w['first'],terminal),'reviewed_expected_closed_labels':len(expected_closed),'reviewed_missing_labels':len(expected_closed-set(labels)),'recorded_page_missing_labels':len(missing),'retry_status_counts':{s:list(retry_status.values()).count(s) for s in set(retry_status.values())},'source_unavailable_reviewed_labels':sum(l<earliest for l in expected_closed) if earliest else 0,'source_earliest_reviewed_label':earliest,'attempted_ranges':len(observed_attempts),'unknown_or_rejected_ranges':sum(s not in ('CAPTURED','CAPTURED_PARTIAL') for _,_,s in observed_attempts),'grant_sha256':pin,'native_calendar_sha256':w['native_calendar_sha256'],'source_timezone':zone,'label_semantics':'UTC_START' if period=='H4' else 'SOURCE_NOMINAL_DATE_NOT_ACTUAL_PUBLICATION','formal_qualification':False,'current_history_target_years':7,'long_term_history_target_years':10,'reviewed_range_is_not_full_market_history':True}

def prepare_older_prefix(v1,history):
    """Construct a separate merged private frame, never a fake V1 proof.

    No overlap accepted, not even equal values: native history and current
    source retain disjoint immutable receipt identity. The frozen current
    trailing-250 window remains exactly unchanged. This frame is not supplied
    to V1 higher-period or formal evidence paths.
    """
    f=v1['frame'];period=v1['period'];h=_frame_digest(f)[1]
    if period not in ('D1','H4') or v1['frame_sha256']!=h or len(f)<250:raise ValueError('HISTORY_PREFIX_V1_BINDING')
    if history.get('asset')!=v1['asset'] or history.get('period')!=period:raise ValueError('HISTORY_PREFIX_SCOPE')
    tail=_frame_digest(f.iloc[-250:])[1]
    hf=history.get('frame')
    if hf is None or hf.empty:return {'status':'HISTORY_PREFIX_EMPTY','merged_frame':f.copy(deep=True),'unchanged_trailing250_sha256':tail,'history_rows':0,'merged_rows':len(f),'formal_qualification':False}
    if history.get('status')!='HISTORY_READ_VERIFIED_PARTIAL' or history.get('formal_qualification') is not False or not hf.index.is_monotonic_increasing or not hf.index.is_unique or hf.index[-1]>=f.index[0] or hf.index.isin(f.index).any():raise ValueError('HISTORY_PREFIX_NOT_DISJOINT')
    merged=pd.concat([hf,f],axis=0)
    if not merged.index.is_monotonic_increasing or not merged.index.is_unique or _frame_digest(merged.iloc[-250:])[1]!=tail:raise ValueError('HISTORY_PREFIX_TAIL_CHANGED')
    reviewed=history.get('reviewed_closed_labels',set())
    observed={pre.format_label(period,t.to_pydatetime()) for t in merged.index}
    return {'status':'HISTORY_OLDER_PREFIX_PREPARED_SEPARATELY','merged_frame':merged,'unchanged_trailing250_sha256':tail,'history_rows':len(hf),'merged_rows':len(merged),'combined_reviewed_expected_labels':len(reviewed),'combined_reviewed_missing_labels':len(reviewed-observed),'combined_target_reviewed_coverage':_target_coverage(period,reviewed,observed,pre.utc(history['analysis_at']),history.get('reviewed_scope_first'),history.get('reviewed_terminal_labels',())),'first_label':merged.index[0].isoformat(),'last_label':merged.index[-1].isoformat(),'native_receipts':history['receipt_sha256s'],'v1_receipts':tuple(v1['receipt_sha256s']),'formal_qualification':False,'v1_higher_proof_replaced':False,'historical_science_admission':'NOT_RUN'}

def inventory(q,source,asset,v1_scopes,*,analysis_at):
    """Price-free private diagnostic only; optional core seam does not affect ranks."""
    out={}
    for period in pre.PERIODS:
        try:
            h=source.load(q,asset,period,analysis_at=analysis_at)
            item={k:v for k,v in h.items() if k not in ('frame','price_texts','receipt_sha256s','reviewed_closed_labels','reviewed_terminal_labels')}
            if period in ('D1','H4') and period in v1_scopes:
                merged=prepare_older_prefix(v1_scopes[period],h)
                item['prefix']={k:v for k,v in merged.items() if k not in ('merged_frame','native_receipts','v1_receipts')}
            if period in ('MN','W1'):item['derived_formal_evidence_replaced']=False
            out[period]=item
        except (ValueError,KeyError,TypeError,sqlite3.Error,ArithmeticError):out[period]={'status':'HISTORY_READ_OR_MERGE_BLOCKED','formal_qualification':False}
    return out

def inventory_from_path(path,source,asset,v1_scopes,*,analysis_at):
    from contextlib import closing
    from pathlib import Path
    from src.collectors import hybrid_twelve_owner as owner
    path=Path(path);owner._private_file(path)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as q:
        q.execute('PRAGMA trusted_schema=OFF');q.execute('PRAGMA query_only=ON');q.execute('BEGIN')
        if q.execute('PRAGMA quick_check').fetchone()!=('ok',):raise ValueError('HISTORY_READ_DB_INTEGRITY')
        return inventory(q,source,asset,v1_scopes,analysis_at=analysis_at)
