"""Exact native AUD D1 versus provider W1/MN quality comparison only.

The result measures source consistency on explicit civil label hypotheses.
It does not prove actual source clock, market calendar, historical vintage,
parent structure, signal or trading eligibility and chooses no best mapping.
"""
from datetime import date,timedelta
from decimal import Decimal
from collections import Counter,defaultdict

def _validate(rows,kind):
    out={}
    for r in rows:
        if not isinstance(r,(tuple,list)) or len(r)!=5:raise ValueError("NATIVE_ROW_SHAPE")
        d=date.fromisoformat(r[0])
        if d.isoformat()!=r[0] or d>=date(2022,1,1) or d in out:raise ValueError("NATIVE_DATE_SCOPE")
        vv=tuple(Decimal(str(x)) for x in r[1:])
        o,h,l,c=vv
        if not all(x.is_finite() and x>0 for x in vv) or not l<=min(o,c)<=max(o,c)<=h:raise ValueError("NATIVE_GEOMETRY")
        out[d]=vv
    if not out:raise ValueError("EMPTY_NATIVE_ROWS")
    return out

def _bounds(d,kind):
    if kind=="W1_MON_LABEL":
        if d.weekday()!=0:return None
        return d,d+timedelta(days=4)
    if kind=="W1_SUN_LABEL":
        if d.weekday()!=6:return None
        return d+timedelta(days=1),d+timedelta(days=5)
    if kind=="W1_FRI_LABEL":
        if d.weekday()!=4:return None
        return d-timedelta(days=4),d
    if kind=="MN_FIRST_LABEL":
        if d.day!=1:return None
        nxt=date(d.year+(d.month==12),1 if d.month==12 else d.month+1,1)
        return d,nxt-timedelta(days=1)
    if kind=="MN_LAST_CALENDAR_LABEL":
        first=d.replace(day=1)
        nxt=date(first.year+(first.month==12),1 if first.month==12 else first.month+1,1)
        if d!=nxt-timedelta(days=1):return None
        return first,d
    if kind=="MN_LAST_WEEKDAY_LABEL":
        first=d.replace(day=1)
        nxt=date(first.year+(first.month==12),1 if first.month==12 else first.month+1,1)
        last=nxt-timedelta(days=1)
        while last.weekday()>=5:last-=timedelta(days=1)
        if d!=last:return None
        return first,last
    raise ValueError("UNKNOWN_FIXED_CIVIL_MODEL")

def compare_native_higher(d1,higher,interval):
    if interval not in ("1week","1month"):raise ValueError("UNSUPPORTED")
    d1=_validate(d1,"D1");higher=_validate(higher,interval)
    models=("W1_MON_LABEL","W1_SUN_LABEL","W1_FRI_LABEL") if interval=="1week" else ("MN_FIRST_LABEL","MN_LAST_CALENDAR_LABEL","MN_LAST_WEEKDAY_LABEL")
    out={}
    for model in models:
        count=Counter()
        for day,target in sorted(higher.items()):
            bound=_bounds(day,model)
            if bound is None:count["label_not_model"]+=1;continue
            a,b=bound
            if a<min(d1) or b>max(d1) or b>=date(2022,1,1):count["boundary_unavailable"]+=1;continue
            # Compare only civil weekdays as an explicitly unverified model.
            expected=[a+timedelta(days=i) for i in range((b-a).days+1) if (a+timedelta(days=i)).weekday()<5]
            if not expected or any(d not in d1 for d in expected):
                count["incomplete_civil_weekday_grid"]+=1;continue
            if any(d.weekday()>=5 and a<=d<=b for d in d1):count["extra_native_weekend_labels"]+=1;continue
            rows=[d1[d] for d in expected]
            ag=(rows[0][0],max(x[1] for x in rows),min(x[2] for x in rows),rows[-1][3])
            count["complete_civil_weekday_grid"]+=1
            count["OHLC_all_exact"]+=int(ag==target)
            for k,x,y in zip("OHLC",ag,target):count[k+"_exact"]+=int(x==y)
        count["observed_higher_rows"]=len(higher)
        out[model]=dict(count)
    return {"status":"NATIVE_HIGHER_CIVIL_GRID_QA_ONLY","interval":interval,"models":out,
            "model_selection":"NOT_PERFORMED","source_clock_authority":False,"source_calendar_authority":False,
            "formal_OHLC":False,"formal_research":False,"M5":"LOCKED"}
