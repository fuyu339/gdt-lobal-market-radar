"""Reusable private capture transport and custody, activation explicitly gated.

The production entry only accepts a deployment-specific *registered* runtime
factory that authenticates the canonical shared coordinator and rights. Neither
a local CAS nor arbitrary command flags can prove cross-host account ownership.
The mock test runner is a separate synthetic-only lane and cannot register real
market receipts. No old one-shot study databases or receipts are used.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import ssl
import stat
import urllib.error
import urllib.parse
import urllib.request
import re

from src.collectors import hybrid_twelve_current as intake
from src.research_simplified import hybrid_coordination as coord

UTC = timezone.utc
REPO = Path(__file__).resolve().parents[2]
# Only application-controlled registered runtime adapters can enable real I/O.
# No production cross-host canonical backend/rights verifier available yet.
_RUNTIME_FACTORIES = {}
HEX = re.compile('[0-9a-f]{64}')


def _clock():
    return datetime.now(UTC)


def _json(v):
    return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)


def _digest(v):
    return sha256(_json(v).encode()).hexdigest()


def _require(value, code):
    if not value: raise ValueError(code)


def _private_dir(path):
    p=Path(path)
    _require(p.is_absolute() and p.resolve()==p and REPO not in (p,*p.parents),'OWNER_PRIVATE_ROOT')
    s=p.stat()
    _require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700,'OWNER_PRIVATE_DIR')
    return p


def _private_file(p):
    s=p.lstat()
    _require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,'OWNER_FILE_MODE')


def _open_database(root, synthetic):
    root=_private_dir(root);path=root/'current-product.sqlite'
    if not path.exists():
        os.close(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600))
    _private_file(path)
    c=sqlite3.connect(path,timeout=5)
    try:
        c.execute('PRAGMA trusted_schema=OFF')
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA secure_delete=ON')
        c.execute('PRAGMA synchronous=FULL')
        c.execute('PRAGMA journal_mode=DELETE')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS identity(k TEXT PRIMARY KEY,v TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts(
            scope_id TEXT PRIMARY KEY,asset TEXT NOT NULL,period TEXT NOT NULL,
            lower_label TEXT NOT NULL,upper_label TEXT NOT NULL,plan_sha TEXT NOT NULL,
            intent_utc TEXT NOT NULL,reservation_sha TEXT,status TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS captures(
            scope_id TEXT PRIMARY KEY REFERENCES attempts(scope_id),receipt_json TEXT NOT NULL,
            original_response BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS rows(
            scope_id TEXT NOT NULL REFERENCES captures(scope_id),
            source_label TEXT NOT NULL,o TEXT NOT NULL,h TEXT NOT NULL,l TEXT NOT NULL,c TEXT NOT NULL,
            PRIMARY KEY(scope_id,source_label));
        CREATE TABLE IF NOT EXISTS invalid_labels(
            scope_id TEXT NOT NULL REFERENCES captures(scope_id),source_label TEXT NOT NULL,
            PRIMARY KEY(scope_id,source_label));
        ''')
        identity={'schema':'GDT_HYBRID_PRIVATE_CUSTODY_V1',
                  'lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
                  'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
        old=dict(c.execute('SELECT k,v FROM identity'))
        _require(not old or old==identity,'OWNER_DB_IDENTITY')
        if not old:
            with c: c.executemany('INSERT INTO identity VALUES(?,?)',identity.items())
        _require(c.execute('PRAGMA quick_check').fetchone()==('ok',),'OWNER_DB_INTEGRITY')
        return c
    except BaseException:
        c.close();raise


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def _https_transport(request_plan,key):
    """Fixed official endpoint, private authorization header, no proxy/redirect."""
    _require(not os.environ.get('SSLKEYLOGFILE'),'TLS_KEYLOG_ACTIVE')
    sslctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    sslctx.verify_mode=ssl.CERT_REQUIRED;sslctx.check_hostname=True;sslctx.load_default_certs()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect(),
                                      urllib.request.HTTPSHandler(context=sslctx))
    url='https://api.twelvedata.com/time_series?'+urllib.parse.urlencode(request_plan['request'])
    req=urllib.request.Request(url,headers={'Authorization':'apikey '+intake._credential(key),
                                         'Accept':'application/json',
                                         'User-Agent':'GDT-Private-Hybrid-Current'})
    try:
        with opener.open(req, timeout=25) as response:
            _require(response.status==200,'PROVIDER_HTTP_STOP')
            raw=response.read(intake.MAX_BYTES+1)
        _require(len(raw)<=intake.MAX_BYTES and key.encode() not in raw,'PROVIDER_RESPONSE_SECRET_OR_SIZE_STOP')
        return raw,_clock()
    except (urllib.error.HTTPError,urllib.error.URLError,TimeoutError,OSError):
        raise ValueError('PROVIDER_NETWORK_OR_HTTP_STOP') from None


def _scope(p):
    q=p['request']
    return _digest([p['asset'],p['period'],q['start_date'],q['end_date'],p['provider']])


def _canonical_step(backend, transition):
    state, oldsha=backend.read()
    _require(state is not None and oldsha==coord.digest(state),'COORD_CANONICAL_READ')
    new,newsha=backend.compare_exchange(oldsha,transition)
    _require(backend.read()==(new,newsha) and newsha==coord.digest(new),'COORD_CANONICAL_READBACK')
    return new,newsha


def _run_capture(p,backend,actor,root,proofs,transport,credential,*,clock,synthetic):
    """One transaction path. Caller lane chooses trusted production or mock."""
    q=p['request']
    _require(intake.plan(p['asset'],p['period'],q['start_date'],q['end_date'],now=datetime.fromisoformat(p['planned_at_utc']))==p,'OWNER_PLAN_BINDING')
    _require(set(proofs)=={'rights_receipt_sha256','canonical_owner_receipt_sha256'} and all(type(v) is str and HEX.fullmatch(v) for v in proofs.values()),'OWNER_PROOFS_FORMAT')
    now=clock();_require(now.tzinfo is not None and timedelta0<=now-datetime.fromisoformat(p['planned_at_utc'])<=timedelta5,'OWNER_FRESH_PLAN_REQUIRED')
    sid=_scope(p);run_id='capture-'+sid
    with closing(_open_database(root,synthetic)) as db:
        # No repeat same capture or overlapping label range until authority
        # separately approves a revision mechanism. Failed scopes also fence.
        # Serialize the range check and insertion. An implicit sqlite
        # transaction on INSERT alone cannot prevent a second process from
        # seeing no overlap before the first writer commits its intent.
        with db:
            db.execute('BEGIN IMMEDIATE')
            overlap=db.execute('SELECT 1 FROM attempts WHERE asset=? AND period=? AND NOT (upper_label<? OR lower_label>?)',
                               (p['asset'],p['period'],q['start_date'],q['end_date'])).fetchone()
            _require(overlap is None,'OWNER_CAPTURE_SCOPE_ALREADY_ATTEMPTED')
            db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?,?)',
                       (sid,p['asset'],p['period'],q['start_date'],q['end_date'],
                        p['plan_sha256'],now.isoformat(),None,'INTENT'))
        started=False;reserved=False;key=None;authority_lost=False
        try:
            _canonical_step(backend,lambda old:coord.begin(old,actor=actor,run_id=run_id,at=clock().isoformat()))
            started=True
            # Durable canonical reservation/read-back prior to credential and
            # transport. Reserved attempts never refunded after failures.
            st,reservation_sha=_canonical_step(backend,lambda old:coord.reserve(old,actor=actor,run_id=run_id,credits=1,at=clock().isoformat()))
            reserved=True
            with db:
                db.execute('UPDATE attempts SET reservation_sha=?,status=? WHERE scope_id=?',
                           (reservation_sha,'RESERVED',sid))
            key=credential()
            # Credential access may stall; the canonical reservation must
            # still be the exact one confirmed before credential access.
            # A stale/ambiguous backend read is not dispatch authority and
            # must not be followed by a cleanup CAS over a successor state.
            authority_lost=True
            _require(backend.read()==(st,reservation_sha)
                     and coord.digest(st)==reservation_sha,
                     'OWNER_CAPTURE_RESERVATION_CHANGED')
            authority_lost=False
            # Evaluate age after the final read, never refresh debit time.
            _require(coord.reservation_fresh(st,actor=actor,run_id=run_id,evaluated_at=clock().isoformat()),
                     'OWNER_CAPTURE_RESERVATION_STALE')
            raw,captured_at=transport(p,key)
            _require(type(raw) is bytes and key.encode() not in raw,'OWNER_RESPONSE_SECRET_STOP')
            receipt,rows,invalid=intake.validate_response(raw,p,captured_at)
            _require(rows,'OWNER_NO_VALID_ROWS')
            receipt.update(schema='GDT_HYBRID_CAPTURE_OWNER_V1',
                lane='SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
                scope_id=sid,request_plan=p,canonical_reservation_sha256=reservation_sha,
                rights_receipt_sha256=None if synthetic else proofs['rights_receipt_sha256'],
                account_lease_receipt_sha256=None if synthetic else proofs['canonical_owner_receipt_sha256'],
                actual_network_verified=not synthetic,
                source_owner_registered=not synthetic,
                accepted_rows_sha256=_digest(rows), invalid_labels_sha256=_digest(invalid),
                historical_scientific_use='FORBIDDEN')
            # Single SQLite transaction for original bytes, labels and receipt.
            with db:
                db.execute('INSERT INTO captures VALUES(?,?,?)',(sid,_json(receipt),raw))
                db.executemany('INSERT INTO rows VALUES(?,?,?,?,?,?)',[(sid,*row) for row in rows])
                db.executemany('INSERT INTO invalid_labels VALUES(?,?)',[(sid,label) for label in invalid])
                db.execute('UPDATE attempts SET status=? WHERE scope_id=?',('CAPTURED',sid))
            stored=db.execute('SELECT receipt_json,original_response FROM captures WHERE scope_id=?',(sid,)).fetchone()
            _require(stored and json.loads(stored[0])==receipt and sha256(stored[1]).hexdigest()==receipt['body_sha256'],'OWNER_CUSTODY_READBACK')
            _require(db.execute('PRAGMA quick_check').fetchone()==('ok',),'OWNER_DB_INTEGRITY')
        except BaseException:
            with db: db.execute('UPDATE attempts SET status=? WHERE scope_id=? AND status!=?',('FAILED_RESERVED' if reserved else 'FAILED_INTENT',sid,'CAPTURED'))
            raise
        finally:
            key=None
            if started and not authority_lost:
                # A completed client attempt holds its reserved credit even on
                # validation failure. CAS failure is a recovery blocker.
                _canonical_step(backend,lambda old:coord.finish(old,actor=actor,run_id=run_id,at=clock().isoformat()))
        return receipt


from datetime import timedelta
timedelta0=timedelta(0);timedelta5=timedelta(minutes=5)


def run_registered(p,runtime_id):
    if runtime_id not in _RUNTIME_FACTORIES:
        raise PermissionError('CANONICAL_OWNER_RUNTIME_NOT_REGISTERED')
    rt=_RUNTIME_FACTORIES[runtime_id]()
    # This verifier is owned by the registered deployment, never CLI data.
    proofs=rt.verify_scope_rights_and_canonical_owner(p)
    _require(rt.credential_mode in ('macos-keychain','cloud-secret'),'OWNER_CREDENTIAL_MODE')
    credential=intake._keychain_secret if rt.credential_mode=='macos-keychain' else intake._cloud_secret
    return _run_capture(p,rt.backend,rt.actor,rt.private_root,proofs,_https_transport,credential,clock=_clock,synthetic=False)


def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--runtime',required=True);a.add_argument('--asset',choices=tuple(intake.ASSETS),required=True)
    a.add_argument('--period',choices=tuple(intake.MINIMUM),required=True)
    a.add_argument('--start',required=True);a.add_argument('--end',required=True)
    x=a.parse_args(argv)
    try:
        p=intake.plan(x.asset,x.period,x.start,x.end)
        result=run_registered(p,x.runtime)
        # Only non-reconstructible counts; actual source receipts stay private.
        print(json.dumps({'status':'PRIVATE_CAPTURE_STORED','source_rows':result['source_rows'],
                          'valid_rows':result['valid_rows'],'invalid_rows':result['invalid_rows'],'M5':'LOCKED'}))
        return 0
    except (PermissionError,ValueError,OSError,sqlite3.Error):
        print(json.dumps({'status':'BLOCKED_OR_FAILED_PRIVATE_CAPTURE','M5':'LOCKED','public_export':False}))
        return 3

if __name__=='__main__':raise SystemExit(main())
