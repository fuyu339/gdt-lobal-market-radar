"""Private observed D1 union -> W1/MN, not calendar-verified complete or formal."""
import hashlib,json,datetime as dt
from pathlib import Path

def run():
    path=Path('data/manifests/priority_fx_union_audit.json'); audit=json.loads(path.read_text()); s=audit['timeframe_summaries']['D1']; src=Path('data/candidate')/s['private_artifact_name']; body=src.read_bytes(); assert hashlib.sha256(body).hexdigest()==s['artifact_sha256']; base=json.loads(body); assert base['diagnostic_only'] and not base['formal_eligible'] and base['private_usage_only']
    now=dt.datetime.now(dt.timezone.utc).isoformat(); results={}
    for tf in ('W1','MN'):
        groups={}
        for r in base['bars']:
            d=dt.date.fromisoformat(r['trade_date']); start=d-dt.timedelta(days=d.weekday()) if tf=='W1' else d.replace(day=1)
            groups.setdefault(start,[]).append(r)
        keys=sorted(groups);bars=[]
        for k in keys[1:-1]:
            rs=groups[k]; first=rs[0];last=rs[-1]; minute_count=sum(r['minute_count'] for r in rs);wall=sum(r['wall_clock_minutes'] for r in rs); hashes=sorted({h for r in rs for h in r['source_sha256s']}); expected_end=k+dt.timedelta(days=7) if tf=='W1' else (k.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
            prior_gap=None if not bars else int((dt.datetime.fromisoformat(first['bar_start'])-dt.datetime.fromisoformat(bars[-1]['bar_end'])).total_seconds()/60)
            adj=(prior_gap==0 and bars[-1]['trailing_missing_minutes']==0 and first['leading_missing_minutes']==0) if bars else False
            r=dict(first,timeframe=tf,trade_date=k.isoformat(),bar_start=first['bar_start'],bar_end=last['bar_end'],open=first['open'],high=max(r['high'] for r in rs),low=min(r['low'] for r in rs),close=last['close'],source_sha256s=hashes,minute_count=minute_count,wall_clock_minutes=wall,observed_minute_fraction_diagnostic=minute_count/wall,first_observed_minute=first['first_observed_minute'],last_observed_minute=last['last_observed_minute'],leading_missing_minutes=first['leading_missing_minutes'],trailing_missing_minutes=last['trailing_missing_minutes'],gap_count_gt_1min=sum(r['gap_count_gt_1min'] for r in rs),max_gap_minutes=max(r['max_gap_minutes'] for r in rs),elapsed_gap_before_minutes=prior_gap,observed_boundary_contiguous=adj,continuity_break_before=not adj,observed_daily_candidates=len(rs),underlying_daily_boundary_breaks=sum(r['continuity_break_before'] for r in rs[1:]),period_expected_end=expected_end.isoformat(),retrieved_at=now)
            bars.append(r)
        payload={**base,'timeframe':tf,'bars':bars}; target=Path('data/candidate')/f"priority-fx-EURUSD-2021-2025-union-{tf}-{audit['lineage_sha256'][:12]}.json";text=json.dumps(payload,indent=2,allow_nan=False)+'\n';target.write_text(text);target.chmod(0o600)
        results[tf]={'candidate_count':len(bars),'excluded':{'outer_archive_group':min(2,len(keys))},'multi_archive_buckets':[{'trade_date':r['trade_date'],'source_sha256s':r['source_sha256s'],'minute_count':r['minute_count']} for r in bars if len(r['source_sha256s'])>1],'buckets_under_995_wallclock':sum(r['observed_minute_fraction_diagnostic']<.995 for r in bars),'noncontiguous_before_count':sum(r['continuity_break_before'] for r in bars),'first':bars[0]['bar_start'],'last':bars[-1]['bar_end'],'private_artifact_name':target.name,'artifact_sha256':hashlib.sha256(text.encode()).hexdigest(),'calendar_complete':'UNVERIFIED','hierarchy_note':'Observed D1-derived; missing sessions and outer group boundaries not certified; count fraction uses observed D1 wall clock only'}
    audit['timeframe_summaries'].update(results);path.write_text(json.dumps(audit,indent=2,allow_nan=False)+'\n');print(json.dumps(results,indent=2))
if __name__=='__main__':run()
