"""Private same-model saved-report daily ranking, no AI or raw market read.

Uses already-verified v1.2 archive evidence only. Never combines scores from
different model versions/dates or overlapping source scopes. Source reports
retain original price details; this is a bounded ranking/coverage digest.
"""
from collections import defaultdict
from datetime import datetime,timezone,timedelta
import re
from pathlib import Path
from zoneinfo import ZoneInfo
from . import hybrid_private_report as base
from . import hybrid_stage_score_v12 as v12

ADELAIDE=ZoneInfo('Australia/Adelaide')
def _require(v,msg):
    if not v:raise PermissionError(msg)


def _report_clock(value):
    """Archive ABI uses normalized ISO text; reject naive/unknown clocks."""
    if type(value) is str:
        try:stamp=datetime.fromisoformat(value)
        except ValueError:raise PermissionError('DAILY_AGGREGATE_REPORT_CLOCK') from None
    elif isinstance(value,datetime):stamp=value
    else:raise PermissionError('DAILY_AGGREGATE_REPORT_CLOCK')
    _require(stamp.tzinfo is not None and stamp.utcoffset() is not None,
              'DAILY_AGGREGATE_REPORT_CLOCK')
    return stamp.astimezone(timezone.utc)


def aggregate_verified(sources,*,now,synthetic=False,fixture_roster=None):
    """Merge distinct actual verified scopes; never recalculate scores."""
    _require(isinstance(now,datetime) and now.tzinfo is not None and now.utcoffset() is not None and len(sources)>=2,'DAILY_AGGREGATE_MULTIPLE_SOURCES_REQUIRED')
    day=now.astimezone(ADELAIDE).date()
    lane='SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT'
    coverage={};events=[];ids=set();source_proofs=[];report_ids=set()
    model=[v12.VERSION,v12.DEFINITION_SHA256]
    for meta,rows,expected_scopes in sources:
        report_clock=_report_clock(meta['report_clock_utc'])
        _require(meta['lane']==lane and meta['M5']=='LOCKED'
            and meta['publication']=='BLOCKED_PRIVATE_ONLY' and meta['model_definition']==model
            and report_clock<=now
            and report_clock.astimezone(ADELAIDE).date()==day
            and meta['report_id'] not in report_ids,'DAILY_AGGREGATE_MODEL_DATE_SCOPE')
        report_ids.add(meta['report_id'])
        actual={(r['instrument_id'],r['period']):r for r in meta['coverage']
                if 'COMPUTED' in r['strategy_status'].values()}
        _require(bool(actual) and set(actual)==set(expected_scopes) and not(set(actual)&set(coverage)),
                  'DAILY_AGGREGATE_OVERLAPPING_OR_UNAPPROVED_SCOPE')
        coverage.update(actual)
        for e in rows:
            key=(e['asset'],e['period']);eid=(e['asset'],e['candidate_id'])
            _require(key in actual and eid not in ids and e['cross_capture_identity']=='UNKNOWN_NOT_LINKED'
                and actual[key]['strategy_status'][e['strategy']]=='COMPUTED'
                and e['actual_capture_at']==actual[key]['actual_capture_at']
                and e['last_market_label']==actual[key]['last_market_label'],
                'DAILY_AGGREGATE_EVENT_SCOPE')
            ids.add(eid);events.append(e)
        source_proofs.append({'receipt_sha256':meta['receipt_sha256'],
             'report_id':meta['report_id'],'scopes':[list(x)for x in sorted(actual)],
             'generated_at_utc':report_clock.isoformat()})
    boards={}
    roster=base._roster(synthetic,fixture_roster)
    for pool in ('global','etf'):
        byasset=defaultdict(list)
        for e in events:
            score=e['scores']['new']
            if e['pool']==pool and score is not None and not score['blocked']:
                byasset[e['asset']].append(e)
        rank=[]
        for asset,rs in byasset.items():
            eligible=sorted((r for r in rs if r['scores']['new']['eligible']),
                            key=lambda r:(-r['scores']['new']['score_lower'],r['candidate_id']))
            if not eligible:continue
            e=eligible[0];score=e['scores']['new']
            rank.append({'asset':asset,'symbol':roster[asset]['symbol'],'period':e['period'],
                'strategy':e['strategy'],'direction':e['direction'],'score_lower':score['score_lower'],
                'score_upper':score['score_upper'],'threshold':score['threshold'],
                'actual_capture_at':e['actual_capture_at'],'last_market_label':e['last_market_label'],
                'direction_conflict':len({r['direction']for r in rs})>1,
                'source_details':'ORIGINAL_PINNED_PRIVATE_REPORT_ONLY','formal_trade_qualification':None})
        boards[pool]=sorted(rank,key=lambda r:(-r['score_lower'],r['asset']))[:10]
    pool_coverage={}
    for pool in ('global','etf'):
        expected=sum(x['pool']==pool for x in roster.values())*len(base.PERIODS)*len(base.METHODS)
        computed=sum(v=='COMPUTED' for r in coverage.values() if r['pool']==pool for v in r['strategy_status'].values())
        pool_coverage[pool]={'computed_cells':computed,'expected_cells':expected,
            'status':'PARTIAL_SCOPE_ONLY'if computed else 'NOT_RUN'}
    return {'schema':'GDT_PHASE_PRIVATE_DAILY_AGGREGATE_V1','lane':lane,'M5':'LOCKED',
        'publication':'BLOCKED_PRIVATE_ONLY','model_definition':model,'adelaide_report_day':day.isoformat(),
        'generated_at_utc':now.astimezone(timezone.utc).isoformat(),'actual_0830':'NOT_RUN',
        'scope_count':len(coverage),'candidate_count':len(events),
        'new_model_score_count':sum(e['scores']['new'] is not None for e in events),
        'boards':boards,'pool_coverage':pool_coverage,'sources':source_proofs,
        'source_market_reads':0,'API_requests':0,'score_recalculations':0,
        'synchronous_market_scan':False,'quality_metrics':'NOT_RUN','formal_trade_qualification':None}


# Public code projection: no reviewed source ingestion or actual deployment entry.
