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
    if higher_source=='NESTED_H4_SYNTHETIC' and (synthetic is not True or period!='H4'):
        raise PermissionError('CURRENT_OWNER_NESTED_FINER_SYNTHETIC_ONLY')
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
            if period!='D1' and higher_source!='NESTED_H4_SYNTHETIC':raise ValueError('CURRENT_OWNER_HIGHER_SOURCE_D1_ONLY')
            full=pd.DataFrame([tuple(map(float,x[1:]))+(True,) for x in all_rows],index=t,columns=['open','high','low','close','is_closed'])
            higher={'frame':full,'frame_sha256':_frame_digest(full)[1],'captured_at':cap,
                    'scope_start':attempts[0][1],'scope_upper':attempts[-1][2],'invalid_labels':all_invalid,
                    'cutoff_diagnostic':cutoff_diagnostic,'receipt_sha256s':receipt_digests,'asset':asset,'period':period}
            if higher_source=='WITH_EXECUTION':return frame,cap,tick,len(attempts),cutoff_diagnostic,higher
            return higher
        return frame,cap,tick,len(attempts),cutoff_diagnostic


def _run(root,asset,period,*,synthetic,runtime=None,return_private_details=False,include_multiperiod_context=False,include_nested_d1_synthetic=False):
    if asset not in intake.ASSETS or period not in intake.MINIMUM:raise ValueError('CURRENT_OWNER_SCAN_SCOPE')
    if include_nested_d1_synthetic and (synthetic is not True or period!='D1' or not return_private_details):
        raise PermissionError('CURRENT_OWNER_NESTED_D1_SYNTHETIC_SCOPE')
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
    nested_context=None;nested_state=None
    if include_nested_d1_synthetic:
        try:
            from .hybrid_nested_d1_dynamic import Context
            finer=_read(root,asset,'H4',synthetic=True,higher_source='NESTED_H4_SYNTHETIC')
            if finer['asset']!=asset or finer['period']!='H4' or finer['invalid_labels']:
                raise ValueError('CURRENT_OWNER_NESTED_FINER_SCOPE')
            ff=finer['frame']
            if _frame_digest(ff)[1]!=finer['frame_sha256']:raise ValueError('CURRENT_OWNER_NESTED_FINER_DIGEST')
            child=ff.loc[(ff.index>=f.index[0])&(ff.index<f.index[-1]+pd.Timedelta(days=1))]
            nested_context=Context(f,child,scope=prefix_cache.scope,finer_sha=_frame_digest(child)[1],
                captured_at=finer['captured_at'],synthetic=True)
            prefix_cache=nested_context.cache
            nested_state={'status':'EXACT_SYNTHETIC_CHILD_GRID','actual_provider_verified':False,'M5':'LOCKED'}
        except (ValueError,TypeError,KeyError,ArithmeticError,PermissionError,AttributeError) as exc:
            nested_state={'status':'UNKNOWN_OR_BINDING_BLOCKED','error_type':type(exc).__name__,'actual_provider_verified':False,'M5':'LOCKED'}
    local_inventory=None;higher_path_inventory=None
    # Independent branches after same exact source binding. A strategy
    # failure does not invent zero opportunities or discard other branch.
    for name,math in (
        ('PA_G12',lambda:_calculate_bound(f,instrument,instrument,source,cap,h,synthetic=synthetic,period=period,return_private_details=return_private_details,prefix_cache=prefix_cache,tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None)),
        ('G3456',lambda:_compute(prefix_cache,tick,synthetic=synthetic,return_private_details=return_private_details,**({'nested_context':nested_context} if nested_context is not None else {})))):
        try:
            if not synthetic and runtime.verify_read_rights(asset,period) is not True:
                raise PermissionError('CURRENT_OWNER_READ_RIGHTS_REJECTED')
            evaluated=math()
            if return_private_details:
                p[name],events=evaluated;details.extend(events)
            else:p[name]=evaluated
        except (ValueError,TypeError,KeyError,ArithmeticError) as e:errors[name]=type(e).__name__
    if nested_context is not None and 'PA_G12' in p:
        try:
            from .hybrid_math import summary
            nr=nested_context.score_approaches(tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None)
            if {x['candidate_id']for x in nr}&{x['candidate_id']for x in details}:
                raise ValueError('CURRENT_OWNER_NESTED_CANDIDATE_COLLISION')
            totals={m:summary([x for x in details+nr if x['strategy']==m]) for m in ('G1','G2')}
            p['PA_G12']['strategy_results'].update(totals)
            p['PA_G12']['source_scope']+=';D1_NESTED_DYNAMIC_A_SYNTHETIC_ONLY'
            details.extend(nr)
            from collections import Counter
            nested_state['separately_scored_g12_count']=len(nr)
            nested_state['g12_counts']=dict(Counter(x['strategy'] for x in nr))
            nsummary,_=nested_context.opportunities()
            nested_state['nested_role_count']=nsummary['role_count']
            nested_state['nested_role_counts']=nsummary['counts']
            nested_state['pa_shape_association_count']=nsummary['approach_PA_counts'].get('PA',0)
            for m,num in nested_state['g12_counts'].items():
                name=m+'|D1_NESTED_DYNAMIC_AB_PROVED'
                p['PA_G12']['approach_counts'][name]=num
        except (ValueError,TypeError,KeyError,ArithmeticError,PermissionError,AttributeError) as exc:
            nested_state['g12_status']='UNKNOWN_OR_BINDING_BLOCKED'
            nested_state['g12_error_type']=type(exc).__name__
    if nested_context is not None and 'PA_G12' in p:
        # The actual shape path is independent of G12 approach evaluation.
        # A failure in either must not suppress the other.
        try:
            from .hybrid_math import summary
            pa=nested_context.score_pa(tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None)
            if {x['candidate_id']for x in pa}&{x['candidate_id']for x in details}:
                raise ValueError('CURRENT_OWNER_NESTED_PA_COLLISION')
            p['PA_G12']['strategy_results']['PA']=summary([x for x in details+pa if x['strategy']=='PA'])
            p['PA_G12']['approach_counts']['PA|D1_NESTED_DYNAMIC_AB_PROVED']=len(pa)
            details.extend(pa)
            nested_state['separately_scored_pa_count']=len(pa)
            nested_state['pa_score_status']='COMPUTED_NESTED_PA_A_B' if pa else 'NO_MATCHING_NESTED_PA_A_B'
        except (ValueError,TypeError,KeyError,ArithmeticError,PermissionError,AttributeError) as exc:
            nested_state['pa_score_status']='UNKNOWN_OR_BINDING_BLOCKED'
            nested_state['pa_error_type']=type(exc).__name__
    result={'schema':'GDT_HYBRID_OWNER_CURRENT_SCAN_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
            'M5':'LOCKED','actual_market':not synthetic,'roster_asset_id':asset,'period':period,'current_market_label':f.index[-1].isoformat(),'capture_pages_verified':pages,'actual_capture_at':None if synthetic else cap,
            'raw_price_rows_returned':False,'current_source_rows':len(f),'branches':p,'branch_errors':errors,
            'global_top10':'NOT_RUN','ETF_top10':'NOT_RUN','formal':None,'actual_0830':'NOT_RUN','publication':'BLOCKED_PRIVATE_ONLY'}
    if nested_state is not None:result['nested_d1_context']=nested_state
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
        if nested_context is not None:
            nested_roles,_=nested_context.at(len(f)-1)
            for m in ('trendline','channel'):
                inventory['role_counts_by_method'][m]=sum(q.method==m for q,_ in nested_roles)
                inventory['seven_method_role_status'][m]='EXACT_D1_H4_NESTED_SYNTHETIC_ONLY'
        result['role_inventory']=inventory
        if private_roles is not None:
            result['private_role_evidence']=private_roles
            # Exact same scan role inventory and cached source geometry only.
            # No obstacle targets or score promotion from partial coverage.
            try:
                from .hybrid_seven_obstacle_inventory import compile_inventory,diagnose,entry_corridors
                si=compile_inventory(prefix_cache,private_roles,synthetic=synthetic,**({'nested_d1_context':nested_context} if nested_context is not None else {}))
                diagnostic_rows=[diagnose(e,si)for e in details]
                from .hybrid_known_seven_path_reference import calculate as seven_paths,compact_reference_inventory
                path_rows=[seven_paths(e,si)for e in details]
                corridor_rows=[entry_corridors(e,si,r) if synthetic else [] for e,r in zip(details,path_rows,strict=True)]
                for e,d,r,c in zip(details,diagnostic_rows,path_rows,corridor_rows,strict=True):
                    e['seven_obstacle_diagnostic']=d
                    e['known_seven_path_reference']=r
                    if synthetic:e['entry_local_corridors']=c
                local_inventory=si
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
                if synthetic:
                    # Same admitted D1 owner frame, no second fetch. Higher
                    # validated horizontal A + current D1 approach are distinct
                    # new candidates, not old D1 candidate scores or P&L reused.
                    try:
                        from .hybrid_higher_g12 import evaluate as higher_g12,score_details
                        from .hybrid_math import summary
                        if 'PA_G12' not in p:raise ValueError('HIGHER_G12_LOCAL_BRANCH_UNAVAILABLE')
                        hs,hr=higher_g12(daily_source,asset=asset,instrument=instrument,source=source,
                            execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,
                            analysis_at=datetime.now(timezone.utc),synthetic=synthetic,tick_size=tick,
                            tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None)
                        new=score_details(hr,execution_frame=f,execution_frame_sha=h,instrument=instrument,
                            source=source,captured_at=cap,synthetic=synthetic)
                        # Weekly diagonal roles require exact nested D1 episode
                        # proof. At present this branch only runs synthetic
                        # inputs; actual provider session proof stays unadmitted.
                        try:
                            from .hybrid_higher_dynamic_g12 import evaluate as dynamic_g12
                            ds,dr=dynamic_g12(daily_source,asset=asset,instrument=instrument,source=source,
                                execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,
                                analysis_at=datetime.now(timezone.utc),synthetic=synthetic,tick_size=tick,
                                tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None)
                            dn=score_details(dr,execution_frame=f,execution_frame_sha=h,instrument=instrument,
                                source=source,captured_at=cap,synthetic=synthetic)
                            result['higher_dynamic_g12_context']={**ds,'separately_scored_candidate_count':len(dn)}
                        except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError,ImportError) as exc:
                            dn=[];ds={};result['higher_dynamic_g12_context']={'status':'UNKNOWN_OR_BINDING_BLOCKED','error_type':type(exc).__name__,'M5':'LOCKED'}
                        new_horizontal_count=len(new);new.extend(dn)
                        if {x['candidate_id']for x in new}&{x['candidate_id']for x in details}:
                            raise ValueError('HIGHER_G12_LOCAL_ID_COLLISION')
                        # Reuse the exact existing D1 obstacle inventory, never
                        # leave the new early-layout paths out of target math.
                        if local_inventory is not None:
                            try:
                                for x in new:
                                    x['seven_obstacle_diagnostic']=diagnose(x,local_inventory)
                                    x['known_seven_path_reference']=seven_paths(x,local_inventory)
                                    if synthetic:x['entry_local_corridors']=entry_corridors(x,local_inventory,x['known_seven_path_reference'])
                            except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):
                                for x in new:
                                    x.pop('seven_obstacle_diagnostic',None)
                                    x.pop('known_seven_path_reference',None)
                                    x.pop('entry_local_corridors',None)
                                hs['local_reference_status']='UNKNOWN_OR_BINDING_BLOCKED'
                        totals={m:summary([x for x in details+new if x['strategy']==m])for m in ('G1','G2')}
                        p['PA_G12']['strategy_results'].update(totals)
                        p['PA_G12']['higher_g12_context']=hs
                        p['PA_G12']['source_scope']+=';W1_MN_HORIZONTAL_A_TO_D1_APPROACH'
                        if dn:p['PA_G12']['source_scope']+=';W1_NESTED_DYNAMIC_A_TO_D1_APPROACH_SYNTHETIC_ONLY'
                        for scope_counts in (hs.get('counts',{}),ds.get('counts',{})):
                            for k,v in scope_counts.items():
                                if k.startswith(('G1|','G2|')):
                                    cnt=p['PA_G12']['approach_counts'];cnt[k]=cnt.get(k,0)+v
                        details.extend(new)
                        result['higher_g12_context']={**hs,'separately_scored_candidate_count':new_horizontal_count}
                    except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError,ImportError) as exc:
                        result['higher_g12_context']={'status':'UNKNOWN_OR_BINDING_BLOCKED','error_type':type(exc).__name__,'M5':'LOCKED'}
                aggregate,context=evaluate_daily_candidates(daily_source,asset=asset,instrument=instrument,
                    execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,
                    analysis_at=datetime.now(timezone.utc),details=[e for e in details if 'higher_g12_role_receipt' not in e],synthetic=synthetic)
                result['multiperiod_context']=aggregate
                for entry in details:
                    if entry['candidate_id'] in context:entry['candidate_higher_context']=context[entry['candidate_id']]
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
            if synthetic and return_private_details:
                from .hybrid_higher_obstacles import evaluate as evaluate_higher_obstacles
                higher_summary,higher_rows=evaluate_higher_obstacles(daily_source if period=='D1' else daily,
                    asset=asset,instrument=instrument,source=source,execution_period=period,
                    execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,
                    analysis_at=datetime.now(timezone.utc),details=details,synthetic=True,retain_inventory=True)
                higher_path_inventory=higher_summary.pop('private_path_inventory_receipt',None)
                result['higher_obstacle_context']=higher_summary
                for entry in details:entry['higher_obstacle_diagnostic']=higher_rows[entry['candidate_id']]

        except (PermissionError,ValueError,TypeError,KeyError,ArithmeticError) as exc:
            result['multiperiod_context']={'status':'UNKNOWN_OR_UNADMITTED','error_type':type(exc).__name__,
                                           'score_transport_allowed':False}
    if return_private_details:
        if len({x['candidate_id'] for x in details})!=len(details):
            raise ValueError('CURRENT_OWNER_DUPLICATE_CANDIDATE_DETAIL')
        for entry in details:
            entry['roster_asset_id']=asset;entry['source']=source
        if synthetic and local_inventory is not None:
            from collections import Counter
            corridors=[c for d in details for c in d.get('entry_local_corridors',[])]
            result['entry_local_corridor_summary']={'scope':'CONDITIONAL_CURRENT_LOCAL_ONLY_NOT_FORMAL',
                'paths':len(corridors),'by_status':dict(Counter(c['status']for c in corridors)),
                'bounded_floor_count':sum(c['local_conditional_gross_RR_floor']is not None for c in corridors),
                'positive_floor_count':sum(c['local_conditional_gross_RR_floor']is not None and c['local_conditional_gross_RR_floor']>0 for c in corridors),
                'singleton_local_scenario_count':sum(c['singleton_local_reference_gross_RR']is not None for c in corridors),
                'no_price_values':True,'formal':None,'M5':'LOCKED','score_authority':False}
        result['candidate_details']={'schema':'GDT_PRIVATE_CANDIDATE_HANDOFF_V1','lane':result['lane'],
            'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED','source_frame_sha256':h,'candidates':details,
            'candidate_details_sha256':owner._digest(details),'private_reference_prices_present':bool(details)}
        if local_inventory is not None:
            result['candidate_details']['known_path_inventory_receipt']=compact_reference_inventory(local_inventory)
        if higher_path_inventory is not None:
            result['candidate_details']['known_higher_path_inventory_receipt']=higher_path_inventory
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

