"""Private lawful same-process personal current report, no data acquisition.
Native capture formats are revalidated against original responses. No formal
execution authority or historical publication-time claim is inferred.
"""
from contextlib import closing
from collections import Counter,deque
from datetime import datetime,timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json,re,sqlite3,time,resource,sys
import pandas as pd
from src.collectors import hybrid_twelve_current as intake,hybrid_twelve_owner as owner
from src.indicators import compute_indicators
from src.collectors.hybrid_personal_retained_seed import admitted_seed
from .hybrid_current_kernel import _frame_digest,_calculate_bound
from .hybrid_g3456_kernel import PrefixCache,Scope,_compute
from .hybrid_nonhorizontal_roles import inventory_handoff
from .hybrid_seven_obstacle_inventory import compile_inventory,diagnose,entry_corridors
from .hybrid_known_seven_path_reference import calculate as seven_paths,compact_reference_inventory
from .hybrid_daily_candidate_context import evaluate_daily_candidates
from .hybrid_higher_obstacles import evaluate as higher_obstacles
from . import hybrid_private_report as report,hybrid_phase_paired_report as paired,hybrid_stage_score_v12 as model

def require(v,code):
    if not v:raise ValueError(code)

def load_source(c,asset,period,*,trusted_receipt_pins=None,analysis_at=None,registered_expansion=None):
    # For retained legacy sources, caller supplies exact independently pinned
    # receipt hashes; for new personal DB use independently persisted marker.
    receipts=[];values={};invalid=set();caps=[];pages=[]
    from src.collectors import hybrid_personal_expansion_rights as rights
    expansion=asset in rights.ASSETS
    if expansion:
        require(registered_expansion is not None and asset in registered_expansion[0]['scopes'],'EXPANSION_READ_NOT_REGISTERED')
        grant,grant_pin=registered_expansion
        require(rights.utc(grant['valid_from_utc'])<=(analysis_at or datetime.now(timezone.utc))<rights.utc(grant['valid_until_utc']),'EXPANSION_RIGHTS_EXPIRED')
    attempts=c.execute("SELECT scope_id,lower_label,upper_label,plan_sha,status FROM attempts WHERE asset=? AND period=? ORDER BY lower_label",(asset,period)).fetchall()
    require(bool(attempts),'NO_CAPTURE_ATTEMPTS')
    for sid,lo,hi,ps,status in attempts:
        if status!='CAPTURED':continue
        item=c.execute("SELECT receipt_json,original_response FROM captures WHERE scope_id=?",(sid,)).fetchone()
        require(item is not None,'CAPTURE_MISSING')
        r=json.loads(item[0],object_pairs_hook=intake._unique);raw=item[1];pin=owner._digest(r)
        if trusted_receipt_pins is not None:
            require(pin in trusted_receipt_pins,'RETAINED_RECEIPT_PIN')
        else:
            require((r.get('personal_scope')=='GDT_USER_20261230_PRIVATE_PERSONAL' and r.get('actual_network_verified') is True and r.get('source_owner_registered') is False) or admitted_seed(c,asset,period,sid,r),'PERSONAL_CAPTURE_MARKER')
        require((r['scope_id'],r['asset'],r['period'],r['request_start'],r['request_end'],r['plan_sha256'])==(sid,asset,period,lo,hi,ps),'CAPTURE_RECEIPT_IDENTITY')
        if expansion:require(rights.capture_binding(registered_expansion,asset,period,r),'EXPANSION_CAPTURE_BINDING')
        cap=datetime.fromisoformat(r['captured_at_utc']);require(cap<=(analysis_at or datetime.now(timezone.utc)),'CAPTURE_FUTURE')
        v,rows,bad=intake.validate_response(raw,r['request_plan'],cap)
        exclude={'schema','rights_receipt_sha256','account_lease_receipt_sha256','actual_network_verified','source_owner_registered'}
        require(all(v[k]==r.get(k) for k in v if k not in exclude),'RAW_RECEIPT_PARITY')
        q=c.execute("SELECT source_label,o,h,l,c FROM rows WHERE scope_id=? ORDER BY source_label",(sid,)).fetchall()
        iq=[x[0] for x in c.execute("SELECT source_label FROM invalid_labels WHERE scope_id=? ORDER BY source_label",(sid,))]
        require(rows==q and bad==iq and owner._digest(rows)==r['accepted_rows_sha256'] and owner._digest(bad)==r['invalid_labels_sha256'],'RAW_NORMALIZED_PARITY')
        for x in rows:
            require(x[0] not in invalid and (x[0] not in values or values[x[0]]==x[1:]),'CAPTURE_OVERLAP_CONFLICT')
            values[x[0]]=x[1:]
        for x in bad:require(x not in values,'CAPTURE_INVALID_OVERLAP');invalid.add(x)
        receipts.append(pin);caps.append((cap,lo,hi))
        pages.append(dict(lower=lo,upper=hi,captured_at=cap,accepted_labels={x[0] for x in rows}))
    require(bool(receipts) and len(values)>=250,'INSUFFICIENT_SOURCE')
    if trusted_receipt_pins is not None:require(set(receipts)==set(trusted_receipt_pins),'RETAINED_PIN_SET')
    labels=sorted(values);idx=pd.DatetimeIndex([intake._label(period,x)for x in labels])
    wall=idx.tz_convert('Australia/Sydney').tz_localize(None) if period=='H4' else idx
    delta=pd.Timedelta(hours=4) if period=='H4' else pd.Timedelta(days=1)
    require(all(wall[i]-wall[i-1]==delta for i in range(len(wall)-249,len(wall))) and not any(labels[-250]<=x<=labels[-1]for x in invalid),'NONCONTIGUOUS_TRAILING_WINDOW')
    f=pd.DataFrame([tuple(map(float,values[l]))+(True,)for l in labels],index=idx,columns=['open','high','low','close','is_closed'])
    from .hybrid_source_tail import diagnose as tail_diagnose
    tail=tail_diagnose(period,valid_labels=labels,invalid_labels=invalid,admitted_pages=pages,as_of=analysis_at or datetime.now(timezone.utc))
    return {'asset':asset,'period':period,'frame':f,'frame_sha256':_frame_digest(f)[1],
            'captured_at':max(x[0]for x in caps).isoformat(),'scope_start':min(x[1]for x in caps),
            'scope_upper':max(x[2]for x in caps),'invalid_labels':sorted(invalid),'receipt_sha256s':receipts,
            'cutoff_diagnostic':tail,'personal_expansion':expansion,
            'price_texts':[v for l in labels[-250:]for v in values[l]]}

