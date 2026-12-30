"""Bounded optional expansion only after the ordinary report is committed.

Uses the same local writer, daily lock and quota ledger; all manifests retain
the report just committed. No separate workflow, account, or public output.
"""
from contextlib import closing
import sqlite3
from src.collectors import hybrid_personal_collector as collector,hybrid_personal_expansion_rights as rights
from . import hybrid_simple_backup as backup


def advance(state,store,data,report_files,credential_getter,registered,capture,*,database,extra_databases):
    """Bounded catalog/FX directory and registered FX first-read batches, each backed up.

    Called only with the existing daily lock held and healthy report already
    independently uploaded/read back. Actual provider quota is checked per
    batch. Optional failures do not invalidate that published private report.
    """
    stages=[]
    # Original three FX batches retain directory/earliest tests. The additional
    # fixed catalog batch permits only exact directory lookups, not prices.
    # Complete pending metadata even when no lawful price registration exists.
    for batch,items in collector.METADATA_BATCHES.items():
        group=tuple(a for a,_ in items)
        with closing(sqlite3.connect((data/'personal-quota.sqlite').as_uri()+'?mode=ro',uri=True)) as q:
            table=q.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='expansion_metadata'").fetchone()
            pending=tuple(a for a in group if not table or not q.execute("SELECT 1 FROM expansion_metadata WHERE asset=?",(a,)).fetchone())
        if pending:
            outcome=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,lock_path=state/'production.lock',
                            metadata_batch=batch,metadata_assets=pending)
            stages.append({'batch':batch,'stage':'metadata','status':outcome['status'],'requests':outcome['actual_requests']})
            if outcome['actual_requests'] or outcome['status']!='METADATA_NO_REPLAY':
                with backup.locked(state):backup.publish_locked(state,store,database,report_files,extra_databases=extra_databases)
            if outcome['status'] not in ('METADATA_PASS_RECORDED','METADATA_NO_REPLAY') or any(x['status'] in ('DEFERRED_NO_REQUEST','ATTEMPTED_UNKNOWN_NO_REPLAY') for x in outcome.get('expansion_metadata',{}).get('status_by_asset',())):
                return {'status':'OPTIONAL_EXPANSION_DEFERRED_REPORT_PRESERVED','stages':stages,'price_rights':'NOT_RUN'}
    if registered is None:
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
            if outcome['actual_requests'] or outcome['status'] not in ('METADATA_NO_REPLAY','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE'):
                with backup.locked(state):backup.publish_locked(state,store,database,report_files,extra_databases=extra_databases)
            if outcome['status'] not in ('PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE'):break
    from src.collectors import hybrid_personal_crypto as crypto
    if (not stages or stages[-1]['status'] in ('METADATA_PASS_RECORDED','METADATA_NO_REPLAY','PERSONAL_CAPTURE_COMPLETE','PERSONAL_CAPTURE_PARTIAL','EXPANSION_FIRST_READ_NO_REPLAY','EXPANSION_NO_VERIFIED_SCOPE')) and any(a in grant['scopes'] for a in crypto.ASSETS):
        outcome=capture(data,assets=collector.ALLOWED,credential_getter=credential_getter,lock_path=state/'production.lock',crypto_price=True,registered_expansion=registered)
        if outcome['status']!='CRYPTO_NO_ADMITTED_OR_PENDING_SCOPE':
            stages.append({'batch':'crypto','stage':'first_read','status':outcome['status'],'requests':outcome['actual_requests']})
            with backup.locked(state):backup.publish_locked(state,store,database,report_files,extra_databases=extra_databases)
    return {'status':'OPTIONAL_EXPANSION_RECORDED' if stages else 'NO_PENDING_REGISTERED_EXPANSION','stages':stages}