def run_synthetic_owner(root,asset,period,*,return_private_details=False,include_nested_d1_synthetic=False):
    # Explicit test-only path, cannot read production DB prices.
    return _run(root,asset,period,synthetic=True,return_private_details=return_private_details,include_nested_d1_synthetic=include_nested_d1_synthetic)

def run_synthetic_weekly_owner(root,asset,*,return_private_details=True,include_dynamic=True):
    """Independent W1 PA from same admitted synthetic D1 owner boundary only.

    Exact nested trend/channel roles use the independently repeated W1 model.

    No provider admission and no conversion of W1 background into execution.
    The remaining six strategies are explicitly NOT_RUN in this W1 lane.
    """
    if asset not in intake.ASSETS or return_private_details is not True:
        raise ValueError('WEEKLY_OWNER_SYNTHETIC_SCOPE')
    from .hybrid_weekly_independent_pa import evaluate
    from .hybrid_math import summary
    local,cap,tick,pages,_,daily=_read(root,asset,'D1',synthetic=True,higher_source='WITH_EXECUTION')
    if (daily['asset']!=asset or daily['period']!='D1' or daily['captured_at']!=cap
            or _frame_digest(daily['frame'].loc[local.index])[1]!=_frame_digest(local)[1]):
        raise ValueError('WEEKLY_OWNER_D1_BINDING')
    cap=daily['captured_at'];instrument='SYNTHETIC_OWNER_'+intake.ASSETS[asset].replace('/','')
    s,details=evaluate(daily,asset=asset,instrument=instrument,source='SYNTHETIC_FIXTURE',
        execution_capture_at=cap,analysis_at=datetime.now(timezone.utc),synthetic=True,
        tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None,
        include_dynamic=include_dynamic)
    # Use only the already verified same-source conditional decimal tick;
    # without it phase score still runs but protection remains unknown.
    computed=s['status'] in ('COMPLETE_CURRENT_W1_PA','COMPLETE_NO_CURRENT_W1_PA_SHAPE')
    branches={}
    if computed:
        branches['PA_G12']={'lane':'SYNTHETIC_ONLY','M5':'LOCKED','period':'W1',
            'strategy_results':{'PA':summary(details),'G1':'NOT_RUN_W1_INDEPENDENT','G2':'NOT_RUN_W1_INDEPENDENT'},
            'source_scope':('W1_INDEPENDENT_HORIZONTAL_AND_NESTED_DYNAMIC_PA_SYNTHETIC_ONLY' if include_dynamic else 'W1_INDEPENDENT_HORIZONTAL_PA_SYNTHETIC_ONLY'),
            'approach_counts':{'PA|W1_SAME_PRIOR_CURRENT_ROLE':s.get('counts',{}).get('SAME_PRIOR_CURRENT_ROLE',0),
                               'PA|W1_NESTED_DYNAMIC_SAME_PRIOR_CURRENT_ROLE':sum(s.get('counts',{}).get(m+'|SAME_PRIOR_CURRENT_ROLE',0) for m in ('trendline','channel')),
                               'PA|MODELED_A_B_NEAR':len(details)}}
    for e in details:
        e['roster_asset_id']=asset;e['source']='SYNTHETIC_FIXTURE'
    market=_stamp_weekly_label(s,details)
    return {'schema':'GDT_HYBRID_OWNER_CURRENT_SCAN_V1','lane':'SYNTHETIC_ONLY','M5':'LOCKED',
        'actual_market':False,'roster_asset_id':asset,'period':'W1','current_market_label':market,
        'actual_capture_at':None,'capture_pages_verified':len(daily['receipt_sha256s']),
        'raw_price_rows_returned':False,'current_source_rows':s['full_contiguous_groups'],
        'branches':branches,'branch_errors':{},'global_top10':'NOT_RUN','ETF_top10':'NOT_RUN',
        'formal':None,'actual_0830':'NOT_RUN','publication':'BLOCKED_PRIVATE_ONLY',
        'weekly_independent':s,
        'candidate_details':{'schema':'GDT_PRIVATE_CANDIDATE_HANDOFF_V1','lane':'SYNTHETIC_ONLY',
            'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
            'source_frame_sha256':s.get('derived_weekly_sha256',daily['frame_sha256']),
            'candidates':details,'candidate_details_sha256':owner._digest(details),
            'private_reference_prices_present':bool(details)}}


