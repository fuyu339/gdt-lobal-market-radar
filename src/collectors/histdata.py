"""HistData official M1 free download; aggregate fixed NY17 D1 candidate bars."""
import argparse, hashlib,http.cookiejar,io,json,re,urllib.request,urllib.parse,zipfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
from contextlib import closing
import pandas as pd
from src.collectors.collect import load_config
from src.storage.market_db import connect,digest,store_snapshot
from src.validators.bars import inspect_bars,weekdays

class OfficialHistDataRedirect(urllib.request.HTTPRedirectHandler):
    """Follow only HTTPS redirects to official HistData hosts. No alternate routes."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target=urllib.parse.urlsplit(newurl)
        if target.scheme!="https" or target.hostname not in ("www.histdata.com","histdata.com"):
            raise ValueError("unexpected HistData download redirect; stop")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def get_zip(symbol,year,month=None):
    if month is not None and not 1<=int(month)<=12: raise ValueError("invalid HistData month")
    suffix=f"/{int(month):02d}" if month is not None else ""
    url=f"https://www.histdata.com/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/{symbol.lower()}/{year}{suffix}"
    ua={"User-Agent":"Mozilla/5.0"}
    if not re.fullmatch(r"[A-Z]{6}",symbol) or not 2000<=int(year)<=datetime.now(timezone.utc).year: raise ValueError("invalid HistData pair/year")
    opener=urllib.request.build_opener(OfficialHistDataRedirect(),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    with opener.open(urllib.request.Request(url,headers=ua),timeout=15) as r:
        page=r.read(2*1024*1024+1)
        if len(page)>2*1024*1024: raise ValueError("HistData form size cap")
        doc=page.decode(errors="replace")
    form=re.search(r'<form id="file_down".*?</form>',doc,re.S)
    if not form or 'action="/get.php"' not in form.group(): raise ValueError("official download form not available (including CAPTCHA/access wall); do not retry or bypass")
    fields=dict(re.findall(r'name="([^"]+)"[^>]*?value="([^"]*)"',form.group()))
    if fields.get("fxpair")!=symbol or fields.get("date")!=str(year) or fields.get("platform")!="ASCII" or fields.get("timeframe")!="M1" or fields.get("datemonth")!=(f"{year}{int(month):02d}" if month is not None else str(year)): raise ValueError("download form identity mismatch")
    if set(fields)!={"tk","date","datemonth","platform","timeframe","fxpair"}: raise ValueError("unexpected download form fields; stop")
    req=urllib.request.Request("https://www.histdata.com/get.php",data=urllib.parse.urlencode(fields).encode(),headers=ua|{"Referer":url,"Content-Type":"application/x-www-form-urlencoded"})
    with opener.open(req,timeout=30) as res: blob=res.read(25*1024*1024+1)
    if len(blob)>25*1024*1024: raise ValueError("compressed size cap")
    if not blob or not zipfile.is_zipfile(io.BytesIO(blob)): raise ValueError(f"official form returned non-ZIP response ({len(blob)} bytes); stop")
    return blob,url

def decode(blob,inst,year,now):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        member=z.getinfo(f"DAT_ASCII_{inst['symbol']}_M1_{year}.csv")
        if member.file_size>120*1024*1024: raise ValueError("inflated size cap")
        with z.open(member) as f:
            frame=pd.read_csv(f,sep=";",header=None,names=["t","open","high","low","close","unused_volume"],dtype={"t":str})
    ts=pd.to_datetime(frame.t,format="%Y%m%d %H%M%S",errors="raise").dt.tz_localize("Etc/GMT+5").dt.tz_convert("America/New_York")
    cols=["open","high","low","close"]
    valid=(frame[cols].notna().all(axis=1)&(frame[cols]>0).all(axis=1)&(frame.low<=frame[["open","close"]].min(axis=1))&(frame.high>=frame[["open","close"]].max(axis=1))&(frame.high>=frame.low))
    duplicate=ts.duplicated(keep=False); order_monotonic=bool(ts.is_monotonic_increasing)
    if not valid.all() or duplicate.any() or not order_monotonic: raise ValueError(f"minute rows={len(frame)}, invalid_ohlc={int((~valid).sum())}, duplicate_timestamps={int(duplicate.sum())}, order_monotonic={order_monotonic}; do not assemble")
    labels=(ts.dt.tz_localize(None).dt.normalize()+pd.to_timedelta((ts.dt.hour>=17).astype(int),unit="D"))
    frame["session"]=labels; agg=frame.groupby("session",sort=True).agg(open=("open","first"),high=("high","max"),low=("low","min"),close=("close","last"),minute_count=("close","size"))
    rows=[]
    for day,r in agg.iterrows():
        end=(day+pd.Timedelta(hours=17)).tz_localize("America/New_York")
        start=(day-pd.Timedelta(days=1)+pd.Timedelta(hours=17)).tz_localize("America/New_York")
        rows.append({"instrument_id":inst["instrument_id"],"source_id":"histdata_ny17_bid_d1","timeframe":"D1","bar_start":start.isoformat(),"bar_end":end.isoformat(),"trade_date":day.date().isoformat(),"timezone":"America/New_York","open":float(r.open),"high":float(r.high),"low":float(r.low),"close":float(r.close),"volume":None,"turnover":None,"bid_ask_type":"BID","tick_size":inst.get("tick_size"),"adjustment_type":"NONE","adjustment_factor":None,"retrieved_at":now.isoformat(),"is_closed":int(end<=now),"revision":0})
    gap_minutes=(ts.diff().dt.total_seconds().div(60))
    return rows,{"minute_rows":len(frame),"day_rows":len(rows),"min_minutes_in_day":int(agg.minute_count.min()),"sessions_under_1000_minutes":int((agg.minute_count<1000).sum()),"minute_gaps_gt_1":int((gap_minutes>1).sum()),"largest_reported_gap_minutes":float(gap_minutes.max()),"first_timestamp":ts.iloc[0].isoformat(),"last_timestamp":ts.iloc[-1].isoformat()}

def run(args):
    ic,sc=load_config(); now=datetime.now(timezone.utc); chosen=set(args.instruments.split(",")); groups=[];logs=[]
    for inst in ic["instruments"]:
        if inst["symbol"] not in chosen or inst["asset_class"]=="ETF": continue
        log={"instrument_id":inst["instrument_id"],"source_id":"histdata_ny17_bid_d1","url":"https://www.histdata.com/download-free-forex-historical-data/","retrieved_at":now.isoformat(),"status":"ERROR"}; rows=[]
        try:
            blob,url=get_zip(inst["symbol"],args.year); log.update(url=url,response_bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest())
            # Keep exact input ZIP privately before validation, never in public repo or shared backup.
            path=Path("data/raw/histdata")/f"{inst['symbol']}-{args.year}-{log['sha256'][:12]}.zip";path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(blob);path.chmod(0o600)
            rows,info=decode(blob,inst,args.year,now);log.update(status="DECODED_CANDIDATE",**info)
        except Exception as exc: log["error"]=str(exc)[:200]
        good,bad,q=inspect_bars(rows,now)
        q.update(status="BLOCKED",grade="C" if good else "E",research_eligible=False,
          reasons=["one-year candidate; five-year+warmup not met","official session calendar and minute gaps pending","independent quote/spot-price validation incomplete","personal backtesting source, redistribution not authorized"])
        groups.append({"instrument_id":inst["instrument_id"],"source_id":"histdata_ny17_bid_d1","valid":good,"rejected":bad,"quality":q});logs.append(log)
        print(inst["symbol"],log["status"],log.get("minute_rows",0),len(good),flush=True)
    with closing(connect(args.db)) as db:
        sid=store_snapshot(db,ic["instruments"],groups,logs,now.isoformat(),digest([ic,sc,"HISTDATA_NY17_CANDIDATE"]))
    manifest={"snapshot_id":sid,"created_at":now.isoformat(),"schema_version":1,"status":"BLOCKED","research_eligible":False,"candidate_local_rows":sum(len(g["valid"])+len(g["rejected"]) for g in groups),"structurally_valid_local_rows":sum(len(g["valid"]) for g in groups),"formal_approved_rows":0,"source_log":logs,"instruments":[{"instrument_id":g["instrument_id"],"source_id":g["source_id"],**g["quality"]} for g in groups]}
    p=Path(args.manifest);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n");print(sid,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--year",type=int,default=2025);p.add_argument("--instruments",default="EURUSD,XAUUSD");p.add_argument("--db",default="data/market.sqlite");p.add_argument("--manifest",default="data/manifests/histdata-2025.json");run(p.parse_args())