def attach_h4_auxiliary(daily,h4,details,*,analysis_at):
    """Document the admitted H4 scope or explicitly withhold unbound capacity.
    Earlier conditional references remain diagnostics, never an H4 certificate.
    """
    from .hybrid_h4_aux_obstacles import compare
    selected=[e for e in details if e['strategy'] in ('PA','G1','G2')]
    for e in selected:
        e.pop('h4_aux_obstacle_advisory',None)
        e['h4_aux_obstacle_status']='H4_SOURCE_NOT_ADMITTED' if h4 is None else 'H4_CANDIDATE_UNBOUND'
    if not selected:return {'status':'H4_NO_APPLICABLE_CANDIDATES'}
    if h4 is None:return {'status':'H4_SOURCE_NOT_ADMITTED','candidates':len(selected)}
    try:
        counts,advice=compare(daily,h4,selected,analysis_at=analysis_at)
    except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error):
        for e in selected:e['h4_aux_obstacle_status']='H4_AUDIT_FAILED'
        return {'status':'H4_AUDIT_FAILED','candidates':len(selected)}
    for e in selected:
        if e['candidate_id'] in advice:
            e['h4_aux_obstacle_advisory']=advice[e['candidate_id']]
            e['h4_aux_obstacle_status']='H4_ADVISORY_BOUND'
    return {**counts,'status':'H4_ADVISORY_EVALUATED','candidate_statuses':dict(Counter(e['h4_aux_obstacle_status'] for e in selected))}


