"""v4.2 production data quality. No research-gate or scoring contamination."""
from __future__ import annotations
from collections import Counter
from datetime import datetime,date,time,timedelta,timezone
import math
import calendar
UTC=timezone.utc
MINIMUM={"MN":24,"W1":52,"D1":60,"H4":120}
CHECKS=("identity","freshness","periods","continuity","special_fields")

def dt(v):
    if isinstance(v,datetime): d=v
    else:d=datetime.fromisoformat(v.replace("Z","+00:00"))
    if d.tzinfo is None or d.utcoffset() is None:raise ValueError("timestamp must be timezone-aware")
    return d.astimezone(UTC)

def validate_bars(rows,as_of,*,expected_starts=None):
    """OHLC validity & completeness; authoritative calendar provided by caller."""
    as_of=dt(as_of); good=[]; bad=[]; dates=Counter(r.get("bar_start") for r in rows)
    order=True; previous=None; jumps=[]
    for r in rows:
        why=[]
        try:
            start,end=dt(r["bar_start"]),dt(r["bar_end"])
            if previous and start<previous: order=False
            previous=start
            if dates[r["bar_start"]]>1:why.append("duplicate_start")
            if end<=start:why.append("invalid_time_bounds")
            if end>as_of or r.get("is_closed")!=1:why.append("incomplete")
            if r.get("published_at") and dt(r["published_at"])>as_of:why.append("not_available_as_of")
            if not r.get("timezone"):why.append("missing_timezone")
            o,h,l,c=(float(r[x]) for x in ("open","high","low","close"))
            if not all(math.isfinite(x) for x in (o,h,l,c)):why.append("nonfinite")
            elif not (l<=min(o,c) and h>=max(o,c) and h>=l):why.append("invalid_ohlc")
            if r.get("volume") not in (None,"UNKNOWN","N/A"):
                vol=float(r["volume"])
                if not math.isfinite(vol) or vol<0:why.append("invalid_volume")
                if vol==0 and o==h==l==c:why.append("zero_volume_flat_placeholder")
            if not r.get("source_id") or not r.get("instrument_id"):why.append("missing_provenance")
        except (ValueError,TypeError,KeyError,OverflowError):why.append("malformed")
        (bad if why else good).append(dict(r,validation_reasons=why))
    good.sort(key=lambda r:dt(r["bar_start"]))
    starts={dt(r["bar_start"]) for r in good}
    expected={dt(x) for x in expected_starts} if expected_starts is not None else None
    missing=sorted(x.isoformat() for x in expected-starts) if expected is not None else []
    unexpected=sorted(x.isoformat() for x in starts-expected) if expected is not None else []
    for a,b in zip(good,good[1:]):
        ca,cb=float(a["close"]),float(b["close"])
        if ca and abs((cb-ca)/abs(ca))>0.15:jumps.append(b["bar_start"])
    # Never delete real jumps or fabricate missing bars.
    return good,bad,{"valid":len(good),"rejected":len(bad),"rejected_reasons":dict(Counter(reason for r in bad for reason in r["validation_reasons"])),
        "time_order":order,"calendar_known":expected is not None,"missing":missing,"unexpected":unexpected,
        "coverage":len(starts&expected)/len(expected) if expected else None,"jump_flags":jumps,
        "continuity_verified":expected is not None and not missing and not unexpected and order and not bad}
def continuous_starts(first,last,step):
    first,last=dt(first),dt(last)
    n=(last-first)//step+1
    if n<0 or n>100_000:raise ValueError("calendar range")
    return [first+i*step for i in range(n)]
