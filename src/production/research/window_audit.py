"""Private, metadata-only bar-window QA; never promotes calendar or source rights."""
from collections import defaultdict
from datetime import datetime
from math import isfinite
from hashlib import sha256
import json


def _ts(value):
    t=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError('timestamp without offset')
    return t


def audit_window(rows, *, instrument, timeframe, source_sha256):
    """Count structural defects without normalizing identity, sorting, or filling.

    Closed flags do not prove calendar completeness. A wall-clock deficit is
    only an observation, since legitimate sessions/holidays may be shorter.
    No original prices or timestamps are returned.
    """
    stats=dict(rows=len(rows),invalid_rows=0,scope_conflicts=0,duplicate_windows=0,
               conflicting_windows=0,reversed_or_equal_end=0,overlapping_windows=0,
               minute_bounds_invalid=0,minute_count_invalid=0,partial_wallclock=0,
               structurally_closed=0,calendar_verified=0,calendar_unverified=0,
               reported_internal_gaps=0)
    seen=defaultdict(set); previous_end=None
    for row in rows:
        if any(row.get(k)!=v for k,v in [('instrument_id',instrument),('timeframe',timeframe),('source_sha256',source_sha256)]):
            stats['scope_conflicts']+=1
        try:
            start,end=_ts(row['bar_start']),_ts(row['bar_end'])
            if start>=end:raise ValueError('nonpositive window')
            o,h,l,c=[float(row[k]) for k in ('open','high','low','close')]
            if not all(isfinite(v) for v in (o,h,l,c)) or l>min(o,c) or max(o,c)>h:raise ValueError('invalid OHLC')
        except (KeyError,TypeError,ValueError):
            stats['invalid_rows']+=1;continue
        key=(start,end); vals=(o,h,l,c)
        if seen[key]:
            stats['duplicate_windows']+=1
            if vals not in seen[key]:stats['conflicting_windows']+=1
        seen[key].add(vals)
        if previous_end is not None:
            stats['reversed_or_equal_end']+=end<=previous_end
            stats['overlapping_windows']+=start<previous_end
        previous_end=end
        stats['structurally_closed']+=row.get('is_closed') in (1,True)
        if row.get('calendar_complete') is True:stats['calendar_verified']+=1
        else:stats['calendar_unverified']+=1
        try:
            first,last=_ts(row['first_observed_minute']),_ts(row['last_observed_minute'])
            if not start<=first<=last<end:raise ValueError('minute outside interval')
        except (KeyError,TypeError,ValueError):stats['minute_bounds_invalid']+=1
        try:
            minutes,wall,gaps=(row[k] for k in ('minute_count','wall_clock_minutes','gap_count_gt_1min'))
            if not all(type(v) is int for v in (minutes,wall,gaps)) or minutes<1 or wall<1 or minutes>wall or gaps<0:raise ValueError('minute counts invalid')
            if wall*60!=(end-start).total_seconds():raise ValueError('wall clock duration mismatch')
            stats['partial_wallclock']+=minutes<wall
            stats['reported_internal_gaps']+=gaps
        except (KeyError,TypeError,ValueError):stats['minute_count_invalid']+=1
    return {**stats,'formal_eligible':False,'qualification':'PRIVATE_WINDOW_STRUCTURAL_QA_ONLY',
            'input_sha256':sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