def scan_scope(source,daily,*,h4=None,private_root=None,analysis_at=None,broker_context=None):
    analysis_at=analysis_at or datetime.now(timezone.utc)
    a=source['asset'];period=source['period']
    from src.collectors import hybrid_personal_crypto as crypto
    is_crypto=source.get('crypto_source')==crypto.CLOCK
    source_id=crypto.CLOCK if is_crypto else intake.PROVIDER
    if is_crypto:symbol=crypto.ASSETS[a].replace('/','')
    elif source.get('personal_expansion') is True:
        from src.collectors.hybrid_personal_expansion_rights import ASSETS
        symbol=ASSETS[a].replace('/','')
    else:symbol=intake.ASSETS[a].replace('/','')
    f=source['frame'].iloc[-250:].copy();h=_frame_digest(f)[1];cap=source['captured_at'];tick=None
    texts=source['price_texts']
    if all(re.fullmatch(r'[0-9]+\.[0-9]{1,12}',x)and Decimal(x)>0 for x in texts):
        q=float(Decimal(10)**(-max(len(x.split('.')[1])for x in texts)));atr=compute_indicators(f).atr20_prev.iloc[-30:]
        if all(pd.notna(v)and .05*float(v)>=q for v in atr):tick=q
    cache=PrefixCache(f,Scope(symbol,source_id,period,cap,h));branches={};errors={};details=[]
    cache.v2_impulse_origin_receipts={}
    for n,fn in [('PA_G12',lambda:_calculate_bound(f,symbol,symbol,source_id,cap,h,synthetic=False,period=period,return_private_details=True,prefix_cache=cache,tick_size=tick,tick_basis='EXPLICIT_CONDITIONAL_TICK'if tick is not None else None)),('G3456',lambda:_compute(cache,tick,synthetic=False,return_private_details=True))]:
        try:branches[n],e=fn();details+=e
        except (ValueError,TypeError,KeyError,ArithmeticError)as e:errors[n]=type(e).__name__
    ri,roles=inventory_handoff(cache,synthetic=False,return_private_details=True);si=compile_inventory(cache,roles,synthetic=False,v2_neutral_density=True,v2_role_conversion=True)
    from .hybrid_impulse_origin_v2 import attach_origin_A
    for e in details:
        attach_origin_A(e,cache.v2_impulse_origin_receipts)
        e['roster_asset_id']=a;e['seven_obstacle_diagnostic']=diagnose(e,si);e['known_seven_path_reference']=seven_paths(e,si)
        e['entry_local_corridors']=entry_corridors(e,si,e['known_seven_path_reference'])
    if period=='D1' and not is_crypto:
        from .hybrid_local_evidence import CurrentG12Evidence
        from .hybrid_stage_evidence import attach_private_distinct_r_structure
        try:
            evi=CurrentG12Evidence(f,'D1')
            for e in details:
                if e['strategy'] in ('G1','G2'):attach_private_distinct_r_structure(e,source_record=source,evidence=evi)
        except (ValueError,TypeError,KeyError,ArithmeticError):pass
    ctx={};hr=None
    if daily is not None and not is_crypto:
        # Preserve completed-bar cutoff and distinguish conditional context.
        try:
            k,crows=evaluate_daily_candidates(daily,asset=a,instrument=symbol,execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,analysis_at=analysis_at,details=details,synthetic=False,execution_period=period)
            for e in details:e['candidate_higher_context']=crows[e['candidate_id']]
            ctx['context_counts']=k['counts']
        except (ValueError,TypeError,KeyError,ArithmeticError):ctx['context_counts']='UNKNOWN'
        try:
            hs,hrows=higher_obstacles(daily,asset=a,instrument=symbol,source=intake.PROVIDER,execution_period=period,execution_frame=f,execution_frame_sha=h,execution_capture_at=cap,analysis_at=analysis_at,details=details,synthetic=False,retain_inventory=True,v2_neutral_density=True)
            hr=hs.pop('private_path_inventory_receipt',None)
            for e in details:e['higher_obstacle_diagnostic']=hrows[e['candidate_id']]
            ctx['higher_counts']=hs['counts']
        except (ValueError,TypeError,KeyError,ArithmeticError):ctx['higher_counts']='UNKNOWN'
    if is_crypto:ctx['crypto_utc_higher_context']=crypto.utc_higher(daily,source)
    if period=='D1' and not is_crypto:
        ctx['h4_aux_obstacle_counts']=attach_h4_auxiliary(source,h4,details,analysis_at=analysis_at)
    if (private_root is not None or broker_context is not None) and not is_crypto:
        from .hybrid_private_broker_context import load,apply
        bc=broker_context if broker_context is not None else load(private_root,now=analysis_at)
        ctx['owner_broker_context_statuses']=dict(Counter(apply(e,bc)['status'] for e in details))
    require(all(e['formal_trade_eligible'] is None and e['actual_order'] is False and e['target'] is None and e['reference_RR'] is None for e in details),'FORMAL_UNPROVEN')
    hand={'schema':'GDT_PRIVATE_CANDIDATE_HANDOFF_V1','lane':'PRIVATE_CURRENT_PRODUCT','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED','source_frame_sha256':h,'candidates':details,'candidate_details_sha256':owner._digest(details),'private_reference_prices_present':bool(details),'known_path_inventory_receipt':compact_reference_inventory(si)}
    if hr is not None:hand['known_higher_path_inventory_receipt']=hr
    result={'schema':'GDT_HYBRID_OWNER_CURRENT_SCAN_V1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','actual_market':True,'roster_asset_id':a,'period':period,'current_market_label':f.index[-1].isoformat(),'actual_capture_at':cap,'branches':branches,'branch_errors':errors,'candidate_details':hand,'role_inventory':ri,'cutoff_diagnostic':source.get('cutoff_diagnostic') or {'status':'AS_OF_LAST_OBSERVED_NOT_LATEST','latest_market_verified':False}}
    scope=report._scope_from_owner(result,synthetic=False,personal_expansion=source.get('personal_expansion') is True,**({'crypto_source':True} if is_crypto else {}))
    if is_crypto:
        ctx['crypto_long_only_disclosure']={'original_phase_observations':len(details),'long_retained':len(scope['candidates']),'short_excluded':sum(e['direction']=='short' for e in details)}
        details=scope['candidates']
    scope['scope_reason']='私人已观察行情；名义尾格：'+str(result['cutoff_diagnostic'].get('nominal_status','UNKNOWN'))+'；不证明实际市场最新或历史可知时间；正式净RR未知'
    if is_crypto:
        higher=ctx['crypto_utc_higher_context']
        counts='；'.join(p+':'+str(higher.get(p,{}).get('trailing_complete_groups','UNKNOWN'))+'/'+str(higher.get(p,{}).get('required_warmup','UNKNOWN')) for p in ('W1','MN'))
        scope['scope_reason']+='；Binance现货UTC独立源，当前仅已验证快照，空头不入机会榜；'+counts+'（完整UTC组/预热门槛，仅未评分背景）；正式成本与源最新状态未证。'
    summary={'asset':a,'period':period,'rows':len(source['frame']),'execution_rows':len(f),'strategy_status':scope['strategy_status'],'strategy_counts':dict(Counter(e['strategy']for e in details)),'candidate_count':len(details),'receipt_sha256s':source['receipt_sha256s'],'raw_normalized_parity':True,'source_frame_sha256':h,'known_local_reference_paths':sum(sum(p.get('gross_scenario_RR') is not None for p in e['known_seven_path_reference']['paths']) for e in details),'formal_net_RR':'UNKNOWN','cutoff_diagnostic':result['cutoff_diagnostic'],**ctx}
    return scope,summary

