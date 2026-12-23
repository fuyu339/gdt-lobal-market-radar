"""Independent calendar/aggregation receipt for the continuous toy-only source.

This module deliberately does not use pandas resample, the fixture generator,
or production data approval. The toy calendar labels completed UTC days at
20:00 (six 4h closes); no inference about a real market calendar is made.
"""
from datetime import timedelta
from hashlib import sha256
import json
import math
import pandas as pd

TFS = ("MN", "W1", "D1", "H4")
PRICE = ("open", "high", "low", "close")
LANE = "SYNTHETIC_ONLY_NOT_PRODUCTION"
STEP = pd.Timedelta(hours=4)

def _utc(t):
    x = pd.Timestamp(t)
    if pd.isna(x) or x.tzinfo is None:
        raise ValueError("NAIVE_OR_MISSING_TIME")
    return x.tz_convert("UTC")

def _hash(rows):
    return sha256(json.dumps(rows, separators=(",", ":"), ensure_ascii=False,
                            allow_nan=False).encode()).hexdigest()

def _valid(row):
    v = tuple(float(row[k]) for k in PRICE)
    return (all(math.isfinite(x) and x > 0 for x in v)
            and v[2] <= min(v[0],v[3]) <= max(v[0],v[3]) <= v[1]
            and row["is_closed"] in (True,1))

def _boundary(t, tf):
    if tf == "H4": return True
    if t.hour != 20: return False
    if tf == "D1": return True
    if tf == "W1": return t.weekday() == 6
    return (t + timedelta(days=1)).month != t.month

def _start(t, tf):
    if tf == "H4": return t - STEP
    if tf == "D1": return t - timedelta(days=1)
    if tf == "W1": return t - timedelta(days=7)
    return t - timedelta(days=t.days_in_month)

def audit_continuous_calendar(raw, frames, cutoff, instrument_id, source_id, *,
                              retain_from=None):
    """Reconstruct exact complete period suffixes from raw observations.

    MN/W1 always require all full raw periods; D1/H4 may specify retention
    boundaries in the declared toy contract. Without these, audit all full
    periods, rather than accepting an inferred start from the supplied bars.
    """
    result = {"lane": LANE, "verified": False, "production_entitlement": False,
              "status": "BLOCKED", "reasons": [], "periods": {}}
    try:
        if not str(instrument_id).startswith("SYNTHETIC_") or not str(source_id).startswith("SYNTHETIC_"):
            raise ValueError("NON_SYNTHETIC_SCOPE")
        cut = _utc(cutoff); retain_from = retain_from or {}
        if set(retain_from) - {"D1","H4"} or set(frames) != set(TFS):
            raise ValueError("INVALID_PERIOD_CONTRACT")
        if not isinstance(raw.index,pd.DatetimeIndex) or raw.index.tz is None:
            raise ValueError("RAW_INDEX_INVALID")
        # Exact causal prefix. Reject unsorted or duplicate raw records.
        if not raw.index.is_unique or not raw.index.is_monotonic_increasing:
            raise ValueError("RAW_DUPLICATE_OR_UNSORTED")
        r=raw.loc[raw.index<=cut]
        if r.empty or _utc(r.index[-1]) != cut:
            raise ValueError("RAW_CUTOFF_MISSING")
        idx=tuple(_utc(x) for x in r.index)
        if any(t.minute or t.second or t.microsecond or t.nanosecond or t.hour%4 for t in idx):
            raise ValueError("RAW_OFF_TOY_CALENDAR")
        if any(b-a!=STEP for a,b in zip(idx,idx[1:])):
            raise ValueError("RAW_MISSING_INTERVAL")
        if any(not _valid(row) for _,row in r.iterrows()):
            raise ValueError("RAW_BAR_INVALID")
        raw_values = {t: tuple(float(x) for x in v)
                      for t,v in zip(idx,r[list(PRICE)].itertuples(index=False,name=None))}
        result["raw_count"] = len(idx)
        result["raw_sha256"] = _hash([[t.isoformat(),*[v.hex() for v in raw_values[t]]] for t in idx])
        for tf in TFS:
            f=frames[tf]
            if not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None or not f.index.is_unique or not f.index.is_monotonic_increasing:
                raise ValueError(tf+"_INDEX_INVALID")
            frame=f.loc[f.index<=cut]
            earlier=_utc(retain_from[tf]) if tf in retain_from else idx[0]
            expected=[t for t in idx if t>=earlier and _boundary(t,tf)
                      and _start(t,tf)+STEP>=idx[0]]
            actual=[_utc(t) for t in frame.index]
            if actual!=expected or not expected:
                result["periods"][tf]={"expected_rows":len(expected),"actual_rows":len(actual)}
                raise ValueError(tf+"_PERIOD_SET_MISMATCH")
            rows=[]
            for end, (_,row) in zip(expected,frame.iterrows()):
                start=_start(end,tf)
                if (_utc(row["bar_start"])!=start or _utc(row["bar_end"])!=end
                    or _utc(row["published_at"])!=end
                    or row["instrument_id"]!=instrument_id or row["source_id"]!=source_id
                    or row["timeframe"]!=tf or not _valid(row)):
                    raise ValueError(tf+"_ROW_METADATA_OR_OHLC_INVALID")
                n=int((end-start)/STEP)
                parts=[raw_values[start+i*STEP] for i in range(1,n+1)]
                values=(parts[0][0],max(x[1] for x in parts),min(x[2] for x in parts),parts[-1][3])
                if values!=tuple(float(row[k]) for k in PRICE):
                    raise ValueError(tf+"_AGGREGATION_MISMATCH")
                rows.append([start.isoformat(),end.isoformat(),*[v.hex() for v in values]])
            result["periods"][tf]={"expected_rows":len(expected),"actual_rows":len(actual),
                                   "first":expected[0].isoformat(),"last":expected[-1].isoformat(),
                                   "sha256":_hash(rows)}
        result.update(verified=True,status="VERIFIED_SYNTHETIC_CALENDAR_ONLY")
    except (ValueError,KeyError,TypeError,OverflowError,AttributeError) as exc:
        result["reasons"].append(str(exc))
    return result

