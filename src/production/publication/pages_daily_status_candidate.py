"""Status-only, market-independent 12-calendar-day public Pages preview.

No market input, data provider credentials, private file reads, reports, prices or derived analysis.
The optional demonstration is entirely fictitious and never represented as a live candidate.
"""
from __future__ import annotations
import argparse
from datetime import date,timedelta
import html
import json
import os
from pathlib import Path

LIMIT=5_000_000
STATUSES={"UNKNOWN":"没有已核验公开运行信息","WORKFLOW_SUCCESS":"工作流成功（仅运行状态）","WORKFLOW_FAILED":"工作流失败（仅运行状态）","PRIVATE_REPORT_COMMITTED":"私人日报已提交；具体内容未公开"}
CSS="""*{box-sizing:border-box}body{font-family:system-ui,-apple-system,sans-serif;margin:0;background:#f5f7fa;color:#192538;line-height:1.6}main{max-width:920px;margin:auto;padding:20px}header,article,details{background:white;border:1px solid #dae1e8;border-radius:9px;padding:16px;margin-bottom:12px}h1,h2,h3{line-height:1.3;margin:0 0 8px}small,.muted{color:#526274}.badge{display:inline-block;background:#e8eef5;border-radius:5px;padding:2px 7px}.warning{background:#fff4dd;border-left:4px solid #bc8b18;padding:10px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}.grid section{border:1px solid #dae1e8;padding:10px;border-radius:6px}dl{display:grid;grid-template-columns:auto 1fr;gap:4px 14px}dt{font-weight:bold}dd{margin:0}summary{cursor:pointer;font-weight:bold}footer{font-size:.85rem;color:#526274}@media(max-width:550px){main{padding:10px}header,article,details{padding:12px}}"""
DEMO="""<aside class="warning"><strong>版式演示｜全部数字和资产为虚构示例，非真实行情、非交易建议</strong><div class="grid">
<section><h3>A榜：无公开资格</h3><p>正式净RR：UNKNOWN。真实A榜待合法公开许可及独立证据。</p></section>
<section><h3>B榜：虚构示例</h3><dl><dt>资产</dt><dd>示例资产（虚构）</dd><dt>周期/方向</dt><dd>H4 / 做多</dd><dt>策略/评分</dt><dd>G1 / 75（虚构）</dd><dt>入场</dt><dd>100.00（虚构）</dd><dt>止损</dt><dd>98.00（虚构）</dd><dt>目标</dt><dd>104.00（虚构）</dd><dt>参考毛RR</dt><dd>2.00（虚构）</dd><dt>正式净RR</dt><dd>UNKNOWN</dd></dl><p>示例确认：等待有效支撑与入场条件；示例失效：支撑失效。因无真实报价及正式净RR证据，仅作虚构布局展示。</p></section>
<section><h3>Attention：演示</h3><p>这里预留尚未满足确认条件的观察机会。没有真实关键位或报价证据，必须等待，不表示真实信号。</p></section></div>
<details><summary>展开示例详细分析</summary><p>示例仅用于说明未来合法展示的字段：策略具体条件、已满足/未满足项、发展阶段、关键位置、首障碍、可能转换、确认与失效。无真实计算证据，不得据此操作。</p></details></aside>"""

def validated(today, states):
    if type(today) is not date or type(states) is not dict or len(states)>12:
        raise ValueError("INVALID_STATUS_SCOPE")
    days=[today-timedelta(days=i) for i in range(12)]
    if any(type(k) is not date or k not in days or type(v) is not str or v not in STATUSES for k,v in states.items()):
        raise ValueError("INVALID_STATUS_VALUE")
    return [(d,states.get(d,"UNKNOWN")) for d in days]

def render(today, states, *, demo=False):
    records=validated(today,states)
    if type(demo) is not bool: raise ValueError("INVALID_DEMO")
    def content(d, state):
        return f'<p class="badge">{html.escape(STATUSES[state])}</p><p>公开市场报告：尚无发布许可；真实行情、价格、信号、评分及分析仅在私人日报保留。</p>'
    d,state=records[0]
    body=f'<article id="today"><h2>{d.isoformat()} · 今日</h2>{content(d,state)}{DEMO if demo else ""}</article>'
    for d,state in records[1:]:
        body+=f'<details><summary>{d.isoformat()} · {html.escape(STATUSES[state])}</summary>{content(d,state)}</details>'
    observed = ('<p>已核验首次新版正常任务：Run 53044993345；2027-01-01 08:29:43 开始，08:37:07 私人日报提交（Adelaide当地时间）。仅为运行证据。</p>' if demo and today == date(2027,1,1) and states.get(today)=="PRIVATE_REPORT_COMMITTED" else "")
    page=(f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>GDT 全球关键位置雷达</title><style>{CSS}</style></head><body><main><header><h1>GDT 全球关键位置雷达</h1><p>最近12日 · Adelaide日期 · 最新日期在上</p><p class="muted">公开状态页；不公开受限市场信息，不自动交易。</p></header>{body}<footer>{observed}公开视图与私人完整报告、归档及数据库分离。本页运行状态不等同于市场分析验收。</footer></main></body></html>\n').encode()
    receipt=(json.dumps({"schema":"GDT_PUBLIC_DAILY_STATUS_V1","scope":"STATUS_ONLY_NO_MARKET_INPUTS","market_publication_rights":"NOT_ESTABLISHED","status":"NO_MARKET_REPORT_PUBLISHED","demonstration_fictional":demo,"days":[{"day":d.isoformat(),"status":s} for d,s in records]},ensure_ascii=True,sort_keys=True,separators=(",",":"))+"\n").encode()
    if len(page)+len(receipt)>LIMIT: raise ValueError("PAGE_SIZE_LIMIT")
    return {"index.html":page,"status.json":receipt}

def build(output, today, states, *, demo=False):
    output=Path(output)
    if not output.is_absolute() or output.parent.resolve()!=output.parent or output.name!="gdt-public-daily-status" or output.exists() or output.is_symlink():
        raise ValueError("OUTPUT_BOUNDARY")
    files=render(today,states,demo=demo)
    output.mkdir(mode=0o700)
    for name,data in files.items():
        fd=os.open(output/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as f: f.write(data)
    verify(output,today,states,demo=demo)
    return sum(map(len,files.values()))

def verify(output,today,states,*,demo=False):
    output=Path(output)
    if output.resolve()!=output or output.is_symlink() or not output.is_dir(): raise ValueError("OUTPUT_BOUNDARY")
    files=render(today,states,demo=demo)
    if set(p.name for p in output.iterdir())!=set(files): raise ValueError("FILE_SET")
    for name,data in files.items():
        p=output/name
        if p.is_symlink() or not p.is_file() or p.stat().st_nlink!=1 or p.stat().st_size!=len(data) or p.read_bytes()!=data: raise ValueError("CONTENT_BOUNDARY")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--today",type=date.fromisoformat,required=True)
    p.add_argument("--status",choices=tuple(STATUSES),default="UNKNOWN")
    p.add_argument("--fictional-demo",action="store_true")
    a=p.parse_args()
    print(build(a.output,a.today,{a.today:a.status},demo=a.fictional_demo))

if __name__=="__main__": main()