def formal_gap_summary(pair_rows):
    """Count evidence gaps without converting a conditional gross RR to net RR."""
    details=[x['detail'] for x in pair_rows]
    paths=[p for x in details for p in x.get('known_seven_path_reference',{}).get('paths',())]
    from math import isfinite
    corridor=[p for x in details for p in x.get('entry_local_corridors',())]
    floors=[p for p in corridor if type(p.get('local_conditional_gross_RR_floor')) in (float,int) and isfinite(p['local_conditional_gross_RR_floor'])]
    conditional=[p for p in paths if type(p.get('gross_scenario_RR')) in (float,int) and isfinite(p['gross_scenario_RR'])]
    return {'candidate_count':len(details),'formal_qualification_unknown_count':sum(x.get('formal_trade_eligible') is None for x in details),
        'owner_broker_context_statuses':dict(Counter(x.get('owner_broker_context',{}).get('status','OWNER_BROKER_CONTEXT_MISSING') for x in details)),
        'actual_directional_entry_missing':sum(x.get('actual_entry') is None for x in details),
        'cost_unknown':sum(x.get('seven_obstacle_diagnostic',{}).get('cost_status')!='VERIFIED' for x in details),
        'global_first_obstacle_unknown':sum(x.get('higher_obstacle_diagnostic',{}).get('global_first_obstacle') is None for x in details),
        'H4_aux_candidate_status_counts':dict(Counter(x['h4_aux_obstacle_status'] for x in details if 'h4_aux_obstacle_status' in x)),
        'local_obstacle_reasons':dict(Counter(x.get('seven_obstacle_diagnostic',{}).get('reason','UNKNOWN') for x in details)),
        'conditional_path_count':len(paths),'conditional_path_statuses':dict(Counter(x.get('status','UNKNOWN') for x in paths)),
        'conditional_gross_reference_count':len(conditional),'conditional_gross_reference_ge_1_5_count':sum(p['gross_scenario_RR']>=1.5 for p in conditional),
        'local_corridor_path_count':len(corridor),'local_corridor_states':dict(Counter(p.get('status','UNKNOWN')for p in corridor)),
        'local_corridor_gross_floor_count':len(floors),'local_corridor_gross_floor_ge_1_5_count':sum(p['local_conditional_gross_RR_floor']>=1.5 for p in floors),
        'local_corridor_singleton_count':sum(p.get('singleton_local_reference_gross_RR') is not None for p in corridor),
        'conditional_gross_is_not_formal_net':True,'M5':'LOCKED'}

def treasury_reference_scopes(context):
    """Attributed observation in private report, zero strategy cells/ranks."""
    from src.collectors.hybrid_personal_treasury_reference import ASSETS as IDS,SOURCE,ATTRIBUTION
    if not isinstance(context,dict) or context.get('source')!=SOURCE or context.get('kind')!='REFERENCE_ONLY' or context.get('actual_market_ohlc') is not False or context.get('attribution')!=ATTRIBUTION:return []
    roster=report._roster(False);out=[]
    for row in context.get('assets',[]):
        a=row.get('asset');latest=row.get('latest')
        if a not in IDS or not isinstance(latest,dict) or latest.get('date') is None:continue
        d=latest['date'];v=latest.get('value_percent')
        try:
            d=datetime.fromisoformat(d).date()
            n=float(v)
            if not __import__('math').isfinite(n) or d>=datetime.fromisoformat(context['as_of_new_york_exclusive_date']).date():continue
        except (ValueError,TypeError,KeyError):continue
        out.append({**roster[a],'period':'D1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','source':SOURCE,'actual_capture_at':None,'last_market_label':d.isoformat(),'strategy_status':dict.fromkeys(report.METHODS,'NOT_RUN'),'candidates':[],'scope_reason':f'官方美债期限收益率参考：{n:g}%（{d.isoformat()}）；数据来源：{ATTRIBUTION}。仅每日参考值，非OHLC；不参与关键位置、PA/G、评分、Attention、RR或机会排名。'})
    return out