def audit_continuous_quotes(raw, quotes, cutoff, *, retained_bars, tick_size, half_spread):
    """Independent quote-tape receipt against defined deterministic toy path.

    Each synthetic bar has four scheduled observations: open at +1 second,
    two ordered intrabar extrema at one-third and two-thirds, and close.
    This is a simulated path, not a claim about unobserved real tick order.
    """
    out={"lane":LANE,"verified":False,"production_entitlement":False,
         "status":"BLOCKED","reasons":[]}
    try:
        if not isinstance(retained_bars,int) or isinstance(retained_bars,bool) or retained_bars<1:
            raise ValueError("INVALID_TOY_QUOTE_WINDOW")
        if not all(math.isfinite(float(x)) and x>0 for x in (tick_size,half_spread)):
            raise ValueError("INVALID_TOY_TARIFF_OR_TICK")
        cut=_utc(cutoff)
        for df in (raw,quotes):
            if not isinstance(df.index,pd.DatetimeIndex) or df.index.tz is None or not df.index.is_unique or not df.index.is_monotonic_increasing:
                raise ValueError("QUOTE_OR_RAW_INDEX_INVALID")
        r=raw.loc[raw.index<=cut].tail(retained_bars)
        q=quotes.loc[quotes.index<=cut]
        if len(r)!=retained_bars or _utc(r.index[-1])!=cut or len(q)!=4*len(r):
            raise ValueError("QUOTE_WINDOW_INCOMPLETE")
        stamps=[]; values=[]
        for t,row in r.iterrows():
            end=_utc(t); start=end-STEP
            if not _valid(row):raise ValueError("QUOTE_SOURCE_BAR_INVALID")
            o,h,l,c=(float(row[x]) for x in PRICE)
            path=(o,l,h,c) if c>=o else (o,h,l,c)
            for stamp,mid in zip((start+pd.Timedelta(seconds=1),start+STEP/3,start+STEP*2/3,end),path):
                stamps.append(stamp)
                bid=round((mid-half_spread)/tick_size)*tick_size
                ask=round((mid+half_spread)/tick_size)*tick_size
                values.append((bid,ask))
        if not all(b-a==STEP for a,b in zip(r.index,r.index[1:])):
            raise ValueError("QUOTE_SOURCE_INTERVAL_MISSING")
        if list(q.index.tz_convert("UTC"))!=stamps:
            raise ValueError("QUOTE_EXACT_FIRST_OBSERVATION_OR_SEQUENCE_MISMATCH")
        if not q["lane"].eq(LANE).all():raise ValueError("NON_SYNTHETIC_QUOTE_LANE")
        rows=[]
        for t, wanted, (_,row) in zip(stamps,values,q.iterrows()):
            bid,ask=float(row["bid"]),float(row["ask"])
            if not (0<bid<ask and all(math.isfinite(x) for x in (bid,ask))
                 and all(math.isclose(a,b,rel_tol=0,abs_tol=tick_size*1e-7) for a,b in zip((bid,ask),wanted))):
                raise ValueError("QUOTE_BID_ASK_DO_NOT_MATCH_RAW_TOY_PATH")
            if "mid" in row and not math.isclose(float(row.mid),(bid+ask)/2,rel_tol=0,abs_tol=tick_size*1e-7):
                raise ValueError("QUOTE_MID_MISMATCH")
            rows.append([t.isoformat(),bid.hex(),ask.hex()])
        out.update(verified=True,status="VERIFIED_SYNTHETIC_QUOTE_PATH_ONLY",
                   quote_count=len(rows),first=stamps[0].isoformat(),last=stamps[-1].isoformat(),
                   sha256=_hash(rows))
    except (ValueError,KeyError,TypeError,OverflowError,AttributeError) as exc:
        out["reasons"].append(str(exc))
    return out
