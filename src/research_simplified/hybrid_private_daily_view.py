"""Compact directly readable private Chinese daily view of already-ranked report.

No new strategy calculation or ranking, no public publishing. The exact
complete original V2 archive is still the authoritative backup.
"""
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from math import isfinite
from collections import Counter
from . import hybrid_simple_backup as backup

MAX_BYTES=128*1024
SUFFIX='-daily-view.zh.txt'
PRIVATE_MARK='GDT私人中文日报'
FIXTURE_MARK='GDT合成测试日报（不是实际行情）'
BACKUP_MARK='GDT Mac本地备份参考日报（非云端实时日报）'
A_READY={'CURRENT_FORMAL_A_COMPLETE','PARTIAL_VERIFIED_SCOPE'}
SCORE_LABELS={'position':'关键位置','signal':'信号','proximity':'接近程度','reaction':'历史反应',
    'background_attention':'多周期/Attention','layout':'布局','freshness':'新鲜度','breakout':'突破','retest':'回踩',
    'attention':'Attention','timeliness':'时效','entry':'入场','target':'目标',
    'position_match':'位置匹配','reversal':'反转','protection':'保护'}
def _observed_coverage(report,synthetic):
    # Baseline coverage is already the trusted same-process report output.
    # It includes roster NOT_RUN placeholders and optional Treasury
    # references; neither an ID nor a score is source/capture coverage.
    if synthetic:return None
    from src.collectors.hybrid_personal_catalog import rows as roster_rows
    roster={a['instrument_id']:a['pool'] for a in roster_rows()}
    observed={}
    for row in report.get('coverage',()):
        aid,period=row.get('instrument_id'),row.get('period')
        if (aid in roster and row.get('pool')==roster[aid] and period in ('D1','H4')
                and row.get('actual_capture_at') is not None and row.get('source')
                and isinstance(row.get('source_frame_sha256'),str)
                and backup.HEX.fullmatch(row['source_frame_sha256'])):
            observed.setdefault(aid,set()).add(period)
    def counts(pool):
        ids={i for i,p in roster.items() if pool is None or p==pool}
        seen=ids&set(observed)
        return (len(seen),len(ids),sum(observed[i]=={'D1','H4'} for i in seen))
    return {p:counts(p) for p in (None,'global','etf','reserve')}

def _conditional_detail(detail):
    """Report exact same-event sealed reference plan; no new math or fill."""
    from .hybrid_math import digest
    p=detail.get('conditional_plan')
    if not isinstance(p,dict):return None
    if (p.get('schema')!='GDT_PRIVATE_CONDITIONAL_PLAN_V1'
            or p.get('publication')!='BLOCKED_PRIVATE_ONLY' or p.get('M5')!='LOCKED'
            or p.get('candidate_id')!=detail.get('candidate_id') or p.get('snapshot_id')!=detail.get('snapshot_id')
            or p.get('plan_sha256')!=digest({k:v for k,v in p.items() if k!='plan_sha256'})
            or p.get('actual_order') is not False or p.get('actual_entry') is not None or p.get('actual_stop') is not None
            or p.get('score_authority') is not False or p.get('formal_trade_eligible') is not None):return None
    return p

def _score_basis(score):
    entries=[]
    for k,c in (score.get('components') or {}).items():
        if (isinstance(c,dict) and type(c.get('lower'))in (int,float) and type(c.get('weight'))in (int,float)
                and isfinite(c['lower']) and isfinite(c['weight'])):
            entries.append(SCORE_LABELS.get(k,k)+' '+str(c['lower'])+'/'+str(c['weight']))
    return '；'.join(entries) if entries else 'UNKNOWN'

def _text(x):
    if x is None:return 'UNKNOWN'
    if type(x)is bool:return '是' if x else '否'
    if type(x)in (int,float):return str(x) if isfinite(x) else 'UNKNOWN'
    if isinstance(x,str):return x.replace('\n',' ').replace('\r',' ')[:300]
    if isinstance(x,(tuple,list)) and len(x)<=10:return ' / '.join(_text(y)for y in x)
    return 'UNKNOWN'
def _line(fields):return '；'.join(k+' '+_text(v)for k,v in fields)
def _count_rows(rows):
    backup.need(type(rows)is list and len(rows)<=10,'DAILY_VIEW_TOP10_SCOPE')
    return rows

