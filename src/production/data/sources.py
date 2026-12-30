"""Production source adapters; metadata-only probes where licensing unresolved."""
from __future__ import annotations
from datetime import datetime,timedelta,timezone
import hashlib,json,time,re,math,urllib.request,urllib.parse,urllib.error,xml.etree.ElementTree as ET
from .quality import dt,validate_bars,continuous_starts,floor_period,aggregate_completed_daily,MINIMUM,qualify_definition
UTC=timezone.utc

def fetch(url,iid,source_id,*,timeout=15,retries=2):
    log={"instrument_id":iid,"source_id":source_id,"url":url,"status":"ERROR","attempts":[]}
    for n in range(retries+1):
        now=datetime.now(UTC).isoformat();log["retrieved_at"]=now
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"GDT-v4.2-public-market-data-check/1.0"}),timeout=timeout) as r:
                blob=r.read(5*1024*1024+1)
                if len(blob)>5*1024*1024:raise ValueError("response cap")
                log.update(http_status=r.status,response_bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),status="HTTP_OK")
                log["attempts"].append({"at":now,"status":"HTTP_OK","http_status":r.status});return blob,log
        except Exception as exc:
            code=exc.code if isinstance(exc,urllib.error.HTTPError) else None
            log["attempts"].append({"at":now,"status":"ERROR","http_status":code,"error":str(exc)[:200]})
            log.update(error=str(exc)[:200],http_status=code)
            # Never bypass auth, geographic limits, or rate limits; stop rather than retry 429.
            if code in (400,401,403,404,418,429,451) or isinstance(exc,ValueError):break
            if n<retries:time.sleep((2,5)[min(n,1)])
    return None,log

def metadata(rows,source_id,verified=False,validation=None):
    return {"approved":verified,"count":len(rows),"first_date":rows[0]["trade_date"] if rows else None,
            "last_date":rows[-1]["trade_date"] if rows else None,"source_id":source_id,"bars":[],
            "validation":validation or {},"structurally_valid":bool(rows)}

def empty_periods():
    return {p:metadata([],None) for p in ("MN","W1","D1","H4")}

def binance_probe(asset,as_of):
    iid=asset["instrument_id"];sym=asset["provider_symbols"]["binance"];source="binance_spot_rest"
    base="https://data-api.binance.vision/api/v3/"
    logs=[];periods=empty_periods();checks={"identity":"UNKNOWN","freshness":"UNKNOWN","periods":"UNKNOWN","continuity":"UNKNOWN","special_fields":False}
    identity=False;tick=None;spot_details={}
    blob,log=fetch(base+"exchangeInfo?"+urllib.parse.urlencode({"symbol":sym}),iid,source);logs.append(log)
    if blob:
        try:
            d=json.loads(blob);rec=d["symbols"][0]
            identity=(len(d["symbols"])==1 and rec["symbol"]==sym and rec["quoteAsset"]=="USDT" and
              rec["baseAsset"]==sym[:-4] and rec["status"]=="TRADING" and rec.get("isSpotTradingAllowed") is True)
            tick=float(next(f["tickSize"] for f in rec["filters"] if f["filterType"]=="PRICE_FILTER"))
            if not identity or not math.isfinite(tick) or tick<=0:raise ValueError("spot symbol/status/tick mismatch")
            definition=qualify_definition(asset,{"definition_kind":"CRYPTO_SPOT","symbol":rec["baseAsset"]+"/"+rec["quoteAsset"],"exchange":"Binance","contract_id":"SPOT"})
            if not definition["accepted"]:raise ValueError(definition["reason"])
            spot_details={"exchange":"Binance","market":"SPOT","identity_verified":True,"tick_size_verified":True,"direction":"LONG_ONLY_SPOT"}
            log.update(status="IDENTITY_PROBE_OK");checks["identity"]=True
        except Exception as exc:log.update(status="INVALID",error=str(exc)[:160]);checks["identity"]=False;identity=False
    freshness=[];continuity=[];series={}
    for p,interval,num,step in (("D1","1d",1000,timedelta(days=1)),("H4","4h",500,timedelta(hours=4))):
        # Anchor request cutoff; latest unfinished bucket may still be returned.
        end_ms=int(dt(as_of).timestamp()*1000)-1
        url=base+"klines?"+urllib.parse.urlencode({"symbol":sym,"interval":interval,"limit":num,"endTime":end_ms})
        blob,log=fetch(url,iid,source);logs.append(log)
        if not blob:continue
        try:
            rows=[];discard=0;now=dt(log["retrieved_at"])
            for k in json.loads(blob):
                if len(k)<8:raise ValueError("invalid kline")
                start=datetime.fromtimestamp(k[0]/1000,UTC);end=datetime.fromtimestamp((k[6]+1)/1000,UTC)
                if end-start!=step or floor_period(start,p)!=start:raise ValueError("boundary mismatch")
                if end>dt(as_of):discard+=1;continue
                rows.append({"instrument_id":iid,"source_id":source,"timeframe":p,"bar_start":start.isoformat(),"bar_end":end.isoformat(),
                    "trade_date":start.date().isoformat(),"timezone":"UTC","open":float(k[1]),"high":float(k[2]),"low":float(k[3]),"close":float(k[4]),"volume":float(k[5]),"turnover":float(k[7]),"price_unit":"USDT/base_unit","tick_size":tick,"adjustment_type":"NONE","contract_id":"SPOT","published_at":None,"retrieved_at":now.isoformat(),"is_closed":1,"revision":0})
            latest=floor_period(as_of,p)-step
            exp=continuous_starts(rows[0]["bar_start"],latest,step) if rows else []
            good,bad,q=validate_bars(rows,as_of,expected_starts=exp)
            close_fresh=bool(good and dt(good[-1]["bar_end"])==floor_period(as_of,p))
            fresh=close_fresh and identity
            freshness.append(fresh);continuity.append(q["continuity_verified"])
            periods[p]=metadata(good,source,False,q);series[p]=good
            log.update(status="STRUCTURAL_CANDIDATE_NO_ARCHIVE",rows_seen=len(rows)+discard,
                complete_valid=len(good),incomplete_discarded=discard,first_date=periods[p]["first_date"],last_date=periods[p]["last_date"],latest_complete_verified=close_fresh,continuity_verified=q["continuity_verified"])
        except Exception as exc:log.update(status="INVALID",error=str(exc)[:200])
    if series.get("D1"):
        for p in ("W1","MN"):
            bars,audit=aggregate_completed_daily(series["D1"],p,as_of,continuous_utc=True)
            periods[p]=metadata(bars,source,False,audit);series[p]=bars
    checks["freshness"]=all(freshness) if len(freshness)==2 else False
    checks["periods"]=all(len(series.get(p,[]))>=MINIMUM[p] for p in MINIMUM)
    checks["continuity"]=all(continuity) if len(continuity)==2 and checks["periods"] else False
    # License gate: production & public derivative use unresolved. No raw bars persisted.
    reason="Vision Dataset Terms v1.1 personal/non-production scope, AI-processing/strategy-development limits and public derivative NC-SA obligations; no production clearance"
    return {"periods":periods,"checks":checks,"base_verified":bool(identity and series.get("D1")),"latest_decisive_missing":checks["freshness"] is False,
            "source_log":logs,"scan_attempted":True,"source_id":source,"source_status":"BLOCKED_LICENSE","primary_first_pass":False,
            "special_data":spot_details,"blockers":[reason,"no independent equivalent-source verification"],"approved_rows":[]}

