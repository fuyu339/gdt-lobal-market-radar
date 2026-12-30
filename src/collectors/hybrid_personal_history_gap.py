"""Plan only previously unattempted closed labels inside legally bounded FX history.
Neither an unknown attempt nor a gap inside a completed request is retried.
"""
from datetime import timedelta
from . import hybrid_twelve_current as intake
from src.research_simplified.hybrid_source_tail import expected_label

def gap_plans(db,assets,latest,stamp,*,personal_expansion=False,windows=None):
    windows=windows or {}
    for asset in assets:
        for period in ('D1','H4'):
            last=latest.get((asset,period))
            if last is None:continue
            if period=='D1':
                lo=max(intake.MINIMUM[period],(stamp.date()-timedelta(days=430)).isoformat())
                step=timedelta(days=1);fmt='%Y-%m-%d'
            else:
                lo=max(intake.MINIMUM[period],(stamp-timedelta(days=116)).strftime(intake.H4_FMT))
                step=timedelta(hours=1);fmt=intake.H4_FMT
            if personal_expansion:
                if not windows.get(asset):continue
                lo=max(lo,windows[asset][period])
            hi=min(last,expected_label(period,stamp,requestable=True))
            t=intake._label(period,lo)
            if period=='H4':
                # Enumerate exact UTC starts on the observed native phase.
                if t.minute or t.second:t=(t+timedelta(hours=1)).replace(minute=0,second=0)
            upper=intake._label(period,hi)
            attempted=[(a,b) for a,b in db.execute('SELECT lower_label,upper_label FROM attempts WHERE asset=? AND period=?',(asset,period))]
            start=end=None
            while t<upper:
                label=t.strftime(fmt)
                eligible=period=='D1' or (t.astimezone(intake.SYDNEY).hour%4==3 and intake._h4_completion_floor(t)<=stamp-timedelta(minutes=2))
                if eligible:
                    covered=any(a<=label<=b for a,b in attempted)
                    separates=end is not None and any(a<=label and b>=end for a,b in attempted)
                    if covered or separates:
                        if start is not None:yield intake.plan(asset,period,start,end,now=stamp,personal_expansion=personal_expansion);start=end=None
                    if not covered:
                        if start is None:start=label
                        end=label
                t+=step
            if start is not None:yield intake.plan(asset,period,start,end,now=stamp,personal_expansion=personal_expansion)
