"""Private same-source EURUSD archive union, never formal calendar certification.
No prices in manifest; no source mix, fill, gap repair or cross-year formal claim.
"""
import hashlib,json,zipfile,datetime as dt
from pathlib import Path
import pandas as pd
import numpy as np
NY='America/New_York'; COLS=['open','high','low','close']

def parse(p):
    sha=hashlib.sha256(p.read_bytes()).hexdigest(); year=int(p.name.split('-')[1]); assert sha.startswith(p.name.split('-')[2].split('.')[0])
    with zipfile.ZipFile(p) as z,z.open(f'DAT_ASCII_EURUSD_M1_{year}.csv') as f:
        q=pd.read_csv(f,sep=';',header=None,names=['raw_ts',*COLS,'unused_volume'],dtype=str)
    original=len(q); assert q.raw_ts.str.startswith(str(year)).all(); dup=q.duplicated(keep='first'); q=q.loc[~dup].copy(); t=pd.to_datetime(q.raw_ts,format='%Y%m%d %H%M%S',errors='raise').dt.tz_localize('Etc/GMT+5').dt.tz_convert(NY)
    q['ts']=t; q['source_sha256']=sha
    for c in COLS:q[c]=pd.to_numeric(q[c],errors='raise')
    valid=(np.isfinite(q[COLS]).all(axis=1)&(q[COLS]>0).all(axis=1)&(q.low<=q[['open','close']].min(axis=1))&(q.high>=q[['open','close']].max(axis=1))&(q.high>=q.low))
    if not valid.all() or t.duplicated().any():raise ValueError('Conflicts or malformed price; no union')
    q=q[['ts',*COLS,'source_sha256']].sort_values('ts');return q,{'archive_period':year,'sha256':sha,'raw_rows':original,'distinct_valid_rows':len(q),'exact_duplicates':int(dup.sum()),'first_observed':q.ts.iloc[0].isoformat(),'last_observed':q.ts.iloc[-1].isoformat()}

def bounds(k,tf):
    if tf=='D1':s=k-pd.Timedelta(days=1)+pd.Timedelta(hours=17); e=k+pd.Timedelta(hours=17)
    else:s=k;e=k+pd.Timedelta(hours=4)
    return s.tz_localize(NY),e.tz_localize(NY)

