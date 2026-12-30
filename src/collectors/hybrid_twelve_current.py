"""Private two-asset capture preparation. Network is deliberately gated off.

No existing Stage 5 one-use fence is reused. Credential retrieval is not
performed by status/plan/collect while cross-host lease verification is absent.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone, date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo
import argparse
import getpass
import json
import os
import platform
import re
import subprocess
import sys

from src.research_simplified.hybrid_admission import ASSETS, PROVIDER

UTC = timezone.utc
SYDNEY = ZoneInfo('Australia/Sydney')
MINIMUM = {'D1':'2025-11-01', 'H4':'2026-09-01 00:00:00'}
H4_FMT = '%Y-%m-%d %H:%M:%S'
MAX_BYTES = 4*1024*1024
KEYCHAIN_SERVICE = 'com.gdt.radar.twelvedata'
SECRET_ENV = 'GDT_TWELVE_API_KEY'
# A local lock alone, provider calendar-day usage and a user-entered number
# cannot verify rolling24 account-wide use or exclusive ownership across hosts.
ACCOUNT_COORDINATOR_REGISTERED = False
MAX_REQUESTS_PER_MINUTE = 7
MAX_REQUESTS_ROLLING_DAY = 790


def _credential(value):
    if type(value) is not str or not re.fullmatch('[A-Za-z0-9_-]{8,128}',value):
        raise ValueError('KEY_FORMAT_OR_AVAILABILITY_STOP')
    return value


def _keychain_secret():
    """Return to the authorized in-process collector only; no printing/argv."""
    if platform.system() != 'Darwin':
        raise PermissionError('KEYCHAIN_DARWIN_ONLY')
    try:
        result = subprocess.run(
            ['/usr/bin/security','find-generic-password','-s',KEYCHAIN_SERVICE,
             '-a',getpass.getuser(),'-w'],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, check=False, timeout=10,
            close_fds=True)
        if result.returncode != 0 or len(result.stdout)>132:
            raise ValueError('KEYCHAIN_NOT_AVAILABLE')
        return _credential(result.stdout.decode('ascii').rstrip('\r\n'))
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise PermissionError('KEYCHAIN_NOT_AVAILABLE') from None


def _cloud_secret():
    """Use only configured ephemeral Secret; no fallback to chat/files."""
    return _credential(os.environ.pop(SECRET_ENV,None))


def _label(period, value):
    if type(value) is not str:
        raise ValueError('LABEL_TYPE')
    if period=='D1':
        d=date.fromisoformat(value)
        if d.isoformat()!=value: raise ValueError('DAILY_LABEL_FORMAT')
        return datetime.combine(d,datetime.min.time(),tzinfo=UTC)
    d=datetime.strptime(value,H4_FMT).replace(tzinfo=UTC)
    if d.strftime(H4_FMT)!=value:raise ValueError('H4_LABEL_FORMAT')
    return d


def _h4_completion_floor(start):
    """Reject premature capture under either elapsed or Sydney nominal grid.

    This is a conservative completion floor, not a verified provider close
    or venue calendar. Preserve the original UTC start label untouched.
    """
    utc_start=start.astimezone(UTC)
    local=utc_start.astimezone(SYDNEY)
    return max(utc_start+timedelta(hours=4),
               (local+timedelta(hours=4)).astimezone(UTC))


def plan(asset, period, start, end, *, now=None, personal_expansion=False):
    symbols=ASSETS
    if personal_expansion:
        from .hybrid_personal_expansion_rights import ASSETS as symbols
    if asset not in symbols or period not in MINIMUM:
        raise ValueError('PRODUCT_ASSET_PERIOD_STOP')
    t=datetime.now(UTC) if now is None else now
    if t.tzinfo is None:raise ValueError('ACTUAL_CLOCK_REQUIRED')
    t=t.astimezone(UTC)
    lo,hi=map(lambda v:_label(period,v),(start,end))
    guard=t-timedelta(minutes=2)
    if lo>hi or start<MINIMUM[period] or hi>=t:
        raise ValueError('PRODUCT_DATE_SCOPE_STOP')
    if period=='D1':
        if hi.date()>=guard.date() or (hi-lo).days>=1000:
            raise ValueError('PRODUCT_DAILY_COMPLETION_OR_PAGE_SIZE_STOP')
    elif _h4_completion_floor(hi)>guard or (hi-lo)>timedelta(hours=4*999):
        raise ValueError('PRODUCT_H4_COMPLETION_OR_PAGE_SIZE_STOP')
    args={'symbol':symbols[asset], 'interval':'1day' if period=='D1' else '4h',
          'start_date':start,'end_date':end,'outputsize':'1000','order':'ASC'}
    if period=='H4': args['timezone']='UTC'
    p={'schema':'GDT_HYBRID_TWELVE_PLAN_V1','asset':asset,'symbol':symbols[asset],
       'period':period,'provider':PROVIDER,'request':args,'planned_at_utc':t.isoformat(),
       'source_clock':'PROVIDER_NOMINAL_DAILY' if period=='D1' else 'PROVIDER_UTC_START_SYDNEY_WALL_PHASE3',
       'rights_verified_for_custody':False,'coordinated_account_lease_verified':False,
       'historical_publication_proved':False,'M5':'LOCKED','purpose':'PRIVATE_CURRENT_PRODUCT_ONLY',
       'requests':0, 'publication':'BLOCKED_PRIVATE_ONLY',
       'status':'PLAN_VALID_NETWORK_BLOCKED_ACCOUNT_COORDINATOR_NOT_REGISTERED'}
    if personal_expansion:p['personal_expansion']=True
    p['plan_sha256']=sha256(json.dumps(p,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return p


def _unique(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError('DUPLICATE_JSON_KEY')
        d[k]=v
    return d


def validate_response(raw, request_plan, received_at):
    """Validate format; no entitlement/owner proof and no trusted owner receipt.

    Return private accepted rows with exact source price strings, invalid labels
    and bounded provenance. Intended for future transport in same private process.
    """
    if type(raw) is not bytes or len(raw)>MAX_BYTES:raise ValueError('RESPONSE_SIZE_STOP')
    if received_at.tzinfo is None:raise ValueError('CAPTURE_CLOCK_STOP')
    captured=received_at.astimezone(UTC)
    p=request_plan; tf=p['period']; req=p['request']
    rebuilt=plan(p['asset'],tf,req['start_date'],req['end_date'], now=datetime.fromisoformat(p['planned_at_utc']),personal_expansion=p.get('personal_expansion') is True)
    if rebuilt!=p or captured<datetime.fromisoformat(p['planned_at_utc']):raise ValueError('PLAN_OR_CAPTURE_BINDING_STOP')
    body=json.loads(raw,object_pairs_hook=_unique,parse_int=str,parse_float=str,
                    parse_constant=lambda _: (_ for _ in ()).throw(ValueError('JSON_CONSTANT_STOP')))
    if not isinstance(body,dict) or body.get('status')!='ok':raise ValueError('RESPONSE_STATUS_STOP')
    meta=body.get('meta'); rows=body.get('values')
    if not isinstance(meta,dict) or meta.get('symbol')!=p['symbol'] or meta.get('interval')!=req['interval']:
        raise ValueError('RESPONSE_ASSET_OR_INTERVAL_STOP')
    if not isinstance(rows,list) or not 0<len(rows)<int(req['outputsize']):raise ValueError('EMPTY_OR_TRUNCATED_PAGE_STOP')
    if tf=='H4' and 'timezone' in meta and meta['timezone'] not in ('UTC','Etc/UTC'):
        raise ValueError('OUTPUT_TIMEZONE_CONFLICT')
    labels=[]; accepted=[]; invalid=[]
    for row in rows:
        if not isinstance(row,dict):raise ValueError('ROW_SHAPE_STOP')
        label=row.get('datetime'); ts=_label(tf,label)
        if not req['start_date']<=label<=req['end_date']:
            raise ValueError('LABEL_SCOPE_STOP')
        if tf=='D1':
            if ts.date()>=captured.date():raise ValueError('FUTURE_DAILY_LABEL_STOP')
        else:
            if _h4_completion_floor(ts)>captured:raise ValueError('UNFINISHED_H4_STOP')
            local=ts.astimezone(SYDNEY)
            # Validate existing observed provider phase, preserve source UTC label.
            if local.hour%4!=3 or local.minute or local.second:
                raise ValueError('H4_SOURCE_PHASE_UNPROVED')
        labels.append(label)
        try:
            prices=tuple(str(row[k]) for k in ('open','high','low','close'))
            v=tuple(Decimal(x) for x in prices);o,h,l,c=v
            if not all(len(x)<40 and a.is_finite() and a>0 for x,a in zip(prices,v)) or not l<=min(o,c)<=max(o,c)<=h:
                raise ValueError
            accepted.append((label,*prices))
        except (ArithmeticError,ValueError,KeyError,TypeError):
            invalid.append(label)
    if labels!=sorted(set(labels)):raise ValueError('LABEL_DUPLICATE_OR_ORDER_STOP')
    receipt={'schema':'GDT_HYBRID_PRIVATE_CAPTURE_FORMAT_V1','provider':PROVIDER,
             'asset':p['asset'],'symbol':p['symbol'],'period':tf,'source_clock':p['source_clock'],
             'plan_sha256':p['plan_sha256'],'request_start':req['start_date'],'request_end':req['end_date'],
             'body_sha256':sha256(raw).hexdigest(),'captured_at_utc':captured.isoformat(),
             'first_market_label':labels[0],'last_market_label':labels[-1],
             'source_rows':len(labels),'valid_rows':len(accepted),'invalid_rows':len(invalid),
             'historical_publication_at':None,'rights_receipt_sha256':None,
             'account_lease_receipt_sha256':None,'actual_network_verified':False,
             'source_owner_registered':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    return receipt, accepted, invalid


def quota_decision(reserved_attempts, *, now):
    """Pure rolling budget check, never proof that the input ledger is complete.

    The future account-wide coordinator must reserve atomically BEFORE sending,
    retain crashed/failed attempts, and forbid access if remote ledger cannot
    be independently verified. This helper cannot enable collection.
    """
    if now.tzinfo is None: raise ValueError('QUOTA_CLOCK_REQUIRED')
    now=now.astimezone(UTC)
    attempts=[]
    for t in reserved_attempts:
        if not isinstance(t,datetime) or t.tzinfo is None:raise ValueError('QUOTA_ATTEMPT_CLOCK_REQUIRED')
        t=t.astimezone(UTC)
        if t>now:raise ValueError('QUOTA_FUTURE_ATTEMPT_STOP')
        attempts.append(t)
    minute=sum(t>now-timedelta(seconds=60) for t in attempts)
    daily=sum(t>now-timedelta(hours=24) for t in attempts)
    return {'minute_reserved':minute,'rolling_24h_reserved':daily,
            'within_local_budget':minute<MAX_REQUESTS_PER_MINUTE and daily<MAX_REQUESTS_ROLLING_DAY,
            'minute_limit':MAX_REQUESTS_PER_MINUTE,'rolling_24h_limit':MAX_REQUESTS_ROLLING_DAY,
            'global_account_owner_verified':False}

def collect(p, credential_mode):
    # No user-supplied boolean, path, command argument or callback may itself
    # attest exclusive cross-host ownership. Keep credentials untouched.
    if not ACCOUNT_COORDINATOR_REGISTERED:
        return {**p,'status':'BLOCKED_ACCOUNT_COORDINATOR_NOT_REGISTERED','credential_accesses':0,'requests':0}
    raise PermissionError('REGISTERED_COLLECTOR_ACTIVATION_NOT_IMPLEMENTED')


def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__);sub=a.add_subparsers(dest='cmd',required=True)
    for name in ('plan','collect'):
        r=sub.add_parser(name)
        r.add_argument('--asset',choices=tuple(ASSETS),required=True)
        r.add_argument('--period',choices=tuple(MINIMUM),required=True)
        r.add_argument('--start',required=True);r.add_argument('--end',required=True)
        if name=='collect':r.add_argument('--credential',choices=('macos-keychain','cloud-secret'),required=True)
    q=a.parse_args(argv)
    try:
        p=plan(q.asset,q.period,q.start,q.end)
        result=collect(p,q.credential) if q.cmd=='collect' else p
        print(json.dumps(result,ensure_ascii=False));return 3 if q.cmd=='collect' else 0
    except (PermissionError,ValueError,TypeError,OverflowError):
        print(json.dumps({'status':'FAILED_CLOSED_PRODUCT_SCOPE','requests':0,'M5':'LOCKED'}));return 3


if __name__=='__main__':raise SystemExit(main())
