"""Common Mac/Linux private operator. Does not substitute saved reports for fresh.

The registered current source reader is the only price-computation route.
A full automatic collect-to-report and publication dispatcher is not registered.
"""
from datetime import datetime,timezone,time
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
    stamp=datetime.now(timezone.utc) if now is None else now
    if stamp.tzinfo is None:raise ValueError('SCHEDULE_CLOCK_REQUIRED')
    local=stamp.astimezone(ADELAIDE)
    # No catch-up as a different report date, and never before target window.
    return {'adelaide_now':local.isoformat(),'target':'08:30 Australia/Adelaide',
            'in_target_window':time(8,30)<=local.time()<time(10,30),
            'status':'BLOCKED_FULL_DAILY_DISPATCHER_NOT_REGISTERED',
            'actual_0830':'NOT_RUN','requests':0,'credential_accesses':0,'M5':'LOCKED',
            'publication':'BLOCKED_PRIVATE_ONLY'}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('status','current','scheduled'))
    p.add_argument('--runtime',choices=('mac','cloud'),required=True)
    p.add_argument('--asset',choices=tuple(intake.ASSETS));p.add_argument('--period',choices=tuple(intake.MINIMUM))
    a=p.parse_args(argv)
    try:
        if a.command=='status':r=status(a.runtime);rc=0
        elif a.command=='scheduled':r=scheduled_check();rc=3
        else:
            if not a.asset or not a.period:raise ValueError('CURRENT_SCOPE_REQUIRED')
            r=current(a.runtime,a.asset,a.period);rc=0
    except (OSError,ValueError,PermissionError,ImportError):
        r=status(a.runtime)|{'status':'BLOCKED_CURRENT_SCOPE_NOT_VERIFIED'};rc=3
    print(json.dumps(r,ensure_ascii=False,allow_nan=False));return rc

if __name__=='__main__':raise SystemExit(main())