def aggregate(q,label,tf,now):
    q=q[['ts',*COLS,'source_sha256']].copy();q['label']=label
    q['_gap']=q.groupby('label',sort=False).ts.diff().dt.total_seconds()/60
    q['_gap_gt_one']=q._gap>1
    g=q.groupby('label',sort=True).agg(open=('open','first'),high=('high','max'),low=('low','min'),close=('close','last'),first=('ts','first'),last=('ts','last'),minutes=('ts','size'),gap_count=('_gap_gt_one','sum'),max_gap=('_gap','max'),source_hashes=('source_sha256',lambda x:sorted(set(x))))
    rows=[];excluded={'outer_partial':0,'weekend_label':0,'ambiguous_time':0}; edge_multi=[]
    for i,(k,a) in enumerate(g.iterrows()):
        if i in (0,len(g)-1):excluded['outer_partial']+=1;continue
        day=k.date() if tf=='D1' else (k.normalize()+pd.Timedelta(days=int(k.hour>=17))).date()
        if day.weekday()>=5:excluded['weekend_label']+=1;continue
        try:s,e=bounds(k,tf)
        except Exception:excluded['ambiguous_time']+=1;continue
        if not (s<=a['first']<=a['last'] and a['last']+pd.Timedelta(minutes=1)<=e):raise ValueError('Boundary violation')
        nominal=int((e-s).total_seconds()//60);count=int(a.minutes); lead=int((a['first']-s).total_seconds()//60); trail=int((e-a['last']).total_seconds()//60)-1
        elapsed_gap=None if not rows else int((s-pd.Timestamp(rows[-1]['bar_end'])).total_seconds()//60)
        # Any gap, incl legitimate weekend, is not inferred to be closure; preserve evidence.
        cont=elapsed_gap is not None and elapsed_gap==0 and rows[-1]['trailing_missing_minutes']==0 and lead==0
        r={'instrument_id':'G04','symbol':'EURUSD','timeframe':tf,'source_id':'histdata_ny17_bid_m1_union_diagnostic','source_sha256s':a.source_hashes,'bar_start':s.isoformat(),'bar_end':e.isoformat(),'trade_date':day.isoformat(),'open':float(a.open),'high':float(a.high),'low':float(a.low),'close':float(a.close),'timezone':NY,'bid_ask_type':'BID','adjustment_type':'NONE','price_unit':'USD/EUR','is_closed':1,'calendar_complete':'UNVERIFIED','minute_count':count,'wall_clock_minutes':nominal,'observed_minute_fraction_diagnostic':count/nominal,'first_observed_minute':a['first'].isoformat(),'last_observed_minute':a['last'].isoformat(),'leading_missing_minutes':lead,'trailing_missing_minutes':trail,'gap_count_gt_1min':int(a.gap_count),'max_gap_minutes':float(a.max_gap) if pd.notna(a.max_gap) else 0,'elapsed_gap_before_minutes':elapsed_gap,'observed_boundary_contiguous':cont,'continuity_break_before':not cont,'retrieved_at':now,'diagnostic_only':True,'formal_eligible':False,'private_usage_only':True}
        if len(a.source_hashes)>1:edge_multi.append({k:r[k] for k in ('bar_start','bar_end','minute_count','source_sha256s','observed_minute_fraction_diagnostic','leading_missing_minutes','trailing_missing_minutes','gap_count_gt_1min')})
        rows.append(r)
    return rows,{'candidate_count':len(rows),'excluded':excluded,'multi_archive_buckets':edge_multi,'buckets_under_995_wallclock':sum(r['observed_minute_fraction_diagnostic']<.995 for r in rows),'noncontiguous_before_count':sum(r['continuity_break_before'] for r in rows)}

def run():
    now=dt.datetime.now(dt.timezone.utc).isoformat(); archives=[];frames=[]
    for p in sorted(Path('data/raw/histdata').glob('EURUSD-????-*.zip')):
        q,meta=parse(p);frames.append(q);archives.append(meta)
    assert [a['archive_period'] for a in archives]==[2021,2022,2023,2024,2025]
    frame=pd.concat(frames,ignore_index=True).sort_values('ts');assert not frame.ts.duplicated().any()
    # UTC discontinuities across annual records; independently sourced holiday labels unavailable.
    boundary=[]
    for a,b in zip(archives,archives[1:]):
        last=pd.Timestamp(a['last_observed']);first=pd.Timestamp(b['first_observed']);boundary.append({'from_archive_year':a['archive_period'],'to_archive_year':b['archive_period'],'last_observed':last.isoformat(),'first_observed':first.isoformat(),'elapsed_minutes':int((first-last).total_seconds()/60),'missing_clock_minutes':int((first-last).total_seconds()/60)-1,'closure_status':'UNKNOWN'})
    local=frame.ts.dt.tz_localize(None); days=local.dt.normalize()+pd.to_timedelta((local.dt.hour>=17).astype(int),unit='D');h=(local-pd.Timedelta(hours=1)).dt.floor('4h')+pd.Timedelta(hours=1)
    out={'as_of':now,'archive_lineage':archives,'annual_boundaries':boundary,'source':'HistData M1 BID official fixed EST; NY17 derived boundaries','calendar_status':'UNKNOWN','formal_eligible':False,'private_only':True,'timeframe_summaries':{}}
    lineage=hashlib.sha256(''.join(a['sha256'] for a in archives).encode()).hexdigest();out['lineage_sha256']=lineage
    for tf,label in [('D1',days),('H4',h)]:
        bars,summary=aggregate(frame,label,tf,now); target=Path(f'data/candidate/priority-fx-EURUSD-2021-2025-union-{tf}-{lineage[:12]}.json'); payload={'symbol':'EURUSD','instrument_id':'G04','timeframe':tf,'archive_period':'2021-2025','source_id':'histdata_ny17_bid_m1_union_diagnostic','source_sha256':lineage,'archive_lineage':archives,'diagnostic_only':True,'formal_eligible':False,'private_usage_only':True,'retrieved_at_semantics':'audit execution time, not original publication time; no point-in-time historical quote lineage','bars':bars}; raw=json.dumps(payload,indent=2,allow_nan=False)+'\n';target.write_text(raw);target.chmod(0o600);summary.update(private_artifact_name=target.name,artifact_sha256=hashlib.sha256(raw.encode()).hexdigest(),first=bars[0]['bar_start'],last=bars[-1]['bar_end']);out['timeframe_summaries'][tf]=summary
    # Examine systematic hour-size missing runs, by month; weekdays only, within raw observed NY sessions.
    sub=frame.loc[frame.ts.dt.year==2023,['ts']].copy(); l=sub.ts.dt.tz_localize(None);sub['session']=l.dt.normalize()+pd.to_timedelta((l.dt.hour>=17).astype(int),unit='D');sub['delta']=sub.groupby('session').ts.diff().dt.total_seconds()/60; g=sub.loc[sub.delta.between(60,239)&(sub.session.dt.dayofweek<5)].copy();g['month']=g.ts.dt.month;g['resume_hour_ny']=g.ts.dt.hour;g['resume_minute']=g.ts.dt.minute;g['duration']=g.delta.astype(int);out['2023_gap_pattern']={'observed_internal_gaps_60_to_239_elapsed_minutes':len(g),'counts_by_month':{str(k):int(v) for k,v in g.groupby('month').size().items()},'most_common_duration_minutes':{str(k):int(v) for k,v in g.duration.value_counts().head(10).items()},'most_common_resume_minutes':{str(k):int(v) for k,v in g.resume_minute.value_counts().head(10).items()},'cause':'UNVERIFIED; observed source gap pattern, not proof of market closure or data error'}
    Path('data/manifests/priority_fx_union_audit.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n');print(json.dumps(out,indent=2,allow_nan=False))
if __name__=='__main__':run()
