"""Private Chinese report from explicit same-process candidate evidence.

The writer never calculates/re-scores candidates and never reads prices, source
databases, credentials or historical aggregate reports. Real input must come
from a trusted registered source reader, not arbitrary externally supplied JSON.
Synthetic fixture writers are explicitly isolated. Neither is a publisher.
"""
from __future__ import annotations
from datetime import datetime,timezone
from hashlib import sha256
from html import escape
import json,math,os,re
from pathlib import Path
import stat
from .hybrid_report_diagnostics import observation_inventory,build_diagnostics,describe_method_scope

ROOT=Path(__file__).resolve().parents[2]
PERIODS=('MN','W1','D1','H4')
METHODS=('PA','G1','G2','G3','G4','G5','G6')
METHOD_NAMES={'PA':'裸K线反转','G1':'支撑守位提前做多','G2':'阻力守位提前做空',
              'G3':'阻力上破首次支撑反应','G4':'支撑下破首次阻力反应',
              'G5':'阻力上破提前关注','G6':'支撑下破提前关注'}
COMPONENTS={'position':'关键位置','signal':'形态及策略质量','confluence':'多周期共振',
            'space':'参考空间/RR','attention':'Attention','freshness':'时效'}
STATUSES={'COMPUTED','NOT_RUN','BLOCKED','UNKNOWN','FAILED','PARTIAL'}
PRIVATE='PRIVATE_CURRENT_PRODUCT'
SYNTH='SYNTHETIC_ONLY'


def _require(cond,code):
    if not cond:raise ValueError(code)


def _aware(x):
    d=datetime.fromisoformat(x)
    _require(d.tzinfo is not None,'REPORT_AWARE_CLOCK')
    return d.astimezone(timezone.utc)


def _score(v):
    _require(type(v) in (int,float) and math.isfinite(v) and 0<=v<=100,'REPORT_SCORE_BOUNDS')
    return v


def _text(v):
    return 'UNKNOWN（未证）' if v is None else str(v)


