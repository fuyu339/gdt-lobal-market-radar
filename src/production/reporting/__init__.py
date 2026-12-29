"""Production daily 61-asset output, append-only archival and machine-readable audit."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from collections import Counter
import csv,json,html,os,tempfile
from math import isfinite
from copy import deepcopy

BOARD_DISPLAY={
 "global_attention":"全球关键位置关注TOP10",
 "global_opportunities":"全球有效交易机会TOP10",
 "etf_attention":"A股ETF关键位置关注TOP10",
 "etf_opportunities":"A股ETF有效交易机会TOP10"
}
UNKNOWN="UNKNOWN"

def num(x):
    try:
        v=float(x)
        return v if isfinite(v) else None
    except (ValueError,TypeError):return None

def ratio(n,d):
    return {"numerator":n,"denominator":d,"rate":n/d if n is not None and d else None}

def status_statistics(rows,source_metrics=None):
    """Ch38 counts: NOT_RUN not successful. Rate denominators fixed core N."""
    source_metrics=source_metrics or {}
    output={}
    for pool in ("global","etf","core"):
        relevant=[r for r in rows if pool=="core" or r["pool"]==pool]
        n=len(relevant)
        base=deepcopy(source_metrics.get(pool,{}))
        def pass_count(key):
            return sum(r.get(key) is True for r in relevant)
        base["pa_completed_rate"]=ratio(pass_count("pa_analysis_completed"),n)
        base["g_completed_rate"]=ratio(pass_count("g_analysis_completed"),n)
        base["only_pa_eligible"]=sum(r.get("pa_pass") is True and r.get("g_pass") is not True for r in relevant)
        base["only_g_eligible"]=sum(r.get("g_pass") is True and r.get("pa_pass") is not True for r in relevant)
        base["dual_strategy_eligible"]=sum(r.get("pa_pass") is True and r.get("g_pass") is True for r in relevant)
        base["conflicts"]=sum(r.get("formal_status")=="CONFLICT" for r in relevant)
        base["formal_eligible"]=sum(r.get("eligible") is True for r in relevant)
        # Ch29 path-level economic sufficiency is distinct from whole
        # opportunity eligibility. Only compact non-price counts from the
        # actual integration boundary enter these report metrics.
        rr=Counter();unadmitted=Counter();statuses=Counter()
        for r in relevant:
            e=r.get("formal_rr_evidence_summary")or{}
            statuses[e.get("status","NOT_RUN")]+=1
            for key in ("QUALIFIED","PROVED_NEGATIVE","UNKNOWN"):
                for dest,name in ((rr,"classification_counts"),(unadmitted,"unadmitted_classification_counts")):
                    count=(e.get(name)or{}).get(key,0)
                    if type(count)is int and count>=0:dest[key]+=count
        base["formal_path_rr_evidence"]={"scope_assets":n,"asset_status_counts":dict(statuses),
            "admitted_path_classification_counts":dict(rr),"unadmitted_path_classification_counts":dict(unadmitted),
            "formal_trade_eligibility_is_separate":True,"M5":"LOCKED"}

        base["data_grade_counts"]=dict(Counter(r.get("quality_grade") or UNKNOWN for r in relevant))
        if "scan_rate" not in base:base["scan_rate"]=ratio(sum(bool(r.get("probe_log") or r.get("verified_archive")) for r in relevant),n)
        for k in ("primary_first_rate","backup_recovery_rate","update_success_rate","latest_available_rate","dual_source_rate","data_5_5_rate","repairs_rate"):
            if k not in base:base[k]=ratio(None,None)
        for p in ("MN","W1","D1","H4"):
            base.setdefault("period_"+p+"_verified_rate",ratio(sum(r.get("periods",{}).get(p,{}).get("approved") is True for r in relevant),n))
        output[pool]=base
    return output

def _value(v):
    if v is None:return "UNKNOWN"
    if isinstance(v,(dict,list,tuple)):return json.dumps(v,ensure_ascii=False,sort_keys=True,default=str)
    if isinstance(v,bool):return "TRUE" if v else "FALSE"
    return str(v)

def _t(v): return _value(v).replace("|","\\|").replace("\n"," ")

def _table(fields,rows):
    lines=["|"+"|".join(h for _,h in fields)+"|","|"+"|".join("---" for _ in fields)+"|"]
    lines+=["|"+"|".join(_t(row.get(k)) for k,_ in fields)+"|" for row in rows]
    return lines

def _json(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False,default=str)+"\n",encoding="utf-8")

GLOBAL_FIELDS=[("instrument_id","编号"),("symbol","代码"),("name","名称"),("close","收盘"),("close_time","时间"),("MN_structure","MN结构"),
    ("W1_structure","W1结构"),("D1_structure","D1结构"),("H4_structure","H4状态"),("support","主要支撑"),
    ("resistance","主要阻力"),("zone_stars","关键区星级"),("attention","关注度"),("pa_status","PA状态"),("g_status","G状态"),
    ("quality_grade","数据质量"),("formal_status","正式资格"),("primary_reason","未入榜原因")]
ETF_FIELDS=[("instrument_id","编号"),("symbol","代码"),("name","名称"),("category","类别"),("close","收盘"),
    ("MN_structure","MN结构"),("W1_structure","W1结构"),("D1_structure","D1结构"),("support","关键支撑"),("resistance","关键阻力"),
    ("zone_stars","星级"),("attention","关注度"),("pa_status","PA状态"),("g_status","G状态"),("avg_turnover_20_cny","成交额"),
    ("premium_pct","估值风险/可比溢价"),("formal_status","正式资格"),("primary_reason","未入榜原因")]
ATTENTION_FIELDS=[("rank","名次"),("code_name","代码及名称"),("zone","关键位置"),("stars","星级"),("distance","当前距离"),
                  ("attention","关注度"),("state","市场状态"),("next_condition","下一观察条件")]
OPP_FIELDS=[("rank","名次"),("code_name","代码及名称"),("method_label","满足方法"),("direction","方向"),("timeframe","执行周期"),
            ("signal_time","信号日期"),("confirmation_time","确认日期"),("entry","入场参考"),("stop","保护边界"),
            ("target","首目标"),("rr_net","当前净RR"),("rank_score","独立评分"),("grade","机会等级"),
            ("invalid_condition","失效条件"),("quality_grade","数据质量")]
ETF_ATTENTION_FIELDS=ATTENTION_FIELDS+[("category","行业/主题"),("premium_pct","可比估值溢价"),("etf_limitations","估值风险说明")]
ETF_OPP_FIELDS=OPP_FIELDS+[("category","行业/主题"),("etf_limitations","ETF专项交易限制")]

def _card(a,report):
    """Ch42 required evidence sections: retain explicit unknown fields instead
    of inferring from incomplete plan or a model's other strategy."""
    p=a.get("display_plan") or {}
    pa=[x for x in a.get("plans",[]) if x.get("method")=="PA"]
    g=[x for x in a.get("plans",[]) if x.get("method")=="G"]
    z=a.get("zone") or {}
    return {"A_基础信息":{**{k:a.get(k) for k in ("instrument_id","symbol","name","close","close_time","quality_grade")},"timeframe":p.get("timeframe")},
            "B_大周期结构":{**{k:a.get(k) for k in ("MN_structure","W1_structure","D1_structure")},"divergences":a.get("timeframe_or_zone_divergences")},
            "C_关键位置":{"zone_lower":z.get("zone_lower",a.get("zone_lower")),"zone_upper":z.get("zone_upper",a.get("zone_upper")),
                "stars":z.get("zone_stars",a.get("zone_stars")),"anchors":z.get("anchor_dates"),"tests":z.get("test_count"),
                "identified_at":z.get("created_at"),"zone":a.get("zone")},
            "D_裸K分析":{"status":a.get("pa_status"),"core_pattern":a.get("pa_core_pattern"),"premise_A":a.get("pa_premise_A"),
                "premise_B":a.get("pa_premise_B"),"K1_K5":a.get("pa_k_details"),"stars":a.get("pa_stars"),
                "independent_entry_paths":pa},
            "E_老耿分析":{"status":a.get("g_status"),"G1_G4":a.get("g_directional_paths"),"P_S_M":a.get("g_P_S_M"),
                "breakout_retest":a.get("g_breakout_retest"),"ADX_DI":a.get("g_ADX_DI"),"confirmation_time":a.get("g_confirmation_time"),"independent_paths":g},
            "F_入场与空间":{k:p.get(k) for k in ("quote","entry","stop","nearest_obstacle","target","rr_standard","rr_plan","rr_best","rr_current","rr_net","cost_evidence","quote_verified","cost_verified","formal_path_rr_classification","formal_path_rr_receipt_verified","formal_path_rr_reason")},
            "G_场景与风险":{"continuation":p.get("continuation_condition"),"waiting":p.get("waiting_condition"),
                "invalidation":p.get("invalid_condition"),"remaining_bars":p.get("remaining_bars"),
                "risks":a.get("reject_reasons"),"independent_scores":[{k:x.get(k) for k in ("method","score","score_details","common_facts","independent_facts")} for x in pa+g],
                "change":next((x for x in report.get("changes",[]) if x.get("instrument_id")==a.get("instrument_id")),None)}}

