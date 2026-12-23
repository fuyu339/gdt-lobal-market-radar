"""Local structured research outputs; does not publish or alter GitHub."""
from __future__ import annotations
from pathlib import Path
import csv
import html
import json
from collections import defaultdict

def _csv_val(v):
    if isinstance(v,(list,tuple,dict)):
        return json.dumps(v,ensure_ascii=False,sort_keys=True,default=str)
    return v

def csv_write(path, rows, fields=()):
    columns=list(dict.fromkeys([*fields,*(k for row in rows for k in row)]))
    with Path(path).open("w",encoding="utf-8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k:_csv_val(v) for k,v in row.items()})

def json_write(path,data):
    Path(path).write_text(json.dumps(data,indent=2,ensure_ascii=False,sort_keys=True,default=str,allow_nan=False)+"\n",encoding="utf-8")

def generate_outputs(directory, manifest, data_quality, gates, runs):
    """Every output binds run_id. Empty output CSV means no corresponding rows;
    manifest status and run statuses distinguish absence of results from zero outcomes.
    """
    out=Path(directory)
    out.mkdir(parents=True,exist_ok=True)
    run_id=manifest["run_id"]
    full=defaultdict(list)
    asset_results=[]
    annual=[]
    equity=[]
    metrics=[]
    for info,result in runs:
        prefix={"run_id":run_id,**info}
        measurement=result.get("metrics")
        asset_results.append({**prefix,"status":result["status"],"reason":result.get("reason"),
                              **(measurement or {})})
        metrics.append({**prefix,"status":result["status"],"reason":result.get("reason"),
                        "segment":result.get("segment"),"metrics":measurement})
        for field in ("signals","events","orders","trades","filter_counts"):
            for n,row in enumerate(result.get(field,[]),1):
                full[field].append({**prefix,"record_id":n,**row})
        yr=defaultdict(list);total=0.0
        trades=result.get("trades",[])
        for row in trades:
            yr[str(row.get("exit_time",""))[:4]].append(row)
            total+=row["result_r"]
            equity.append({**prefix,"exit_time":row["exit_time"],"cumulative_closed_trade_r":total,
                           "note":"realized per-asset R; not portfolio mark-to-market"})
        for year,rows in sorted(yr.items()):
            from src.statistics import trade_metrics
            annual.append({**prefix,"year":year,**trade_metrics(rows,bootstrap=False)})
    json_write(out/"manifest.json",manifest)
    csv_write(out/"data_quality.csv",[{"run_id":run_id,**row} for row in data_quality],
              ["run_id","snapshot_id","instrument_id","source_id","grade","research_eligible","coverage"])
    csv_write(out/"data_gate.csv",[{"run_id":run_id,"instrument_id":k,**v} for k,v in gates.items()],
              ["run_id","instrument_id","status","reason"])
    for key,name in [("signals","signals.csv"),("events","signal_events.csv"),("filter_counts","filter_results.csv"),
                     ("orders","orders.csv"),("trades","trades.csv")]:
        csv_write(out/name,full[key],["run_id","experiment_id","instrument","timeframe","segment","scenario","path","record_id"])
    json_write(out/"metrics.json",{"run_id":run_id,"status":manifest["status"],"results":metrics})
    csv_write(out/"annual_results.csv",annual,["run_id","instrument","experiment_id","year","closed_trade_count"])
    csv_write(out/"asset_results.csv",asset_results,["run_id","experiment_id","instrument","segment","status","reason"])
    csv_write(out/"equity_curve.csv",equity,["run_id","experiment_id","instrument","exit_time","cumulative_closed_trade_r"])
    for name,group in [("ablation_results.csv","ablation"),("sensitivity_results.csv","sensitivity")]:
        csv_write(out/name,[{"run_id":run_id,"group":group,"status":"NOT_RUN","reason":"Experiment implementation/approved data not verified"}],
                  ["run_id","group","status","reason"])
    lines=["# 全球关键位置雷达 v4.2-V — 基础研究报告","",
           f"- Run ID: {run_id}",f"- 运行状态: **{manifest['status']}**",
           f"- 代码/配置冻结哈希: {manifest.get('config_hash','UNKNOWN')}",
           "- 仅为研究性模拟，不代表实际交易或未来盈利；不得公开未获许可的行情。",
           "", "## 数据资格", "", "|资产ID|状态|理由|","|---|---|---|"]
    for k,v in gates.items():
        lines.append(f"|{k}|{v['status']}|{str(v.get('reason') or '通过当前输入资格门槛').replace('|','/')}|")
    lines.extend(["","## 基础独立策略与组合（单资产）","",
       f"实际完成的运行: {sum(r['status']=='COMPLETED' for _,r in runs)} / {len(runs)}",
       f"已关闭模拟成交: {len(full['trades'])}（跨实验/成本/路径重复记录，不是独立样本数）",
       f"若全部数据被阻塞，此数字不是“无信号”，而是没有执行可用正式回测。",
       "", "## 未执行研究与限制", "",
       "- 当前报告不认定任何策略已通过研究验收；仅在真实合格数据、独立 OOS、成本和组合风险门槛完整时才能评估。",
       "- 未执行的实验保留 NOT_RUN 状态；无真实数据即 BLOCKED。",
       "- 成本来自研究假设而非实际历史报价；单资产累计R回撤不等同组合盯市回撤。",
       "- No lookahead: 每时间段采用截止当期最后一根K线的前缀；跨边界仓位及订单截断并记录，不将结果带到下段。",
       "- 闭合成交的 MAE/MFE 尚未核验；没有用整根入场/退出K线的未来部分计算它们。",
       "", "## 完整输出","", "参见 manifest.json, data_gate.csv, metrics.json, asset_results.csv, filter_results.csv, trades.csv 及其余结构化文件。"])
    text="\n".join(lines)+"\n"
    (out/"report.md").write_text(text,encoding="utf-8")
    (out/"report.html").write_text("<!DOCTYPE html><html lang='zh'><meta charset='utf-8'><title>v4.2-V 研究报告</title><style>body{max-width:950px;margin:36px auto;padding:24px;font:16px/1.7 system-ui;color:#18324b;background:#fafcff}pre{white-space:pre-wrap;word-break:break-word}</style><body><pre>"+html.escape(text)+"</pre></body></html>",encoding="utf-8")
