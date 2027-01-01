"""Offline presentation adapter for exact current-day GDT private compact view.

Only existing computed text; no calculations, ranking, new quote, network,
data provider, Drive, public output or mutation of the original.
"""
import hashlib, html, re
from datetime import date

MAX_SOURCE=128*1024
MAX_HTML=1024*1024
CSS="""*{box-sizing:border-box}body{font-family:system-ui,-apple-system,sans-serif;background:#f5f7fa;color:#192538;margin:0;line-height:1.65}main{max-width:1000px;margin:auto;padding:18px}header,section,article,details{background:white;border:1px solid #dbe1e8;border-radius:9px;padding:12px;margin:10px 0}h1,h2,h3{line-height:1.35;margin:0 0 8px}.badge{display:inline-block;background:#e9eff7;padding:2px 8px;border-radius:5px}.warning{background:#fff4dc;border-left:4px solid #b88a23;padding:10px}.plan{background:#f0f5fa;padding:8px;border-radius:6px;margin:6px 0}.summary{font-weight:600}summary{cursor:pointer;font-weight:bold}p{overflow-wrap:anywhere;white-space:pre-wrap;margin:6px 0}footer{font-size:.85rem;color:#526274}@media(max-width:550px){main{padding:8px}header,section,article,details{padding:10px}}"""
HEX=re.compile(r"[0-9a-f]{64}\Z")
RANK=re.compile(r"^\d+\. ")
RECEIPT="完整私人日报回执SHA256："
BOARD=("A榜 TOP10","B榜 TOP10","Attention TOP10")
POOL=re.compile(r"^===== (全球市场|ETF) =====$")

def parse(raw, source_sha, day):
    if date.fromisoformat(day).isoformat()!=day:raise ValueError("DAY")
    if not (type(raw) is bytes and 0<len(raw)<=MAX_SOURCE and HEX.fullmatch(source_sha) and hashlib.sha256(raw).hexdigest()==source_sha):
        raise ValueError("SOURCE_SHA_OR_SIZE")
    lines=raw.decode("utf-8").splitlines()
    if not lines or lines[0]!="GDT私人中文日报 "+day:
        raise ValueError("NOT_CURRENT_PRIVATE_REPORT")
    receipts=[x[len(RECEIPT):] for x in lines if x.startswith(RECEIPT)]
    if len(receipts)!=1 or not HEX.fullmatch(receipts[0]):
        raise ValueError("MISSING_ORIGINAL_RECEIPT")
    pools=[i for i,x in enumerate(lines) if POOL.fullmatch(x)]
    if len(pools)!=2 or lines[pools[0]]!="===== 全球市场 =====" or lines[pools[1]]!="===== ETF =====":
        raise ValueError("POOL_SCOPE")
    # All ordinary header, status and candidate text is retained exactly;
    # only markup and position of detailed evidence change.
    return lines,pools,receipts[0]

def p(line, cls=""):
    return f'<p class="{cls}">{html.escape(line)}</p>'

def cards(lines):
    out=[];i=0
    while i<len(lines):
        if not RANK.match(lines[i]):
            if lines[i]:out.append(p(lines[i]))
            i+=1;continue
        headline=lines[i];i+=1
        plan=[];detail=[]
        while i<len(lines) and not RANK.match(lines[i]):
            line=lines[i]
            if line.strip():
                if line.lstrip().startswith(("条件布局","条件路径","提前局部情景","条件局部情景","参考路径","参考目标/RR","参考净RR","用户成本情景参考净RR","各路径独立")):
                    plan.append(line)
                else:detail.append(line)
            i+=1
        out.append('<article>'+p(headline,"summary")+''.join(p(x,"plan") for x in plan)+
                   ('<details><summary>展开原报告详细依据</summary>'+''.join(p(x) for x in detail)+'</details>' if detail else '')+'</article>')
    return ''.join(out)

def render(raw,sha,day):
    lines,pools,receipt=parse(raw,sha,day)
    body=[]
    for i,start in enumerate(pools):
        group=lines[start+1:pools[i+1] if i+1<len(pools) else len(lines)]
        hits=[j for j,x in enumerate(group) if x.startswith(BOARD)]
        if len(hits)!=3 or tuple(next(b for b in BOARD if group[j].startswith(b)) for j in hits)!=BOARD:
            raise ValueError("BOARD_SCOPE")
        body.append('<section><h2>'+html.escape(POOL.fullmatch(lines[start]).group(1))+'</h2>')
        if hits[0]:body.append(''.join(p(x) for x in group[:hits[0]] if x))
        for n,j in enumerate(hits):
            body.append('<section><h3>'+html.escape(BOARD[n])+'</h3>'+p(group[j])+
                        cards(group[j+1:hits[n+1] if n+1<len(hits) else len(group)])+'</section>')
        body.append('</section>')
    header=''.join(p(x) for x in lines[1:pools[0]] if x)
    page=('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+
          '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'+
          '<title>GDT 私人中文日报 '+day+'</title><style>'+CSS+'</style></head><body><main><header><h1>'+html.escape(lines[0])+'</h1>'+
          '<p class="warning">仅本人私人查看。此页是现有真实计算报告的排版转换，不是正式成交、重新计算或公开发布。UNKNOWN不补填。</p>'+
          '<p class="badge">A榜·B榜·Attention</p></header>'+''.join(body)+
          '<details><summary>展开原生产覆盖、时钟和运行证据</summary>'+header+'</details>'+
          '<details><summary>展开原简明日报（未删减原文）</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+html.escape(raw.decode("utf-8"))+'</pre></details>'+
          '<footer>原简明文本SHA256：'+sha+'<br>原完整报告回执SHA256：'+receipt+'。此附件含完整简明文本及其展开证据；完整V2原始证据仍在原私人归档，本转换未修改。</footer></main></body></html>\n').encode()
    if len(page)>MAX_HTML:raise ValueError("HTML_BUDGET")
    return page