def treasury_probe(assets,as_of,*,month=None,fetcher=None):
    """Official US2Y/US10Y reference daily observations; NOT fabricated OHLC."""
    year=dt(as_of).year
    if month is not None:
        if not isinstance(month,str) or re.fullmatch(r'[0-9]{4}(0[1-9]|1[0-2])',month) is None:raise ValueError('TREASURY_REFERENCE_MONTH')
        param='field_tdr_date_value_month='+month
    else:param='field_tdr_date_value='+str(year)
    url='https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&'+param
    blob,orig=(fetch if fetcher is None else fetcher)(url,"G02","treasury_daily_reference")
    result={};refs=[]
    series={a["instrument_id"]:[] for a in assets}
    if blob:
        try:
            root=ET.fromstring(blob)
            from zoneinfo import ZoneInfo
            cutoff=dt(as_of).astimezone(ZoneInfo("America/New_York")).date()
            for entry in root.findall("{*}entry"):
                props=entry.find(".//{*}properties")
                if props is None:continue
                date_el=next((x for x in props if x.tag.split("}")[-1] in ("NEW_DATE","NEW_DATE_STR")),None)
                if date_el is None or not date_el.text:continue
                day=datetime.fromisoformat(date_el.text).date()
                if month is not None and day.strftime('%Y%m')!=month:raise ValueError('TREASURY_REFERENCE_MONTH_MISMATCH')
                # Conservative as-of gate: don't take even today's possibly published value.
                if day>=cutoff:continue
                for a in assets:
                    field="BC_2YEAR" if a["instrument_id"]=="G02" else "BC_10YEAR"
                    elem=next((x for x in props if x.tag.split("}")[-1]==field),None)
                    if elem is not None and elem.text:
                        value=float(elem.text)
                        if math.isfinite(value):series[a["instrument_id"]].append({"instrument_id":a["instrument_id"],"source_id":"treasury_daily_reference","trade_date":day.isoformat(),"value":value})
            orig["status"]="REFERENCE_ONLY"
        except Exception as exc:orig.update(status="INVALID",error=str(exc)[:160])
    for a in assets:
        iid=a["instrument_id"];values=sorted(series[iid],key=lambda x:x["trade_date"]);refs+=values
        log=dict(orig,instrument_id=iid,observations=len(values),first_date=values[0]["trade_date"] if values else None,last_date=values[-1]["trade_date"] if values else None)
        aux={"observations":len(values),"kind":"single_daily_par_yield_not_ohlc","latest":values[-1] if values else None,"change_bp":{str(n):(values[-1]["value"]-values[-n-1]["value"])*100 if len(values)>n else None for n in (20,60,120)}}
        result[iid]={"periods":empty_periods(),"checks":{"identity":True if values else "UNKNOWN","freshness":"UNKNOWN","periods":False,"continuity":"UNKNOWN","special_fields":False},"base_verified":False,"latest_decisive_missing":False,"source_log":[log],"scan_attempted":True,"source_id":"treasury_daily_reference","source_status":"REFERENCE_ONLY","primary_first_pass":False,"special_data":aux,"blockers":["single official daily reference value, not OHLC; no formal price structure or signal"],"approved_rows":[]}
    return result,refs