def board_rows(board,entries):
    out=[]
    for i,a in enumerate(entries,1):
        p=a.get("display_plan") or {}
        row={"rank":i,"code_name":str(a.get("symbol"))+" "+str(a.get("name"))+("（备用池）" if a.get("pool")=="reserve" else ""),
             "instrument_id":a["instrument_id"],"method_label":a.get("method_label"),"rank_score":a.get("rank_score"),
             **{k:p.get(k) for k in ("direction","timeframe","signal_time","confirmation_time","entry","stop","target","rr_net","grade","invalid_condition")},
             "quality_grade":a.get("quality_grade"),"zone":a.get("zone"),"stars":a.get("zone_stars"),
             "distance":a.get("current_distance"),"attention":a.get("attention"),"state":a.get("structure_state"),
             "next_condition":a.get("next_observation_condition"),"category":a.get("category"),"premium_pct":a.get("premium_pct"),
             "independent_plans":a.get("display_related_plans"),"etf_limitations":a.get("special_limitations")}
        out.append(row)
    return out

def render_markdown(report):
    core=report["core_rows"];boards=report["boards"]
    lines=["# 全球关键位置雷达 v4.2 — 正式生产扫描","",
       "## 第一章　运行摘要","",
       f"- 报告ID：{report['run_id']}", f"- 报告生成时间：{_value(report.get('generated_at'))}",f"- 数据截止：{_value(report.get('as_of'))}",f"- 运行状态：**{report['status']}**",
       f"- 核心资产：全球 {sum(r['pool']=='global' for r in core)}/37；ETF {sum(r['pool']=='etf' for r in core)}/24。",
       "- 不等于已获取/已分析61项；真实采集及策略完成率见下表。只做技术研究，不是交易指令，不代表盈利。",
       "- 四榜数量："+ "；".join(BOARD_DISPLAY[k]+f" {len(v)}/10" for k,v in boards.items()),"",
       "真实数据和策略指标：", "", "```json",json.dumps(report["metrics"],ensure_ascii=False,indent=2,default=str),"```","",
       "主要限制："]+["- "+x for x in report["limitations"]]
    lines+=["","## 第二章　全球市场整体结构","","```json",json.dumps(report["market_summary"],ensure_ascii=False,indent=2,default=str),"```",
            "","## 第三章　全球37项完整扫描表",""]+_table(GLOBAL_FIELDS,[r for r in core if r["pool"]=="global"])
    for chapter,key in (("第四章","global_attention"),("第五章","global_opportunities")):
        lines+=["",f"## {chapter}　{BOARD_DISPLAY[key]}（{len(boards[key])}/10）",""]+_table(ATTENTION_FIELDS if "attention" in key else OPP_FIELDS,board_rows(key,boards[key]))
        if not boards[key]:lines+=["（未有合格榜单项；不代表相关市场不存在机会。）"]
    lines+=["","## 第六章　A股ETF完整扫描表",""]+_table(ETF_FIELDS,[r for r in core if r["pool"]=="etf"])
    for chapter,key in (("第七章","etf_attention"),("第八章","etf_opportunities")):
        lines+=["",f"## {chapter}　{BOARD_DISPLAY[key]}（{len(boards[key])}/10）",""]+_table(ETF_ATTENTION_FIELDS if "attention" in key else ETF_OPP_FIELDS,board_rows(key,boards[key]))
        if not boards[key]:lines+=["（未有合格榜单项；不代表相关市场不存在机会。）"]
    lines+=["","## 第九章　等待区、冲突区及风险区",""]
    lines+=_table([("instrument_id","编号"),("zone_type","观察/风险"),("reason","原因")],report["waiting_risk_conflict"])
    for key in ("global_opportunities","etf_opportunities"):
        for i,a in enumerate(boards[key][:3],1):
            lines+=["",f"### 重点卡 {key} {i} — {a.get('symbol')}","",
                    "A 基础信息 / B 大周期 / C 关键位置 / D 裸K / E 老耿 / F 入场与空间 / G 场景风险",
                    "```json",json.dumps(_card(a,report),ensure_ascii=False,indent=2,default=str),"```"]
    lines+=["","## 第十章　跨期变化与数据审计","",f"归档：{report['archive_path']}",
            "首期基线不算全部新增；数据修订/换源/规则变化不等于市场变化。","",
            "```json",json.dumps(report["changes"],ensure_ascii=False,indent=2,default=str),"```","","采集审计（逐资产失败/核验记录见源日志）：","",
            f"- 源日志记录数：{len(report['source_log'])}",
            "- 生命周期恢复："+_value(report.get("recovery")),
            "- 数据源切换和异常修复："+_value(report.get("repairs",None)),
            "- 未完成任务与下一轮需补资料："]+["- "+v for v in report.get("limitations",[])]+["- 未发送除非另有真实确认。"]
    return "\n".join(lines)+"\n"

