"""Historical Twelve clock hypotheses and page boundary diagnostics.

The March 2020 vendor description reports Monday 07:00 Sydney to Friday
17:00 EST. The October 2025 v2 description advertises continuous updates.
Neither proves a complete historical calendar, dated bar-vintage map or
candle anchor. This module deliberately outputs hypotheses, not qualification.
No prices, credential, networking, filling or deletion.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC=timezone.utc
SYDNEY=ZoneInfo("Australia/Sydney")
NY=ZoneInfo("America/New_York")
FIXED_EST=timezone(timedelta(hours=-5))
LABEL="HISTORICAL_SESSION_HYPOTHESES_NOT_AUTHORITY"

def _dt(s):
    t=datetime.fromisoformat(s)
    if t.tzinfo is None or t.utcoffset()!=timedelta(0):
        raise ValueError("EXPLICIT_UTC_LABEL_REQUIRED")
    return t.astimezone(UTC)

def _native_day(s):
    t=date.fromisoformat(s)
    if t.isoformat()!=s:raise ValueError("EXACT_NATIVE_DAILY_LABEL_REQUIRED")
    return t

def _week_open_close(monday, zone):
    start=datetime.combine(monday,datetime.min.time(),SYDNEY).replace(hour=7).astimezone(UTC)
    end=datetime.combine(monday+timedelta(days=4),datetime.min.time(),zone).replace(hour=17).astimezone(UTC)
    return start,end

def _weeks(a,b):
    d=a.astimezone(SYDNEY).date()
    d-=timedelta(days=d.weekday()+7)
    last=b.astimezone(SYDNEY).date()+timedelta(days=7)
    while d<=last:
        yield d
        d+=timedelta(days=7)

def _offset_changes(a,b,zone):
    # Hourly UTC scan suffices for the two stated historical time zones;
    # records changes inside the interval, not an inferred causal explanation.
    t=a;prev=t.astimezone(zone).utcoffset();out=[]
    while t<b:
        nxt=min(b,t+timedelta(hours=1))
        offset=nxt.astimezone(zone).utcoffset()
        if offset!=prev:
            out.append({"bracket_left_UTC":t.isoformat(),"bracket_right_UTC":nxt.isoformat(),
                        "offset_before_seconds":int(prev.total_seconds()),
                        "offset_after_seconds":int(offset.total_seconds())})
        t=nxt;prev=offset
    return out

def clock_hypotheses(first,last):
    """Count possible historical weekly hours, two meanings of vendor 'EST'."""
    a,b=_dt(first),_dt(last)
    if a>b:raise ValueError("REVERSED_SPAN")
    out={}
    for name,zone in (("FRIDAY_FIXED_EST",FIXED_EST),("FRIDAY_NEW_YORK_CIVIL",NY)):
        hours=0.0;count=0
        for wk in _weeks(a,b):
            lo,hi=_week_open_close(wk,zone)
            if hi>a and lo<b:
                count+=1;hours+=(min(hi,b)-max(lo,a)).total_seconds()/3600
        out[name]={"candidate_overlapped_hours":hours,"candidate_weeks":count}
    return {"status":LABEL,"candidate_models":out,
            "Sydney_offset_transitions":_offset_changes(a,b,SYDNEY),
            "New_York_offset_transitions":_offset_changes(a,b,NY),
            "calendar_authority":False,"formal_OHLC":False,"historical_known_at":False}

def classify_pair(left,right,interval):
    """Audit elapsed-time and weekly-boundary hypotheses; never infer a holiday."""
    if interval not in ("1h","4h"):raise ValueError("INTRADAY_ONLY")
    a,b=_dt(left),_dt(right)
    if a>=b:raise ValueError("DUPLICATE_OR_REVERSED")
    grid=3600 if interval=="1h" else 14400
    seconds=int((b-a).total_seconds())
    candidates={}
    for name,zone in (("FRIDAY_FIXED_EST",FIXED_EST),("FRIDAY_NEW_YORK_CIVIL",NY)):
        overlaps=[]
        for wk in _weeks(a,b):
            _,end=_week_open_close(wk,zone)
            next_open,_=_week_open_close(wk+timedelta(days=7),zone)
            if end<b and next_open>a:
                overlaps.append({"candidate_close_UTC":end.isoformat(),"candidate_reopen_UTC":next_open.isoformat(),
                                 "contained_within_pair":a<=end and next_open<=b})
        candidates[name]=overlaps
    return {"left_UTC":a.isoformat(),"right_UTC":b.isoformat(),"elapsed_seconds":seconds,
            "grid_seconds":grid,"remainder_seconds":seconds%grid,
            "Sydney_offset_transitions":_offset_changes(a,b,SYDNEY),
            "New_York_offset_transitions":_offset_changes(a,b,NY),
            "candidate_weekend_overlap":candidates,
            "disposition":"UNKNOWN_NOT_HOLIDAY_OR_DST_PROOF","formal_OHLC":False}

def cross_page_diagnostic(pages, symbol, interval):
    """Consume only accepted safe receipt rows, not asserted source contents."""
    if interval not in ("1day","1h","4h"):raise ValueError("UNSUPPORTED_INTERVAL")
    selected=[p for p in pages if p.get("symbol")==symbol and p.get("interval")==interval]
    if not selected:raise ValueError("PAGES_ABSENT")
    selected.sort(key=lambda p:p["planned_start"])
    accepted=[]
    prior_end=None
    for p in selected:
        begin,end=p["planned_start"],p["planned_end"]
        if begin>end or (prior_end is not None and begin<=prior_end):
            raise ValueError("OVERLAPPING_OR_REVERSED_REQUEST_WINDOWS")
        prior_end=end
        if p.get("status") not in ("BOUNDED_GEOMETRY_QA_ONLY","SOURCE_BOUNDED_METADATA_QA_ONLY"):
            continue
        first=p.get("first",p.get("first_label"));last=p.get("last",p.get("last_label"))
        parse=_native_day if interval=="1day" else _dt
        f,l=parse(first),parse(last)
        if f>l or type(p.get("accepted_rows")) is not int or p["accepted_rows"]<=0:
            raise ValueError("INVALID_ACCEPTED_PAGE")
        # The native labels must remain within the corresponding requested page.
        if interval=="1day":
            lb,ub=_native_day(begin),_native_day(end)
        else:
            lb,ub=(datetime.fromisoformat(x).replace(tzinfo=UTC) for x in (begin,end))
        if not lb<=f<=l<=ub:raise ValueError("PAGE_LABEL_OUT_OF_REQUEST")
        accepted.append((p,f,l))
    result={"symbol":symbol,"interval":interval,"requested_pages":len(selected),
            "accepted_pages":len(accepted),"accepted_rows":sum(p["accepted_rows"] for p,_,_ in accepted),
            "status":"RECEIPT_METADATA_DIAGNOSTIC_ONLY","formal_OHLC":False,
            "calendar_authority":False,"exact_missing_labels_available":False,
            "M5":"LOCKED","cross_page_pairs":[]}
    if not accepted:return result
    result.update(first_label=accepted[0][1].isoformat(),last_label=accepted[-1][2].isoformat())
    if interval=="1day":
        first,last=accepted[0][1],accepted[-1][2]
        def weekdays(a,b):return sum((a+timedelta(days=i)).weekday()<5 for i in range((b-a).days+1))
        result.update(weekday_count_requested_NOT_CALENDAR=weekdays(_native_day(selected[0]["planned_start"]),_native_day(selected[-1]["planned_end"])),
            weekday_count_observed_span_NOT_CALENDAR=weekdays(first,last),
            observed_span_weekday_discrepancy_NOT_MISSING_PROOF=weekdays(first,last)-result["accepted_rows"])
    else:
        for (_,f,l),(q,nf,nl) in zip(accepted,accepted[1:]):
            result["cross_page_pairs"].append(classify_pair(l.isoformat(),nf.isoformat(),interval))
        result.update(clock_hypotheses=clock_hypotheses(accepted[0][1].isoformat(),accepted[-1][2].isoformat()))
        result["within_page_irregular_grid_pairs_reported"]=sum(p.get("diagnostic",{}).get("interval_alignment_conflicts",len(p.get("irregular_grid_pairs",[]))) for p,_,_ in accepted)
        result["cross_page_irregular_grid_pairs"]=sum(x["remainder_seconds"]!=0 for x in result["cross_page_pairs"])
    return result
