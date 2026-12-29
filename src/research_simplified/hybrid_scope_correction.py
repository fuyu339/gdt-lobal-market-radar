"""Private reporting-label correction only, never a source-data replay.

Read a verified existing owner-only report JSON, preserve scores, candidate
identities, coverage statuses, source labels and report formation time.
Write a new corrected report directory, leave original files untouched.
"""
from copy import deepcopy
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
import json,os,re,stat
from .hybrid_report_diagnostics import candidate_role_scope,describe_method_scope
from . import hybrid_private_report as report


def correct_scope_labels(data):
    if (data.get('schema')!='GDT_HYBRID_PRIVATE_REPORT_V1' or data.get('lane')!='PRIVATE_CURRENT_PRODUCT'
        or data.get('publication')!='BLOCKED_PRIVATE_ONLY' or data.get('M5')!='LOCKED'
        or not isinstance(data.get('coverage'),list) or not isinstance(data.get('score_diagnostics'),list)):
        raise ValueError('SCOPE_CORRECTION_REPORT_SHAPE')
    d=deepcopy(data);scope_labels=set();observations={}
    for c in d['coverage']:
        key=(c['instrument_id'],c['period'])
        if 'COMPUTED' not in c['strategy_status'].values():
            c['method_scope']='NOT_RUN';continue
        inv=c.get('observation_inventory');period=c['period']
        scoped=candidate_role_scope(inv,period=period,method_scope=c.get('method_scope'))
        c['method_scope']=describe_method_scope(inv,period=period,method_scope=c.get('method_scope'))
        scope_labels.update(v for v in c['method_scope'].split(';') if v and v!='NOT_RUN')
        if not isinstance(inv,dict) or not isinstance(inv.get('position_inventory'),dict):continue
        pos=inv['position_inventory'];pos.update(scoped)
        if scoped['effective_candidate_role_scope'] in ('HORIZONTAL_AND_CONDITIONAL_TREND_CHANNEL_G3456','HORIZONTAL_PLUS_DYNAMIC_ROLE_PATH_CHECKED'):
            for m in ('trendline','channel'):
                if m in pos.get('current_root_by_position',{}):
                    pos['current_root_by_position'][m]['role_scope']='INDEPENDENT_DYNAMIC_G3456_PREFIX_PATH_CONDITIONAL_NOT_CURRENT_CANDIDATES'
            if isinstance(pos.get('conditional_current_role_diagnostics'),dict):
                pos['conditional_current_role_diagnostics']['scored_role_scope']='DIAGNOSTIC_ONLY_NOT_SCORE_AUTHORITY'
        for strategy,ob in inv.get('by_strategy',{}).items():
            if not isinstance(ob,dict):continue
            counters=ob.get('observation_counters')
            if strategy in ('G3','G4','G5','G6') and isinstance(counters,dict):
                ob.update(horizontal_original_A_prefix_observations=counters.get('A_LOCAL_ORIGINAL_ROLE_PROVED',0),
                    dynamic_original_A_prefix_observations=counters.get('A_LOCAL_ORIGINAL_DYNAMIC_ROLE_PROVED',0),
                    A_prefix_observations_not_unique_candidates=True)
            observations[key+(strategy,)]=ob
    d['method_scope']=';'.join(sorted(scope_labels)) or 'NOT_RUN'
    for item in d['score_diagnostics']:
        key=(item['instrument_id'],item['execution_period'],item['strategy'])
        # Only metadata attached to observed scopes. Never add counts/scores
        # in previously uncomputed status, never change any computed score.
        if item.get('strategy_status')=='COMPUTED' and key in observations:
            item['original_observations']=deepcopy(observations[key])
    return d


def write_scope_correction(original,expected_sha256,output):
    original=Path(original)
    if not original.is_absolute() or original.resolve()!=original or report.ROOT in (original,*original.parents):
        raise ValueError('SCOPE_CORRECTION_PRIVATE_PATH')
    s=original.lstat();parent=original.parent.stat()
    if (not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1
        or not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.getuid() or stat.S_IMODE(parent.st_mode)!=0o700):
        raise PermissionError('SCOPE_CORRECTION_PRIVATE_MODE')
    if not isinstance(expected_sha256,str) or not re.fullmatch('[a-f0-9]{64}',expected_sha256):raise ValueError('SCOPE_CORRECTION_SHA')
    raw=original.read_bytes()
    if sha256(raw).hexdigest()!=expected_sha256:raise ValueError('SCOPE_CORRECTION_SHA')
    d=correct_scope_labels(json.loads(raw))
    # Do not call build(): report generation, scores and ranks stay intact.
    d['method_scope_correction']={'prior_report_sha256':expected_sha256,
        'corrected_at_utc':datetime.now(timezone.utc).isoformat(),
        'source_reads':0,'strategy_recalculations':0,'rank_recalculations':0,
        'scope_metadata_only':True}
    return report.write(d,output)
