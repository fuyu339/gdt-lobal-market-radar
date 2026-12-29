"""Candidate-specific W1/MN context from a single admitted D1 owner read.

No price acquisition or second read, no historical actual publication proof,
no score mapping in the frozen stage-aware v1.0 model. Context diagnostics
are bound to the candidate's own B (or first C) nominal completed D1 label.
"""
from collections import Counter
from datetime import date,timedelta
import pandas as pd
from .hybrid_current_kernel import _frame_digest
from .hybrid_higher_context import _calculate_bound,_period_bounds,CALENDAR,POST_V2
from .hybrid_math import _stamp,digest

ANCHOR={'PA':'B','G1':'B','G2':'B','G3':'C','G4':'C','G5':'B','G6':'B'}
PHASES={'PA':'STANDARD_SHAPE_OBSERVED','G1':'APPROACH_OBSERVED','G2':'APPROACH_OBSERVED',
        'G3':'CONFIRMED_ABC','G4':'CONFIRMED_ABC','G5':'EARLY_AB','G6':'EARLY_AB'}


def evaluate_daily_candidates(daily,*,asset,instrument,execution_frame,execution_frame_sha,
                              execution_capture_at,analysis_at,details,synthetic,execution_period="D1"):
    if daily.get('asset')!=asset or daily.get('period')!='D1' or execution_period not in ('D1','H4'):
        raise ValueError('D1_CONTEXT_ASSET_PERIOD')
    f=daily['frame'];h=daily['frame_sha256'];cap=pd.Timestamp(_stamp(daily['captured_at']))
    exec_cap=pd.Timestamp(_stamp(execution_capture_at));now=pd.Timestamp(_stamp(analysis_at))
    if _frame_digest(f)[1]!=h or _frame_digest(execution_frame)[1]!=execution_frame_sha or (execution_period=='D1' and cap!=exec_cap) or cap>now or exec_cap>now:
        raise ValueError('D1_CONTEXT_FRAME_CLOCK_BINDING')
    receipts=daily['receipt_sha256s']
    if not receipts or not all(type(x)is str and len(x)==64 and set(x)<=set('0123456789abcdef') for x in receipts):
        raise ValueError('D1_CONTEXT_RECEIPTS')
    if not f.index.is_monotonic_increasing or not f.index.is_unique or not len(execution_frame) or (execution_period=='D1' and not execution_frame.index.isin(f.index).all()):
        raise ValueError('D1_CONTEXT_EXECUTION_PREFIX')
    # Validate the entire admitted D1 envelope before slicing an event.
    # Otherwise a suffix containing undeclared or not-yet-complete daily
    # labels could become a completed higher-period vote for that event.
    start=date.fromisoformat(daily['scope_start']);declared=date.fromisoformat(daily['scope_upper'])
    if (not start<=declared or (not synthetic and start<POST_V2)
        or declared>(cap-pd.Timedelta(minutes=2)).date()-timedelta(days=1)):
        raise ValueError('D1_CONTEXT_DECLARED_DAILY_SCOPE')
    index=f.index.tz_convert('UTC');invalid_labels=daily['invalid_labels']
    invalid={date.fromisoformat(x) for x in invalid_labels}
    if (not (index==index.normalize()).all() or any(not start<=x<=declared for x in index.date)
        or len(invalid)!=len(invalid_labels) or invalid&set(index.date)
        or any(not start<=x<=declared for x in invalid)):
        raise ValueError('D1_CONTEXT_NATIVE_DAILY_LABEL_SCOPE')
    # Source rows used by the strategy kernel MUST be identical to the
    # corresponding rows from the same source read (including values).
    if execution_period=='D1' and _frame_digest(f.loc[execution_frame.index])[1]!=execution_frame_sha:
        raise ValueError('D1_CONTEXT_EXECUTION_PARITY')
    final=execution_frame.index[-1].tz_convert('UTC')
    delta=pd.Timedelta(days=1) if execution_period=='D1' else pd.Timedelta(hours=4)
    if final+delta+pd.Timedelta(minutes=2)>exec_cap:raise ValueError('D1_CONTEXT_LATEST_INCOMPLETE')
    cutoff=daily.get('cutoff_diagnostic') or {};stale=cutoff.get('latest_market_verified') is False
    if execution_period=='D1' and daily['scope_upper']>final.date().isoformat():stale=True
    if execution_period=='H4' and f.index[-1].date()<(final+delta).date()-timedelta(days=1):stale=True
    target_keys={e.get('candidate_id') for e in details}
    if None in target_keys or len(target_keys)!=len(details):raise ValueError('D1_CONTEXT_CANDIDATE_IDS')
    cached={};out={};counts=Counter();missing=Counter()
    for d in details:
        cid=d['candidate_id'];s=d.get('strategy');anchor=ANCHOR.get(s)
        try:
            if anchor is None or d.get('phase')!=PHASES[s] or d.get('execution_period')!=execution_period or d.get('instrument_id')!=instrument:
                raise ValueError('D1_CONTEXT_CANDIDATE_SCOPE')
            if not synthetic and pd.Timestamp(_stamp(d['actual_capture_at']))!=exec_cap:
                raise ValueError('D1_CONTEXT_CANDIDATE_CAPTURE')
            if pd.Timestamp(_stamp(d['current_market_label']))!=final:
                raise ValueError('D1_CONTEXT_CANDIDATE_MARKET')
            label=pd.Timestamp(_stamp(d[anchor+'_nominal_observation']))
            if label not in execution_frame.index or (execution_period=='D1' and label!=label.normalize()) or label>final:
                raise ValueError('D1_CONTEXT_EVENT_NOT_IN_EXECUTION_PREFIX')
            if s in ('G3','G4') and pd.Timestamp(_stamp(d['B_nominal_observation']))>=label:
                raise ValueError('D1_CONTEXT_C_BEFORE_B')
            end=label+delta
            if end+pd.Timedelta(minutes=2)>exec_cap:raise ValueError('D1_CONTEXT_EVENT_INCOMPLETE')
            expected=end.date()-timedelta(days=1);key=expected.isoformat()
            upper=min(expected,declared,(cap-pd.Timedelta(minutes=2)).date()-timedelta(days=1))
            if key not in cached:
                prefix=f.loc[f.index.date<=upper].copy(deep=True);invalid=[x for x in daily['invalid_labels'] if x<=upper.isoformat()]
                if not len(prefix):raise ValueError('D1_CONTEXT_NO_DAILY_COMPLETE_PREFIX')
                q=_calculate_bound(prefix,daily['scope_start'],upper.isoformat(),invalid,cap.isoformat(),_frame_digest(prefix)[1],
                                  synthetic=synthetic,calendar=CALENDAR)
                periods=('W1','MN') if execution_period=='D1' else ('D1','W1','MN')
                ev={p:q['evidence'][p] for p in periods}
                for p,e in ev.items():
                    a,b=_period_bounds(p,expected)
                    wanted=b if b<=expected else a-timedelta(days=1)
                    if (e['latest_nominal_completed_group']!=wanted.isoformat()
                        or e['trailing_end']!=wanted.isoformat()):
                        e.update(direction=None,reason='EXPECTED_COMPLETED_HIGHER_GROUP_UNPROVED')
                cached[key]=ev
            per=cached[key];align={}
            for p,e in per.items():
                ddir=e['direction'];align[p]='UNKNOWN' if ddir is None else 'ALIGNED' if ddir==d['direction'] else 'OPPOSED'
                counts[p+'_'+align[p]]+=1
                if ddir is None:missing[p+'_'+e['reason']]+=1
            entry={'schema':'GDT_PRIVATE_D1_CANDIDATE_HIGHER_CONTEXT_V1','lane':'SYNTHETIC_ONLY' if synthetic else 'PRIVATE_CURRENT_PRODUCT',
                   'candidate_id':cid,'snapshot_id':d['snapshot_id'],'asset':asset,'strategy':s,'execution_period':execution_period,
                   'candidate_phase_anchor':anchor,'candidate_nominal_end':end.isoformat(),'source_capture_at':None if synthetic else cap.isoformat(),'execution_capture_at':None if synthetic else exec_cap.isoformat(),
                   'analysis_at':now.isoformat(),'as_of_latest_not_proved':stale,
                   'source_scope_upper':daily['scope_upper'],'source_last_daily_label':f.index[-1].date().isoformat(),
                   'derived_not_native':['W1','MN'],'evidence':per,'alignments':align,'daily_source_frame_sha256':h,'execution_frame_sha256':execution_frame_sha,
                   'owner_capture_receipts_sha256':digest(receipts),'candidate_background_v1_1_scope':'CURRENT_CONDITIONAL_ONLY',
                   'historical_actual_known_at':None,'score_transport_allowed':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
                   'raw_prices_returned':False}
            entry['context_evidence_sha256']=digest(entry);out[cid]=entry
        except (TypeError,KeyError,ValueError,ArithmeticError) as exc:
            counts['CANDIDATE_CONTEXT_UNKNOWN']+=1
            out[cid]={'schema':'GDT_PRIVATE_D1_CANDIDATE_HIGHER_CONTEXT_V1','candidate_id':cid,'status':'UNKNOWN_OR_UNBOUND',
                      'reason':type(exc).__name__,'score_transport_allowed':False,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}
    aggregate={'schema':'GDT_D1_CANDIDATE_CONTEXT_SUMMARY_V1','status':'PRIVATE_CURRENT_BACKGROUND_ONLY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY',
               'asset':asset,'execution_period':execution_period,'candidate_count':len(details),'distinct_event_date_prefixes':len(cached),
               'counts':dict(counts),'missing_reasons':dict(missing),'source_as_of_latest_not_proved':stale,
               'score_transport_allowed':False,'formal':None,'historical_actual_known_at':None,'raw_prices_returned':False}
    return aggregate,out
