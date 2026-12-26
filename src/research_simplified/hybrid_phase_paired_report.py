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
import os,re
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


def _render(d):
    esc=lambda x:escape(base._text(x))
    h=['<!doctype html><html lang="zh"><meta charset="utf-8"><title>雷达阶段评分同批对照</title><body>',
       '<h1>全球关键位置雷达 — 阶段评分同批对照</h1>',
       '<p>'+esc(d['lane'])+'；实际生成 UTC '+esc(d['generated_at_utc'])+'；私人限定范围。不是正式交易资格、盈利验证或08:30实际发布。只按可靠下界排序；不补榜、不使用可能上界。原基准保留。</p>']
    modes=('old','v1_0','v1_1','new') if 'v1_1' in d['boards'] else ('old','v1_0','new') if 'v1_0' in d['boards'] else MODES
    if len(modes)==4:
        h+=['<p>经独立审核的阶段评分1.2（证据归属门禁）；当前同一证据上的原评分、1.0、1.1仅对照，不代表历史首次分数。定义 '+esc(d['stage_score_definition'])+'。仅1.2可靠下界作为新版排名。</p>']
    elif len(modes)==3:
        h+=['<p>经独立审核的阶段评分1.1（当前条件性背景）；原评分、1.0仅比较，不替代旧日报或正式资格。定义 '+esc(d['stage_score_definition'])+'。本次新捕获同候选，未复算旧记录。</p>']
    for pool,title in (('global','全球市场'),('etf','ETF')):
        h+=['<h2>'+title+'</h2><p>实际扫描覆盖与缺口：'+esc(d['pool_coverage'][pool])+'</p>',
            '<table border="1"><tr><th>原评分 TOP10（同批基准）</th>'+('<th>阶段评分1.0（仅对照）</th>' if len(modes)>=3 else '')+('<th>阶段评分1.1（仅对照）</th>' if len(modes)==4 else '')+'<th>新版阶段评分 TOP10（探索）</th></tr>']
        for i in range(max([len(d['boards'][m][pool]) for m in modes]+[1])):
            t=[]
            for m in modes:
                b=d['boards'][m][pool];v=b[i] if i<len(b) else None
                t.append('<td>'+esc(None if v is None else (v['symbol'],v['strategy'],base.METHOD_NAMES[v['strategy']],v['direction'],v['score_lower'],v['direction_conflict']))+'</td>')
            h+=['<tr>'+''.join(t)+'</tr>']
        h+=['</table><p>没有显示项不等于全市场没有机会；未计算范围仍未知。</p>']
    h+=['<h2>同候选实际评分及风险解释（含未入榜）</h2>']
    for r in d['pair_rows']:
        c=r['detail'];new=r['new']
        h+=['<h3>'+esc(r['symbol'])+' '+esc(r['strategy'])+' '+esc(base.METHOD_NAMES[r['strategy']])+' '+esc(r['period'])+' '+esc(r['phase'])+'</h3>',
            '<p>原评分 '+esc([r['old']['score_lower'],r['old']['score_upper']])+'；新版可靠/可能上界 '+esc(None if new is None else [new['score_lower'],new['score_upper']])+'；门槛 '+esc(r['old']['threshold'])+'；未评分 '+esc(r['new_score_unavailable_reason'])+'</p>']
        if len(modes)>=3:
            prior=r.get('v1_0')
            h+=['<p>1.0对照可靠/可能上界 '+esc(None if prior is None else [prior['score_lower'],prior['score_upper']])+
                '；1.1条件背景状态 '+esc(None if new is None else new.get('context_status'))+'。</p>']
        if len(modes)==4:
            prior11=r.get('v1_1')
            h+=['<p>1.1同证据对照 '+esc(None if prior11 is None else [prior11['score_lower'],prior11['score_upper']])+'；1.2归属状态 '+esc(None if new is None else new.get('ownership_status'))+'。</p>']
        details={'方向':r['direction'],'位置类型/周期':[c.get('position_type'),c.get('origin_period')],
                 'A/B/C/D结构证据':c.get('structure_evidence'),'未证条件':c.get('unknown_conditions'),
                 '原评分依据':r['old']['components'],'新版评分依据':None if new is None else new['components'],
                 '实际行情截止':r['last_market_label'],'实际获取时间UTC':r['actual_capture_at'],'数据源及限制':[r['source'],r['scope_reason']],
                 '参考布局几何（非成交）':c.get('layout_geometry_bounds'),'保护侧结构边界':c.get('protective_structure_edge'),
                 '条件保护（非实际止损）':c.get('conditional_model_protection'),'实际入场':c.get('actual_entry'),'实际止损':c.get('actual_stop'),
                 '参考目标':c.get('target'),'参考RR':c.get('reference_RR'),'主要风险':c.get('risk_notes'),'硬阻断':None if new is None else new['blocked_reasons']}
        if len(modes)==4:
            details['证据归属（重复/未证为UNKNOWN）']=None if new is None else new.get('positive_atom_proof_ledger')
        h+=['<dl>'+''.join('<dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd>' for k,v in details.items())+'</dl>']
        if r['strategy'] in ('G5','G6'):h+=['<p>提前提示未来C点；新角色未验证不得标为已验证。</p>']
        elif r['strategy'] in ('G3','G4'):h+=['<p>未来D点是布局观察，不是成交。</p>']
    h+=['<h2>配对评分统计</h2><pre>'+esc(d['safe_summary'])+'</pre>',
        '<h2>覆盖、状态与数据时效</h2><pre>'+esc(d['coverage'])+'</pre>',
        '<p>G5/G6与G3/G4共享结构身份不等于跨快照确认转换。无真实下单；正式净RR≥1.5与M5不变。</p></body></html>']
    return ('\n'.join(h)+'\n').encode()


def _write(d,output):
    p=base._output_parent(output)
    files={'paired-report.json':base._json(d),'paired-report.zh.html':_render(d),
           'safe-summary.json':base._json(d['safe_summary'])}
    os.mkdir(p,mode=0o700)
    for name,data in files.items():base._write(p/name,data)
    hashes={name:sha256(data).hexdigest() for name,data in files.items()}
    for name,h in hashes.items():base._require(sha256((p/name).read_bytes()).hexdigest()==h,'PAIR_READBACK')
    receipt={'schema':'GDT_STAGE_PAIRED_REPORT_RECEIPT_V1','status':'COMPLETE_PRIVATE_REPORT_WRITE',
             'lane':d['lane'],'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','file_sha256':hashes}
    base._write(p/'receipt.json',base._json(receipt))
    return {'file_receipt':receipt,'safe_summary':d['safe_summary']}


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