def _csv(path,rows):
    fields=GLOBAL_FIELDS+[(k,h) for k,h in ETF_FIELDS if k not in {x[0] for x in GLOBAL_FIELDS}]
    fields+= [("run_id","run_id"),("pool","pool"),("reject_reasons","reject_reasons")]
    keys=[k for k,_ in fields]
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=keys)
        writer.writeheader()
        for row in rows:
            writer.writerow({k:_value(row.get(k)) for k in keys})

def archive_report(report,output):
    """Append-only report directory, no overwrite historical run. latest points
    only to files successfully created; original archive remains accessible.
    """
    from src.production.costs import contains_synthetic_evidence
    if contains_synthetic_evidence(report):
        raise ValueError("synthetic evidence forbidden in production report archive")
    root=Path(output)
    date=report["report_date"];run_id=report["run_id"]
    target=root/date/run_id
    target.mkdir(parents=True,exist_ok=False)
    report["archive_path"]=str(target)
    report["saved"]=True
    base=f"Global_Radar_v4.2_{date}"
    text=render_markdown(report)
    _json(target/(base+".json"),report)
    _csv(target/(base+".csv"),[{**r,"run_id":run_id} for r in report["core_rows"]])
    (target/(base+".md")).write_text(text,encoding="utf-8")
    (target/(base+".html")).write_text("<!DOCTYPE html><html lang='zh'><meta charset='utf-8'><title>v4.2</title><style>body{font:14px/1.6 system-ui;color:#15334d;margin:24px;background:#f9fbff}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><body><pre>"+html.escape(text)+"</pre></body></html>",encoding="utf-8")
    _json(target/"manifest.json",{k:report.get(k) for k in ("schema_version","run_id","as_of","report_date","status","archive_path","rules_hash","source_snapshot_id","limitations","recovery","saved")})
    _json(target/"rankings.json",{"run_id":run_id,"boards":{k:board_rows(k,v) for k,v in report["boards"].items()},"counts":report["board_counts"],"exclusions":report.get("ranking_excluded",[])})
    _json(target/"changes.json",{"run_id":run_id,"changes":report["changes"]})
    _json(target/"source_log.json",{"run_id":run_id,"source_log":report["source_log"]})
    _json(target/"events.json",{"run_id":run_id,"events":report.get("events",[]),"recovery":report.get("recovery")})
    pointer={"run_id":run_id,"report_date":date,"report_json":str(target/(base+".json")),"report_md":str(target/(base+".md")),
             "report_html":str(target/(base+".html")),"report_csv":str(target/(base+".csv")),"status":report["status"]}
    root.mkdir(parents=True,exist_ok=True)
    tmp=root/".latest.tmp"
    _json(tmp,pointer);os.replace(tmp,root/"latest.json")
    return pointer
