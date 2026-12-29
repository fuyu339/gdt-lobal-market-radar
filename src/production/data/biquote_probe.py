"""Bounded documented biquote HTTP probe; never approves or retains price data.
Provider terms permit programmatic product use, conditioned on upstream rights.
No order, account, login, retry, raw redistribution or automatic schedule.
"""
from __future__ import annotations
import datetime as dt, hashlib, json, math, time, urllib.request, urllib.error
from pathlib import Path
BASE='https://biquote.io'
SYMBOLS=('EURUSD','USDJPY','XAUUSD')

def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'GDT-research/4.2 (bounded public data capability check)'})
    with urllib.request.urlopen(req,timeout=20) as r:
        body=r.read(2_000_000+1)
        if len(body)>2_000_000:raise ValueError('Response too large')
        if not r.url.startswith(BASE+'/api/') and not r.url.startswith('https://api.biquote.io/api/'):
            raise ValueError('Unexpected redirect')
        return json.loads(body),{'http_status':r.status,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),'url':r.url}

def summarize(payload,tf,asof):
    rows=payload if isinstance(payload,list) else payload.get('bars',[])
    if not isinstance(rows,list):raise ValueError('Unknown bars shape')
    valid=[];open_count=0;invalid=0;source_set=set();stamp_fields=set()
    for row in rows:
        try:
            name=next(k for k in ('timestamp','time','openTime','t') if k in row)
            stamp_fields.add(name);t=row[name]
            if isinstance(t,str):t=dt.datetime.fromisoformat(t.replace('Z','+00:00'))
            else:raise ValueError('Undocumented numeric timestamp')
            if t.tzinfo is None:raise ValueError('Naive timestamp')
            if row.get('isOpen') is True or t+dt.timedelta(hours=4 if tf=='H4' else 24)>asof:
                open_count+=1;continue
            o,h,l,c=(float(row[k]) for k in ('open','high','low','close'))
            if not (all(math.isfinite(v) and v>0 for v in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h):raise ValueError('Invalid OHLC')
            valid.append(t.astimezone(dt.timezone.utc));source_set.add(str(row.get('source','UNREPORTED')))
        except (KeyError,ValueError,TypeError,StopIteration):invalid+=1
    return {'response_keys':sorted(payload.keys()) if isinstance(payload,dict) else ['array'],'bar_keys':sorted(rows[0].keys()) if rows else [],'candidate_count':len(rows),'open_or_unclosed_count':open_count,'invalid_count':invalid,'structurally_valid_closed_count':len(valid),'distinct_closed_timestamps':len(set(valid)),'first_start':min(valid).isoformat() if valid else None,'last_start':max(valid).isoformat() if valid else None,'order':'ascending' if valid==sorted(valid) else 'descending' if valid==sorted(valid,reverse=True) else 'mixed','utc_open_hours':sorted({v.hour for v in valid}),'row_source_labels':sorted(source_set),'timestamp_fields':sorted(stamp_fields),'formal_approved_count':0,'archived_count':0}

def main():
    now=dt.datetime.now(dt.timezone.utc);results=[]
    out={'as_of':now.isoformat(),'terms':'https://api.biquote.io/terms.html','docs':'https://biquote.io/docs/','permission':'Provider grants automated product use, local cache and derived reporting only to extent of upstream rights; no raw feed redistribution. Upstream rights and source-specific data lineage unresolved.','blockers':['Mixed Yahoo bootstrap / MT5 / live mid-price aggregation; source provenance per bar not established','Declared rolling D1 500, H4 180, no native W1/MN; H4 below regular 500 analysis window and D1 5y research unavailable','Bar boundary/timezone and source-specific closure/calendar not qualified','XAUUSD underlying exact spot vs broker metal CFD unclear'],'evidence_rows':results}
    stop=False
    for sym in SYMBOLS:
        for label,path in [('META',f'/api/symbols/{sym}'),('D1',f'/api/{sym}/ohlc?interval=1d&limit=500'),('H4',f'/api/{sym}/ohlc?interval=4h&limit=180')]:
            row={'symbol':sym,'timeframe':label,'source_id':'biquote_candidate','url':BASE+path}
            if stop:row['status']='NOT_RUN_AFTER_PROVIDER_FAILURE';results.append(row);continue
            try:
                obj,meta=fetch(BASE+path);row.update(meta);row['status']='CANDIDATE_RESPONSE'
                if label=='META':row['identity']={k:obj[k] for k in ('name','symbol','description','type','exchange','source','dataSource','digits','point','tickSize','contractSize','currencyBase','currencyProfit') if k in obj};row['meta_keys']=sorted(obj.keys())
                else:row.update(summarize(obj,label,now))
            except Exception as e:
                row.update(status='BLOCKED_PROBE_FAILURE',error=f'{type(e).__name__}: {e}');stop=True
            results.append(row);time.sleep(0.8)
    Path('data/manifests/priority_biquote_probe.json').write_text(json.dumps(out,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    print(json.dumps(out,indent=2,ensure_ascii=False,allow_nan=False))
if __name__=='__main__':main()
