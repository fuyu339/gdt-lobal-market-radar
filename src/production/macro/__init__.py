"""Production v4.2 chapter 37. Computations require complete, legal input bars.

Inputs must already be approved for the requested analysis by production data
gates. No inference from missing endpoints and no trading instruction.
"""
from __future__ import annotations
from collections.abc import Mapping
import math
import pandas as pd

CURRENCIES=("USD","EUR","GBP","AUD","NZD","JPY","CHF","CAD")
WINDOWS=(1,5,20)
HISTORY=(20,60,120)

def _closed_frame(frame):
    if frame is None or not hasattr(frame,"columns") or frame.empty or "close" not in frame: return None
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:return None
    if "is_closed" not in frame or not frame["is_closed"].isin([True,1]).all():return None
    if frame["close"].isna().any() or not all(math.isfinite(float(x)) for x in frame.close):return None
    return frame

def _stamp(x):
    return x.isoformat() if hasattr(x,"isoformat") else str(x)

def historical_change(frame, *, yield_percent=False):
    """20/60/120 session change with auditable closes and range extrema.

    Yield inputs in percent points yield basis points; for zero/negative
    price denominator use absolute difference. Range excludes base bar,
    includes last n observations as prescribed. Ties report earliest.
    """
    f=_closed_frame(frame)
    result={}
    for n in HISTORY:
        if f is None or len(f)<n+1 or not {"high","low"}.issubset(f.columns):
            result[str(n)]={"status":"UNKNOWN","reason":"完整历史或OHLC不足"}
            continue
        b=float(f.close.iloc[-n-1]);cur=float(f.close.iloc[-1]);window=f.iloc[-n:]
        h=window.high; l=window.low
        if h.isna().any() or l.isna().any() or not all(math.isfinite(float(x)) for x in [*h,*l]):
            result[str(n)]={"status":"UNKNOWN","reason":"高低价历史不足"};continue
        if yield_percent: unit="bp";value=(cur-b)*100
        elif b<=0 or cur<0: unit="absolute";value=cur-b
        else: unit="percent";value=(cur/b-1)*100
        result[str(n)]={"status":"COMPUTED","value":value,"unit":unit,
            "base_date":_stamp(f.index[-n-1]),"base_close":b,"last_date":_stamp(f.index[-1]),"last_close":cur,
            "high":float(h.max()),"high_date":_stamp(h.idxmax()),"low":float(l.min()),"low_date":_stamp(l.idxmin())}
    return result

def _pair(name):
    x=name.upper().replace("/","").replace("-","").replace("_","")
    if len(x)!=6 or x[:3] not in CURRENCIES or x[3:] not in CURRENCIES or x[:3]==x[3:]:return None
    return x[:3],x[3:]

def currency_strength(frames:Mapping[str,pd.DataFrame]):
    """Chapter 37.2: exact pair-direction signs. Same start/end sessions only.

    Input keys are official quote symbols with base then quote. Prefer trade_date
    when supplied; otherwise datetime/date index must have matching comparable
    timestamps. Different endpoints or ambiguous duplicate pair orientations are
    excluded, not flattened to unchanged. A partial set is never ranked as full.
    """
    results={}
    for n in WINDOWS:
        candidates=[]
        for symbol,f in frames.items():
            pair=_pair(symbol);f=_closed_frame(f)
            if not pair or f is None or len(f)<n+1:continue
            if "trade_date" in f:
                dates=f.trade_date.iloc[[-n-1,-1]].tolist()
            else: dates=[_stamp(f.index[-n-1]),_stamp(f.index[-1])]
            if any(pd.isna(t) for t in dates):continue
            dates=tuple(map(str,dates))
            first,last=float(f.close.iloc[-n-1]),float(f.close.iloc[-1])
            if first<=0 or last<=0:continue
            candidates.append((pair,symbol,dates,1 if last>first else -1 if last<first else 0))
        # Select largest comparable endpoint group, then newest lexical pair.
        counts={}
        for _,_,ends,_ in candidates:counts[ends]=counts.get(ends,0)+1
        selected=max(counts,key=lambda e:(counts[e], e[-1],e[0])) if counts else None
        used=[];missing_or_conflicting=[];scores=dict.fromkeys(CURRENCIES,0);participation=dict.fromkeys(CURRENCIES,0);pairs={}
        for pair,symbol,ends,sign in candidates:
            if ends!=selected:continue
            unordered=tuple(sorted(pair));pairs.setdefault(unordered,[]).append((pair,symbol,sign))
        for key,options in pairs.items():
            if len(options)!=1:missing_or_conflicting.extend(x[1] for x in options);continue
            (base,quote),symbol,sign=options[0]
            scores[base]+=sign;scores[quote]-=sign;participation[base]+=1;participation[quote]+=1;used.append(symbol)
        complete=len(used)==28 and all(v==7 for v in participation.values())
        results[str(n)]={"status":"COMPUTED" if complete else "PARTIAL" if used else "UNKNOWN",
            "comparable_pair_count":len(used),"expected_pair_count":28,
            "comparable_start":None if selected is None else selected[0],"comparable_end":None if selected is None else selected[1],
            "scores":scores if used else None,"participation":participation,"included":sorted(used),
            "duplicate_pair_conflicts":sorted(missing_or_conflicting),
            "ranking":sorted(CURRENCIES,key=lambda x:(-scores[x],x)) if complete else None}
    return results

def yield_curve_spread(us2y,us10y):
    """Same-date US10Y minus US2Y, units are percentage points -> bp.

    Market close times and units must be validated by caller; no OHLC fabrication.
    """
    a=_closed_frame(us2y);b=_closed_frame(us10y)
    if a is None or b is None:return {"status":"UNKNOWN","reason":"缺少同口径收益率数据"}
    # Require same day for the latest reference; never forward-fill.
    if a.index[-1]!=b.index[-1]:return {"status":"UNKNOWN","reason":"最新收益率日期不同"}
    joined=pd.concat([b.close.rename("ten"),a.close.rename("two")],axis=1,join="inner")
    if joined.empty or joined.isna().any().any():return {"status":"UNKNOWN","reason":"无法对齐共同日期"}
    spread=(joined.ten-joined.two)*100
    return {"status":"COMPUTED","date":_stamp(spread.index[-1]),"value_bp":float(spread.iloc[-1]),
            "changes_bp":{str(n):(float(spread.iloc[-1]-spread.iloc[-n-1]) if len(spread)>=n+1 else None) for n in HISTORY},
            "common_dates":len(spread)}
