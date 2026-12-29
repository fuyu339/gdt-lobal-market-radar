"""Private EURUSD archive coverage sensitivity against independent calendar references.
Not a venue calendar: OANDA published hours apply to OANDA only; HistData
source session/holiday identity unknown. No formal eligibility or price output.
"""
import datetime as dt, hashlib, json, re, zipfile
from pathlib import Path
from zoneinfo import ZoneInfo
UTC=dt.timezone.utc; EST=dt.timezone(dt.timedelta(hours=-5)); NY=ZoneInfo('America/New_York')

def minute(t): return int(t.timestamp()//60)
def run(root=Path('data/raw/histdata')):
    annual=[]
    for p in sorted(root.glob('EURUSD-????-*.zip')):
        year=int(p.name.split('-')[1]); prefix=p.name.split('-')[2].split('.')[0]; h=hashlib.sha256(p.read_bytes()).hexdigest()
        if not h.startswith(prefix):raise ValueError('Source checksum')
        lo=minute(dt.datetime(year,1,1,tzinfo=EST)); hi=minute(dt.datetime(year+1,1,1,tzinfo=EST))
        minutes=set();raw=0
        with zipfile.ZipFile(p) as z,z.open(f'DAT_ASCII_EURUSD_M1_{year}.csv') as f:
            for line in f:
                raw+=1
                t=line.split(b';',1)[0].decode('ascii')
                # Fixed-width official ASCII timestamp; avoid millions of strptime calls.
                if len(t)!=15 or t[8]!=' ' or t[13:]!='00':raise ValueError('Unexpected M1 timestamp')
                x=minute(dt.datetime(int(t[:4]),int(t[4:6]),int(t[6:8]),int(t[9:11]),int(t[11:13]),tzinfo=EST))
                if x<lo or x>=hi:raise ValueError('Unexpected year')
                minutes.add(x)
        row={'year':year,'source_sha256':h,'raw_rows':raw,'distinct_source_minutes':len(minutes),'reference_calendars':{}}
        for name,a,b in [('CONVENTIONAL_NY17_NO_HOLIDAY',0,0),('OANDA_NY17_05_16_59_NO_HOLIDAY',5,1)]:
            expected=set();days=[]; h4=0;h4_nonempty=0; unobserved_dates=[]; gap_counts={}; complete_days=0; partial_days=0; short_day_count=0; max_gap=0
            day=dt.date(year-1,12,31);end=dt.date(year+1,1,3)
            while day<end:
                day+=dt.timedelta(days=1)
                if day.weekday()>=5:continue
                start=dt.datetime.combine(day-dt.timedelta(days=1),dt.time(17),NY);stop=dt.datetime.combine(day,dt.time(17),NY)
                x=max(lo,minute(start)+a);y=min(hi,minute(stop)-b)
                if y<=x:continue
                wanted=set(range(x,y));expected.update(wanted)
                present=wanted&minutes;days.append(len(present))
                if len(present)==len(wanted):complete_days+=1
                if not present:unobserved_dates.append(day.isoformat())
                if x!=minute(start)+a or y!=minute(stop)-b:partial_days+=1
                if present and len(present)/len(wanted)<.995:short_day_count+=1
                previous=x-1
                for v in sorted(present):
                    gap=v-previous-1
                    if gap:
                        max_gap=max(max_gap,gap);k='1' if gap==1 else '2-5' if gap<=5 else '6-59' if gap<60 else '60-239' if gap<240 else '240+';gap_counts[k]=gap_counts.get(k,0)+1
                    previous=v
                if y-previous-1:
                    gap=y-previous-1;max_gap=max(max_gap,gap);k='1' if gap==1 else '2-5' if gap<=5 else '6-59' if gap<60 else '60-239' if gap<240 else '240+';gap_counts[k]=gap_counts.get(k,0)+1
                for j in range(6):
                    s=minute(start+dt.timedelta(hours=4*j));e=minute(start+dt.timedelta(hours=4*(j+1)));sl=max(s,x);el=min(e,y)
                    if sl<el:
                        h4+=1;h4_nonempty+=any(v in present for v in range(sl,el))
            inside=expected&minutes
            row['reference_calendars'][name]={'expected_minutes':len(expected),'observed_inside':len(inside),'observed_outside':len(minutes-expected),'missing_minutes':len(expected-inside),'minute_coverage_sensitivity':len(inside)/len(expected),'expected_nonholiday_unadjusted_sessions':len(days),'nonempty_sessions':sum(v>0 for v in days),'completely_observed_sessions':complete_days,'partial_archive_edge_sessions':partial_days,'nonempty_under_99_5pct_sessions':short_day_count,'missing_entire_session_dates':unobserved_dates,'expected_H4_buckets':h4,'nonempty_H4_buckets':h4_nonempty,'max_missing_run_minutes':max_gap,'missing_runs_by_size':gap_counts}
        annual.append(row)
    out={'as_of':dt.datetime.now(UTC).isoformat(),'symbol':'EURUSD','source':'HistData official M1 BID archive fixed EST; calendar identity unverified','sources':['https://www.histdata.com/f-a-q/','https://www.oanda.com/us-en/trading/hours-of-operation/','https://www.oanda.com/us-en/trading/holiday-trading-hours/','https://www.oanda.com/assets/documents/402/Hours_of_Operation_bT4prdz.pdf'],'calendar_status':'UNKNOWN: sensitivity models are independent reference schedules without holiday corrections, not HistData contractual calendar. OANDA session daily pause 6 minutes; holidays vary by broker; source identified no holiday calendar and quote gaps may be normal. Never infer actual closures from missing rows.','annual':annual,'formal_eligibility':False,'warmup':'Five annual archives 2021–25 have no prior 250 Daily warm-up and do not cover current Dec 2026. Existing independent D1 candidate segments do not establish five years continuous postwarmup; 250 warmup further reduces available evaluation period.'}
    return out
if __name__=='__main__':
    obj=run();Path('data/manifests/priority_fx_calendar_audit.json').write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n');print(json.dumps(obj,indent=2,ensure_ascii=False))
