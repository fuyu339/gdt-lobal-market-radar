"""Bounded optional expansion only after the ordinary report is committed.

Uses the same local writer, daily lock and quota ledger; all manifests retain
the report just committed. No separate workflow, account, or public output.
"""
from contextlib import closing
import sqlite3,os
from src.collectors import hybrid_personal_collector as collector,hybrid_personal_expansion_rights as rights
from . import hybrid_simple_backup as backup,hybrid_personal_expansion_observations as observations

def _persist(state,store,data,database,report_files,extra_databases,stage,outcome):
    with backup.locked(state):
        observations.record(data,stage,outcome)
        backup.publish_locked(state,store,database,report_files,extra_databases=extra_databases)


def _history_after_report(state,store,data,report_files,credential_getter,registered,capture,stages,*,database,extra_databases):
    # Only an actually unattempted, closed, already-authorized history gap
    # qualifies. No usage probe when there is no work.
    from src.collectors.hybrid_personal_history_gap import gap_plans
    with closing(sqlite3.connect((data/database).as_uri()+'?mode=ro',uri=True)) as db,closing(sqlite3.connect((data/'personal-quota.sqlite').as_uri()+'?mode=ro',uri=True)) as q:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempts'").fetchone():return
        latest={(a,p):v for a,p,v in db.execute("SELECT a.asset,a.period,max(r.source_label) FROM attempts a JOIN rows r USING(scope_id) WHERE a.status='CAPTURED' GROUP BY a.asset,a.period")}
        stamp=collector.now()
        pending=next(gap_plans(db,collector.ALLOWED,latest,stamp),None)
        if pending is None and registered:
            admitted=rights.admitted_assets(db,q,registered)
            windows={a:rights.metadata_window(q,a,batch) for batch,items in collector.EXPANSION_BATCHES.items() for a,_ in items if a in admitted}
            pending=next(gap_plans(db,admitted,latest,stamp,personal_expansion=True,windows=windows),None)
        if pending is None:return
    # Several bounded batches may use real remaining capacity. Every
    # accepted/attempted batch is persisted; stop on no work, quota/error or
    # the existing finite per-job bound. No unbounded retries.
    for _ in range(10):
        outcome=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,lock_path=state/'production.lock',history_backfill=True,**({'registered_expansion':registered} if registered else {}))
        if outcome['status']=='HISTORY_NO_UNATTEMPTED_GAP':break
        stages.append({'batch':'history','stage':'unattempted_history_gap','status':outcome['status'],'requests':outcome['actual_requests']})
        if outcome.get('deferred_pages'):stages[-1]['deferred_pages']=outcome['deferred_pages']
        _persist(state,store,data,database,report_files,extra_databases,stages[-1],outcome)
        if (outcome['status'] not in ('PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL') or not outcome['actual_requests'] or not outcome.get('deferred_pages')):break


def _etf_after_report(state,store,data,report_files,credential_getter,capture,stages,*,database,extra_databases):
    # Identity-only, never price admission. No credit use by default.
    if os.getenv('GDT_ENABLE_ETF_DIRECTORY')!='true':return
    if stages and (stages[-1]['status'] not in ('METADATA_PASS_RECORDED','METADATA_NO_REPLAY','PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE','PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION') or any(x.get('deferred_pages') for x in stages)):return
    for batch,items in collector.ETF_METADATA_BATCHES.items():
        with closing(sqlite3.connect((data/'personal-quota.sqlite').as_uri()+'?mode=ro',uri=True)) as q:
            table=q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='expansion_metadata'").fetchone()
            pending=tuple(a for a,_ in items if not table or not q.execute('SELECT 1 FROM expansion_metadata WHERE asset=?',(a,)).fetchone())
        if not pending:continue
        out=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,lock_path=state/'production.lock',metadata_batch=batch,metadata_assets=pending)
        stages.append({'batch':batch,'stage':'etf_identity_only','status':out['status'],'requests':out['actual_requests'],'etf_price':'BLOCKED_BASIC_PRO_PLUS'})
        if out['actual_requests'] or out['status']!='METADATA_NO_REPLAY':
            _persist(state,store,data,database,report_files,extra_databases,stages[-1],out)
        break


