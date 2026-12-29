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


def aggregate_verified(sources,*,now,synthetic=False,fixture_roster=None,_selected_projection=False):
    """Merge distinct actual verified scopes; never recalculate scores."""
    _require(isinstance(now,datetime) and now.tzinfo is not None and now.utcoffset() is not None and len(sources)>=(1 if _selected_projection else 2),'DAILY_AGGREGATE_MULTIPLE_SOURCES_REQUIRED')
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


def _scope_clocks(c,report_clock):
    """The capture and observed nominal bar label are independent clocks."""
    observed=_report_clock(c['last_market_label'])
    acquired=_report_clock(c['actual_capture_at'])
    period=c['period']
    _require(period in ('D1','H4'),'DAILY_SCOPE_SELECTION_NATIVE_PERIOD')
    minimum=timedelta(days=1) if period=='D1' else timedelta(hours=4)
    _require(observed+minimum<=acquired<=report_clock,
              'DAILY_SCOPE_SELECTION_CAUSAL_CAPTURE')
    return observed,acquired


def aggregate_selected_verified(sources,*,now,synthetic=False,fixture_roster=None):
    """Explicit one-report-per-scope selection; no greedy score choice.

    Inputs are fully receipt-verified, same-day/model source reports, each
    accompanied by the exact selected scope list. Every computed scope in
    every input is either selected once or explicitly superseded by a
    source with *strictly newer* observed bar AND actual capture clocks.
    Equal, crossed, or unknown clocks fail closed. No row scores participate
    in source selection. Exclusion counts are audit metadata only.
    """
    _require(isinstance(now,datetime) and now.tzinfo is not None and now.utcoffset() is not None
        and len(sources)>=2,'DAILY_SCOPE_SELECTION_MULTIPLE_SOURCES')
    day=now.astimezone(ADELAIDE).date();model=[v12.VERSION,v12.DEFINITION_SHA256]
    lane='SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT'
    parsed=[];union=set();chosen={};ids=set();receipts=set()
    for meta,rows,approved in sources:
        clock=_report_clock(meta['report_clock_utc'])
        _require(meta['lane']==lane and meta['M5']=='LOCKED'
            and meta['publication']=='BLOCKED_PRIVATE_ONLY' and meta['model_definition']==model
            and clock<=now and clock.astimezone(ADELAIDE).date()==day
            and meta['report_id'] not in ids and meta['receipt_sha256'] not in receipts,
            'DAILY_SCOPE_SELECTION_MODEL_DATE_SCOPE')
        ids.add(meta['report_id']);receipts.add(meta['receipt_sha256'])
        encl=[(c['instrument_id'],c['period'])for c in meta['coverage']
              if 'COMPUTED' in c['strategy_status'].values()]
        actual={(c['instrument_id'],c['period']):c for c in meta['coverage']
                if 'COMPUTED' in c['strategy_status'].values()}
        allow=[tuple(x)for x in approved]
        _require(bool(actual) and len(encl)==len(actual) and len(allow)==len(set(allow))
            and set(allow)<=set(actual) and not(set(allow)&set(chosen)),
            'DAILY_SCOPE_SELECTION_EXPLICIT_SCOPE')
        clocks={k:_scope_clocks(c,clock)for k,c in actual.items()}
        rowids=set();bykey=defaultdict(list)
        for e in rows:
            k=(e['asset'],e['period']);eid=(e['asset'],e['candidate_id'])
            _require(k in actual and eid not in rowids and e['cross_capture_identity']=='UNKNOWN_NOT_LINKED'
                and actual[k]['strategy_status'][e['strategy']]=='COMPUTED'
                and e['actual_capture_at']==actual[k]['actual_capture_at']
                and e['last_market_label']==actual[k]['last_market_label'],
                'DAILY_SCOPE_SELECTION_EVENT_BINDING')
            rowids.add(eid);bykey[k].append(e)
        _require(len(rows)==meta['event_count'],'DAILY_SCOPE_SELECTION_EVENT_COUNT')
        item={'meta':meta,'rows':rows,'actual':actual,'allow':set(allow),'clocks':clocks,'bykey':bykey}
        parsed.append(item);union|=set(actual)
        for k in allow:chosen[k]=item
    _require(set(chosen)==union,'DAILY_SCOPE_SELECTION_UNREPLACED_SCOPE')
    projected=[];audit=[]
    for item in parsed:
        meta=item['meta'];approved=item['allow'];audit_rows=[]
        for k,cov in sorted(item['actual'].items()):
            observed,acquired=item['clocks'][k];other=chosen[k]
            events=item['bykey'][k]
            record={'scope':list(k),'market_cutoff_utc':observed.isoformat(),
                'actual_acquisition_utc':acquired.isoformat(),'candidate_count':len(events),
                'model_eligible_candidate_count':sum(x['scores']['new'] is not None and x['scores']['new']['eligible'] for x in events)}
            if k in approved:
                record['status']='SELECTED_EXPLICITLY'
            else:
                newer,nacquired=other['clocks'][k]
                _require(newer>observed and nacquired>acquired,
                          'DAILY_SCOPE_SELECTION_NOT_STRICTLY_NEWER_BOTH_CLOCKS')
                record.update(status='EXCLUDED_SUPERSEDED_BY_STRICTLY_NEWER_MARKET_AND_CAPTURE_CLOCKS',
                    selected_report_id=other['meta']['report_id'],
                    selected_receipt_sha256=other['meta']['receipt_sha256'],
                    selected_market_cutoff_utc=newer.isoformat(),selected_actual_acquisition_utc=nacquired.isoformat())
            audit_rows.append(record)
        audit.append({'report_id':meta['report_id'],'receipt_sha256':meta['receipt_sha256'],
                      'generated_at_utc':_report_clock(meta['report_clock_utc']).isoformat(),
                      'explicit_selected_scopes':[list(k)for k in sorted(approved)],
                      'scope_decisions':audit_rows})
        if approved:
            # No rescoring; projected rows are exact subsets of receipt-
            # verified report content, selection independently established.
            selected={**meta,'coverage':[r for k,r in item['actual'].items()if k in approved]}
            selected_rows=[e for e in item['rows']if (e['asset'],e['period'])in approved]
            projected.append((selected,selected_rows,sorted(approved)))
    result=aggregate_verified(projected,now=now,_selected_projection=True,synthetic=synthetic,fixture_roster=fixture_roster)
    result['scope_selection']={'schema':'GDT_PHASE_EXPLICIT_SCOPE_SELECTION_V1',
        'policy':'EXPLICIT_SELECTION_STRICT_BOTH_CLOCKS_SUPERSESSION_NO_SCORE_SELECTION',
        'original_verified_report_count':len(parsed),'selected_scope_count':len(chosen),
        'excluded_scope_count':sum(len(x['actual'])-len(x['allow'])for x in parsed),
        'excluded_candidate_count':sum(v['candidate_count'] for r in audit for v in r['scope_decisions']
                                       if v['status']!='SELECTED_EXPLICITLY'),
        'reports':audit,'score_recalculations':0,'source_market_reads':0}
    return result