def floor_period(as_of,period):
    x=dt(as_of)
    day=x.replace(hour=0,minute=0,second=0,microsecond=0)
    if period=="D1":return day
    if period=="H4":return day.replace(hour=(x.hour//4)*4)
    if period=="W1":return day-timedelta(days=day.weekday())
    if period=="MN":return day.replace(day=1)
    raise ValueError(period)

def aggregate_completed_daily(rows,period,as_of,*,calendar_expected=None,continuous_utc=False):
    """Aggregate W1/MN only when EVERY expected session exists and period closed.

    No generic weekday guess; caller must provide authentic session/date calendar
    for non-continuous assets and correct venue-local boundaries. This version
    supports UTC 24/7 fully and blocks unresolved exchange calendars.
    """
    if period not in ("W1","MN"):raise ValueError("only W1 and MN")
    if not continuous_utc:return [],{"status":"BLOCKED_VENUE_CALENDAR_AGGREGATION_NOT_IMPLEMENTED"}
    as_of=dt(as_of); keys={}
    for row in rows:
        if row.get("timeframe")!="D1":raise ValueError("not D1")
        key=floor_period(row["bar_start"],period)
        keys.setdefault(key,[]).append(row)
    out=[];blocked=[]
    for key,group in sorted(keys.items()):
        end=key+timedelta(days=7) if period=="W1" else (key.replace(day=28)+timedelta(days=4)).replace(day=1)
        if end>as_of:continue
        expected=continuous_starts(key,end-timedelta(days=1),timedelta(days=1))
        # One source/definition only.
        signatures={(r.get("source_id"),r.get("instrument_id"),r.get("price_unit"),r.get("adjustment_type"),r.get("contract_id"),r.get("timezone")) for r in group}
        if len(signatures)!=1:blocked.append({"period":key.isoformat(),"reason":"mixed_source_or_definition"});continue
        valid,bad,q=validate_bars(group,as_of,expected_starts=expected)
        if not q["continuity_verified"] or not valid:blocked.append({"period":key.isoformat(),"reason":"incomplete_required_sessions"});continue
        a=valid[0];v=lambda field:sum(float(r[field]) for r in valid) if all(r.get(field) not in (None,"N/A","UNKNOWN") for r in valid) else "UNKNOWN"
        out.append(dict(a,timeframe=period,bar_start=key.isoformat(),bar_end=end.isoformat(),trade_date=key.date().isoformat(),
            open=a["open"],high=max(r["high"] for r in valid),low=min(r["low"] for r in valid),close=valid[-1]["close"],volume=v("volume"),turnover=v("turnover"),published_at=max(r.get("published_at") or r["bar_end"] for r in valid),is_closed=1))
    return out,{"status":"OK" if out else "BLOCKED","blocked":blocked}

def qualify_definition(asset,provider):
    """Reject price definitions that are not the configured asset, before OHLC.

    Provider adapter supplies authenticated/verified metadata; this guard must
    never turn a candidate name into an identity claim. In particular, a
    futures series cannot masquerade as a spot metal and a daily yield
    reference observation cannot be a yield OHLC bar.
    """
    expected=asset.get("asset_class")
    kind=provider.get("definition_kind")
    if expected=="YIELD":
        if kind!="YIELD_OHLC" or provider.get("actual_ohlc_fields") is not True:
            return {"accepted":False,"reason":"daily_reference_not_ohlc"}
    elif kind!=expected:
        return {"accepted":False,"reason":"price_definition_mismatch"}
    if provider.get("symbol")!=asset.get("symbol"):
        return {"accepted":False,"reason":"symbol_mismatch"}
    if expected=="METAL_SPOT" and provider.get("contract_id") not in (None,"SPOT"):
        return {"accepted":False,"reason":"spot_requires_no_futures_contract"}
    if expected in ("FUTURE","CRYPTO_SPOT","ETF") and provider.get("exchange")!=asset.get("exchange"):
        return {"accepted":False,"reason":"exchange_mismatch"}
    if expected=="FUTURE" and (not provider.get("contract_id") or provider.get("contract_id") in ("CONTINUOUS","UNKNOWN")):
        return {"accepted":False,"reason":"exact_contract_required"}
    return {"accepted":True,"reason":"definition_only_other_checks_required"}

def gate(checks,*,base_verified=False,latest_decisive_missing=False,independent_equivalent=False,
         auxiliary_missing=False,conclusion_sensitive_conflict=False):
    """S/E quality separate from 100-point strategies. Unknown never equals pass."""
    if set(checks)!=set(CHECKS):raise ValueError("five explicit data checks required")
    passed=sum(v is True for v in checks.values())
    if not base_verified:grade="E"
    elif latest_decisive_missing:grade="D"
    elif passed<5 or conclusion_sensitive_conflict:grade="C"
    elif auxiliary_missing:grade="B"
    elif independent_equivalent:grade="S"
    else:grade="A"
    eligible=grade in ("S","A","B") and passed==5 and not conclusion_sensitive_conflict
    return {"quality_grade":grade,"data_checks":checks,"checks_passed":passed,
            "common_data_pass":eligible,"status":"DATA_READY" if eligible else "UNKNOWN"}
def ratio(n,d):
    return {"numerator":n,"denominator":d,"rate":n/d if d else "N/A"}

def compare_sources(left,right,*,same_definition,independent,sensitivity_check=None):
    """20 most recent shared complete bars with explicit tick tolerance."""
    if not same_definition or not independent:return {"verified":False,"reason":"different_definition_or_not_independent"}
    a={r["bar_start"]:r for r in left};b={r["bar_start"]:r for r in right}
    common=sorted(a.keys()&b.keys())[-20:];mismatches=[];sensitive=[]
    if len(common)<20:return {"verified":False,"reason":"fewer_than_20_common","common":len(common)}
    for t in common:
        try:
            tol=max(float(a[t]["tick_size"]),float(b[t]["tick_size"]))
            if tol<=0:raise ValueError()
        except (ValueError,TypeError,KeyError):return {"verified":False,"reason":"unknown_tick_tolerance"}
        if any(abs(float(a[t][x])-float(b[t][x]))>tol+1e-12 for x in ("open","high","low","close")):mismatches.append(t)
        if sensitivity_check and sensitivity_check(a[t],b[t]):sensitive.append(t)
    return {"verified":not mismatches and not sensitive and sensitivity_check is not None,
            "common":len(common),"mismatches":mismatches,"sensitive_conflicts":sensitive,
            "sensitivity_status":"RUN" if sensitivity_check else "NOT_RUN"}