def _json(v):
    return (json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()


def _roster(synthetic,fixture_roster=None):
    if synthetic:
        _require(isinstance(fixture_roster,list) and fixture_roster,'REPORT_SYNTHETIC_ROSTER')
        rows=fixture_roster
        _require(all(r['instrument_id'].startswith('SYNTHETIC_') for r in rows),'REPORT_SYNTHETIC_ASSET')
    else:
        _require(fixture_roster is None,'REPORT_ACTUAL_ROSTER_OVERRIDE')
        cfg=json.loads((ROOT/'config/production_instruments.json').read_text())
        rows=[r for r in cfg['instruments'] if r['pool'] in ('global','etf')]
        _require(sum(x['pool']=='global' for x in rows)==37 and sum(x['pool']=='etf' for x in rows)==24,'REPORT_CORE_ROSTER')
    out={}
    for r in rows:
        ident=r['instrument_id'];_require(ident not in out and r['pool'] in ('global','etf'),'REPORT_ROSTER_IDENTITY')
        out[ident]={'instrument_id':ident,'symbol':r['symbol'],'name':r['name'],'pool':r['pool']}
    return out


def build(scopes,*,synthetic,fixture_roster=None,now=None):
    """Normalize bounded explicit per-scope scores, preserving all unknowns."""
    roster=_roster(synthetic,fixture_roster);lane=SYNTH if synthetic else PRIVATE
    now=datetime.now(timezone.utc) if now is None else now
    _require(now.tzinfo is not None,'REPORT_CLOCK')
    byscope={}; candidates=[]; ids=set()
    for s in scopes:
        _require(s.get('lane')==lane and s.get('M5')=='LOCKED' and s.get('publication')=='BLOCKED_PRIVATE_ONLY','REPORT_SCOPE_LANE')
        ident=s['instrument_id'];period=s['period'];key=(ident,period)
        _require(ident in roster and period in PERIODS and key not in byscope,'REPORT_SCOPE_ID')
        a=roster[ident]
        _require(s['symbol']==a['symbol'] and s['pool']==a['pool'],'REPORT_SCOPE_ROSTER_MISMATCH')
        st=s['strategy_status'];_require(set(st)==set(METHODS) and all(v in STATUSES for v in st.values()),'REPORT_SCOPE_STATUS')
        if not synthetic and any(x=='COMPUTED' for x in st.values()):
            _require(s.get('actual_capture_at') is not None and s.get('source') is not None,'REPORT_CAPTURE_REQUIRED')
        capture=s.get('actual_capture_at')
        if capture is not None:
            _require(_aware(capture)<=now,'REPORT_FUTURE_CAPTURE')
        if synthetic:_require(capture is None,'REPORT_SYNTHETIC_ACTUAL_CAPTURE')
        byscope[key]={**a,'period':period,'source':s.get('source'),'actual_capture_at':capture,
                      'last_market_label':s.get('last_market_label'),'strategy_status':dict(st),
                      'scope_reason':s.get('scope_reason'),'observation_inventory':s.get('observation_inventory'),
                      'source_frame_sha256':s.get('source_frame_sha256'),'method_scope':describe_method_scope(s.get('observation_inventory'),period=period,method_scope=s.get('method_scope','HORIZONTAL_ONLY_CURRENT_MODEL')) if 'COMPUTED' in st.values() else 'NOT_RUN'}
        for c in s['candidates']:
            strategy=c['strategy'];ident2=c['candidate_id']
            _require(strategy in METHODS and st[strategy]=='COMPUTED','REPORT_CANDIDATE_UNRUN')
            _require(type(ident2) is str and ident2 and (ident,ident2) not in ids,'REPORT_CANDIDATE_DUPLICATE');ids.add((ident,ident2))
            _require(c['direction'] in ('long','short'),'REPORT_CANDIDATE_DIRECTION')
            low,high=_score(c['score_lower']),_score(c['score_upper']);_require(low<=high,'REPORT_CANDIDATE_BOUNDS')
            blocked=c['blocked_reasons'];_require(isinstance(blocked,(list,tuple)) and all(type(x) is str for x in blocked),'REPORT_CANDIDATE_BLOCK')
            threshold=60 if strategy in ('G5','G6') else 70
            # Explicit evidence only: no deriving score or inferred prices.
            v={**a,'period':period,'candidate_id':ident2,'physical_id':c.get('physical_id'),'structure_id':c.get('structure_id'),'snapshot_id':c.get('snapshot_id'),'strategy':strategy,'strategy_name':METHOD_NAMES[strategy],
               'direction':c['direction'],'score_lower':low,'score_upper':high,
               'threshold':threshold,'eligible':not blocked and low>=threshold,'blocked_reasons':list(blocked),
               'source':s.get('source'),'actual_capture_at':capture,'last_market_label':s.get('last_market_label'),'scope_reason':s.get('scope_reason'),
               'position_type':c.get('position_type'),'origin_period':c.get('origin_period'),
               'phase':c.get('phase'),'reference_entry':c.get('reference_entry'),'protection':c.get('protection'),
               'target':c.get('target'),'reference_RR':c.get('reference_RR'),'components':c.get('components'),
               'structure_evidence':c.get('structure_evidence'),'unknown_conditions':c.get('unknown_conditions'),
               'risk_notes':c.get('risk_notes'),'reference_current_close':c.get('reference_current_close'),
               'layout_geometry_bounds':c.get('layout_geometry_bounds'),'protective_structure_edge':c.get('protective_structure_edge'),
               'conditional_model_protection':c.get('conditional_model_protection'),'price_basis':c.get('price_basis'),
               'conditional_local_evidence':c.get('conditional_local_evidence'),
               'formal_trade_qualification':None}
            candidates.append(v)
    coverage=[];boards={'global':[],'etf':[]};pool_state={}
    for a in roster.values():
        for period in PERIODS:
            key=(a['instrument_id'],period)
            coverage.append(byscope.get(key,{**a,'period':period,'source':None,'actual_capture_at':None,
                                               'last_market_label':None,'strategy_status':dict.fromkeys(METHODS,'NOT_RUN'),'scope_reason':'SCOPE_NOT_REQUESTED','observation_inventory':None,'source_frame_sha256':None}))
    for pool in boards:
        active=[r for r in candidates if r['pool']==pool and not r['blocked_reasons']]
        groups={}
        for c in active:groups.setdefault(c['instrument_id'],[]).append(c)
        eligible=[]
        for group in groups.values():
            chosen=sorted((r for r in group if r['eligible']),key=lambda r:(-r['score_lower'],r['candidate_id']))
            if not chosen:continue
            best=dict(chosen[0]);best['direction_conflict']=len({x['direction'] for x in group})>1
            best['other_observations']=[x for x in sorted(group,key=lambda r:(-r['score_lower'],r['candidate_id'])) if x['candidate_id']!=best['candidate_id']]
            eligible.append(best)
        boards[pool]=sorted(eligible,key=lambda r:(-r['score_lower'],r['instrument_id'],r['candidate_id']))[:10]
        cc=[x for x in coverage if x['pool']==pool]
        expected=len(cc)*len(METHODS)
        done=sum(v=='COMPUTED' for z in cc for v in z['strategy_status'].values())
        pool_state[pool]={'computed_strategy_cells':done,'expected_strategy_cells':expected,
                          'asset_count':len({z['instrument_id'] for z in cc}),
                          'reportable_assets':len(eligible),'displayed_assets':len(boards[pool]),
                          'coverage':'COMPLETE_NOMINAL_CELLS_LIMITED_METHODS' if done==expected else ('PARTIAL' if done else 'NOT_RUN'),
                          'ranking_status':'LIMITED_METHODS_ONLY' if done==expected else ('PARTIAL_SCOPE_ONLY' if done else 'NOT_RUN')}
    return {'schema':'GDT_HYBRID_PRIVATE_REPORT_V1','lane':lane,'M5':'LOCKED',
            'report_generated_at_utc':now.astimezone(timezone.utc).isoformat(),'actual_0830':'NOT_RUN',
            'report_writer_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
            'publication':'BLOCKED_PRIVATE_ONLY','formal_trade_qualification':None,'method_scope':';'.join(sorted({v for x in byscope.values() for v in x['method_scope'].split(';') if v and v!='NOT_RUN'})) or 'NOT_RUN','pool_status':pool_state,
            'boards':boards,'coverage':coverage,'candidate_count':len(candidates),
            'score_diagnostics':build_diagnostics(coverage,candidates),
            'opportunity_event_index':[{k:r[k] for k in ('instrument_id','pool','period','candidate_id','physical_id','structure_id','snapshot_id',
                'strategy','direction','phase','score_lower','score_upper','threshold','eligible','actual_capture_at','last_market_label')}
                |{'cross_capture_identity':'UNKNOWN_NOT_LINKED','hard_blocked':bool(r['blocked_reasons'])} for r in candidates]}


def _scope_from_owner(result,*,synthetic=False,personal_expansion=False,crypto_source=False):
    """Same-process owner output; never fabricated from aggregates."""
    from collections import Counter
    from src.collectors import hybrid_twelve_owner as owner, hybrid_twelve_current as intake
    lane=SYNTH if synthetic else PRIVATE
    source='SYNTHETIC_FIXTURE' if synthetic else intake.PROVIDER
    _require(result['schema']=='GDT_HYBRID_OWNER_CURRENT_SCAN_V1' and result['lane']==lane and result['actual_market'] is (not synthetic)
             and result['publication']=='BLOCKED_PRIVATE_ONLY' and result['M5']=='LOCKED','REPORT_ACTUAL_OWNER_LANE')
    asset=result['roster_asset_id'];period=result['period'];roster=_roster(False)
    from src.collectors import hybrid_personal_crypto as crypto
    if crypto_source:
        _require(crypto_source is True and not synthetic and not personal_expansion and asset in crypto.ASSETS and period in ('D1','H4'),'REPORT_CRYPTO_SOURCE_SCOPE')
        source=crypto.CLOCK
    weekly=(synthetic is True and period=='W1'); monthly=(synthetic is True and period=='MN')
    from src.collectors.hybrid_personal_expansion_rights import ASSETS as expansion_assets
    registered=asset in intake.ASSETS or (personal_expansion is True and not synthetic and asset in expansion_assets) or (crypto_source is True and asset in crypto.ASSETS)
    _require(registered and asset in roster and (period in intake.MINIMUM or weekly or monthly),'REPORT_REGISTERED_ASSET')
    if weekly:
        ws=result.get('weekly_independent')
        _require(type(ws)is dict and ws.get('lane')=='SYNTHETIC_ONLY' and ws.get('execution_period')=='W1'
                 and ws.get('M5')=='LOCKED' and ws.get('formal') is None and ws.get('position_scope') in ('HORIZONTAL_ONLY','HORIZONTAL_AND_NESTED_DYNAMIC'),
                 'REPORT_WEEKLY_SYNTHETIC_SCOPE')
    if monthly:
        ms=result.get('monthly_independent')
        _require(type(ms)is dict and ms.get('lane')=='SYNTHETIC_ONLY' and ms.get('execution_period')=='MN'
                 and ms.get('M5')=='LOCKED' and ms.get('formal') is None and ms.get('position_scope')=='HORIZONTAL_ONLY',
                 'REPORT_MONTHLY_SYNTHETIC_SCOPE')
    info=roster[asset]
    if synthetic:
        synthetic_id='SYNTHETIC_OWNER_'+intake.ASSETS[asset].replace('/','')
        info={'instrument_id':synthetic_id,'symbol':synthetic_id,'pool':'global','name':'固定合成持有者测试'}
    hand=result['candidate_details'];details=hand['candidates']
    _require(hand['schema']=='GDT_PRIVATE_CANDIDATE_HANDOFF_V1' and hand['lane']==lane and hand['M5']=='LOCKED'
             and hand['publication']=='BLOCKED_PRIVATE_ONLY' and owner._digest(details)==hand['candidate_details_sha256'],'REPORT_HANDOFF_BINDING')
    status=dict.fromkeys(METHODS,'NOT_RUN');counts=Counter()
    branches=result['branches'];errors=result['branch_errors']
    for branch,methods in (('PA_G12',METHODS[:3]),('G3456',METHODS[3:])):
        if branch in errors:
            status.update(dict.fromkeys(methods,'FAILED'));continue
        if branch not in branches:continue
        b=branches[branch];_require(b['lane']==lane and b['M5']=='LOCKED' and b['period']==period,'REPORT_BRANCH_BINDING')
        scores=b['strategy_results'] if branch=='PA_G12' else b['scores']
        for m in methods:
            v=scores[m]
            if isinstance(v,str) and v.startswith('NOT_RUN'):continue
            _require(isinstance(v,dict) and type(v['count']) is int and v['count']>=0,'REPORT_BRANCH_COUNT')
            if branch=='G3456' and v.get('status','').startswith('NOT_RUN'):
                _require(v['count']==0,'REPORT_UNRUN_WITH_COUNT');continue
            status[m]='COMPUTED';counts[m]=v['count']
    _require(Counter(x['strategy'] for x in details)==+counts,'REPORT_HANDOFF_COUNT_PARITY')
    cap=result['actual_capture_at'];market=result['current_market_label'];converted=[];physical=set()
    for e in details:
        _require(e['schema']=='GDT_PRIVATE_CANDIDATE_EVIDENCE_V1' and e['lane']==lane and e['M5']=='LOCKED'
                 and e['publication']=='BLOCKED_PRIVATE_ONLY' and e['roster_asset_id']==asset
                 and e['symbol'].replace('/','')==info['symbol'].replace('/','') and e['pool']==info['pool']
                 and e['execution_period']==period and e['source']==source and e['actual_capture_at']==cap
                 and e['current_market_label']==market and e['actual_order'] is False and e['formal_trade_eligible'] is None,'REPORT_CANDIDATE_HANDOFF_BINDING')
        if weekly:
            from .hybrid_math import digest
            wr=e.get('weekly_independent_receipt')
            _require(type(wr)is dict and wr.get('schema')=='GDT_W1_INDEPENDENT_PA_V1'
                and wr.get('actual_provider_admitted') is False and wr.get('formal') is None
                and wr.get('derived_weekly_sha256')==hand['source_frame_sha256']
                and wr.get('source_daily_frame_sha256')==ws.get('source_daily_frame_sha256')
                and wr.get('receipt_sha256')==digest({k:v for k,v in wr.items()if k!='receipt_sha256'})
                and e['strategy']=='PA','REPORT_WEEKLY_PA_EVIDENCE')
            if 'monthly_background' in ws or 'weekly_monthly_context' in e:
                from .hybrid_weekly_independent_pa import verify_monthly_candidate_context
                _require('monthly_background' in ws and verify_monthly_candidate_context(e,ws['monthly_background']),
                         'REPORT_WEEKLY_MONTHLY_BACKGROUND')
            if e['position_type']!='horizontal':
                method=e['position_type']
                _require(ws['position_scope']=='HORIZONTAL_AND_NESTED_DYNAMIC'
                    and method in ('trendline','channel') and wr.get('position_method')==method
                    and wr.get('model_identity')==wr.get('identity')
                    and wr.get('prior_role',{}).get('model_identity')==wr.get('identity')
                    and wr.get('current_role',{}).get('model_identity')==wr.get('identity')
                    and wr.get('current_role',{}).get('model')==e.get('projection_model')
                    and wr.get('current_role',{}).get('completed_end')==e.get('projection_at')
                    and digest(wr['prior_role'])==e.get('prior_role_proof_id')
                    and digest(wr['current_role'])==e.get('current_role_proof_id')
                    and type(wr.get('signal_projected_bounds')) is list and bool(wr['signal_projected_bounds'])
                    and tuple(wr['signal_projected_bounds'][-1])==tuple(e['layout_geometry_bounds']),
                    'REPORT_WEEKLY_DYNAMIC_PA_EVIDENCE')
        if monthly:
            from .hybrid_math import digest
            from .hybrid_conditional_plan import build as build_plan
            mr=e.get('monthly_independent_receipt')
            _require(type(mr)is dict and mr.get('schema')=='GDT_MN_INDEPENDENT_PA_V1'
                and mr.get('actual_provider_admitted') is False and mr.get('formal') is None and mr.get('M5')=='LOCKED'
                and mr.get('derived_monthly_sha256')==hand['source_frame_sha256']==ms.get('derived_monthly_sha256')
                and mr.get('source_daily_frame_sha256')==ms.get('source_daily_frame_sha256')
                and mr.get('source_receipts_sha256')==ms.get('source_receipts_sha256')
                and mr.get('receipt_sha256')==digest({k:v for k,v in mr.items()if k!='receipt_sha256'})
                and e['strategy']=='PA' and e['position_type']=='horizontal' and e['origin_period']=='MN'
                and e['reference_RR'] is None and e['target'] is None
                and mr.get('known_horizontal_role_subset_count')==ms.get('known_current_horizontal_roles')
                and mr.get('known_local_obstacle_sha256')==digest(e['conditional_reference']['nearest_known_local_obstacle'])
                and e['conditional_plan']==build_plan(e)
                and mr.get('conditional_plan_sha256')==e['conditional_plan']['plan_sha256'],
                'REPORT_MONTHLY_PA_EVIDENCE')
            from .hybrid_monthly_independent_pa import verify_path_reference
            try:
                _require(verify_path_reference(e,ms,hand['source_frame_sha256']),'REPORT_MONTHLY_PATH_REFERENCE')
            except (ValueError,TypeError,KeyError,IndexError) as exc:
                raise ValueError('REPORT_MONTHLY_PATH_REFERENCE') from exc

        if weekly and e.get('weekly_known_role_path_reference') is not None:
            from .hybrid_conditional_plan import build as build_plan
            from src.production.costs import gross_rr
            wk=e['weekly_known_role_path_reference'];plan=e['conditional_plan']
            _require(type(wk)is dict and wk.get('schema')=='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1'
                and wk.get('geometry_scope')=='W1_EXACT_COMPLETED_WEEK_KNOWN_ROLE_SUBSET_ONLY'
                and wk.get('raw_geometry_universe_complete') is False and wk.get('unknown_nearer_possible') is True
                and wk.get('actual_fill') is None and wk.get('net_RR') is None
                and wk.get('global_first_obstacle') is None and wk.get('formal_trade_eligible') is None
                and wk.get('score_authority') is False
                and wk.get('source_frame_sha256')==hand['source_frame_sha256']
                and wk.get('weekly_current_role_receipt_sha256')==wr['receipt_sha256']
                and wk.get('candidate_id')==e['candidate_id'] and wk.get('snapshot_id')==e['snapshot_id']
                and plan==build_plan(e) and wk.get('plan_sha256')==plan['plan_sha256']
                and wk.get('reference_sha256')==digest({k:v for k,v in wk.items()if k!='reference_sha256'}),
                'REPORT_WEEKLY_REFERENCE_SCOPE')
            rp=plan['reference_entry_paths'];paths=wk.get('paths')
            _require(type(paths)is list and len(paths)==len(rp)
                     and [p['path']for p in paths]==[p['path']for p in rp],
                     'REPORT_WEEKLY_REFERENCE_PATHS')
            for p,q in zip(paths,rp):
                _require(p['reference_entry']==q['reference_price']
                    and p['reference_stop']==plan['conditional_model_protection']
                    and p['risk_distance']==q['conditional_risk_distance'],
                    'REPORT_WEEKLY_REFERENCE_PATH_RISK')
                target=p['known_subset_buffered_target'];rr=p['gross_scenario_RR']
                if p['status']=='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED':
                    _require(target is not None and rr is not None
                        and p.get('nearest_role_proof_id') is not None
                        and rr==gross_rr(p['reference_entry'],p['reference_stop'],target,e['direction']),
                        'REPORT_WEEKLY_REFERENCE_SCENARIO')
                else:
                    _require(target is None and rr is None,'REPORT_WEEKLY_REFERENCE_UNKNOWN_NOT_TARGET')
            from .hybrid_weekly_independent_pa import verify_path_reference
            try:
                _require(verify_path_reference(e,hand['source_frame_sha256']),'REPORT_WEEKLY_PATH_REFERENCE')
            except (ValueError,TypeError,KeyError,IndexError) as exc:
                raise ValueError('REPORT_WEEKLY_PATH_REFERENCE') from exc
        if period in ('D1','H4') and e.get('known_seven_path_reference') is not None:
            from .hybrid_known_seven_path_reference import verify_owner_reference
            try:
                _require(verify_owner_reference(e,hand.get('known_path_inventory_receipt'),hand['source_frame_sha256']),
                         'REPORT_SEVEN_PATH_REPLAY')
            except (ValueError,TypeError,KeyError,IndexError) as exc:
                raise ValueError('REPORT_SEVEN_PATH_REPLAY') from exc
        if period in ('D1','H4') and (e.get('higher_obstacle_diagnostic')or{}).get('known_combined_layout_paths') is not None:
            from .hybrid_higher_obstacles import verify_owner_higher_reference
            try:
                _require(verify_owner_higher_reference(e,hand.get('known_higher_path_inventory_receipt'),hand['source_frame_sha256'],synthetic=synthetic),
                         'REPORT_HIGHER_PATH_REPLAY')
            except (ValueError,TypeError,KeyError,IndexError) as exc:
                raise ValueError('REPORT_HIGHER_PATH_REPLAY') from exc
        # Same A+B phase cannot have duplicate physical identity in one scope.
        _require(e['physical_id'] not in physical,'REPORT_PHYSICAL_ID_DUPLICATE');physical.add(e['physical_id'])
        _require(e['display_threshold']==(60 if e['strategy'] in ('G5','G6') else 70)
                 and e['display_eligible'] is (not e['blocked_reasons'] and e['score_lower']>=e['display_threshold']),'REPORT_HANDOFF_SCORE_PARITY')
        if crypto_source and e['direction']!='long':continue
        converted.append({**e,'reference_entry':e['actual_entry'],'protection':e['actual_stop'],
                          'structure_evidence':{k:e.get(k) for k in ('original_role','current_role_verified','pattern','formation_clock_basis','A_nominal_observation','B_nominal_observation','C_nominal_observation','D_nominal_observation','prior_role_proof_id','current_role_proof_id','projection_model')},
                          'unknown_conditions':{'historical_actual_known_at':e['historical_actual_known_at'],'actual_age':e['actual_age']},
                          'risk_notes':e['risk']})
    return {**info,'period':period,'lane':lane,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
            'strategy_status':status,'actual_capture_at':cap,'source':source,'last_market_label':market,'candidates':converted,
            'scope_reason':('AS_OF_LAST_OBSERVED_NOT_LATEST; 申请截至2026-12-25，实际截至2026-12-24；缺日原因UNKNOWN；时效UNKNOWN，不证明最新行情'
                            if result.get('cutoff_diagnostic',{}).get('status')=='AS_OF_LAST_OBSERVED_NOT_LATEST' else None),
            'method_scope':branches.get('PA_G12',{}).get('source_scope','HORIZONTAL_ONLY_CURRENT_MODEL'),
            'source_frame_sha256':hand['source_frame_sha256'],'observation_inventory':observation_inventory(branches,result.get('role_inventory'))}

def write_registered_scope(runtime_id,asset,period,output):
    """Only authenticated runtime reader can supply actual report detail."""
    _output_parent(output)
    from .hybrid_owner_scan import run_registered_current
    data=run_registered_current(runtime_id,asset,period,return_private_details=True)
    s=_scope_from_owner(data)
    return write(build([s],synthetic=False),output)

def _validate_batch_scopes(scopes,*,synthetic=False):
    from src.collectors import hybrid_twelve_current as intake
    periods=set(PERIODS) if synthetic is True else set(intake.MINIMUM)
    _require(isinstance(scopes,(tuple,list)) and 1<=len(scopes)<=len(intake.ASSETS)*len(periods),'REPORT_BATCH_SCOPE_SIZE')
    out=[]
    for item in scopes:
        _require(isinstance(item,(tuple,list)) and len(item)==2,'REPORT_BATCH_SCOPE_FORMAT')
        asset,period=item
        _require(asset in intake.ASSETS and period in periods,'REPORT_BATCH_SCOPE_NOT_REGISTERED')
        _require((asset,period) not in out,'REPORT_BATCH_SCOPE_DUPLICATE')
        out.append((asset,period))
    return tuple(out)


def _batch_info(asset,synthetic):
    from src.collectors import hybrid_twelve_current as intake
    if not synthetic:return _roster(False)[asset]
    ident='SYNTHETIC_OWNER_'+intake.ASSETS[asset].replace('/','')
    return {'instrument_id':ident,'symbol':ident,'pool':'global','name':'固定合成持有者测试'}


def _failure_scope(asset,period,exc,*,synthetic):
    # Only short static error codes, never raw exceptions/provider response.
    raw=str(exc)
    code=raw if re.fullmatch('(?:CURRENT_OWNER|REPORT|OWNER)_[A-Z0-9_]{1,80}',raw) else type(exc).__name__
    unavailable={'CURRENT_OWNER_CAPTURE_MISSING','CURRENT_OWNER_DB_BUSY','CURRENT_OWNER_LATEST250_INSUFFICIENT',
                 'CURRENT_OWNER_LATEST_LABEL_INVALID','CURRENT_OWNER_CURRENT_CUTOFF_REJECTED'}
    disposition='BLOCKED' if isinstance(exc,(PermissionError,FileNotFoundError)) or code in unavailable else 'FAILED'
    return {**_batch_info(asset,synthetic),'period':period,'lane':SYNTH if synthetic else PRIVATE,
            'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','source':None,'actual_capture_at':None,
            'last_market_label':None,'strategy_status':dict.fromkeys(METHODS,disposition),'scope_reason':code,'candidates':[]}


def _batch(scopes,reader,output,*,synthetic):
    """Private same-process dispatcher; reader selected by outer lane, not CLI."""
    requested=_validate_batch_scopes(scopes,synthetic=synthetic);_output_parent(output)
    t0=datetime.now(timezone.utc);records=[];outcomes=[]
    for a,period in requested:
        try:
            result=reader(a,period)
            rec=_scope_from_owner(result,synthetic=synthetic)
            _require(rec['instrument_id']==_batch_info(a,synthetic)['instrument_id'] and rec['period']==period,'REPORT_BATCH_OWNER_SCOPE_MISMATCH')
            disposition='CALCULATED_LIMITED_SCOPE' if 'COMPUTED' in rec['strategy_status'].values() else 'NO_COMPUTED_SCOPE'
        except Exception as exc:
            rec=_failure_scope(a,period,exc,synthetic=synthetic)
            disposition=next(iter(rec['strategy_status'].values()))
        records.append(rec)
        outcomes.append({'asset':rec['instrument_id'],'period':period,'status':disposition,
                         'reason':rec.get('scope_reason'),'strategy_status':rec['strategy_status']})
    fixture_roster=None
    if synthetic:
        fixture_roster=list({r['instrument_id']:_batch_info(a,True) for r,(a,_) in zip(records,requested)}.values())
        fixture_roster.append({'instrument_id':'SYNTHETIC_UNRUN_ETF','symbol':'SYNTHETIC_UNRUN_ETF','name':'未运行模拟ETF','pool':'etf'})
    t1=datetime.now(timezone.utc)
    d=build(records,synthetic=synthetic,fixture_roster=fixture_roster,now=t1)
    d['batch']={'started_at_utc':t0.isoformat(),'completed_scope_reads_at_utc':t1.isoformat(),
                'requested_scope_count':len(requested),'outcomes':outcomes,'new_provider_requests':0}
    receipt=write(d,output)
    return {'schema':'GDT_HYBRID_BATCH_RECEIPT_V1',
            'status':'PRIVATE_BATCH_LIMITED_REPORT_WRITTEN' if any(x['status']=='CALCULATED_LIMITED_SCOPE' for x in outcomes) else 'PRIVATE_BATCH_BLOCKED_REPORT_WRITTEN',
            'lane':d['lane'],'requested_scope_count':len(requested),'outcomes':outcomes,
            'pool_status':d['pool_status'],'file_receipt':receipt,'requests':0,'actual_0830':'NOT_RUN','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}


def write_registered_batch(runtime_id,scopes,output):
    from src.collectors import hybrid_twelve_owner as owner
    requested=_validate_batch_scopes(scopes)
    if runtime_id not in owner._RUNTIME_FACTORIES:raise PermissionError('CURRENT_OWNER_RUNTIME_NOT_REGISTERED')
    from .hybrid_owner_scan import run_registered_current
    return _batch(requested,lambda a,p:run_registered_current(runtime_id,a,p,return_private_details=True),output,synthetic=False)


def write_synthetic_owner_batch(root,scopes,output):
    from .hybrid_owner_scan import (run_synthetic_owner,run_synthetic_weekly_owner,
                                    run_synthetic_monthly_owner)
    def read(a,p):
        if p=='MN': return run_synthetic_monthly_owner(root,a,return_private_details=True)
        if p=='W1': return run_synthetic_weekly_owner(root,a,return_private_details=True)
        return run_synthetic_owner(root,a,p,return_private_details=True)
    return _batch(scopes,read,output,synthetic=True)

def render(d):
    esc=lambda x:escape(_text(x))
    title='全球关键位置雷达 — '+('合成工程演示（不是实际市场）' if d['lane']==SYNTH else '私人当前限定范围机会分析')
    h=['<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>'+esc(title)+'</title></head><body>',
       '<h1>'+esc(title)+'</h1>','<p>生成时钟（UTC）：'+esc(d['report_generated_at_utc'])+
       '；实际08:30独立发布：NOT_RUN。非正式交易资格；所有未知均未补分。无下单、无公开发布。</p>',
       '<p>实际计算方法范围：'+esc(d.get('method_scope'))+'；非完整七类位置验收。</p>']
    if d.get('merged_existing_private_reports'):
        m=d['merged_existing_private_reports']
        h+=['<p>独立采集报告合并（不是同一次采集）：'+esc(m.get('sources'))+'。原始截止时点保留；没有行情、策略或排名重算。未展示的完整候选明细未保存在原报告，保留已存事件索引及评分统计，不补造。</p>']
    if d.get('method_scope_correction'):
        h+=['<p>仅更正方法范围及观察统计标签（未重算行情、策略或排名）；更正UTC '+esc(d['method_scope_correction'].get('corrected_at_utc'))+'。原报告生成时间保持不变。</p>']
    if d.get('batch'):
        h+=['<p>批次启动 '+esc(d['batch']['started_at_utc'])+'；逐范围读取完成 '+esc(d['batch']['completed_scope_reads_at_utc'])+'；新供应商请求0。各范围时钟独立披露，不假定同步或完整扫描。</p>']
    for pool,zh in (('global','全球市场'),('etf','ETF')):
        p=d['pool_status'][pool];h+=['<h2>'+zh+'</h2><p>覆盖：'+esc(p['coverage'])+'，已计算策略格 '+esc(p['computed_strategy_cells'])+'/'+esc(p['expected_strategy_cells'])+
          '；显示 '+esc(p['displayed_assets'])+'个资产；'+esc(p['ranking_status'])+'。</p>']
        if not d['boards'][pool]:
            h+=['<p>'+('已计算范围未展示候选，缺失范围未知；不代表市场没有机会。')+'</p>']
        if d['boards'][pool]:
            cols=('资产','策略编号及名称','关键位置周期','方向','可靠评分','参考RR','机会状态')
            h+=['<table border="1"><tr>'+''.join('<th>'+x+'</th>' for x in cols)+'</tr>']
            for item in d['boards'][pool]:
                vals=(item['symbol'],item['strategy']+' '+item['strategy_name'],item['origin_period'],
                      'CONFLICT' if item['direction_conflict'] else item['direction'],item['score_lower'],
                      item['reference_RR'],item['phase'])
                h+=['<tr>'+''.join('<td>'+esc(v)+'</td>' for v in vals)+'</tr>']
            h+=['</table>']
        for r in d['boards'][pool]:
            h+=['<h3>'+esc(r['symbol'])+' '+esc(r['name'])+' — '+esc(r['strategy'])+' '+esc(r['strategy_name'])+'</h3>',
                '<p>方向 '+esc(r['direction'])+('（存在方向冲突）' if r['direction_conflict'] else '')+
                '；可靠分数 '+esc(r['score_lower'])+'；可能上界 '+esc(r['score_upper'])+'；门槛 '+esc(r['threshold'])+'。</p>']
            pairs={'执行周期':r['period'],'关键位置类型':r['position_type'],'位置来源周期':r['origin_period'],
                   '机会阶段':r['phase'],'来源':r['source'],'行情实际获取时钟':r['actual_capture_at'],
                   '实际行情截止标签':r['last_market_label'],'行情时效说明':r.get('scope_reason'),'结构证据':r['structure_evidence'],
                   '尚未成立/证据未知':r['unknown_conditions'],'当前参考价（非成交）':r['reference_current_close'],'参考布局几何区域（非成交入场）':r['layout_geometry_bounds'],'实际入场':r['reference_entry'],'保护侧结构边界':r['protective_structure_edge'],'条件模型保护（非实际止损）':r['conditional_model_protection'],'实际止损':r['protection'],'报价及空间口径':r['price_basis'],'局部Attention/首障碍诊断（非目标证明）':r['conditional_local_evidence'],
                   '参考目标':r['target'],'参考RR':r['reference_RR'],'评分构成':r['components'],'主要风险':r['risk_notes']}
            h+=['<dl>'+''.join('<dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd>' for k,v in pairs.items())+'</dl>']
            if r['other_observations']:
                h+=['<p>其他已观察策略（含低于展示门槛）：'+esc([(x['strategy'],x['period'],x['score_lower'],x['direction']) for x in r['other_observations']])+'</p>']
    h+=['<h2>覆盖详情</h2><table border="1"><tr><th>资产</th><th>周期</th><th>来源</th><th>获取时间UTC</th><th>实际行情截止标签</th><th>范围及限制</th>'+''.join('<th>'+x+'</th>' for x in METHODS)+'</tr>']
    for c in d['coverage']:
        h+=['<tr><td>'+esc(c['symbol'])+'</td><td>'+esc(c['period'])+'</td><td>'+esc(c['source'])+'</td><td>'+esc(c['actual_capture_at'])+'</td><td>'+esc(c.get('last_market_label'))+'</td><td>'+esc(c.get('scope_reason'))+'</td>'+
            ''.join('<td>'+esc(c['strategy_status'][m])+'</td>' for m in METHODS)+'</tr>']
    h+=['</table><h2>执行周期 / 策略评分诊断</h2><p>只统计同次可靠评分下界；原始观察是各自定义的关联或阶段计数，不是独立交易。未运行、失败和未知不以零替代。</p>']
    for x in d.get('score_diagnostics',[]):
        if x['strategy_status']=='NOT_RUN' and x.get('scope_reason')=='SCOPE_NOT_REQUESTED':continue
        h+=['<h3>'+esc(x['symbol'])+' '+esc(x['execution_period'])+' '+esc(x['strategy'])+' — '+esc(x['strategy_status'])+'</h3>',
            '<p>原始观察 '+esc(x['original_observations'])+'；候选凭证/去重 '+esc(x['candidate_detail_count'])+'/'+esc(x['deduplicated_candidate_count'])+
            '；硬阻断 '+esc(x['hard_blocked_count'])+'；未阻断 '+esc(x['unblocked_count'])+'；达到 '+esc(x['display_threshold'])+
            '分门槛 '+esc(x['display_eligible_count'])+'；已接入评分凭证中未知分数 '+esc(x['unknown_score_detail_count'])+'。</p>',
            '<p>未阻断最低/最高/平均/中位：'+esc([x['unblocked_min'],x['unblocked_max'],x['unblocked_mean'],x['unblocked_median']])+
            '；可靠区间分布 '+esc(x['unblocked_score_distribution'])+'。</p>',
            '<p>最高可靠候选可能上界 '+esc(x['highest_reliable_possible_upper'])+'；六项上下界 '+esc(x['highest_reliable_six_components'])+'；60–70分显式证据原因 '+esc(x['near70'])+'。</p>']
    h+=['<h2>位置几何 / 角色证据库存（辅助诊断）</h2><p>候选计算范围逐周期列明；有效趋势线/通道仅在已执行独立条件角色路径时接入G3–G6。A点根观察不等于独立候选；独立当前角色诊断本身不授予策略资格或评分。起涨跌G3–G6逐前缀仍待证明；其余未证角色为UNKNOWN。</p>']
    for c in d['coverage']:
        if c.get('observation_inventory') is None:continue
        h+=['<p>'+esc(c['symbol'])+' '+esc(c['period'])+'：'+esc(c['observation_inventory'].get('position_inventory'))+'</p>']
    h+=['<p>正式净RR≥1.5规则及M5锁定未变。此报告只供人工研究。</p></body></html>']
    return ('\n'.join(h)+'\n').encode()


def _write(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())


def _output_parent(output):
    p=Path(output);parent=p.parent
    _require(parent.is_absolute() and parent.resolve()==parent and ROOT not in (parent,*parent.parents),'REPORT_PRIVATE_PARENT')
    s=parent.stat();_require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700,'REPORT_PRIVATE_DIR')
    _require(not p.exists() and not p.is_symlink(),'REPORT_OUTPUT_EXISTS')
    return p

def write(d,output):
    """Exclusive new directory; receipt written last marks completed batch."""
    p=_output_parent(output)
    payload=_json(d);html=render(d)
    os.mkdir(p,mode=0o700)
    _write(p/'report.json',payload);_write(p/'report.zh.html',html)
    receipt={'schema':'GDT_HYBRID_PRIVATE_REPORT_RECEIPT_V1','lane':d['lane'],'M5':'LOCKED',
             'publication':'BLOCKED_PRIVATE_ONLY','actual_0830':'NOT_RUN',
             'file_sha256':{name:sha256(data).hexdigest() for name,data in (('report.json',payload),('report.zh.html',html))},
             'status':'COMPLETE_PRIVATE_REPORT_WRITE'}
    for name,h in receipt['file_sha256'].items():
        _require(sha256((p/name).read_bytes()).hexdigest()==h,'REPORT_WRITE_READBACK')
    _write(p/'receipt.json',_json(receipt))
    return receipt


def write_synthetic(scopes,roster,output):
    return write(build(scopes,synthetic=True,fixture_roster=roster),output)