def advance(state,store,data,report_files,credential_getter,registered,capture,*,database,extra_databases):
    """Bounded catalog/FX directory and registered FX first-read batches, each backed up.

    Called only with the existing daily lock held and healthy report already
    independently uploaded/read back. Actual provider quota is checked per
    batch. Optional failures do not invalidate that published private report.
    """
    stages=[]
    quarantine_completed_or_bounded=False
    # Default-disabled; no existing workflow variable or grant is synthesized.
    # Only the existing healthy-after-report/daily-lock path may invoke V2.
    if os.getenv('GDT_ENABLE_HISTORY_V2')=='true':
        from src.collectors import hybrid_personal_history_executor as history
        from datetime import datetime,timezone
        try:
            end=datetime.fromisoformat(os.environ['GDT_HISTORY_V2_DEADLINE_UTC'])
            now=collector.now()
            if end.tzinfo is None:raise ValueError('HISTORY_DEADLINE')
            seconds=min(5400,int((end-now).total_seconds())-120)
            if seconds<60:return {'status':'HISTORY_V2_TIME_DEFER_REPORT_PRESERVED','stages':stages}
            def persist():
                # Executor holds this very production.lock; no nested lock.
                # Existing writer's content-addressed uploads/readbacks protect
                # raw intent before external requests and unchanged report.
                out=backup.publish_locked(state,store,database,report_files,extra_databases=extra_databases)
                found=backup.latest(store,database)
                if not found or found[0]!=out['manifest']:raise ValueError('HISTORY_MANIFEST_READBACK')
                return out
            outcome=history.execute_after_report(data,store,credential_getter,lock_path=state/'production.lock',publish_intent=persist,enabled=True,max_seconds=seconds)
            stages.append({'batch':'history_v2','stage':'native_history','status':outcome['status'],'requests':outcome['actual_requests'],'new_rows':outcome['new_rows'],'promoted_quarantine_rows':outcome.get('promoted_quarantine_rows',0)})
            if outcome['status'] not in ('HISTORY_V2_NO_REVIEWED_REGISTRATION','HISTORY_V2_NO_PENDING_OR_BUDGET'):
                return {'status':'HISTORY_V2_BATCH_REPORT_PRESERVED','stages':stages}
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):
            return {'status':'HISTORY_V2_BLOCKED_REPORT_PRESERVED','stages':stages}
    # Raw acquisition remains isolated from strict history admission. A pilot
    # never bypasses provider/account/retention review or fabricates a calendar.
    if os.getenv('GDT_ENABLE_HISTORY_QUARANTINE')=='true':
        from src.collectors import hybrid_personal_history_quarantine as quarantine
        from datetime import datetime,timezone
        try:
            raw_epoch=collector.now().astimezone(timezone.utc).date()
            end=datetime.fromisoformat(os.environ['GDT_HISTORY_V2_DEADLINE_UTC'])
            if end.tzinfo is None:raise ValueError('QUARANTINE_DEADLINE')
            seconds=min(5400,int((end-collector.now()).total_seconds())-120)
            if seconds<120:return {'status':'QUARANTINE_TIME_DEFER_REPORT_PRESERVED','stages':stages}
            def persist_quarantine():
                out=backup.publish_locked(state,store,database,report_files,extra_databases=extra_databases)
                found=backup.latest(store,database)
                if not found or found[0]!=out['manifest']:raise ValueError('QUARANTINE_MANIFEST_READBACK')
                return out
            out=quarantine.execute_after_report(data,store,credential_getter,lock_path=state/'production.lock',publish_intent=persist_quarantine,enabled=True,max_seconds=seconds)
            stages.append({'batch':'history_quarantine','stage':'raw_observation_only','status':out['status'],'requests':out['actual_requests'],'price_requests':out['price_requests'],'quarantined_rows':out['quarantined_rows'],'new_rows':0,'scientific_admission':False,**({'rejection_diagnostic':out['rejection_diagnostic']} if 'rejection_diagnostic' in out else {}),**({'pages':out['pages'],'preflight_pages_checked':out['preflight_pages_checked'],'deferred_pages':out['deferred_pages'],'expired_or_not_yet_valid_pages':out['expired_or_not_yet_valid_pages']} if 'pages' in out else {})})
            if out['status'] not in ('QUARANTINE_NO_REVIEWED_REGISTRATION','QUARANTINE_OVERLAP_NO_REPLAY','QUARANTINE_BATCH_NO_ELIGIBLE_PAGES'):
                # Only a bounded normal batch exit can proceed to independent
                # metadata; unknown, permission, quota and transport failures
                # still terminate the job. Preserve raw priority and UTC epoch.
                quarantine_completed_or_bounded=(out['status'] in ('QUARANTINE_BATCH_COMPLETE','QUARANTINE_BATCH_DEFERRED')
                    and os.getenv('GDT_ENABLE_HISTORY_METADATA')=='true'
                    and collector.now().astimezone(timezone.utc).date()==raw_epoch)
                if not quarantine_completed_or_bounded:return {'status':'QUARANTINE_BATCH_REPORT_PRESERVED','stages':stages}
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):return {'status':'QUARANTINE_BLOCKED_REPORT_PRESERVED','stages':stages}
    # Independent metadata-only opt-in. Never implies any price/retention
    # grant; if history remains pending it has priority above this stage.
    if os.getenv('GDT_ENABLE_HISTORY_METADATA')=='true':
        from src.collectors import hybrid_personal_history_metadata as metadata
        from datetime import datetime
        try:
            end=datetime.fromisoformat(os.environ['GDT_HISTORY_V2_DEADLINE_UTC'])
            if end.tzinfo is None:raise ValueError('HISTORY_METADATA_DEADLINE')
            seconds=min(5400,int((end-collector.now()).total_seconds())-120)
            if seconds<60:return {'status':'HISTORY_METADATA_TIME_DEFER_REPORT_PRESERVED','stages':stages}
            def persist_metadata():
                out=backup.publish_locked(state,store,database,report_files,extra_databases=extra_databases)
                found=backup.latest(store,database)
                if not found or found[0]!=out['manifest']:raise ValueError('HISTORY_METADATA_MANIFEST_READBACK')
                return out
            outcome=metadata.execute_after_report(data,credential_getter,lock_path=state/'production.lock',publish_intent=persist_metadata,enabled=True,max_seconds=seconds)
            stages.append({'batch':'history_metadata','stage':'review_only_metadata','status':outcome['status'],'requests':outcome['actual_requests'],'new_metadata':outcome['new_metadata'],'price_requests':0,'price_rights':'NOT_VERIFIED'})
            if outcome['status']!='HISTORY_METADATA_NO_PENDING':return {'status':'HISTORY_METADATA_BATCH_REPORT_PRESERVED','stages':stages}
        except (ValueError,OSError,sqlite3.Error,KeyError,TypeError):return {'status':'HISTORY_METADATA_BLOCKED_REPORT_PRESERVED','stages':stages}
    if quarantine_completed_or_bounded:return {'status':'QUARANTINE_BATCH_REPORT_PRESERVED','stages':stages}
    # Original three FX batches retain directory/earliest tests. The additional
    # fixed catalog batch permits only exact directory lookups, not prices.
    # Complete pending metadata even when no lawful price registration exists.
    for batch,items in collector.METADATA_BATCHES.items():
        if batch in collector.ETF_METADATA_BATCHES:continue
        group=tuple(a for a,_ in items)
        with closing(sqlite3.connect((data/'personal-quota.sqlite').as_uri()+'?mode=ro',uri=True)) as q:
            table=q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='expansion_metadata'").fetchone()
            pending=tuple(a for a in group if not table or not q.execute("SELECT 1 FROM expansion_metadata WHERE asset=?",(a,)).fetchone())
        if pending:
            outcome=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,lock_path=state/'production.lock',
                            metadata_batch=batch,metadata_assets=pending)
            stages.append({'batch':batch,'stage':'metadata','status':outcome['status'],'requests':outcome['actual_requests']})
            if outcome['actual_requests'] or outcome['status']!='METADATA_NO_REPLAY':
                _persist(state,store,data,database,report_files,extra_databases,stages[-1],outcome)
            if outcome['status'] not in ('METADATA_PASS_RECORDED','METADATA_NO_REPLAY') or any(x['status'] in ('DEFERRED_NO_REQUEST','ATTEMPTED_UNKNOWN_NO_REPLAY') for x in outcome.get('expansion_metadata',{}).get('status_by_asset',())):
                return {'status':'OPTIONAL_EXPANSION_DEFERRED_REPORT_PRESERVED','stages':stages,'price_rights':'NOT_RUN'}
    if registered is None:
        _history_after_report(state,store,data,report_files,credential_getter,registered,capture,stages,database=database,extra_databases=extra_databases)
        _etf_after_report(state,store,data,report_files,credential_getter,capture,stages,database=database,extra_databases=extra_databases)
        return {'status':'METADATA_RECORDED_PRICE_NOT_RUN' if stages else 'NO_PENDING_METADATA_PRICE_NOT_RUN','stages':stages,'price_rights':'UNREGISTERED'}
    grant,pin=registered;allowed=set(grant['scopes'])
    # Price phase exclusively requires current explicit independent registration
    # and same account, even if all directory/earliest metadata passed.
    for batch,items in collector.EXPANSION_BATCHES.items():
        if not rights.utc(grant['valid_from_utc'])<=collector.now()<rights.utc(grant['valid_until_utc']):break
        group=tuple(a for a,_ in items if a in allowed)
        if not group:continue
        # First read is a single page per period, for actual independently
        # registered scopes only. Already-attempted pages are not repeated.
        with closing(sqlite3.connect((data/'personal-quota.sqlite').as_uri()+'?mode=ro',uri=True)) as q,closing(sqlite3.connect((data/database).as_uri()+'?mode=ro',uri=True)) as db:
            pending=tuple(a for a in group if rights.metadata_window(q,a,batch) is not None and any(not db.execute("SELECT 1 FROM attempts WHERE asset=? AND period=?",(a,p)).fetchone() for p in ('D1','H4')))
        if pending:
            if not rights.utc(grant['valid_from_utc'])<=collector.now()<rights.utc(grant['valid_until_utc']):break
            outcome=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,lock_path=state/'production.lock',
                            price_batch=batch,registered_expansion=registered)
            stages.append({'batch':batch,'stage':'first_read','status':outcome['status'],'requests':outcome['actual_requests']})
            if outcome.get('deferred_pages'):stages[-1]['deferred_pages']=outcome['deferred_pages']
            if outcome['actual_requests'] or outcome['status'] not in ('METADATA_NO_REPLAY','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE'):
                _persist(state,store,data,database,report_files,extra_databases,stages[-1],outcome)
            if outcome['status'] not in ('PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE'):break
    from src.collectors import hybrid_personal_crypto as crypto
    if (not stages or stages[-1]['status'] in ('METADATA_PASS_RECORDED','METADATA_NO_REPLAY','PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE')) and any(a in grant['scopes'] for a in crypto.ASSETS):
        outcome=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,lock_path=state/'production.lock',crypto_price=True,registered_expansion=registered)
        if outcome['status']!='CRYPTO_NO_ADMITTED_OR_PENDING_SCOPE':
            stages.append({'batch':'crypto','stage':'first_read','status':outcome['status'],'requests':outcome['actual_requests']})
            _persist(state,store,data,database,report_files,extra_databases,stages[-1],outcome)
    if not stages or stages[-1]['status'] in ('METADATA_PASS_RECORDED','METADATA_NO_REPLAY','PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE','PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION'):
        _history_after_report(state,store,data,report_files,credential_getter,registered,capture,stages,database=database,extra_databases=extra_databases)
        _etf_after_report(state,store,data,report_files,credential_getter,capture,stages,database=database,extra_databases=extra_databases)
    return {'status':'OPTIONAL_EXPANSION_RECORDED' if stages else 'NO_PENDING_REGISTERED_EXPANSION','stages':stages}