def _scan_asset(job):
    asset,ps,analysis_at,bc=job
    scopes=[];summaries=[];errors={}
    for p,v in ps.items():
        try:
            s,info=scan_scope(v,ps.get('D1'),h4=ps.get('H4'),analysis_at=analysis_at,broker_context=bc)
            scopes.append(s);summaries.append(info)
        except (ValueError,TypeError,KeyError,ArithmeticError) as e:
            errors[asset+'/'+p]=str(e) if re.fullmatch('[A-Z0-9_]+',str(e)) else type(e).__name__
    return scopes,summaries,errors


def _worker_offline():
    # Workers receive only already validated private data frames. They have
    # no Drive/market role and must never access network or credentials.
    import socket,os
    for name in ("GDT_TWELVE_API_KEY","GDT_DRIVE_OAUTH_JSON","GDT_RUNTIME_FILE_ID","GH_TOKEN","GITHUB_TOKEN"):
        os.environ.pop(name,None)
    def deny(*args,**kwargs):raise OSError('PERSONAL_CORE_WORKER_OFFLINE')
    socket.socket.connect=deny;socket.socket.connect_ex=deny
    socket.create_connection=deny;socket.getaddrinfo=deny


def _scan_jobs(jobs,workers):
    require(type(workers) is int and workers in (1,2),'PERSONAL_CORE_WORKERS')
    if workers==1:
        for job in jobs:yield _scan_asset(job)
        return
    # Bounded two independent process workers. The parent alone owns the
    # read transaction and validated input. FIFO guarantees original order;
    # unexpected process failure is explicit, never silently replayed.
    from concurrent.futures import ProcessPoolExecutor
    import multiprocessing
    with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('spawn'),initializer=_worker_offline) as ex:
        q=deque();it=iter(jobs)
        for _ in range(2):
            job=next(it,None)
            if job is not None:q.append(ex.submit(_scan_asset,job))
        while q:
            yield q.popleft().result()
            job=next(it,None)
            if job is not None:q.append(ex.submit(_scan_asset,job))



def _optional_formal_lanes(directory, assets, analysis_at, *, input_status=None, state_db=None,source_receipts=None):
    """Current B computation is already complete. Isolate errors in each
    optional formal analysis so an unavailable A/Attention cannot erase B.
    Exceptions are disclosed as status/type, never as successful proof or
    raw private values. KeyboardInterrupt/SystemExit still propagate.
    """
    from . import hybrid_personal_formal_v2 as formal
    from . import hybrid_personal_formal_a_board as a_board
    try:paths=formal.evaluate(directory,assets=assets,analysis_at=analysis_at,input_status=input_status)
    except Exception as exc:paths=formal._unknown('FORMAL_V2_RUNTIME_ERROR','FORMAL_V2_RUNTIME_ERROR:'+type(exc).__name__.upper())
    try:board=a_board.production_current(directory,assets=assets,analysis_at=analysis_at,state_db=state_db)
    except Exception as exc:board=a_board._unknown('FORMAL_A_RUNTIME_ERROR:'+type(exc).__name__.upper())
    attention={'coverage':'UNKNOWN','global_attention':[],'etf_attention':[],'verified_asset_count':0,
               'requested_input_asset_count':len(assets),'publication':'BLOCKED_PRIVATE_ONLY','formal_trade_eligible':None}
    if directory is not None:
        try:
            from src.production.integration.current_attention_producer import produce_private_current_attention
            attention=produce_private_current_attention(directory,assets=assets,analysis_at=analysis_at,state_db=state_db,
                       **({} if source_receipts is None else {'source_receipts':source_receipts}))
        except Exception as exc:attention['reason']='ATTENTION_RUNTIME_ERROR:'+type(exc).__name__.upper()
    return paths,board,attention

def _capture_formal_decision(directory,assets,actual_decision_at):
    """Capture the formal clock once at actual shared-core entry.

    A caller-supplied B cutoff can be intentionally historical (Mac backup,
    broker references, test/replay). Its equality to a stale review must
    never mint present authority. The independent review pin chooses the
    formal reference cutoff; the physical entry boundary determines whether
    that cutoff can even be considered for current verification.
    """
    from src.production.integration.formal_decision_clock import resolve,BLOCKED,FormalDecisionClock
    at=pd.Timestamp(actual_decision_at)
    try:return resolve(directory,assets=assets,analysis_at=at)
    except Exception:return FormalDecisionClock(BLOCKED,at,at,reason="FORMAL_DECISION_CLOCK_RUNTIME_ERROR")