def render(report,*,analysis_at,report_receipt_sha256,synthetic=False,report_day=None):
    lane='SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT'
    backup.need(report.get('lane')==lane and report.get('M5')=='LOCKED'
        and report.get('publication')=='BLOCKED_PRIVATE_ONLY'
        and backup.HEX.fullmatch(report_receipt_sha256),'DAILY_VIEW_PRIVATE_SCOPE')
    backup.need(analysis_at.tzinfo is not None,'DAILY_VIEW_CLOCK')
    local=analysis_at.astimezone(ZoneInfo('Australia/Adelaide'))
    # Logical production date is fixed by the daily transaction. If the
    # report finishes after midnight, retain its run-date identity, while
    # showing the exact actual analysis clock. A backup-reference report
    # is never permitted to masquerade as a cloud current-day view.
    day=local.date().isoformat() if report_day is None else report_day
    backup.need(isinstance(day,str) and datetime.fromisoformat(day).date().isoformat()==day,'DAILY_VIEW_REPORT_DAY')
    backup_ref=(report.get('report_source') or {}).get('mode')=='MAC_OFFLINE_BACKUP_REFERENCE'
    mark=FIXTURE_MARK if synthetic else BACKUP_MARK if backup_ref else PRIVATE_MARK
    lines=[mark+' '+day,
           'Adelaide分析时点：'+local.isoformat(),'完整私人日报回执SHA256：'+report_receipt_sha256,
           '仅本人登录私人Drive查看；非自动交易、非实际成交。正式净RR门槛≥1.5；缺证保持UNKNOWN。',
           '本文件只摘录同一批已计算及已排序结果，完整解释及V2分段原报告另有备份。']
    if backup_ref:lines.append('备份标记日：'+_text(report['report_source'].get('backup_marker_day'))+'；本地无联网采集，不代表当前云端日报。')
    if day!=local.date().isoformat():lines.append('日报归属日与实际分析日不同；保留真实分析时点，不将延迟视为实时。')
    if report.get('formal_decision_clock'):
        clock=report['formal_decision_clock']
        lines.append('正式分析决策时钟：'+_line([('模式',clock.get('mode')),('正式截止UTC',clock.get('formal_decision_at_utc')),('独立审定UTC',clock.get('independent_review_at_utc')),('实际正式分析边界UTC',clock.get('current_decision_boundary_at_utc')),('B分析UTC',clock.get('B_analysis_at_utc'))]))
    if report.get('formal_as_of_reference') is not None:
        lines.append('AS_OF_REVIEWED_CUTOFF_NOT_CURRENT：历史审定时点只读参考，非当前A榜，不更新当前活动库存；完整历史参考见私人报告。')
    freshness=report.get('formal_source_current_freshness')or{}
    counts=report.get('safe_summary')or{}
    lines+=['','行情覆盖：'+_line([('正式源当前状态',freshness.get('status')),('已验最新资产',freshness.get('verified_latest_asset_count')),
            ('本次请求',freshness.get('requested_asset_count')),('候选数',counts.get('total_candidate_count'))]),
            '正式源与B榜行情分别验收；未覆盖或未验证市场不视为没有机会。']
    cov_actual=_observed_coverage(report,synthetic)
    if cov_actual is not None:
        seen,target,both=cov_actual[None]
        lines.append('已读合法私人OHLC范围（非正式最新市场证明）：'+str(seen)+'/'+str(target)
            +'资产；D1/H4两周期齐 '+str(both)+'；单周期 '+str(seen-both)+'；未覆盖 '+str(target-seen)+'。')
    else:lines.append('合成测试不计入任何真实OHLC资产覆盖。')
    a=report.get('formal_A_board')or{};att=report.get('independent_attention')or{}
    why=Counter(str(x.get('status','UNKNOWN'))[:100] for x in freshness.get('per_asset',())
                if isinstance(x,dict) and x.get('actual_latest_market_verified') is not True)
    if why:lines.append('正式源缺证摘要：'+'；'.join(k+' '+str(n) for k,n in sorted(why.items())))
    ad=a.get('diagnostics')or{};reasons=ad.get('reason_counts')or{}
    if isinstance(reasons,dict) and reasons:
        lines.append('正式A库存缺证摘要：'+'；'.join(_text(k)+' '+_text(n) for k,n in sorted(reasons.items())[:12]))
    # Exact selected candidate identity, never rank or choose another row.
    details={}
    for row in report.get('pair_rows',[]):
        key=(row.get('asset'),row.get('candidate_id'))
        backup.need(key not in details,'DAILY_VIEW_DUPLICATE_CANDIDATE')
        details[key]=row
    for pool,title in (('global','全球市场'),('etf','ETF')):
        lines+=['','===== '+title+' =====']
        ap=(a.get('pools')or{}).get(pool)or{}
        astate=ap.get('status','NOT_RUN_EVIDENCE_INCOMPLETE')
        lines+=['A榜 TOP10（正式机会）：'+_line([('状态',astate),('已验授权资产',ap.get('verified_assets')),
                ('授权范围',ap.get('required_assets')),('目标范围',ap.get('target_assets'))])]
        entries=ap.get('entries')
        if astate in A_READY and type(entries)is list:
            for n,row in enumerate(_count_rows(entries),1):
                p=row.get('display_plan')or{}
                backup.need(row.get('eligible') is True and row.get('formal_status')=='ELIGIBLE'
                            and p.get('rr_net') is not None and p['rr_net']>=1.5,'DAILY_VIEW_UNQUALIFIED_A_ROW')
                lines.append(str(n)+'. '+_line([('资产',row.get('symbol') or row.get('instrument_id')),('策略',row.get('method_label')),
                      ('方向',row.get('formal_direction')),('周期',p.get('timeframe')),('路径',p.get('path_id')),('评分',row.get('rank_score')),
                      ('参考入场',p.get('entry')),('止损',p.get('stop')),('有效目标',p.get('target')),('正式净RR',p.get('rr_net'))]))
            if not entries:lines.append('已验授权范围无正式合格机会；未覆盖市场仍未知。')
        else:lines.append('未完成完整当前正式资格验收，A榜保持UNKNOWN；不等于市场无机会。')
        b=(report.get('boards')or{}).get('new',{}).get(pool,[])
        cov=(report.get('pool_coverage')or{}).get(pool)or{}
        lines+=['B榜 TOP10（参考机会，不是正式交易资格）：'+_line([('状态',cov.get('ranking_status')),('覆盖',cov.get('coverage')),
                ('实算策略格',cov.get('computed_strategy_cells')),('范围内策略格',cov.get('expected_strategy_cells'))])]
        if cov_actual is not None:
            seen,target,both=cov_actual[pool]
            lines.append('该市场已读OHLC资产 '+str(seen)+'/'+str(target)+'；D1/H4齐 '+str(both)+'；未覆盖 '+str(target-seen)+'。')
        for n,row in enumerate(_count_rows(b),1):
            matched=details.get((row.get('asset'),row.get('candidate_id')))
            backup.need(matched is not None and matched.get('new',{}).get('display_eligible') is True
                        and matched['new']['score_lower']==row.get('score_lower'),'DAILY_VIEW_B_SELECTION_MISMATCH')
            d=matched.get('detail')or{}
            lines.append(str(n)+'. '+_line([('资产',row.get('symbol')),('策略',row.get('strategy')),('方向',row.get('direction')),
                  ('周期',matched.get('period')),('阶段',matched.get('phase')),('可靠评分',row.get('score_lower')),
                  ('位置',d.get('position_type')),('同资产方向冲突',row.get('direction_conflict')),
                  ('行情截止',matched.get('last_market_label')),('获取UTC',matched.get('actual_capture_at')),('来源',matched.get('source')),
                  ('风险提示',d.get('risk_notes'))]))
            lines.append('   评分依据（各组可靠下界/权重）：'+_score_basis(matched['new'])+'；未证条件 '+_text(d.get('unknown_conditions')))
            plan=_conditional_detail(d)
            if plan is not None:
                lines.append('   条件布局（非成交）：'+_line([('原区域',plan.get('observation_zone')),('触发条件',plan.get('trigger_condition')),
                    ('失效条件',plan.get('invalidation_condition')),('条件保护',plan.get('conditional_model_protection')),
                    ('提前观察保护边界',plan.get('provisional_watch_boundary'))]))
            else:lines.append('   触发/失效及条件布局需原同事件证据；当前UNKNOWN。')
            seven=d.get('known_seven_path_reference')
            checked=False
            if plan is not None and isinstance(seven,dict):
                from .hybrid_math import digest
                checked=(seven.get('schema')=='GDT_PRIVATE_KNOWN_SEVEN_PATH_REFERENCES_V1'
                    and seven.get('reference_sha256')==digest({k:v for k,v in seven.items()if k!='reference_sha256'})
                    and seven.get('candidate_id')==d.get('candidate_id') and seven.get('snapshot_id')==d.get('snapshot_id')
                    and seven.get('plan_sha256')==plan.get('plan_sha256')
                    and seven.get('score_authority')is False and seven.get('global_first_obstacle') is None)
            shown=0
            if checked:
                paths=seven.get('paths')or[]
                backup.need(type(paths)is list and len(paths)<=20,'DAILY_VIEW_B_PATH_SCOPE')
                for p in paths:
                    lines.append('   条件路径 '+_line([('编号',p.get('path')),('状态',p.get('status')),
                        ('参考入场',p.get('reference_entry')),('参考保护',p.get('reference_stop')),
                        ('已证局部近障碍',p.get('nearest_known_raw_edge')),('障碍类型',p.get('nearest_known_raw_method')),
                        ('风险距离',p.get('risk_distance')),('局部参考目标',p.get('known_subset_buffered_target')),('参考毛RR',p.get('gross_scenario_RR')),
                        ('正式净RR',None)]))
                    shown+=1
                if paths:lines.append('   各路径独立或互斥，不合并收益；全局首障碍/正式目标及正式净RR未证。')
            elif isinstance(seven,dict):
                lines.append('   原七路径参考证据未完整核验，不使用该逐路径目标/RR。')
            if plan is not None and not shown:
                # An earlier same-event plan may have explicitly verified
                # local-only scenario arithmetic even without the seven-path
                # receipt. Display its own sealed values, never call those
                # a formal effective target/stop or known executable net RR.
                groups=(('early_reference_target_scenarios','EARLY_G12_REFERENCE_ONLY_KNOWN_LOCAL_EDGE_NOT_EFFECTIVE_FIRST_OBSTACLE','提前局部情景'),
                        ('conditional_local_target_scenarios','KNOWN_CURRENT_LOCAL_EDGE_IF_RETAINED_NOT_EFFECTIVE_FIRST_OBSTACLE','条件局部情景'))
                for key,scope,label in groups:
                    scenarios=plan.get(key)or[]
                    backup.need(type(scenarios)is list and len(scenarios)<=20,'DAILY_VIEW_LOCAL_SCENARIO_SCOPE')
                    for p in scenarios:
                        if (p.get('scope')!=scope or p.get('score_authority')is not False
                                or p.get('net_RR') is not None or p.get('global_first_obstacle') is not None):continue
                        lines.append('   '+label+' '+_line([('编号',p.get('path')),('参考入场',p.get('reference_entry')),
                            ('条件/临时保护',p.get('provisional_reference_stop',p.get('conditional_protection'))),
                            ('局部参考目标',p.get('reference_target',p.get('known_subset_buffered_target'))),
                            ('参考毛RR',p.get('gross_reference_RR',p.get('gross_scenario_RR'))),('正式净RR',None)]))
                        shown+=1
                if not shown:
                    for p in list(plan.get('reference_entry_paths')or[])+list(plan.get('provisional_watch_paths')or[]):
                        lines.append('   参考路径 '+_line([('编号',p.get('path')),('参考入场',p.get('reference_price')),
                            ('条件/临时保护',p.get('provisional_boundary',plan.get('conditional_model_protection'))),
                            ('条件',p.get('condition')),('正式净RR',None)]))
            if not shown:lines.append('   参考目标/RR未证；不以缺证阻断B候选。')
            # Existing same-candidate owner cost scenario only. It neither
            # supplies an authenticated executable quote nor modifies score.
            bc=d.get('owner_broker_context')or{}
            net_count=0
            if (bc.get('status')=='OWNER_BROKER_CONTEXT_SCENARIO_ONLY'
                    and bc.get('score_authority') is False and bc.get('actual_quote_verified') is False
                    and bc.get('actual_cost_verified') is False and bc.get('formal_net_RR') is None
                    and bc.get('formal_trade_eligible') is None
                    and isinstance(bc.get('owner_input_sha256'),str) and backup.HEX.fullmatch(bc['owner_input_sha256'])):
                paths=bc.get('scenario_paths')or[]
                backup.need(type(paths)is list and len(paths)<=20,'DAILY_VIEW_REFERENCE_COST_SCOPE')
                for p in paths:
                    n=p.get('conditional_net_RR_cost_scenario')
                    if (type(n) in (int,float) and isfinite(n) and p.get('formal_net_RR') is None
                            and p.get('formal_trade_eligible') is None):
                        lines.append('   用户成本情景参考净RR（未独立认证，不计分） '+_line([
                            ('路径',p.get('path')),('参考净RR',n),('正式净RR',None)]))
                        net_count+=1
            if not net_count:lines.append('   参考净RR UNKNOWN；正式净RR UNKNOWN。')
        if not b:lines.append('本次未展示B候选；覆盖缺口仍保留，不能解释为全市场无机会。')
        lines+=['Attention TOP10（独立关注，不代替A或B）：'+_line([('状态',att.get('coverage')),
                ('已验资产',att.get('verified_asset_count'))])]
        ar=att.get(pool+'_attention',[])
        for n,row in enumerate(_count_rows(ar),1):
            lines.append(str(n)+'. '+_line([('资产',row.get('symbol')or row.get('instrument_id')),('Attention',row.get('attention')),
                                            ('结构状态',row.get('structure_state'))]))
        if not ar:lines.append('未展示独立Attention；缺证范围不是零机会。')
    raw=('\n'.join(lines)+'\n').encode('utf-8')
    backup.need(0<len(raw)<=MAX_BYTES,'DAILY_VIEW_SIZE')
    return raw

