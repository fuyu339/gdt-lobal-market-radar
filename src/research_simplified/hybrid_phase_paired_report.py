"""Same-scan baseline/stage-score comparison; private output, no market access.

One registered owner handoff is normalized by the existing report gate.  The
independent experimental score consumes that exact detail. Neither the old
rules, candidate generation, nor production/official report is mutated.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from statistics import mean, median
import os,re,json
from . import hybrid_private_report as base

METHODS=base.METHODS
BINS=('95–100','90–<95','85–<90','80–<85','70–<80','60–<70','50–<60','<50')
LAYOUT={'conditional_layout':'layout_geometry_bounds','conditional_protection':'conditional_model_protection',
        'actual_entry':'actual_entry','actual_stop':'actual_stop','target':'target','reference_RR':'reference_RR'}
MODES=('old','new')


def _distribution(values):
    values=list(values)
    counts=dict.fromkeys(BINS,0)
    for v in values:
        i=next((i for i,n in enumerate((95,90,85,80,70,60,50)) if v>=n),7)
        counts[BINS[i]]+=1
    return {'count':len(values),'min':min(values,default=None),'max':max(values,default=None),
            'mean':mean(values) if values else None,'median':median(values) if values else None,
            'bins':counts}


def _old(c):
    l,h=base._score(c['score_lower']),base._score(c['score_upper'])
    t=60 if c['strategy'] in ('G5','G6') else 70
    base._require(l<=h and c['display_threshold']==t and
                  c['display_eligible'] is (not c['blocked_reasons'] and l>=t),'PAIR_OLD_SCORE_BINDING')
    return {'score_lower':l,'score_upper':h,'threshold':t,'display_eligible':c['display_eligible'],
            'blocked_reasons':list(c['blocked_reasons']),'components':c['components']}


def reviewed_model(model_definition_sha):
    """Resolve only the explicitly reviewed frozen definition; no free config."""
    from . import hybrid_stage_score as v10
    from . import hybrid_stage_score_v11 as v11
    from . import hybrid_stage_score_v12 as v12
    if model_definition_sha==v10.DEFINITION_SHA256:
        module=v10
    elif model_definition_sha==v11.DEFINITION_SHA256:
        module=v11
    elif model_definition_sha==v12.DEFINITION_SHA256:
        module=v12
    else:
        raise ValueError('PAIR_MODEL_DEFINITION_NOT_REGISTERED')
    module.verify_definition()
    return module


def _new(c,old,model=None):
    if model is None:
        from .hybrid_stage_score import assess_detail
    else:
        assess_detail=model.assess_detail
    s=assess_detail(c)
    if model is not None:
        base._require(s['version']==model.VERSION and s['definition_sha256']==model.DEFINITION_SHA256,
                      'PAIR_MODEL_DEFINITION_MISMATCH')
    base._require(s['schema']=='GDT_STAGE_CANDIDATE_SCORE_V1' and s['M5']=='LOCKED' and
                  s['formal_trade_eligible'] is None,'PAIR_STAGE_SCOPE')
    for k in ('candidate_id','snapshot_id','physical_id','structure_id','strategy','direction','phase'):
        base._require(s[k]==c[k],'PAIR_STAGE_IDENTITY')
    base._require(s['old_score_lower']==old['score_lower'] and s['old_score_upper']==old['score_upper'] and
                  s['old_display_eligible'] is old['display_eligible'],'PAIR_STAGE_BASELINE_BINDING')
    l,h=base._score(s['score_lower']),base._score(s['score_upper'])
    base._require(l<=h and s['threshold']==old['threshold'] and
                  s['display_eligible'] is (not s['blocked_reasons'] and l>=s['threshold']),
                  'PAIR_STAGE_THRESHOLD_PARITY')
    base._require(isinstance(s['components'],dict) and isinstance(s['blocked_reasons'],(list,tuple)),
                  'PAIR_STAGE_SHAPE')
    return s


def _group(rows,status,modes=MODES):
    if status!='COMPUTED':
        return {'status':status,'candidate_count':None,'paired_count':None}
    paired=[r for r in rows if r['new'] is not None]
    out={'status':'COMPUTED' if len(paired)==len(rows) else 'PARTIAL_STAGE_SCORE',
         'candidate_count':len(rows),'paired_count':len(paired),'new_unavailable_count':len(rows)-len(paired),
         'old_all':_distribution(r['old']['score_lower'] for r in rows if not r['old']['blocked_reasons']),
         'old_all_display_eligible':sum(r['old']['display_eligible'] for r in rows)}
    # Both distributions use identical paired event denominator, with complete
    # hard-block counts separately; no theoretical upper used for selection.
    for m in modes:
        good=[r[m] for r in paired if not r[m]['blocked_reasons']]
        out[m+'_paired_reliable_unblocked']=_distribution(x['score_lower'] for x in good)
        out[m+'_paired_hard_blocked']=len(paired)-len(good)
        out[m+'_paired_eligible']=sum(r[m]['display_eligible'] for r in paired)
        out[m+'_paired_max_possible_upper_diagnostic']=max((x['score_upper'] for x in good),default=None)
    same_unblocked=[r for r in paired if not r['old']['blocked_reasons'] and not r['new']['blocked_reasons']]
    deltas=[r['new']['score_lower']-r['old']['score_lower'] for r in same_unblocked]
    out['both_unblocked_delta']={'count':len(deltas),'mean':mean(deltas) if deltas else None,
        'median':median(deltas) if deltas else None,'higher':sum(x>0 for x in deltas),
        'equal':sum(x==0 for x in deltas),'lower':sum(x<0 for x in deltas)}
    out['threshold_transitions']={k:sum(r['old']['display_eligible'] is a and r['new']['display_eligible'] is b for r in paired)
        for k,a,b in (('neither',False,False),('old_only',True,False),('new_only',False,True),('both',True,True))}
    if 'v1_0' in modes:
        comp='v1_1' if 'v1_1' in modes else 'new'
        out['v1_0_vs_v1_1_threshold_transitions']={k:sum(r['v1_0']['display_eligible'] is a and r[comp]['display_eligible'] is b for r in paired)
            for k,a,b in (('neither',False,False),('v1_0_only',True,False),('v1_1_only',False,True),('both',True,True))}
        out['v1_1_context_status_counts']=dict(Counter(r['new'].get('context_status','UNKNOWN_OR_UNBOUND') for r in paired))
        eligible_both=[r for r in paired if not r['v1_0']['blocked_reasons'] and not r[comp]['blocked_reasons']]
        change=[r[comp]['score_lower']-r['v1_0']['score_lower'] for r in eligible_both]
        out['v1_0_vs_v1_1_both_unblocked_delta']={'count':len(change),'mean':mean(change) if change else None,
            'median':median(change) if change else None,'higher':sum(x>0 for x in change),'equal':sum(x==0 for x in change),'lower':sum(x<0 for x in change)}
    if 'v1_1' in modes:
        out['ownership_receipt_status_counts']=dict(Counter(r['new'].get('ownership_status','UNKNOWN') for r in paired))
        atoms=Counter();reasons=Counter()
        for r in paired:
            for name,proof in r['new'].get('positive_atom_proof_ledger',{}).items():
                atoms[(name,proof.get('status','UNKNOWN'))]+=1
                reason=proof.get('reason')
                if type(reason) is str and re.fullmatch(r'OWNERSHIP_[A-Z0-9_]{1,100}',reason):reasons[reason]+=1
        out['ownership_atom_status_counts']={name+'|'+status:n for (name,status),n in atoms.items()}
        out['ownership_reason_counts']=dict(reasons)
        out['v1_1_vs_v1_2_threshold_transitions']={k:sum(r['v1_1']['display_eligible'] is a and r['new']['display_eligible'] is b for r in paired)
            for k,a,b in (('neither',False,False),('v1_1_only',True,False),('v1_2_only',False,True),('both',True,True))}
        active=[r for r in paired if not r['v1_1']['blocked_reasons'] and not r['new']['blocked_reasons']]
        delta=[r['new']['score_lower']-r['v1_1']['score_lower'] for r in active]
        out['v1_1_vs_v1_2_both_unblocked_delta']={'count':len(delta),'mean':mean(delta) if delta else None,
            'median':median(delta) if delta else None,'higher':sum(x>0 for x in delta),'equal':sum(x==0 for x in delta),'lower':sum(x<0 for x in delta)}
    out['layout_evidence_available']={k:sum(r['detail'].get(v) is not None for r in paired) for k,v in LAYOUT.items()}
    out['complete_entry_stop_target_RR_count']=sum(all(r['detail'].get(LAYOUT[k]) is not None for k in
            ('actual_entry','actual_stop','target','reference_RR')) for r in paired)
    return out


def _rank(rows,m,pool):
    groups=defaultdict(list)
    for r in rows:
        if r['pool']==pool and r[m] is not None:groups[r['asset']].append(r)
    rank=[]
    for asset,rs in groups.items():
        active=[r for r in rs if not r[m]['blocked_reasons']]
        choices=sorted((r for r in active if r[m]['display_eligible']),
                       key=lambda r:(-r[m]['score_lower'],r['candidate_id']))
        if not choices:continue
        row=choices[0]
        rank.append({'candidate_id':row['candidate_id'],'asset':asset,'symbol':row['symbol'],
                     'strategy':row['strategy'],'direction':row['direction'],'score_lower':row[m]['score_lower'],
                     'direction_conflict':len({x['direction'] for x in active})>1,
                     'other_candidate_ids':[x['candidate_id'] for x in active if x is not row]})
    return sorted(rank,key=lambda r:(-r['score_lower'],r['asset'],r['candidate_id']))[:10]


def _build(scopes,*,synthetic,fixture_roster=None,now=None,model_definition_sha=None):
    selected=reviewed_model(model_definition_sha) if model_definition_sha is not None else None
    v11=selected is not None and selected.VERSION.startswith('STAGE-AWARE-CANDIDATE-1.1-')
    v12=selected is not None and selected.VERSION.startswith('STAGE-AWARE-CANDIDATE-1.2-')
    modes=('old','v1_0','v1_1','new') if v12 else ('old','v1_0','new') if v11 else MODES
    # Reuse exact coverage, source-roster and baseline lane constraints.
    baseline=base.build(scopes,synthetic=synthetic,fixture_roster=fixture_roster,now=now)
    rows=[];ids=set();failures=Counter()
    for s in scopes:
        for c in s['candidates']:
            old=_old(c);cid=c['candidate_id'];key=(s['instrument_id'],cid)
            base._require(key not in ids and all(isinstance(c.get(k),str) and c[k] for k in
                     ('physical_id','structure_id','snapshot_id')),'PAIR_EVENT_IDENTITY')
            ids.add(key)
            prior=None;prior11=None
            try:
                new=_new(c,old) if selected is None else _new(c,old,selected)
                reason=None
                if v11 or v12:
                    from . import hybrid_stage_score as v10
                    base._require(new['base_v1_0_definition_sha256']==v10.DEFINITION_SHA256,'PAIR_V10_DEFINITION_BINDING')
                    lo,hi=base._score(new['v1_0_score_lower']),base._score(new['v1_0_score_upper'])
                    base._require(lo<=hi,'PAIR_V10_SCORE_INTERVAL')
                    eligible=not new['blocked_reasons'] and lo>=new['threshold']
                    if 'v1_0_display_eligible' in new:
                        base._require(new['v1_0_display_eligible'] is eligible,'PAIR_V10_THRESHOLD_PARITY')
                    prior={'score_lower':lo,'score_upper':hi,'threshold':new['threshold'],'display_eligible':eligible,
                           'blocked_reasons':list(new['blocked_reasons']),'version':v10.VERSION}
                    if v12:
                        from . import hybrid_stage_score_v11 as v11model
                        base._require(new['base_v1_1_definition_sha256']==v11model.DEFINITION_SHA256,'PAIR_V11_DEFINITION_BINDING')
                        l11,h11=base._score(new['v1_1_score_lower']),base._score(new['v1_1_score_upper'])
                        elig11=not new['blocked_reasons'] and l11>=new['threshold']
                        base._require(l11<=h11 and new['v1_1_display_eligible'] is elig11,'PAIR_V11_SCORE_BINDING')
                        prior11={'score_lower':l11,'score_upper':h11,'threshold':new['threshold'],'display_eligible':elig11,
                                 'blocked_reasons':list(new['blocked_reasons']),'version':v11model.VERSION}
                        base._require(new['score_lower']<=l11 and new['ownership_gate']=='DISTINCT_CANONICAL_SOURCE_RESOURCES_ONLY'
                                      and new['raw_proof_material_returned'] is False,'PAIR_V12_OWNERSHIP_GATE')
                    else:
                        l11,h11=new['score_lower'],new['score_upper']
                    # Overlay is only a 5-point background; either bound may
                    # change by at most 5 (including loss of prior credit).
                    base._require(abs(l11-lo)<=5.0000000001 and abs(h11-hi)<=5.0000000001,
                                  'PAIR_V11_BACKGROUND_DELTA')
            except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
                # Malformed identity evidence is not a zero score or old-score substitute.
                new=None;prior=None;prior11=None;msg=str(exc)
                reason=msg if re.fullmatch(r'(?:PAIR|STAGE_SCORE|STAGE_V11|STAGE_V12)_[A-Z0-9_]{1,100}',msg) else type(exc).__name__
                failures[reason]+=1
            rows.append({'asset':s['instrument_id'],'pool':s['pool'],'symbol':s['symbol'],'period':s['period'],
                         'strategy':c['strategy'],'direction':c['direction'],'candidate_id':cid,'snapshot_id':c['snapshot_id'],
                         'physical_id':c['physical_id'],'structure_id':c['structure_id'],'phase':c['phase'],
                         'actual_capture_at':s.get('actual_capture_at'),'last_market_label':s.get('last_market_label'),
                         'source':s.get('source'),'scope_reason':s.get('scope_reason'),
                         'old':old,'new':new,'new_score_unavailable_reason':reason,'detail':c,
                         **({'v1_0':prior} if v11 or v12 else {}),**({'v1_1':prior11} if v12 else {})})
    bycell=defaultdict(list)
    for r in rows:bycell[(r['asset'],r['period'],r['strategy'])].append(r)
    cell=[]
    for s in baseline['coverage']:
        for m in METHODS:
            g=bycell[(s['instrument_id'],s['period'],m)]
            cell.append({'asset':s['instrument_id'],'pool':s['pool'],'execution_period':s['period'],'strategy':m,
                         **_group(g,s['strategy_status'][m],modes)})
    bystrategy={}
    for m in METHODS:
        rr=[r for r in rows if r['strategy']==m]
        done=sum(c['strategy']==m and c['status'] in ('COMPUTED','PARTIAL_STAGE_SCORE') for c in cell)
        bystrategy[m]={'computed_scope_count':done,**_group(rr,'COMPUTED' if done else 'NOT_RUN',modes)}
    byasset={}
    for asset in sorted({s['instrument_id'] for s in baseline['coverage']}):
        rr=[r for r in rows if r['asset']==asset]
        computed=sum(c['asset']==asset and c['status'] in ('COMPUTED','PARTIAL_STAGE_SCORE') for c in cell)
        byasset[asset]={'computed_strategy_cells':computed,**_group(rr,'COMPUTED' if computed else 'NOT_RUN',modes)}
    versions={(r['new']['version'],r['new']['definition_sha256']) for r in rows if r['new'] is not None}
    base._require(len(versions)<=1,'PAIR_SCORE_VERSION_MIXED')
    # Identity references are private. Same structure/snapshot is not proof of
    # chronological C transition; mark shared identity, never auto-add points.
    ids_by_structure=defaultdict(list)
    for r in rows:ids_by_structure[(r['asset'],r['structure_id'],r['snapshot_id'],r['direction'])].append(r)
    phase_links=[]
    for group in ids_by_structure.values():
        for a,b in (('G5','G3'),('G6','G4')):
            x=[r['candidate_id'] for r in group if r['strategy']==a];y=[r['candidate_id'] for r in group if r['strategy']==b]
            if x and y:
                phase_links.append({'former':x,'later':y,'status':'SAME_STRUCTURE_SNAPSHOT_ONLY_TRANSITION_CLOCK_UNKNOWN'})
    boards={m:{pool:_rank(rows,m,pool) for pool in ('global','etf')} for m in modes}
    # Non-price safe summary has no row IDs, timestamps, price values,
    # scope source hashes or per-candidate evidence.
    aggregate={'schema':'GDT_STAGE_PAIRED_SAFE_SUMMARY_V1','lane':baseline['lane'],'M5':'LOCKED',
               'publication':'BLOCKED_PRIVATE_ONLY','comparison':'SAME_CURRENT_CANDIDATES_NOT_MARKET_VALIDATION',
               'total_candidate_count':len(rows),'total_paired_count':sum(r['new'] is not None for r in rows),
               'new_unavailable_reason_counts':dict(failures),'by_strategy':bystrategy,'by_asset':byasset,'by_asset_period_strategy':cell,
               'stage_score_version':(selected.VERSION if selected is not None else next(iter(versions))[0] if versions else None),
               'old_baseline_pool_coverage':baseline['pool_status'],
               'displayed_assets_by_model':{m:{p:len(boards[m][p]) for p in boards[m]} for m in modes},
               'same_structure_phase_link_count':len(phase_links),'new_provider_requests':0,
               'quality_metrics_MFE_MAE_real_returns':'NOT_RUN_CURRENT_SNAPSHOT',
               'actual_0830':'NOT_RUN','formal_trade_qualification':None}
    if v12:
        # A future same-scan report records stage-aware diagnostic counts,
        # not price values, scores or formal target/protection claims.
        from .hybrid_layout_diagnostics import summarize as layout_diagnostics
        aggregate['layout_diagnostics_by_asset']={
            asset:layout_diagnostics(r['detail'] for r in rows if r['asset']==asset)
            for asset in sorted({r['asset'] for r in rows})}
        from .hybrid_attention_diagnostics import summarize as attention_diagnostics
        aggregate['attention_transport_diagnostics_by_asset']={
            asset:attention_diagnostics(r['detail'] for r in rows if r['asset']==asset)
            for asset in sorted({r['asset'] for r in rows})}
        aggregate.update(schema='GDT_STAGE_PAIRED_SAFE_SUMMARY_V1_2',
            selected_model_definition_sha256=selected.DEFINITION_SHA256,
            comparison='SAME_NEW_CAPTURE_OLD_V1_0_V1_1_V1_2_NOT_MARKET_VALIDATION',
            rank_model='new',other_models='SAME_CURRENT_EVIDENCE_COMPARISON_ONLY_NOT_HISTORICAL_SCORES')
    elif v11:
        aggregate.update(schema='GDT_STAGE_PAIRED_SAFE_SUMMARY_V1_1',
            selected_model_definition_sha256=selected.DEFINITION_SHA256,
            comparison='SAME_NEW_CAPTURE_OLD_V1_0_V1_1_NOT_MARKET_VALIDATION',
            rank_model='new',other_models='COMPARISON_ONLY')
    return {'schema':'GDT_STAGE_PAIRED_PRIVATE_REPORT_V1_2' if v12 else 'GDT_STAGE_PAIRED_PRIVATE_REPORT_V1_1' if v11 else 'GDT_STAGE_PAIRED_PRIVATE_REPORT_V1','lane':baseline['lane'],'M5':'LOCKED',
            'publication':'BLOCKED_PRIVATE_ONLY','generated_at_utc':baseline['report_generated_at_utc'],
            'coverage':baseline['coverage'],'pool_coverage':baseline['pool_status'],'boards':boards,
            'stage_score_definition':([selected.VERSION,selected.DEFINITION_SHA256] if selected is not None else list(next(iter(versions))) if versions else None),
            'pair_rows':rows,'same_structure_phase_links':phase_links,'safe_summary':aggregate}


def _higher_dynamic_reference_details(higher,rows):
    """Synthetic-only receipt-bound reference ceilings; never real RR."""
    from .hybrid_math import digest
    paths={p['path'] for p in higher.get('paths',[])}
    if higher.get('reference_sha256')!=digest({k:v for k,v in higher.items()if k!='reference_sha256'}):
        return []
    out=[]
    for row in rows:
        q=row.get('conditional_dynamic_reference')
        n=row.get('conditional_synthetic_weekly_dynamic_narrowing')
        if not isinstance(q,dict) or not isinstance(n,dict):continue
        if not (q.get('schema')=='GDT_SYNTHETIC_W1_DYNAMIC_CONDITIONAL_REFERENCE_V1'
                and q.get('M5')=='LOCKED'
                and q.get('path')==row.get('path') in paths
                and q.get('reference_sha256')==row.get('reference_sha256')==higher.get('reference_sha256')
                and n.get('reference_sha256')==higher.get('reference_sha256')
                and q.get('receipt_sha256')==digest({k:v for k,v in q.items()if k!='receipt_sha256'})
                and n.get('proof_sha256')==digest({k:v for k,v in n.items()if k!='proof_sha256'})
                and q.get('nested_role_binding_sha256')==n.get('nested_role_binding_sha256')
                and q.get('higher_frame_sha256')==(n.get('conditional_receipt')or{}).get('higher_frame_sha256')
                and q.get('unknown_nearer_possible') is True and q.get('score_authority') is False
                and all(k in q and q[k] is None for k in ('global_first_obstacle','effective_target','net_RR','gross_RR','actual_fill','formal'))):
            continue
        out.append({k:q[k] for k in ('path','nearer_or_tied_dynamic_count','nearest_dynamic_methods',
            'conditional_component_lower_distance','overlap','conditional_gross_RR_ceiling')})
    return out


def _conditional_local_scenario_display(detail,plan):
    """Disambiguate old observed-close and verified per-entry G references."""
    original='条件性局部布局（已知障碍边界不变假设；非全局目标、非成交；净RR未知）'
    if detail.get('strategy') in ('PA','G1','G2','G3','G4','G5','G6') and detail.get('known_seven_path_reference') is not None:
        from .hybrid_known_seven_path_reference import g_stage_entry_edge_comparison
        label='G布局逐路径障碍优先对照（收盘边界非未来入场首障碍；更近已证角色优先；仍非全局目标、成交或净RR）'
        if (detail.get('higher_obstacle_diagnostic')or{}).get('known_combined_layout_paths') is not None:
            from .hybrid_higher_obstacles import g_cross_period_entry_comparison
            label='G布局逐路径障碍优先对照（收盘→本周期→跨周期；采用已证组合中较近边界，重叠则未知；非全局目标、成交或净RR）'
            comparisons=g_cross_period_entry_comparison(detail)
        else:
            comparisons=g_stage_entry_edge_comparison(detail)
        if detail.get('strategy')=='PA':label=label.replace('G布局','PA布局',1)
        return label, comparisons if comparisons else 'UNKNOWN：逐路径依据未证，不显示旧收盘情景作为首障碍'
    return original,plan.get('conditional_local_target_scenarios',[])

def _pa_e4_scenario_display(detail,plan):
    """E4 shares E2 entry, not E2 protection. Reuse only replayed edge,
    recomputing risk/reward using the independently validated E4 stop."""
    from src.production.costs import gross_rr
    from .hybrid_conditional_plan import build
    e4=plan.get('conditional_pa_e4_reference')
    if not isinstance(e4,dict) or build(detail)!=plan:return None
    if detail.get('known_seven_path_reference') is None:return e4
    _,rows=_conditional_local_scenario_display(detail,plan)
    out={**e4,'observed_close_conditioned_target':e4['known_subset_buffered_target'],
         'observed_close_conditioned_gross_RR':e4['gross_scenario_RR'],
         'known_subset_buffered_target':None,'gross_scenario_RR':None,
         'entry_obstacle_scope':'ENTRY_ROLE_EVIDENCE_UNKNOWN','unknown_nearer_possible':True}
    if not isinstance(rows,list):return out
    e2=[r for r in rows if r.get('path')=='E2']
    if len(e2)!=1 or e2[0]['reference_entry']!=e4['reference_entry']:return out
    r=e2[0];combined='combined_subset_status' in r
    target=r['combined_known_subset_buffered_target' if combined else 'entry_known_subset_buffered_target']
    out.update(entry_obstacle_scope=r['combined_subset_status' if combined else 'entry_subset_status'],
               dynamic_recheck_required=r['dynamic_recheck_required'])
    if target is not None:
        rr=gross_rr(e4['reference_entry'],e4['reference_stop'],target,detail['direction'])
        if rr is not None:out.update(known_subset_buffered_target=target,gross_scenario_RR=rr)
    return out


def _early_g12_scenario_display(detail,plan):
    if detail.get('known_seven_path_reference') is not None:
        label,comparison=_conditional_local_scenario_display(detail,plan)
        return 'G1/G2提前临时保护（非实际止损、未触发）—'+label,comparison
    return 'G1/G2提前参考目标及毛RR（局部已知障碍情景；非正式止损、非全局目标、非成交）',plan['early_reference_target_scenarios']


def private_board_status(d,*,formal_board=None):
    """Status-only separation of private B candidates from unrun formal A.

    Do not call the original OQ B scientific ranking, infer A zero
    opportunities, or change the existing reliable-lower board selection.
    """
    if d.get('lane')!='PRIVATE_CURRENT_PRODUCT':return None
    formal=d.get('formal_v2_execution') or {}
    actual_pools={x.get('pool') for x in formal.get('formal_path_results',()) if formal.get('lane')=='PRIVATE_CURRENT_PRODUCT' and x['evidence'].get('formal_net_RR') is not None}
    from .hybrid_personal_formal_a_board import _BoardResult
    def formal_state(pool):
        # A stored JSON report can reproduce its original bytes, not mint a
        # new verified A board. This presentation receives only the in-memory
        # consumer result from the current production call.
        actual=formal_board.actual_pool(pool) if type(formal_board)is _BoardResult else None
        if actual is not None:return {k:actual[k] for k in ('status','displayed_assets','verified_assets','required_assets','target_assets','uncovered_target_assets')}
        return {'status':'PARTIAL_FORMAL_PATHS_NOT_UNIVERSE' if pool in actual_pools else 'NOT_RUN_EVIDENCE_INCOMPLETE','displayed_assets':None}
    return {pool:{'A_formal':formal_state(pool),
        'B_basic_candidate':{'status':d['pool_coverage'][pool]['ranking_status'],
            'coverage':d['pool_coverage'][pool]['coverage'],'displayed_assets':len(d['boards']['new'][pool]),
            'science_scope':'PRIVATE_BASIC_CANDIDATES_NOT_ORIGINAL_OQ_VALIDATION'}}
        for pool in ('global','etf')}


def _render_lines(d,*,formal_board=None):
    esc=lambda x:escape(base._text(x))
    yield from ['<!doctype html><html lang="zh"><meta charset="utf-8"><title>雷达阶段评分同批对照</title><body>',
       '<h1>全球关键位置雷达 — 阶段评分同批对照</h1>',
       '<p>'+esc(d['lane'])+'；实际生成 UTC '+esc(d['generated_at_utc'])+'；私人限定范围。不是正式交易资格、盈利验证或08:30实际发布。只按可靠下界排序；不补榜、不使用可能上界。原基准保留。</p>']
    if (d.get('report_source') or {}).get('mode')=='MAC_OFFLINE_BACKUP_REFERENCE':
        yield '<p><strong>Mac本地备份参考日报（非云端实时日报）</strong>；备份标记日 '+esc(d['report_source']['backup_marker_day'])+'；本次未联网采集，基础候选来自所选备份；正式资格仅在独立当前证据可证时判断。</p>'
    if d.get('formal_decision_clock'):
        yield '<p>正式分析决策时钟（独立于实际运行及报告生成）：'+esc(d['formal_decision_clock'])+'</p>'
    if d.get('formal_as_of_reference') is not None:
        yield '<h2>历史审定时点（只读参考，非当前A榜）</h2><pre>'+esc(d['formal_as_of_reference'])+'</pre>'
    rr_state=d['safe_summary'].get('current_inventory_RR')
    if rr_state is not None:
        yield '<p>独立正式当前库存净RR验证：'+esc(rr_state['status'])+'；已验证路径数 '+esc(rr_state['verified_current_paths'])+'（与独立局部路径包分开；缺证不是零机会）。</p>'
    modes=('old','v1_0','v1_1','new') if 'v1_1' in d['boards'] else ('old','v1_0','new') if 'v1_0' in d['boards'] else MODES
    if len(modes)==4:
        yield from ['<p>经独立审核的阶段评分1.2（证据归属门禁）；当前同一证据上的原评分、1.0、1.1仅对照，不代表历史首次分数。定义 '+esc(d['stage_score_definition'])+'。仅1.2可靠下界作为新版排名。</p>']
    elif len(modes)==3:
        yield from ['<p>经独立审核的阶段评分1.1（当前条件性背景）；原评分、1.0仅比较，不替代旧日报或正式资格。定义 '+esc(d['stage_score_definition'])+'。本次新捕获同候选，未复算旧记录。</p>']
    states=private_board_status(d,formal_board=formal_board)
    for pool,title in (('global','全球市场'),('etf','ETF')):
        if states is not None:
            b=states[pool]['B_basic_candidate']
            ast=states[pool]['A_formal']
            a_status=('当前完整正式库存，按冻结资格及相关性规则排名，展示 '+esc(ast['displayed_assets'])+' 项。' if ast['status']=='CURRENT_FORMAL_A_COMPLETE' else
                      '当期合法授权范围已全部验证，展示 '+esc(ast['displayed_assets'])+' 项；已验 '+esc(ast['verified_assets'])+'/'+esc(ast['target_assets'])+' 个目标资产，未覆盖 '+esc(ast['uncovered_target_assets'])+' 个，不代表全市场完整。' if ast['status']=='PARTIAL_VERIFIED_SCOPE' else
                      'NOT_RUN 证据不足，不能解释为零机会。' if ast['status']=='NOT_RUN_EVIDENCE_INCOMPLETE' else esc(ast['status'])+' 未完成全市场正式资格，不能解释为零机会。')
            yield '<h2>'+title+' A/B榜验收状态</h2><p>A榜（正式机会）：'+a_status+'B榜（当前私人基础候选，非原OQ科学验证）：'+esc(b['status'])+'；覆盖 '+esc(b['coverage'])+'；展示资产 '+esc(b['displayed_assets'])+'。下表仅新版可靠下界为B基础候选排名，其他为同批版本对照；PA、G1/G2、G3/G4、G5/G6才是四套独立阶段评分，不是四列历史版本。</p>'
            if ast['status'] in ('CURRENT_FORMAL_A_COMPLETE','PARTIAL_VERIFIED_SCOPE'):
                actual=formal_board.actual_pool(pool)
                yield '<h3>'+title+'正式A榜 TOP10（'+('全目标当前库存' if ast['status']=='CURRENT_FORMAL_A_COMPLETE' else '仅已验合法授权范围，非全市场')+'）</h3>'
                if not actual['entries']:yield '<p>完整已验范围中无正式合格机会，不代表未覆盖市场。</p>'
                for row in actual['entries']:
                    p=row['display_plan']
                    yield '<pre>'+esc({'资产':row['instrument_id'],'方向':row['formal_direction'],'策略':row['method_label'],'评分':row['rank_score'],
                        '当前正式入场/止损/目标/净RR':[p.get(k) for k in ('entry','stop','target','rr_net')],
                        '事件':p.get('event_id'),'周期':p.get('timeframe'),'条件':p.get('common_facts')})+'</pre>'
        yield from ['<h2>'+title+'</h2><p>实际扫描覆盖与缺口：'+esc(d['pool_coverage'][pool])+'</p>',
            '<table border="1"><tr><th>原评分 TOP10（同批基准）</th>'+('<th>阶段评分1.0（仅对照）</th>' if len(modes)>=3 else '')+('<th>阶段评分1.1（仅对照）</th>' if len(modes)==4 else '')+'<th>新版阶段评分 TOP10（探索）</th></tr>']
        for i in range(max([len(d['boards'][m][pool]) for m in modes]+[1])):
            t=[]
            for m in modes:
                b=d['boards'][m][pool];v=b[i] if i<len(b) else None
                t.append('<td>'+esc(None if v is None else (v['symbol'],v['strategy'],base.METHOD_NAMES[v['strategy']],v['direction'],v['score_lower'],v['direction_conflict']))+'</td>')
            yield from ['<tr>'+''.join(t)+'</tr>']
        yield from ['</table><p>没有显示项不等于全市场没有机会；未计算范围仍未知。</p>']
    freshness=d.get('formal_source_current_freshness')
    if isinstance(freshness,dict):
        yield '<h2>独立正式行情源当前完整性（与B榜来源及交易资格分开）</h2><p>'+esc(freshness.get('status'))+'；本次资产范围 '+esc(freshness.get('requested_asset_count'))+'；当前已独立验真 '+esc(freshness.get('verified_latest_asset_count'))+'；最新合法可得 '+esc(freshness.get('verified_legal_available_asset_count'))+'。此项不证明B榜使用同一原始数据、不授予A榜及交易资格，延迟或证据不足保持未证。</p>'
        for row in freshness.get('per_asset',()):
            yield '<pre>'+esc(row)+'</pre>'
    independent=d.get('independent_attention')
    if isinstance(independent,dict):
        yield '<h2>独立当前Attention关注机会（不以正式净RR或A榜资格为前置）</h2><p>已独立验证范围：'+esc(independent.get('coverage'))+'；已验资产 '+esc(independent.get('verified_asset_count'))+'；本次请求范围 '+esc(independent.get('requested_input_asset_count'))+'。证据不完整不等于没有关注机会；不以B分数替代原Attention。</p>'
        for pool,title in (('global','全球市场'),('etf','ETF')):
            yield '<h3>'+title+' Attention TOP10（原独立规则，仅实际已验范围）</h3>'
            rows=independent.get(pool+'_attention',())
            if not rows:yield '<p>没有展示项；未证范围保持UNKNOWN，不等于全市场无机会。</p>'
            for row in rows:
                yield '<pre>'+esc({k:row.get(k) for k in ('instrument_id','symbol','attention','structure_state','zone_stars')})+'</pre>'
        for row in independent.get('per_asset',()):
            if row.get('status')=='ACTUAL_PARTIAL_ATTENTION_COMPONENTS':
                yield '<pre>'+esc({'资产':row.get('instrument_id'),'证据':'部分已验原周期C/T/R，非完整Attention排名','分项':row.get('period_scores'),'未证原因':row.get('reason')})+'</pre>'
    formal=d.get('formal_v2_execution')
    if isinstance(formal,dict):
        yield '<h2>正式V2路径实际计算与证据状态（独立于B榜）</h2><p>'+esc(formal['status'])+'；正式净RR：'+esc(formal['formal_net_RR'])+'；此处仅展示原冻结正式适配器计算的路径证据，不等于全市场A榜覆盖、完整交易资格或实际成交。没有完整证据时保留UNKNOWN；条件毛RR、参考净RR及B榜正常输出。</p>'
        if formal.get('formal_path_results'):
            for row in formal['formal_path_results']:
                yield '<pre>'+esc(row)+'</pre>'
        else:
            yield '<p>本轮没有已准入的完整实际正式路径证据：'+esc(formal.get('reason'))+'。</p>'
    yield from ['<h2>同候选实际评分及风险解释（含未入榜）</h2>']
    for r in d['pair_rows']:
        c=r['detail'];new=r['new']
        yield from ['<h3>'+esc(r['symbol'])+' '+esc(r['strategy'])+' '+esc(base.METHOD_NAMES[r['strategy']])+' '+esc(r['period'])+' '+esc(r['phase'])+'</h3>',
            '<p>原评分 '+esc([r['old']['score_lower'],r['old']['score_upper']])+'；新版可靠/可能上界 '+esc(None if new is None else [new['score_lower'],new['score_upper']])+'；门槛 '+esc(r['old']['threshold'])+'；未评分 '+esc(r['new_score_unavailable_reason'])+'</p>']
        if len(modes)>=3:
            prior=r.get('v1_0')
            yield from ['<p>1.0对照可靠/可能上界 '+esc(None if prior is None else [prior['score_lower'],prior['score_upper']])+
                '；1.1条件背景状态 '+esc(None if new is None else new.get('context_status'))+'。</p>']
        if len(modes)==4:
            prior11=r.get('v1_1')
            yield from ['<p>1.1同证据对照 '+esc(None if prior11 is None else [prior11['score_lower'],prior11['score_upper']])+'；1.2归属状态 '+esc(None if new is None else new.get('ownership_status'))+'。</p>']
        details={'方向':r['direction'],'位置类型/周期':[c.get('position_type'),c.get('origin_period')],
                 'A/B/C/D结构证据':c.get('structure_evidence'),'未证条件':c.get('unknown_conditions'),
                 '原评分依据':r['old']['components'],'新版评分依据':None if new is None else new['components'],
                 '实际行情截止':r['last_market_label'],'实际获取时间UTC':r['actual_capture_at'],'数据源及限制':[r['source'],r['scope_reason']],
                 '参考布局几何（非成交）':c.get('layout_geometry_bounds'),'保护侧结构边界':c.get('protective_structure_edge'),
                 '条件保护（非实际止损）':c.get('conditional_model_protection'),'实际入场':c.get('actual_entry'),'实际止损':c.get('actual_stop'),
                 '参考目标':c.get('target'),'参考RR':c.get('reference_RR'),'主要风险':c.get('risk_notes'),'硬阻断':None if new is None else new['blocked_reasons']}
        from .hybrid_impulse_origin_v2 import describe_origin_A
        impulse=describe_origin_A(c)
        if impulse is not None:details['起涨跌区域A证据（仅独立源测试，不作为目标）']=impulse
        from .hybrid_background_report import describe
        background=describe(c,new,r)
        if background:
            details['已完成高周期方向与实际独立背景得分（事件时点条件背景，非正式资格）']=background
        attention=c.get('conditional_role_attention')
        if isinstance(attention,dict):
            from .hybrid_math import digest
            if (attention.get('schema')=='GDT_NONHORIZONTAL_PA_SAME_EVENT_ATTENTION_V1'
                and attention.get('attention_evidence_sha256')==digest({k:v for k,v in attention.items()if k!='attention_evidence_sha256'})
                and attention.get('physical_id')==c.get('physical_id')
                and attention.get('prior_role_proof_id')==c.get('prior_role_proof_id')
                and attention.get('current_role_proof_id')==c.get('current_role_proof_id')
                and attention.get('signal_nominal')==c.get('B_nominal_observation')
                and attention.get('score_authority')is False and attention.get('formal_eligible')is False
                and attention.get('Attention')is None):
                details['非水平位置条件Attention区间（C/R实算，T未证，不重复计分）']={k:attention[k]for k in ('C','T','R_structure','R_slope','R_retracement','S_interval')}
                from .hybrid_nonhorizontal_roles import verify_dynamic_raw_member_quality
                member=verify_dynamic_raw_member_quality(attention)
                if member is not None:
                    details['独立动态原始成员T及条件S区间（非融合T，年龄/新鲜度未证；不计分）']=member
        weekly=c.get('higher_g12_role_receipt')
        if isinstance(weekly,dict) and c.get('lane')=='SYNTHETIC_ONLY' and weekly.get('candidate_id')==c.get('candidate_id') and weekly.get('snapshot_id')==c.get('snapshot_id'):
            from .hybrid_higher_dynamic_g12 import verify_raw_member_T
            member=verify_raw_member_T(weekly)
            if member is not None:details['G1/G2已完成W1动态单成员T（年龄/新鲜度、融合T及Attention未证；不计分）']=member
            from .hybrid_higher_dynamic_g12 import verify_completed_weekly_CR
            cr=verify_completed_weekly_CR(weekly)
            if cr is not None:details['G1/G2已完成W1原始角色C/R及条件S（非D1当前，非正式Attention，不计分）']=cr
        if c.get('nested_d1_raw_member_T') is not None:
            from .hybrid_nested_member_quality import verify_candidate
            member=verify_candidate(c)
            if member is not None:details['D1嵌套原始成员T（G3–G6仅突破前A角色；年龄/新鲜度、融合T及Attention未证；不计分）']=member
        if c.get('nested_d1_current_CR') is not None:
            from .hybrid_nested_current_attention import verify_candidate as verify_nested_CR
            cr=verify_nested_CR(c)
            if cr is not None:details['D1嵌套当前角色C/R实算及条件S（非融合T，非正式Attention，不计分）']=cr
        if c.get('conditional_g_stage_layout') is not None:
            from .hybrid_g_stage_layout import verify as verify_stage_layout
            if verify_stage_layout(c):
                g=c['conditional_g_stage_layout']
                details['G3—G6实际突破/回测及布局失效参考（实际成交、正式资格、得分未授予）']=g
        g_attention=c.get('conditional_g_phase_attention')
        if isinstance(g_attention,dict) and r['strategy'] in ('G3','G4','G5','G6'):
            from .hybrid_math import digest
            from .hybrid_g_phase_attention import verify_report_attention,verify_report_d01
            if (verify_report_attention(c)
                and g_attention.get('schema')=='GDT_PRIVATE_G_PHASE_ATTENTION_V1'
                and g_attention.get('attention_evidence_sha256')==digest({k:v for k,v in g_attention.items()if k!='attention_evidence_sha256'})
                and g_attention.get('candidate_id')==c.get('candidate_id') and g_attention.get('snapshot_id')==c.get('snapshot_id')
                and g_attention.get('physical_id')==c.get('physical_id') and g_attention.get('strategy')==r['strategy']
                and g_attention.get('phase')==r['phase']
                and g_attention.get('signal_nominal')==c.get('B_nominal_observation' if r['strategy'] in ('G5','G6') else 'C_nominal_observation')
                and g_attention.get('score_authority') is False and g_attention.get('Attention') is None
                and g_attention.get('formal_eligible') is False):
                details['G阶段条件Attention（B或C事件前缀；未证项不计分）']={k:g_attention[k]for k in ('C','T','R_structure','R_slope','R_retracement','S_interval')}
                if c.get('lane')=='SYNTHETIC_ONLY' and g_attention.get('synthetic_d01_research'):
                    d01=g_attention['synthetic_d01_research']
                    if (verify_report_d01(c) and d01.get('schema')=='GDT_SYNTHETIC_D01_EVENT_DIAGNOSTIC_V1'
                        and d01.get('receipt_sha256')==digest({k:v for k,v in d01.items()if k!='receipt_sha256'})
                        and d01.get('event_prefix_sha256')==g_attention['event_prefix_sha256']
                        and d01.get('signal_nominal')==g_attention['signal_nominal']
                        and d01.get('score_authority') is False and d01.get('formal_eligible') is False):
                        details['G阶段D01独立研究（合成验证，不进入实际评分）']={
                            'R_retracement':d01['research_R_retracement'],
                            'R_interval':g_attention['synthetic_d01_R_interval'],
                            'S_interval':g_attention['synthetic_d01_S_interval']}
        seven=c.get('known_seven_path_reference')
        if isinstance(seven,dict) and seven.get('paths'):
            from .hybrid_math import digest
            if (seven.get('schema')=='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1'
                and seven.get('reference_sha256')==digest({k:v for k,v in seven.items()if k!='reference_sha256'})
                and seven.get('candidate_id')==c.get('candidate_id') and seven.get('snapshot_id')==c.get('snapshot_id')
                and seven.get('plan_sha256')==(c.get('conditional_plan')or{}).get('plan_sha256')
                and seven.get('score_authority')is False and seven.get('global_first_obstacle')is None):
                details['七类位置已证局部边界逐路径参考目标（动态边界须复验；非全局目标、非净RR、非成交）']=seven['paths']
                e1=seven.get('e1_signal_close_reference')
                if (isinstance(e1,dict) and r['strategy']=='PA' and e1.get('scope')=='SIGNAL_CLOSE_FROZEN_KNOWN_RAW_ROLE_SUBSET_NOT_ENTRY_QUOTE'
                    and e1.get('path')=='E1' and e1.get('score_authority') is False and e1.get('actual_order') is False
                    and e1.get('unknown_nearer_possible') is True and e1.get('signal_close_anchor')==c.get('reference_current_close')
                    and all(k in e1 and e1[k] is None for k in ('actual_first_quote','actual_entry','actual_fill','global_first_obstacle','effective_target','gross_scenario_RR','net_RR'))):
                    details['PA E1信号收盘锚定局部条件目标（实际第一报价未证；非入场/成交/全局目标/RR）']=e1
                if seven.get('exclusive_pa_ranges'):
                    details['PA E8局部互斥条件毛RR范围（两分支均已证才有范围，非全局目标/净RR/成交）']=seven['exclusive_pa_ranges']
        if c.get('lane')=='PRIVATE_CURRENT_PRODUCT':
            from .hybrid_stage_evidence import private_distinct_r_structure_display
            rs=private_distinct_r_structure_display(c)
            if rs:details['独立六枢轴R结构及原始S条件贡献（仅本周期；跨周期独立、完整Attention及新增评分映射未证；不加分）']=rs
            from .hybrid_h4_aux_obstacles import display as h4_aux_display
            h4state=c.get('h4_aux_obstacle_status')
            if h4state in ('H4_SOURCE_NOT_ADMITTED','H4_AUDIT_FAILED','H4_CANDIDATE_UNBOUND','H4_ADVISORY_BOUND'):
                details['H4辅助障碍本次计算状态（缺证或未绑定时不回退旧路径成本上限；不等于正式目标）']=h4state
            h4aux=h4_aux_display(c)
            if h4aux:details['H4名义截点辅助水平障碍与已证动态、密集区障碍（只缩小或扣留旧条件参考；非正式全局首障碍及净RR，不计分）']=h4aux
            from .hybrid_conditional_cost_capacity import evaluate as conditional_cost_capacity
            cost_capacity=conditional_cost_capacity(c)
            if cost_capacity:details['逐路径条件成本容纳上限（每单位持仓的本品种价格单位；C赢+1.5×C亏≤上限；负值仅指该参考路径零成本不足1.5；实际成本及正式净RR未知）']=cost_capacity
            if c.get('owner_broker_context') is not None:
                details['用户提供经纪商报价及六项成本情景（未经独立认证，非正式净RR，未证明真实入场；不计分）']=c['owner_broker_context']
            from .hybrid_seven_obstacle_inventory import corridor_display
            corridor=corridor_display(c)
            if corridor:details['逐布局本地七类障碍保守缓冲空间与毛RR下界（非全局首障碍、非实际净RR；未知近障碍仍保留）']=corridor
        if c.get('weekly_monthly_context') is not None:
            from .hybrid_weekly_independent_pa import verify_monthly_candidate_context
            if verify_monthly_candidate_context(c):
                q=c['weekly_monthly_context'];e=q['common']['evidence']
                details['W1信号时点已完成月线方向背景（独立计算，不计分）']={'方向':e['direction'],'关系':q['alignment'],
                    '完整连续月数':e['trailing_contiguous_groups'],'月线截止':e['trailing_end'],'状态':e['reason']}
        wk=c.get('weekly_known_role_path_reference')
        if isinstance(wk,dict) and wk.get('paths'):
            from .hybrid_math import digest
            if (c.get('execution_period')=='W1' and c.get('lane')=='SYNTHETIC_ONLY'
                and wk.get('schema')=='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1'
                and wk.get('geometry_scope')=='W1_EXACT_COMPLETED_WEEK_KNOWN_ROLE_SUBSET_ONLY'
                and wk.get('raw_geometry_universe_complete') is False
                and wk.get('reference_sha256')==digest({k:v for k,v in wk.items()if k!='reference_sha256'})
                and wk.get('candidate_id')==c.get('candidate_id') and wk.get('snapshot_id')==c.get('snapshot_id')
                and wk.get('source_frame_sha256')==(c.get('weekly_independent_receipt')or{}).get('derived_weekly_sha256')
                and wk.get('weekly_current_role_receipt_sha256')==(c.get('weekly_independent_receipt')or{}).get('receipt_sha256')
                and wk.get('plan_sha256')==(c.get('conditional_plan')or{}).get('plan_sha256')
                and wk.get('score_authority') is False and wk.get('global_first_obstacle') is None
                and wk.get('net_RR') is None and wk.get('unknown_nearer_possible') is True):
                details['W1已证局部角色逐路径参考（仅完整周，动态边界复验；非全局目标/净RR/成交）']=wk['paths']
                e1=wk.get('e1_signal_close_reference')
                if (r['strategy']=='PA' and isinstance(e1,dict) and e1.get('scope')=='SIGNAL_CLOSE_FROZEN_KNOWN_RAW_ROLE_SUBSET_NOT_ENTRY_QUOTE'
                    and e1.get('path')=='E1' and e1.get('signal_close_anchor')==c.get('reference_current_close')
                    and e1.get('score_authority') is False and e1.get('actual_order') is False
                    and e1.get('unknown_nearer_possible') is True
                    and all(k in e1 and e1[k] is None for k in ('actual_first_quote','actual_entry','actual_fill','global_first_obstacle','effective_target','gross_scenario_RR','net_RR'))):
                    details['W1 PA E1信号收盘锚定局部条件目标（仅已证边界，实际第一报价未证，不计RR）']=e1
                if wk.get('exclusive_pa_ranges'):
                    details['W1 PA E8局部互斥条件毛RR范围（两分支均已证方可计算）']=wk['exclusive_pa_ranges']
        mn=c.get('monthly_known_role_path_reference')
        if isinstance(mn,dict) and mn.get('paths'):
            from .hybrid_math import digest
            from .hybrid_monthly_independent_pa import KNOWN_SUBSET_SCOPE
            mr=c.get('monthly_independent_receipt')or{}
            if (c.get('execution_period')=='MN' and c.get('lane')=='SYNTHETIC_ONLY'
                and mn.get('schema')=='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1'
                and mn.get('geometry_scope')==KNOWN_SUBSET_SCOPE
                and mn.get('raw_geometry_universe_complete') is False
                and mn.get('reference_sha256')==digest({k:v for k,v in mn.items()if k!='reference_sha256'})
                and mn.get('candidate_id')==c.get('candidate_id') and mn.get('snapshot_id')==c.get('snapshot_id')
                and mn.get('source_frame_sha256')==mr.get('derived_monthly_sha256')
                and mn.get('monthly_current_role_receipt_sha256')==mr.get('receipt_sha256')
                and mn.get('plan_sha256')==(c.get('conditional_plan')or{}).get('plan_sha256')
                and mn.get('score_authority') is False and mn.get('global_first_obstacle') is None
                and mn.get('net_RR') is None and mn.get('actual_fill') is None
                and mn.get('unknown_nearer_possible') is True):
                details['MN已证水平局部角色逐路径参考（仅完整月；角色须复验，非全局目标/净RR/成交）']=mn['paths']
                e1=mn.get('e1_signal_close_reference')
                if (r['strategy']=='PA' and isinstance(e1,dict) and e1.get('scope')=='SIGNAL_CLOSE_FROZEN_KNOWN_RAW_ROLE_SUBSET_NOT_ENTRY_QUOTE'
                    and e1.get('path')=='E1' and e1.get('signal_close_anchor')==c.get('reference_current_close')
                    and e1.get('score_authority') is False and e1.get('actual_order') is False
                    and e1.get('unknown_nearer_possible') is True
                    and all(k in e1 and e1[k] is None for k in ('actual_first_quote','actual_entry','actual_fill','global_first_obstacle','effective_target','gross_scenario_RR','net_RR'))):
                    details['MN PA E1信号收盘锚定局部条件目标（仅已证边界，实际第一报价未证，不计RR）']=e1
                if mn.get('exclusive_pa_ranges'):
                    details['MN PA E8局部互斥条件毛RR范围（两分支均已证方可计算）']=mn['exclusive_pa_ranges']
        higher=(c.get('higher_obstacle_diagnostic')or{}).get('known_combined_layout_paths')
        if isinstance(higher,dict) and higher.get('paths'):
            from .hybrid_math import digest
            if (higher.get('schema')=='GDT_PRIVATE_CROSS_PERIOD_KNOWN_LAYOUT_PATHS_V1'
                and higher.get('reference_sha256')==digest({k:v for k,v in higher.items()if k!='reference_sha256'})
                and higher.get('candidate_id')==c.get('candidate_id') and higher.get('snapshot_id')==c.get('snapshot_id')
                and higher.get('plan_sha256')==(c.get('conditional_plan')or{}).get('plan_sha256')
                and higher.get('local_reference_sha256')==(c.get('known_seven_path_reference')or{}).get('reference_sha256')
                and higher.get('score_authority') is False and higher.get('global_first_obstacle') is None):
                details['多周期已证局部边界条件性逐路径参考（非全局首障碍、非净RR、非成交）']=higher['paths']
                e1=higher.get('e1_signal_close_reference')
                if (r['strategy']=='PA' and isinstance(e1,dict) and e1.get('scope')=='SIGNAL_CLOSE_FROZEN_COMBINED_KNOWN_ROLE_SUBSET_NOT_ENTRY_QUOTE'
                    and e1.get('path')=='E1' and e1.get('signal_close_anchor')==c.get('reference_current_close')
                    and e1.get('score_authority') is False and e1.get('actual_order') is False
                    and e1.get('unknown_nearer_possible') is True
                    and all(k in e1 and e1[k] is None for k in ('actual_first_quote','actual_entry','actual_fill','global_first_obstacle','effective_target','gross_scenario_RR','net_RR'))):
                    details['PA E1信号收盘锚定跨周期条件目标（仅已证边界；实际第一报价未证，不计RR）']=e1
                if higher.get('exclusive_pa_ranges'):
                    details['PA E8跨周期互斥条件毛RR范围（两分支均已证才有范围，非全局目标/净RR/成交）']=higher['exclusive_pa_ranges']
                if c.get('lane')=='SYNTHETIC_ONLY':
                    dynamic=_higher_dynamic_reference_details(higher,(c.get('higher_obstacle_diagnostic')or{}).get('known_higher_d02_path_envelopes',[]))
                    if dynamic:details['W1斜向角色参考毛RR上限（合成条件观察，仍有未知首障碍，不计分）']=dynamic
        from .hybrid_g12_prospective import conditional_approach_prices
        approach_prices=conditional_approach_prices(c)
        if approach_prices is not None:
            details['G1/G2接近条件价格边界（当前区间及ATR不变的情景；非70分触发价、非成交、动态位置须复算）']=approach_prices
        plan=c.get('conditional_plan')
        if isinstance(plan,dict) and (plan.get('conditional_local_target_scenarios') or plan.get('reference_entry_paths') or plan.get('provisional_watch_paths') or plan.get('early_reference_target_scenarios')):
            # Source paired report is private; never copy these prices to the
            # public aggregate, ranking digest or production target fields.
            from .hybrid_conditional_plan import build as build_plan
            if plan==build_plan(c):
                if plan.get('provisional_watch_paths'):
                    details['G1/G2提前观察区域（临时边界与距离；正式信号保护位尚未知）']=plan['provisional_watch_paths']
                # Per-entry role evidence is computed independently of the
                # observed-close horizontal subset. A missing old close
                # scenario is not a reason to hide a valid new comparison.
                if plan.get('early_reference_target_scenarios') or (
                    c.get('strategy') in ('G1','G2') and plan.get('provisional_watch_paths')
                    and c.get('known_seven_path_reference') is not None):
                    label,scenario=_early_g12_scenario_display(c,plan)
                    details[label]=scenario
                if plan.get('reference_entry_paths'):
                    details['计划参考路径与风险距离（条件观察；非成交；动态位置须重新投影）']=plan['reference_entry_paths']
                if plan.get('conditional_pa_e4_reference'):
                    details['PA E4独立区边止损条件参考（非实际成交、非全局目标/净RR，不增加候选或评分）']=_pa_e4_scenario_display(c,plan)
                if plan.get('conditional_pa_oco_observations'):
                    details['PA E8互斥组合观察（非额外入场路径、非订单；同柱顺序未知）']=plan['conditional_pa_oco_observations']
                if plan.get('conditional_local_target_scenarios') or (
                    c.get('strategy') in ('PA','G3','G4','G5','G6')
                    and c.get('known_seven_path_reference') is not None
                    and plan.get('reference_entry_paths')):
                    label,scenario=_conditional_local_scenario_display(c,plan)
                    details[label]=scenario
        if len(modes)==4:
            details['证据归属（重复/未证为UNKNOWN）']=None if new is None else new.get('positive_atom_proof_ledger')
        yield from ['<dl>'+''.join('<dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd>' for k,v in details.items())+'</dl>']
        if r['strategy'] in ('G5','G6'):yield from ['<p>提前提示未来C点；新角色未验证不得标为已验证。</p>']
        elif r['strategy'] in ('G3','G4'):yield from ['<p>未来D点是布局观察，不是成交。</p>']
    yield from ['<h2>配对评分统计</h2><pre>'+esc(d['safe_summary'])+'</pre>',
        '<h2>覆盖、状态与数据时效</h2><pre>'+esc(d['coverage'])+'</pre>',
        '<p>G5/G6与G3/G4共享结构身份不等于跨快照确认转换。无真实下单；正式净RR≥1.5与M5不变。</p></body></html>']



def _render(d):
    """Legacy bytes API, exact existing rendering; writer uses bounded stream."""
    return b''.join(_html_chunks(d))


def _html_chunks(d,*,formal_board=None):
    for line in _render_lines(d,formal_board=formal_board):
        yield (line+'\n').encode()


def _json_chunks(value):
    # Same encoder options and trailing LF as base._json, except writing
    # one bounded buffer at a time rather than serializing the full object.
    encoder=json.JSONEncoder(ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
    for token in encoder.iterencode(value):yield token.encode()
    yield b'\n'


def _write_chunks(path,chunks):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    digest=sha256();buf=bytearray();size=0
    with os.fdopen(fd,'wb')as f:
        for chunk in chunks:
            base._require(type(chunk)is bytes,'PAIR_CHUNK_TYPE')
            size+=len(chunk)
            if len(buf)+len(chunk)>256*1024 and buf:
                f.write(buf);digest.update(buf);buf.clear()
            if len(chunk)>=256*1024:
                f.write(chunk);digest.update(chunk)
            else:buf.extend(chunk)
        if buf:f.write(buf);digest.update(buf)
        f.flush();os.fsync(f.fileno())
    return digest.hexdigest(),size


def _write(d,output,*,formal_board=None):
    p=base._output_parent(output)
    pin_path=p.with_name(p.name+'.receipt-pin.json')
    base._require(not pin_path.exists() and not pin_path.is_symlink(),'PAIR_RECOVERY_PIN_EXISTS')
    # Preserve exact bytes, full detail and receipt ordering. No cap change:
    # this writer historically allowed arbitrary artifact size; the archive
    # reader's independent 16MiB per-file gate remains unchanged.
    files={'paired-report.json':_json_chunks(d),'paired-report.zh.html':_html_chunks(d,formal_board=formal_board),
           'safe-summary.json':_json_chunks(d['safe_summary'])}
    os.mkdir(p,mode=0o700)
    written={name:_write_chunks(p/name,data)for name,data in files.items()}
    from . import hybrid_report_archive as safe
    for name,(h,size) in written.items():
        base._require(safe._hash_written_file(p/name,size)==h,'PAIR_READBACK')
    hashes={name:h for name,(h,_)in written.items()}
    receipt={'schema':'GDT_STAGE_PAIRED_REPORT_RECEIPT_V1','status':'COMPLETE_PRIVATE_REPORT_WRITE',
             'lane':d['lane'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','file_sha256':hashes}
    receipt_bytes=base._json(receipt)
    pin=sha256(receipt_bytes).hexdigest()
    # Persist the original writer-memory fingerprint independently of receipt.json.
    # A crash before the receipt completes cannot be indexed: recovery must
    # still verify all original bytes. Never reconstruct a missing trusted pin.
    base._write(pin_path,base._json({'schema':'GDT_PAIRED_ARCHIVE_RECOVERY_PIN_V1',
        'receipt_sha256':pin,'lane':d['lane'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}))
    fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    base._write(p/'receipt.json',receipt_bytes)
    base._require(safe._hash_written_file(p/'receipt.json',len(receipt_bytes))==pin,'PAIR_RECEIPT_READBACK')
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    return {'file_receipt':receipt,'safe_summary':d['safe_summary'],'recovery_receipt_sha256':pin}


def write_same_process(results,output,*,synthetic=False,model_definition_sha=None):
    """One-read registered-owner integration, no separate market/data request.

    This is an in-process function, never an external JSON ingestion CLI.
    The caller owns runtime authority; existing handoff checks remain mandatory.
    """
    base._output_parent(output)
    if model_definition_sha is not None:reviewed_model(model_definition_sha)
    scopes=[base._scope_from_owner(r,synthetic=synthetic) for r in results]
    roster=None
    if synthetic:
        roster=list({s['instrument_id']:{k:s[k] for k in ('instrument_id','symbol','name','pool')} for s in scopes}.values())
        roster.append({'instrument_id':'SYNTHETIC_UNRUN_ETF','symbol':'SYNTHETIC_UNRUN_ETF','name':'未运行模拟ETF','pool':'etf'})
    return _write(_build(scopes,synthetic=synthetic,fixture_roster=roster,model_definition_sha=model_definition_sha),output)
