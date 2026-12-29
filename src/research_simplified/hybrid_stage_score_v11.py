"""Independent v1.1 conditional higher-period background overlay.

v1.0 remains byte-identical and independently computed for every same-event
pair. No old report replay, source access, or formal authorization.
"""
from copy import deepcopy
from pathlib import Path
from hashlib import sha256
import json
from datetime import date,timedelta
import pandas as pd
from . import hybrid_stage_score as base
from .hybrid_math import digest,_stamp

DEFINITION=Path(__file__).resolve().parents[2]/'docs/research-v1.2/stage-aware-candidate-background-v1.1-frozen.json'
DEFINITION_SHA256='70713e0af56bb700e7bf9b1d105fa499749799c17feeae0914caa554a6445648'
VERSION='STAGE-AWARE-CANDIDATE-1.1-CONTEXT-20261227.1'


def verify_definition():
    raw=DEFINITION.read_bytes()
    if sha256(raw).hexdigest()!=DEFINITION_SHA256:raise ValueError('STAGE_V11_FREEZE_SHA')
    p=json.loads(raw);base.verify_definition()
    if p['version']!=VERSION or p['M5']!='LOCKED' or p['base_v1_0_sha256']!=base.DEFINITION_SHA256 or any(sum(v.values())!=5 for v in p['background_weights'].values()):
        raise ValueError('STAGE_V11_FREEZE_SCOPE')
    return p


def _context(detail,weights):
    r=detail.get('candidate_higher_context')
    if not isinstance(r,dict) or r.get('status')=='UNKNOWN_OR_UNBOUND':return None
    stage='C' if detail['strategy'] in ('G3','G4') else 'B'
    p=detail['execution_period']
    if (r.get('schema')!='GDT_PRIVATE_D1_CANDIDATE_HIGHER_CONTEXT_V1'
        or r.get('M5')!='LOCKED' or r.get('publication')!='BLOCKED_PRIVATE_ONLY' or r.get('lane')!=detail['lane']
        or r.get('candidate_background_v1_1_scope')!='CURRENT_CONDITIONAL_ONLY' or r.get('score_transport_allowed') is not False
        or r.get('historical_actual_known_at') is not None or r.get('raw_prices_returned') is not False
        or r.get('candidate_id')!=detail['candidate_id'] or r.get('snapshot_id')!=detail['snapshot_id']
        or r.get('asset')!=detail.get('roster_asset_id') or r.get('strategy')!=detail['strategy']
        or r.get('execution_period')!=p or r.get('candidate_phase_anchor')!=stage
        or digest({k:v for k,v in r.items() if k!='context_evidence_sha256'})!=r.get('context_evidence_sha256')
        or set(r.get('evidence',{}))!=set(weights) or set(r.get('alignments',{}))!=set(weights)):
        raise ValueError('STAGE_V11_CONTEXT_BINDING')
    end=pd.Timestamp(_stamp(detail[stage+'_nominal_observation']))+(pd.Timedelta(days=1) if p=='D1'else pd.Timedelta(hours=4))
    if pd.Timestamp(r['candidate_nominal_end'])!=end:raise ValueError('STAGE_V11_EVENT_CLOCK')
    if detail['lane']=='PRIVATE_CURRENT_PRODUCT':
        ex=pd.Timestamp(_stamp(detail['actual_capture_at']))
        if pd.Timestamp(r['execution_capture_at'])!=ex or max(pd.Timestamp(r['source_capture_at']),ex)>pd.Timestamp(r['analysis_at']) or end>ex:
            raise ValueError('STAGE_V11_ACTUAL_CAPTURE')
    return r