def write_view(report,output,*,analysis_at,report_receipt_sha256,synthetic=False,report_day=None):
    p=Path(output).with_name(Path(output).name+SUFFIX)
    raw=render(report,analysis_at=analysis_at,report_receipt_sha256=report_receipt_sha256,synthetic=synthetic,report_day=report_day)
    backup.private(p.parent);backup.write(p,raw)
    backup.need(backup.source(p).read_bytes()==raw,'DAILY_VIEW_LOCAL_READBACK')
    return {'status':'PRIVATE_VIEW_PREPARED','file':p.name,'sha256':backup.sha(raw),'bytes':len(raw)}

def publish_committed_view(store,manifest,day,*,local_file=None,synthetic=False):
    """Publish only a view whose bytes were committed to a regular backup.

    Direct immutable dated object in the same private folder, not Pages.
    A same-day retry restores only the small existing view chunk, never
    recomputes the report or recaptures data.
    """
    if synthetic:backup.need(type(store)is backup.LocalStore,'DAILY_VIEW_SYNTHETIC_STORE_ONLY')
    backup.need(isinstance(day,str) and datetime.fromisoformat(day).date().isoformat()==day,'DAILY_VIEW_DAY')
    keys=[k for k in manifest['files'] if k.endswith(SUFFIX)]
    if not keys:return {'status':'PRIVATE_DAILY_VIEW_NOT_AVAILABLE_IN_COMMITTED_BACKUP'}
    backup.need(len(keys)==1,'DAILY_VIEW_COMMITTED_FILE_COUNT')
    key=keys[0];spec=manifest['files'][key]
    backup.need(key.startswith(day+'-') and Path(key).name==key and 0<spec['bytes']<=MAX_BYTES
        and len(spec['segments'])==1 and spec['segments'][0]==[spec['sha256'],spec['bytes']]
        and backup.HEX.fullmatch(spec['sha256']),'DAILY_VIEW_COMMITTED_FILE_SCOPE')
    if local_file is not None:
        p=Path(local_file);backup.need(p.name==key,'DAILY_VIEW_LOCAL_COMMITTED_NAME')
        raw=backup.source(p).read_bytes()
    else:
        chunk_prefix=spec.get('chunk_prefix',backup.PREFIX+'chunk-')
        backup.need(chunk_prefix in (backup.PREFIX+'chunk-',backup.PREFIX+'recovery-chunk-'),'DAILY_VIEW_CHUNK_SCOPE')
        raw=store.get(chunk_prefix+spec['sha256'])
    backup.need(len(raw)==spec['bytes'] and backup.sha(raw)==spec['sha256'],'DAILY_VIEW_COMMITTED_BYTE_MISMATCH')
    mark=FIXTURE_MARK if synthetic else PRIVATE_MARK
    backup.need(raw.decode('utf-8').splitlines()[0]==mark+' '+day,'DAILY_VIEW_ACTUAL_OR_DAY_MISMATCH')
    name=backup.PREFIX+('fixture-' if synthetic else '')+'daily-view-'+day+'.zh.txt'
    store.put_text(name,raw)
    backup.need(store.get(name)==raw,'DAILY_VIEW_DIRECT_READBACK')
    from .hybrid_daily_view_readback import record
    receipt=record(store,day,name,raw,manifest=manifest,key=key,synthetic=synthetic)
    return {'status':'PRIVATE_DAILY_VIEW_READY' if not synthetic else 'SYNTHETIC_DAILY_VIEW_ONLY',
            'name':name,'sha256':backup.sha(raw),'bytes':len(raw),**receipt}
