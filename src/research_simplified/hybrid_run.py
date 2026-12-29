"""Common Mac/Linux private operator. Does not substitute saved reports for fresh.

The registered current source reader is the only price-computation route.
A full automatic collect-to-report and publication dispatcher is not registered.
"""
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import argparse,json
from src.collectors import hybrid_twelve_owner as owner
from src.collectors import hybrid_twelve_current as intake

ADELAIDE=ZoneInfo('Australia/Adelaide')


def status(runtime):
    registered=runtime in owner._RUNTIME_FACTORIES
    return {'schema':'GDT_HYBRID_RUN_V1','runtime':runtime,
            'current_scope_runtime_registered':registered,
            'runtime_verification':'NOT_RUN',
            'full_daily_dispatcher':'NOT_REGISTERED','current_report':'NOT_RUN',
            'actual_0830':'NOT_RUN','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
            'requests':0,'credential_accesses':0}


def current(runtime,asset,period):
    if runtime not in owner._RUNTIME_FACTORIES:
        raise PermissionError('CURRENT_OWNER_NOT_REGISTERED')
    from .hybrid_owner_scan import run_registered_current
    # Existing authenticated capture, not a new request or complete ranking.
    result=run_registered_current(runtime,asset,period)
    return {'schema':'GDT_HYBRID_RUN_V1','status':'CURRENT_SCOPE_CALCULATED_ONLY',
            'current_report':'LIMITED_SCOPE_AGGREGATE_NOT_FULL_REPORT','actual_0830':'NOT_RUN',
            'source_result':result,'M5':'LOCKED','requests':0,'publication':'BLOCKED_PRIVATE_ONLY'}


def scheduled_check(*,now=None):
    # Same Adelaide gate on Mac and Linux; no price access or live dispatch.
    from .hybrid_daily_gate import plan
    stamp=datetime.now(timezone.utc) if now is None else now
    receipt=plan(stamp)
    local=stamp.astimezone(ADELAIDE)
    return receipt | {'adelaide_now':local.isoformat(),
            'target':'08:30 Australia/Adelaide',
            'in_target_window':receipt['state']=='DUE_CANONICAL_STATE_UNKNOWN',
            'status':'BLOCKED_FULL_DAILY_DISPATCHER_NOT_REGISTERED',
            'actual_0830':'NOT_RUN',
            'publication':'BLOCKED_PRIVATE_ONLY'}


def archive_written_report(output,index_root,receipt):
    """Return a receipt pin from writer memory even if index append fails."""
    from hashlib import sha256
    from .hybrid_private_report import _json
    from .hybrid_report_archive import index
    pin=sha256(_json(receipt)).hexdigest()
    try:
        result=index(output,index_root,expected_receipt=receipt)
        return {**result,'recovery_receipt_sha256':pin},True
    except Exception:
        return {'status':'REPORT_WRITTEN_INDEX_FAILED_CLOSED',
                'recovery_receipt_sha256':pin},False


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('status','current','scheduled','batch','archive-status'))
    p.add_argument('--runtime',choices=('mac','cloud'),required=True)
    p.add_argument('--asset',choices=tuple(intake.ASSETS));p.add_argument('--period',choices=tuple(intake.MINIMUM));p.add_argument('--output');p.add_argument('--scope',action='append');p.add_argument('--index-root');p.add_argument('--private-details-output')
    a=p.parse_args(argv)
    try:
        if a.output and a.command not in ('current','batch'):raise ValueError('OUTPUT_ONLY_CURRENT_OR_BATCH')
        if a.scope and a.command!='batch':raise ValueError('SCOPE_ONLY_BATCH')
        if a.private_details_output and not (a.output and a.command in ('current','batch')):raise ValueError('DETAIL_SIDECAR_REQUIRES_REPORT_OUTPUT')
        if a.index_root and not (a.command=='archive-status' or a.output and a.command in ('current','batch')):raise ValueError('INDEX_REQUIRES_REPORT_OUTPUT')
        if a.command=='status':r=status(a.runtime);rc=0
        elif a.command=='archive-status':
            if not a.index_root:raise ValueError('INDEX_ROOT_REQUIRED')
            from .hybrid_report_archive import status as archived_status
            r=archived_status(a.index_root);rc=0
        elif a.command=='scheduled':r=scheduled_check();rc=3
        elif a.command=='batch':
            if not a.output or not a.scope or a.asset or a.period:raise ValueError('BATCH_SCOPE_AND_OUTPUT_REQUIRED')
            scopes=[tuple(s.split(':')) for s in a.scope]
            from .hybrid_private_report import write_registered_batch
            if a.private_details_output:
                from .hybrid_private_detail_sidecar import write_registered_batch_with_details
                r=write_registered_batch_with_details(a.runtime,scopes,a.output,a.private_details_output)
            else:r=write_registered_batch(a.runtime,scopes,a.output)
            rc=0 if r['status']=='PRIVATE_BATCH_LIMITED_REPORT_WRITTEN' else 3
            if a.index_root:
                r['archive_index'],ok=archive_written_report(a.output,a.index_root,r['file_receipt'])
                if not ok:rc=3
        else:
            if not a.asset or not a.period:raise ValueError('CURRENT_SCOPE_REQUIRED')
            if a.output:
                # Registry gate before source details or filesystem output.
                if a.runtime not in owner._RUNTIME_FACTORIES:
                    raise PermissionError('CURRENT_OWNER_NOT_REGISTERED')
                from .hybrid_private_report import write_registered_scope
                if a.private_details_output:
                    from .hybrid_private_detail_sidecar import write_registered_scope_with_details
                    r=write_registered_scope_with_details(a.runtime,a.asset,a.period,a.output,a.private_details_output)
                else:
                    receipt=write_registered_scope(a.runtime,a.asset,a.period,a.output)
                    r={'status':'PRIVATE_LIMITED_SCOPE_REPORT_WRITTEN','receipt':receipt}
                r.update(schema='GDT_HYBRID_RUN_V1',requests=0,actual_0830='NOT_RUN',publication='BLOCKED_PRIVATE_ONLY',M5='LOCKED')
            else:r=current(a.runtime,a.asset,a.period)
            rc=0
            if a.index_root:
                r['archive_index'],ok=archive_written_report(a.output,a.index_root,r['receipt'])
                if not ok:rc=3
    except (OSError,ValueError,PermissionError,ImportError):
        r=status(a.runtime)|{'status':'BLOCKED_CURRENT_SCOPE_NOT_VERIFIED'};rc=3
    print(json.dumps(r,ensure_ascii=False,allow_nan=False));return rc

if __name__=='__main__':raise SystemExit(main())