def _verified_direction_group(context,period,evidence):
    # A sealed direction cannot vote from a later complete group or exceed
    # the original source envelope. Recompute the exact wanted group from
    # the candidate B/C nominal closing boundary; not from report time.
    from .hybrid_higher_context import _period_bounds,WINDOWS
    try:
        expected=pd.Timestamp(context['candidate_nominal_end']).date()-timedelta(days=1)
        lo,hi=_period_bounds(period,expected)
        wanted=hi if hi<=expected else lo-timedelta(days=1)
        group=date.fromisoformat(evidence['latest_nominal_completed_group'])
        trailing_end=date.fromisoformat(evidence['trailing_end'])
        trailing_start=date.fromisoformat(evidence['trailing_start'])
        n=evidence['trailing_contiguous_groups']
        declared=date.fromisoformat(context['source_scope_upper'])
        observed=date.fromisoformat(context['source_last_daily_label'])
        if not (group==trailing_end==wanted and group<=min(declared,observed)
                and type(n)is int and 21<=n<=WINDOWS[period]
                and evidence.get('window_cap')==WINDOWS[period]):
            return False
        # Validate actual calendar-group length without interpreting unknown
        # native historical release times as timely publication.
        tlo,_=_period_bounds(period,trailing_start)
        if tlo!=trailing_start:return False
        day=trailing_start
        for _ in range(n):
            a,b=_period_bounds(period,day)
            day=b+timedelta(days=1)
        return day-timedelta(days=1)==group
    except (KeyError,ValueError,TypeError,ArithmeticError,AttributeError):
        return False


def assess_detail(detail):
    p=verify_definition();prior=base.assess_detail(detail);result=deepcopy(prior)
    period=detail.get('execution_period');weights=p['background_weights'].get(period)
    if weights is None:
        return {**result,'version':VERSION,'definition_sha256':DEFINITION_SHA256,'base_v1_0_definition_sha256':base.DEFINITION_SHA256,
                'v1_0_score_lower':prior['score_lower'],'v1_0_score_upper':prior['score_upper'],'context_status':'NOT_RUN_EXECUTION_PERIOD'}
    context=_context(detail,weights)
    atom={}
    for k,w in weights.items():
        state='UNKNOWN';align='UNKNOWN'
        if context:
            e=context['evidence'][k];align=context['alignments'][k]
            if e['direction'] in ('long','short'):
                expected='ALIGNED' if e['direction']==detail['direction'] else 'OPPOSED'
                if (align!=expected or not e.get('ATR20_prev_label_ready') or e.get('reason')!='INDEPENDENT_BOTH_DIRECTIONS_AGREE_NOMINAL_ONLY'
                    or not _verified_direction_group(context,k,e)):
                    raise ValueError('STAGE_V11_DIRECTION_PROOF')
                state='TRUE' if align=='ALIGNED' else 'FALSE'
            elif align!='UNKNOWN':raise ValueError('STAGE_V11_UNKNOWN_DIRECTION')
        atom['background_'+k]={'weight':w,'state':state,'lower':w if state=='TRUE' else 0,'upper':0 if state=='FALSE' else w,
                             'basis':'COMPLETE_PERIOD_CURRENT_CONDITIONAL_SAME_EVENT_'+align}
    group=result['components']['background_attention'];group['atoms'].pop('background_context')
    group['atoms'].update(atom)
    for field in ('lower','upper'):
        group[field]=round(sum(v[field] for v in group['atoms'].values()),10)
        result['score_'+field]=round(sum(v[field] for v in result['components'].values()),10)
    result['missing_facts']=[k for k in result['missing_facts'] if k!='background_context']+[k for k,v in atom.items() if v['state']=='UNKNOWN']
    result.update(version=VERSION,definition_sha256=DEFINITION_SHA256,base_v1_0_definition_sha256=base.DEFINITION_SHA256,
        v1_0_score_lower=prior['score_lower'],v1_0_score_upper=prior['score_upper'],v1_0_display_eligible=prior['display_eligible'],
        display_eligible=not result['blocked_reasons'] and result['score_lower']>=result['threshold'],
        context_status='CURRENT_CONDITIONAL_SAME_EVENT_BACKGROUND' if context else 'UNKNOWN_OR_UNBOUND',
        historical_actual_context_known_at=None)
    return result
