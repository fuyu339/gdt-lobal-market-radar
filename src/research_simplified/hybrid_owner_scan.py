"""Read-only authenticated owner-storage → common current calculation kernels.

No API or historical study database. Private actual use requires a registered
runtime with current rights and canonical capture proof; synthetic helper
only accepts a synthetic database and returns explicitly synthetic aggregates.
"""
from contextlib import closing
from datetime import datetime,timezone
from decimal import Decimal
from hashlib import sha256
import json,sqlite3,re
from pathlib import Path
import pandas as pd
from src.collectors import hybrid_twelve_owner as owner, hybrid_twelve_current as intake
from .hybrid_current_kernel import _frame_digest, _calculate_bound
from .hybrid_g3456_kernel import Scope, PrefixCache, _compute
from src.indicators import compute_indicators


def _read(root,asset,period,*,synthetic,runtime=None,higher_source=False):
    root=owner._private_dir(root);path=root/'current-product.sqlite'
    owner._private_file(path)
    if any((root/('current-product.sqlite'+s)).exists() or (root/('current-product.sqlite'+s)).is_symlink() for s in ('-wal','-shm','-journal')):
        raise ValueError('CURRENT_OWNER_DB_BUSY')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA trusted_schema=OFF');c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
        if c.execute('PRAGMA quick_check').fetchone()!=('ok',):raise ValueError('CURRENT_OWNER_DB_INTEGRITY')
        if set(c.execute("SELECT name,type FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))!={(x,'table') for x in ('identity','attempts','captures','rows','invalid_labels')}:
            raise ValueError('CURRENT_OWNER_DB_SCHEMA')
        identity=dict(c.execute('SELECT k,v FROM identity'))
        if identity!={'schema':'GDT_HYBRID_PRIVATE_CUSTODY_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}:
            raise PermissionError('CURRENT_OWNER_DB_LANE')
        attempts=c.execute('SELECT scope_id,lower_label,upper_label,plan_sha,reservation_sha FROM attempts WHERE asset=? AND period=? AND status=? ORDER BY lower_label',(asset,period,'CAPTURED')).fetchall()
        if not attempts:raise ValueError('CURRENT_OWNER_CAPTURE_MISSING')
        cutoff_diagnostic=None
        if not synthetic:
            latest=c.execute('SELECT receipt_json FROM captures WHERE scope_id=?',(attempts[-1][0],)).fetchone()
            if latest is None or runtime.verify_current_cutoff(asset,period,json.loads(latest[0])) is not True:
                raise PermissionError('CURRENT_OWNER_CURRENT_CUTOFF_REJECTED')
            diagnostic=getattr(type(runtime),'current_cutoff_diagnostic',None)
            if callable(diagnostic):
                cutoff_diagnostic=runtime.current_cutoff_diagnostic(asset,period)
        all_rows=[];captures=[];last_end=None;all_invalid=[];receipt_digests=[]
        for sid,lo,hi,ps,rs in attempts:
            if last_end is not None and lo<=last_end:raise ValueError('CURRENT_OWNER_CAPTURE_OVERLAP')
            last_end=hi
            found=c.execute('SELECT receipt_json FROM captures WHERE scope_id=?',(sid,)).fetchone()
            if found is None:raise ValueError('CURRENT_OWNER_RECEIPT_MISSING')
            r=json.loads(found[0]);p=r.get('request_plan')
            if (r.get('schema')!='GDT_HYBRID_CAPTURE_OWNER_V1' or r.get('lane')!=identity['lane'] or r.get('scope_id')!=sid
                or (r.get('asset'),r.get('period'),r.get('request_start'),r.get('request_end'),r.get('plan_sha256'),r.get('canonical_reservation_sha256'))!=(asset,period,lo,hi,ps,rs)
                or not isinstance(p,dict) or p.get('plan_sha256')!=ps or owner._scope(p)!=sid
                or r.get('M5')!='LOCKED' or r.get('publication')!='BLOCKED_PRIVATE_ONLY' or r.get('historical_scientific_use')!='FORBIDDEN'):
                raise ValueError('CURRENT_OWNER_RECEIPT_BINDING')
            if not isinstance(rs,str) or not owner.HEX.fullmatch(rs):raise ValueError('CURRENT_OWNER_RESERVATION')
            if synthetic:
                if r.get('actual_network_verified') is not False or r.get('source_owner_registered') is not False or r.get('rights_receipt_sha256') is not None or r.get('account_lease_receipt_sha256') is not None:
                    raise PermissionError('CURRENT_OWNER_SYNTHETIC_PROOF')
            else:
                if (r.get('actual_network_verified') is not True or r.get('source_owner_registered') is not True
                    or not all(isinstance(r.get(k),str) and owner.HEX.fullmatch(r[k]) for k in ('rights_receipt_sha256','account_lease_receipt_sha256'))
                    or runtime.verify_capture_receipt(r) is not True):raise PermissionError('CURRENT_OWNER_CAPTURE_PROOF_REJECTED')
            # Price bytes are read only after strict lane and source authority.
            raw=c.execute('SELECT original_response FROM captures WHERE scope_id=?',(sid,)).fetchone()[0]
            cap=datetime.fromisoformat(r['captured_at_utc'])
            if cap.tzinfo is None or cap>datetime.now(timezone.utc):raise ValueError('CURRENT_OWNER_CAPTURE_CLOCK')
            rr,rows,invalid=intake.validate_response(raw,p,cap)
            # Compare all original format receipt facts; owner fields override
            # four entries only and are independently verified above.
            overrides={'schema','rights_receipt_sha256','account_lease_receipt_sha256','actual_network_verified','source_owner_registered'}
            if any(r.get(k)!=v for k,v in rr.items() if k not in overrides):raise ValueError('CURRENT_OWNER_FORMAT_RECEIPT_PARITY')
            actual=c.execute('SELECT source_label,o,h,l,c FROM rows WHERE scope_id=? ORDER BY source_label',(sid,)).fetchall()
            inval=[x[0] for x in c.execute('SELECT source_label FROM invalid_labels WHERE scope_id=? ORDER BY source_label',(sid,))]
            if actual!=rows or inval!=invalid or owner._digest(rows)!=r['accepted_rows_sha256'] or owner._digest(invalid)!=r['invalid_labels_sha256']:
                raise ValueError('CURRENT_OWNER_ROW_PARITY')
            all_rows.extend(rows);captures.append(cap);all_invalid.extend(invalid);receipt_digests.append(owner._digest(r))
        labels=[x[0] for x in all_rows]
        if labels!=sorted(set(labels)):raise ValueError('CURRENT_OWNER_LABEL_OVERLAP')
        t=pd.DatetimeIndex([intake._label(period,v) for v in labels])
        wall=t.tz_convert('Australia/Sydney').tz_localize(None) if period=='H4' else t
        delta=pd.Timedelta(hours=4) if period=='H4' else pd.Timedelta(days=1)
        n=1
        for i in range(len(t)-1,0,-1):
            if n==250 or wall[i]-wall[i-1]!=delta:break
            n+=1
        # A malformed trailing source record is not silently ignored; it means
        # today's latest completed bar not verified, not a current opportunity.
        if not labels or labels[-1]!=r['last_market_label']:raise ValueError('CURRENT_OWNER_LATEST_LABEL_INVALID')
        if n!=250:raise ValueError('CURRENT_OWNER_LATEST250_INSUFFICIENT')
        chosen=all_rows[-250:];idx=t[-250:]
        frame=pd.DataFrame([tuple(map(float,x[1:]))+(True,) for x in chosen],index=idx,columns=['open','high','low','close','is_closed'])
        # Conditional decimal granularity only when original text retained and
        # exact existing ATR buffer dominance check passes.
        texts=[v for x in chosen for v in x[1:]];tick=None
        if all(isinstance(x,str) and re.fullmatch(r'[0-9]+\.[0-9]{1,12}',x) and Decimal(x)>0 for x in texts):
            quantum=float(Decimal(10)**(-max(len(x.split('.')[1]) for x in texts)))
            a=compute_indicators(frame).atr20_prev.iloc[max(20,len(frame)-30):]
            if len(a) and all(pd.notna(v) and .05*float(v)>=quantum for v in a):tick=quantum
        cap=max(captures).isoformat()
        if higher_source:
            if period!='D1':raise ValueError('CURRENT_OWNER_HIGHER_SOURCE_D1_ONLY')
            full=pd.DataFrame([tuple(map(float,x[1:]))+(True,) for x in all_rows],index=t,columns=['open','high','low','close','is_closed'])
            higher={'frame':full,'frame_sha256':_frame_digest(full)[1],'captured_at':cap,
                    'scope_start':attempts[0][1],'scope_upper':attempts[-1][2],'invalid_labels':all_invalid,
                    'cutoff_diagnostic':cutoff_diagnostic,'receipt_sha256s':receipt_digests,'asset':asset,'period':period}
            if higher_source=='WITH_EXECUTION':return frame,cap,tick,len(attempts),cutoff_diagnostic,higher
            return higher
        return frame,cap,tick,len(attempts),cutoff_diagnostic


def _run(root,asset,period,*,synthetic,runtime=None,return_private_details=False,include_multiperiod_context=False):
    if asset not in intake.ASSETS or period not in intake.MINIMUM:raise ValueError('CURRENT_OWNER_SCAN_SCOPE')
    daily_source=None
    if include_multiperiod_context and period=='D1':
        f,cap,tick,pages,cutoff_diagnostic,daily_source=_read(root,asset,period,synthetic=synthetic,runtime=runtime,higher_source='WITH_EXECUTION')
    else:
        f,cap,tick,pages,cutoff_diagnostic=_read(root,asset,period,synthetic=synthetic,runtime=runtime)
    symbol=intake.ASSETS[asset].replace('/','')
    instrument='SYNTHETIC_OWNER_'+symbol if synthetic else symbol
    source='SYNTHETIC_FIXTURE' if synthetic else intake.PROVIDER
    _,h=_frame_digest(f);p={};errors={};details=[]
    prefix_cache=PrefixCache(f,Scope(instrument,source,period,cap,h))
    # Independent branches after same exact source binding. A strategy
    # failure does not invent zero opportunities or discard other branch.
    for name,math in (
        ('PA_G12',lambda:_calculate_bound(f,instrument,instrument,source,cap,h,synthetic=synthetic,period=period,return_private_details=return_private_details,prefix_cache=prefix_cache,tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None)),
        ('G3456',lambda:_compute(prefix_cache,tick,synthetic=synthetic,return_private_details=return_private_details))):
        try:
            if not synthetic and runtime.verify_read_rights(asset,period) is not True:
                raise PermissionError('CURRENT_OWNER_READ_RIGHTS_REJECTED')
            evaluated=math()
            if return_private_details:
                p[name],events=evaluated;details.extend(events)
            else:p[name]=evaluated
        except (ValueError,TypeError,KeyError,ArithmeticError) as e:errors[name]=type(e).__name__
    result={'schema':'GDT_HYBRID_OWNER_CURRENT_SCAN_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'M5':'LOCKED','actual_market':not synthetic,'roster_asset_id':asset,'period':period,'current_market_label':f.index[-1].isoformat(),'capture_pages_verified':pages,'actual_capture_at':None if synthetic else cap,
            'raw_price_rows_returned':False,'current_source_rows':len(f),'branches':p,'branch_errors':errors,
            'global_top10':'NOT_RUN','ETF_top10':'NOT_RUN','formal':None,'actual_0830':'NOT_RUN','publication':'BLOCKED_PRIVATE_ONLY'}
    if cutoff_diagnostic is not None:
        if (cutoff_diagnostic['status']!='AS_OF_LAST_OBSERVED_NOT_LATEST'
                or cutoff_diagnostic['freshness']!='UNKNOWN'
                or cutoff_diagnostic['latest_market_verified'] is not False
                or f.index[-1].date().isoformat()!=cutoff_diagnostic['actual_last_label']
                or any(e['actual_age'] is not None or e['components']['freshness']['lower']!=0
                       for e in details)):
            raise PermissionError('CURRENT_OWNER_ASOF_DIAGNOSTIC_OR_FRESHNESS')
        result['cutoff_diagnostic']=cutoff_diagnostic
    # Independent role diagnostics use the exact current G3456 root cache.
    # Nonhorizontal proof does not admit A, a strategy candidate or score.
    try:
        from .hybrid_nonhorizontal_roles import inventory_handoff
        if not synthetic and runtime.verify_read_rights(asset,period) is not True:
            raise PermissionError('CURRENT_OWNER_ROLE_RIGHTS_REJECTED')
        inventory,private_roles=inventory_handoff(prefix_cache,synthetic=synthetic,
                                                    return_private_details=return_private_details)
        result['role_inventory']=inventory
        if private_roles is not None:
            result['private_role_evidence']=private_roles
            # Exact same scan role inventory and cached source geometry only.
            # No obstacle targets or score promotion from partial coverage.
            try:
                from .hybrid_seven_obstacle_inventory import compile_inventory,diagnose
                si=compile_inventory(prefix_cache,private_roles,synthetic=synthetic)
                diagnostic_rows=[diagnose(e,si)for e in details]
                for e,d in zip(details,diagnostic_rows,strict=True):e['seven_obstacle_diagnostic']=d
                result['seven_obstacle_coverage']={'status':'CURRENT_CONDITIONAL_LOCAL_ONLY','per_method':si['per_method'],'formal':None,'score_authority':False,'global_first_obstacle':None}
            except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError,ImportError) as exc:
                result['seven_obstacle_coverage']={'status':'UNKNOWN_OR_BINDING_BLOCKED','error_type':type(exc).__name__,'formal':None,'score_authority':False,'global_first_obstacle':None}
    except (PermissionError,ValueError,TypeError,KeyError,ArithmeticError,ImportError) as exc:
        result['role_inventory']={'status':'FAILED_OR_UNKNOWN_ROLE_DIAGNOSTICS',
                                  'error_type':type(exc).__name__,'M5':'LOCKED',
                                  'candidate_eligibility_changed':False,'strategy_score_changed':False}
    if include_multiperiod_context:
        try:
            if not synthetic and runtime.verify_read_rights(asset,'D1') is not True:
                raise PermissionError('MULTIPERIOD_D1_READ_RIGHTS_REJECTED')
            if period=='D1':
                if not return_private_details:raise ValueError('MULTIPERIOD_D1_CANDIDATE_DETAIL_REQUIRED')
                from .hybrid_daily_candidate_context import evaluate_daily_candidates
                aggregate,context=evaluate_daily_candidates(daily_source,asset=asset,instrument=instrument,
                    execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,
                    analysis_at=datetime.now(timezone.utc),details=details,synthetic=synthetic)
                result['multiperiod_context']=aggregate
                for entry in details:entry['candidate_higher_context']=context[entry['candidate_id']]
            elif period=='H4':
                from .hybrid_multiperiod_context import evaluate
                daily=_read(root,asset,'D1',synthetic=synthetic,runtime=runtime,higher_source=True)
                result['multiperiod_context']=evaluate(daily,asset=asset,execution_period=period,
                    execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,
                    analysis_at=datetime.now(timezone.utc),synthetic=synthetic)
                if return_private_details:
                    from .hybrid_daily_candidate_context import evaluate_daily_candidates
                    aggregate,context=evaluate_daily_candidates(daily,asset=asset,instrument=instrument,
                        execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,
                        analysis_at=datetime.now(timezone.utc),details=details,synthetic=synthetic,execution_period='H4')
                    result['candidate_multiperiod_context']=aggregate
                    for entry in details:entry['candidate_higher_context']=context[entry['candidate_id']]
            else:raise ValueError('MULTIPERIOD_EXECUTION_PERIOD')
        except (PermissionError,ValueError,TypeError,KeyError,ArithmeticError) as exc:
            result['multiperiod_context']={'status':'UNKNOWN_OR_UNADMITTED','error_type':type(exc).__name__,
                                           'score_transport_allowed':False}
    if return_private_details:
        if len({x['candidate_id'] for x in details})!=len(details):
            raise ValueError('CURRENT_OWNER_DUPLICATE_CANDIDATE_DETAIL')
        for entry in details:
            entry['roster_asset_id']=asset;entry['source']=source
        result['candidate_details']={'schema':'GDT_PRIVATE_CANDIDATE_HANDOFF_V1','lane':result['lane'],
            'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED','source_frame_sha256':h,'candidates':details,
            'candidate_details_sha256':owner._digest(details),'private_reference_prices_present':bool(details)}
    return result


def run_registered_current(runtime_id,asset,period,*,return_private_details=False,include_multiperiod_context=False):
    if runtime_id not in owner._RUNTIME_FACTORIES:
        raise PermissionError('CURRENT_OWNER_RUNTIME_NOT_REGISTERED')
    runtime=owner._RUNTIME_FACTORIES[runtime_id]()
    try:
        if any(not callable(getattr(runtime,k,None)) for k in ('verify_read_rights','verify_capture_receipt','verify_current_cutoff')) or runtime.verify_read_rights(asset,period) is not True:
            raise PermissionError('CURRENT_OWNER_READ_RIGHTS_REJECTED')
        if return_private_details and (not callable(getattr(runtime,'verify_private_report_rights',None)) or runtime.verify_private_report_rights(asset,period) is not True):
            raise PermissionError('CURRENT_OWNER_PRIVATE_REPORT_RIGHTS_REJECTED')
        return _run(runtime.private_root,asset,period,synthetic=False,runtime=runtime,return_private_details=return_private_details,include_multiperiod_context=include_multiperiod_context)
    finally:
        close=getattr(runtime,'close',None)
        if callable(close):close()

def run_synthetic_owner(root,asset,period,*,return_private_details=False):
    # Explicit test-only path, cannot read production DB prices.
    return _run(root,asset,period,synthetic=True,return_private_details=return_private_details)