def run_synthetic_monthly_owner(root,asset,*,return_private_details=True):
    """Independent MN PA from same admitted synthetic D1 owner boundary only.

    Exact completed monthly horizontal roles only.

    No provider admission and no conversion of MN background into execution.
    The remaining six strategies are explicitly NOT_RUN in this MN lane.
    """
    if asset not in intake.ASSETS or return_private_details is not True:
        raise ValueError('MONTHLY_OWNER_SYNTHETIC_SCOPE')
    from .hybrid_monthly_independent_pa import evaluate
    from .hybrid_math import summary
    local,cap,tick,pages,_,daily=_read(root,asset,'D1',synthetic=True,higher_source='WITH_EXECUTION')
    if (daily['asset']!=asset or daily['period']!='D1' or daily['captured_at']!=cap
            or _frame_digest(daily['frame'].loc[local.index])[1]!=_frame_digest(local)[1]):
        raise ValueError('MONTHLY_OWNER_D1_BINDING')
    cap=daily['captured_at'];instrument='SYNTHETIC_OWNER_'+intake.ASSETS[asset].replace('/','')
    s,details=evaluate(daily,asset=asset,instrument=instrument,source='SYNTHETIC_FIXTURE',
        execution_capture_at=cap,analysis_at=datetime.now(timezone.utc),synthetic=True,
        tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK' if tick is not None else None)
    # Use only the already verified same-source conditional decimal tick;
    # without it phase score still runs but protection remains unknown.
    computed=s['status'] in ('COMPLETE_CURRENT_MN_PA','COMPLETE_NO_CURRENT_MN_PA_SHAPE')
    branches={}
    if computed:
        branches['PA_G12']={'lane':'SYNTHETIC_ONLY','M5':'LOCKED','period':'MN',
            'strategy_results':{'PA':summary(details),'G1':'NOT_RUN_MN_INDEPENDENT','G2':'NOT_RUN_MN_INDEPENDENT'},
            'source_scope':'MN_INDEPENDENT_HORIZONTAL_PA_SYNTHETIC_ONLY',
            'approach_counts':{'PA|MN_SAME_PRIOR_CURRENT_ROLE':s.get('counts',{}).get('SAME_PRIOR_CURRENT_ROLE',0),
                               'PA|MODELED_A_B_NEAR':len(details)}}
    for e in details:
        e['roster_asset_id']=asset;e['source']='SYNTHETIC_FIXTURE'
    market=_stamp_weekly_label(s,details)
    return {'schema':'GDT_HYBRID_OWNER_CURRENT_SCAN_V1','lane':'SYNTHETIC_ONLY','M5':'LOCKED',
        'actual_market':False,'roster_asset_id':asset,'period':'MN','current_market_label':market,
        'actual_capture_at':None,'capture_pages_verified':len(daily['receipt_sha256s']),
        'raw_price_rows_returned':False,'current_source_rows':s['full_contiguous_groups'],
        'branches':branches,'branch_errors':{},'global_top10':'NOT_RUN','ETF_top10':'NOT_RUN',
        'formal':None,'actual_0830':'NOT_RUN','publication':'BLOCKED_PRIVATE_ONLY',
        'monthly_independent':s,
        'candidate_details':{'schema':'GDT_PRIVATE_CANDIDATE_HANDOFF_V1','lane':'SYNTHETIC_ONLY',
            'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED',
            'source_frame_sha256':s.get('derived_monthly_sha256',daily['frame_sha256']),
            'candidates':details,'candidate_details_sha256':owner._digest(details),
            'private_reference_prices_present':bool(details)}}



def _stamp_weekly_label(summary,details):
    if details:
        labels={e['current_market_label']for e in details}
        if len(labels)!=1:raise ValueError('WEEKLY_OWNER_CURRENT_LABEL')
        return next(iter(labels))
    return pd.Timestamp(summary['last_complete_group'],tz='UTC').isoformat() if summary.get('last_complete_group') else None