def _formal_at_decision(directory,assets,analysis_at,*,input_status=None,state_db=None,_captured_clock=None):
    """One exact typed clock shared by formal lanes; historical is read-only.

    The production entry always supplies its own frozen clock captured before
    B computation. The explicit argument is internal (not a CLI/serialized
    qualification assertion), so retrospective B timestamps cannot alter it.
    """
    from src.production.integration.formal_decision_clock import CURRENT,HISTORY,FormalDecisionClock
    from src.production.integration.current_source_report_freshness import verify_registered_current_source_coverage,_summary,_row
    from . import hybrid_personal_formal_v2 as formal,hybrid_personal_formal_a_board as a_board
    clock=_captured_clock if _captured_clock is not None else _capture_formal_decision(directory,assets,analysis_at)
    require(type(clock)is FormalDecisionClock,'FORMAL_DECISION_CLOCK_TYPED')
    cut=clock.decision_at
    def unknown_source(reason,at):
        return _summary(tuple(assets),[_row(a,status=reason) for a in assets],at)
    def freshness(at,receipts):
        try:return verify_registered_current_source_coverage(directory,assets=assets,analysis_at=at,source_receipts=receipts)
        except Exception:return unknown_source('FORMAL_SOURCE_RUNTIME_ERROR',at)
    if clock.mode==CURRENT:
        source_receipts=[]
        paths,board,attention=_optional_formal_lanes(directory,assets,cut,input_status=input_status,state_db=state_db,source_receipts=source_receipts)
        return paths,board,attention,freshness(cut,source_receipts),clock.report(),None
    # Never invoke current inventory producer or Attention/checkpoint on an
    # earlier/ambiguous review. Current reports remain explicitly incomplete.
    reason=clock.mode
    paths=formal._unknown(reason)
    board=a_board._unknown(reason)
    attention={'coverage':'UNKNOWN','global_attention':[],'etf_attention':[],'verified_asset_count':0,
               'requested_input_asset_count':len(assets),'publication':'BLOCKED_PRIVATE_ONLY','formal_trade_eligible':None,'reason':reason}
    fresh=unknown_source(reason,clock.run_at)
    historical=None
    if clock.mode==HISTORY:
        source=freshness(cut,())
        # This result is *only* about the reviewed cutoff, not today.
        # Retain historical path calculations in a separate reference, not
        # the live formal execution/board/receipt/eligible-path counters.
        source_rows=source.get('per_asset',())
        verified=tuple(r['instrument_id'] for r in source_rows if r.get('source_authority_verified') is True)
        historical={'status':HISTORY,'decision_at_utc':cut.isoformat(),'actual_latest_market_verified':False,
                    'formal_trade_eligible':None,'current_checkpoint_written':False,'source_verified_asset_count':len(verified),
                    'historical_path_results':[]}
        if verified:
            try:
                result=formal.evaluate(directory,assets=verified,analysis_at=cut,input_status=input_status)
                for row in result.get('formal_path_results',()):
                    historical['historical_path_results'].append({
                        'status':HISTORY,'instrument_id':row['instrument_id'],'timeframe':row['timeframe'],
                        'path_id':row['path_id'],'decision_at':row['decision_at'],
                        'historical_net_RR':row['evidence'].get('formal_net_RR'),
                        'historical_RR_classification':row['evidence'].get('classification'),
                        'formal_trade_eligible':None})
            except Exception:
                historical['path_status']='FORMAL_HISTORICAL_REFERENCE_RUNTIME_ERROR'
    return paths,board,attention,fresh,clock.report(),historical

def run(root, assets, output, *, retained_pins=None,registered_expansion=None,reference_context=None,workers=1,analysis_at=None,broker_context=None,formal_v2_directory=None,formal_v2_input_status=None,formal_state_db=None,backup_reference_day=None,report_day=None,private_history_store=None):
    started=time.perf_counter()
    program_started_at=datetime.now(timezone.utc)
    if backup_reference_day is not None:
        from datetime import date
        require(isinstance(backup_reference_day,str) and date.fromisoformat(backup_reference_day).isoformat()==backup_reference_day,'PERSONAL_CORE_BACKUP_REFERENCE_DAY')
    root=owner._private_dir(Path(root));db=root/'current-product.sqlite';owner._private_file(db)
    model.verify_definition();scopes=[];summaries=[];errors={}
    analysis_at=analysis_at or datetime.now(timezone.utc)
    require(analysis_at.tzinfo is not None and analysis_at<=datetime.now(timezone.utc),'PERSONAL_CORE_ANALYSIS_CLOCK')
    history_source=None;history_inventory=None
    if private_history_store is None and backup_reference_day is not None:
        # Verified local private backup registry only; no network or new key.
        try:
            from src.collectors.hybrid_personal_history_lifecycle import BackupRegistrationStore
            from src.collectors.hybrid_personal_history_executor import REGISTRY
            stored=BackupRegistrationStore(root/'personal-quota.sqlite')
            if stored.names(REGISTRY)==[REGISTRY]:private_history_store=stored
        except (ValueError,OSError,sqlite3.Error):pass
    if private_history_store is not None:
        from .hybrid_personal_history_source import HistorySource
        history_inventory={}
        try:history_source=HistorySource(private_history_store,access_at=datetime.now(timezone.utc))
        except (ValueError,TypeError,KeyError,OSError):history_inventory['status']='HISTORY_REGISTRATION_BLOCKED'
    captured_formal_clock=_capture_formal_decision(formal_v2_directory,assets,program_started_at)
    require(type(workers)is int and workers in (1,2),'PERSONAL_CORE_WORKERS')
    from .hybrid_private_broker_context import load as broker_load
    bc=broker_context if broker_context is not None else broker_load(root,now=analysis_at)
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True))as c:
        c.execute('PRAGMA trusted_schema=OFF');c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
        require(c.execute('PRAGMA quick_check').fetchone()==('ok',),'DB_INTEGRITY')
        require(dict(c.execute('SELECT k,v FROM identity'))=={'schema':'GDT_HYBRID_PRIVATE_CUSTODY_V1','lane':'PRIVATE_CURRENT_PRODUCT','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'},'DB_IDENTITY')
        from src.collectors import hybrid_personal_crypto as crypto
        def jobs():
            for a in assets:
                ps={}
                for p in ('D1','H4'):
                    try:ps[p]=crypto.load_source(c,a,p,registered_expansion,analysis_at) if a in crypto.ASSETS else load_source(c,a,p,trusted_receipt_pins=None if retained_pins is None else retained_pins[(a,p)],analysis_at=analysis_at,registered_expansion=registered_expansion)
                    except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error)as e:errors[a+'/'+p]=str(e) if re.fullmatch('[A-Z0-9_]+',str(e))else type(e).__name__
                if history_source is not None:
                    from .hybrid_personal_history_source import inventory_from_path
                    try:history_inventory[a]=inventory_from_path(root/'personal-quota.sqlite',history_source,a,ps,analysis_at=analysis_at)
                    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error):history_inventory[a]={'status':'HISTORY_READ_BLOCKED'}
                # Never feed merged history into frozen V1 score/higher-context
                # or independent formal evidence interfaces.
                yield a,ps,analysis_at,bc
        for ss,ii,ee in _scan_jobs(jobs(),workers):
            scopes.extend(ss);summaries.extend(ii);errors.update(ee)
    require(bool(scopes),'NO_ADMITTED_SCOPE')
    scanned=time.perf_counter()
    built=paired._build(scopes+treasury_reference_scopes(reference_context),synthetic=False,model_definition_sha=model.DEFINITION_SHA256)
    if history_inventory is not None:built['private_history_inventory']={'scope':'PRIVATE_READ_ONLY_CONDITIONAL_HISTORY','current_target_years':7,'long_term_target_years':10,'formal_qualification':False,'assets':history_inventory}
    formal_gaps=formal_gap_summary(built['pair_rows'])
    from .hybrid_conditional_cost_capacity import summarize as summarize_cost_capacity
    formal_gaps['conditional_cost_capacity']=summarize_cost_capacity(x['detail'] for x in built['pair_rows'])
    tails=[i['cutoff_diagnostic'] for i in summaries]
    formal_gaps['market_tail']={'required_scopes':2*len(assets),'observed_scopes':len(tails),'nominal_latest_verified_scopes':sum(t.get('source_nominal_latest_verified') is True for t in tails),'requestable_cutoff_verified_scopes':sum(t.get('source_requestable_cutoff_verified') is True for t in tails),'nominal_status_counts':dict(Counter(t.get('nominal_status','UNKNOWN') for t in tails)),'unavailable_scope_count':2*len(assets)-len(tails),'actual_latest_market_verified':False}
    # Independently reviewed actual V2 request(s), if supplied, are executed
    # through the formal frozen path adapter, not ranked as B candidates.
    # Absence or rejected inputs cannot stop the ordinary private report.
    from . import hybrid_personal_formal_v2 as formal
    (formal_execution,current_a,attention,formal_fresh,formal_clock,as_of_reference)=_formal_at_decision(
        formal_v2_directory,assets,analysis_at,input_status=formal_v2_input_status,state_db=formal_state_db,_captured_clock=captured_formal_clock)
    formal_clock['program_started_at_utc']=program_started_at.isoformat()
    formal_clock['B_analysis_at_utc']=analysis_at.isoformat()
    formal_clock['report_generated_at_utc']=built['generated_at_utc']
    built['formal_decision_clock']=formal_clock
    built['safe_summary']['formal_decision_clock']={k:v for k,v in formal_clock.items() if k!='market_cutoffs_utc'}
    if as_of_reference is not None:
        built['formal_as_of_reference']=as_of_reference
    built['formal_source_current_freshness']=formal_fresh
    built['safe_summary']['formal_source_current_freshness']={k:formal_fresh[k] for k in
        ('status','requested_asset_count','verified_latest_asset_count','verified_legal_available_asset_count','actual_latest_market_verified')}
    formal_gaps['formal_source_current_freshness']=formal_fresh
    formal_execution['actual_latest_market_verified']=formal_fresh['actual_latest_market_verified']
    a_status=current_a.serialized()
    current_rr_count=current_a.diagnostics.get('actual_current_inventory_verified_rr_paths')
    formal_gaps['current_inventory_RR']={'verified_current_paths':current_rr_count,
        'status':'VERIFIED_CURRENT_INVENTORY_PATH_RESULTS' if current_rr_count else 'NO_VERIFIED_CURRENT_RR_EVIDENCE',
        'scope':'ACTUAL_INDEPENDENT_CURRENT_INVENTORY_ONLY'}
    # Preserve standalone path receipts and their counts unchanged. The daily
    # overall RR status must also reflect independently proven current
    # inventory paths even when the standalone path-packet summary is empty.
    overall_rr=('VERIFIED_CURRENT_INVENTORY_PATH_RESULTS' if current_rr_count else formal_execution['formal_net_RR'])
    formal_execution['formal_A_board_complete']=a_status['formal_A_board_complete']
    formal_execution['formal_market_inventory_complete']=a_status['formal_market_inventory_complete']
    if backup_reference_day is not None:
        built['report_source']={'mode':'MAC_OFFLINE_BACKUP_REFERENCE','backup_marker_day':backup_reference_day,'live_collection':False}
        built['safe_summary']['report_source']=built['report_source']
    built['formal_A_board']=a_status
    built['independent_attention']=attention
    built['safe_summary']['independent_attention']={k:attention.get(k) for k in ('coverage','verified_asset_count','requested_input_asset_count')}
    built['formal_v2_execution']=formal_execution
    built['safe_summary']['formal_v2_execution']=formal.safe_summary(formal_execution)
    built['safe_summary']['current_inventory_RR']=formal_gaps['current_inventory_RR']
    built['safe_summary']['formal_A_board']={p:{k:a_status['pools'][p][k] for k in ('status','displayed_assets','verified_assets','required_assets','target_assets','uncovered_target_assets') if k in a_status['pools'][p]} for p in ('global','etf')}
    formal_gaps['formal_v2_execution']=formal.safe_summary(formal_execution)
    formal_gaps['A_B_board_status']=paired.private_board_status(built,formal_board=current_a)
    scored=time.perf_counter()
    saved=paired._write(built,Path(output),formal_board=current_a);safe=saved['safe_summary']
    # Same selected rows; no second scan or ranking. The compact sidecar is
    # outside the complete original report and separately backed up.
    try:
        from .hybrid_private_daily_view import write_view
        daily_view=write_view(built,Path(output),analysis_at=analysis_at,report_receipt_sha256=saved['recovery_receipt_sha256'],report_day=report_day if backup_reference_day is None else backup_reference_day)
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError):
        daily_view={'status':'PRIVATE_VIEW_NOT_PREPARED'}
    written=time.perf_counter()
    metrics={'analysis_cutoff_utc':analysis_at.isoformat(),'workers':workers,'peak_child_process_RSS_bytes':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss*(1 if sys.platform=='darwin' else 1024),'scan_seconds':scanned-started,'score_rank_and_diagnostics_seconds':scored-scanned,'report_write_seconds':written-scored,'core_total_seconds':written-started,'peak_process_RSS_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=='darwin' else 1024),'source_sqlite_bytes':db.stat().st_size,'logical_report_bytes':sum(p.stat().st_size for p in Path(output).iterdir() if p.is_file())}
    return {'status':'PRIVATE_PERSONAL_REPORT_WRITTEN','scopes':summaries,'errors':errors,'total_candidates':safe['total_candidate_count'],'total_paired':safe['total_paired_count'],'displayed_assets_by_model':safe['displayed_assets_by_model'],'private_report_file_count':len(saved['file_receipt']['file_sha256']),'daily_view':daily_view,'private_report_receipt_sha256':saved['recovery_receipt_sha256'],'runtime_metrics':metrics,'formal_net_RR':overall_rr,'formal_gap_summary':formal_gaps,'actual_latest_market_verified':formal_fresh['actual_latest_market_verified'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
