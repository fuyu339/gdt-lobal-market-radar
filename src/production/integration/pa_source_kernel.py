"""Generic PA local technical geometry and source archive comparison kernel.

Pure computation on caller-provided bars and independently reconstructed
candidate/source receipts. It is not a market authorization, source signer,
formal PA birth, complete signal, actual execution, or ranking proof.
A matching archive is only equality to an independently recomputed input,
never a substitute for independent fresh-source reconstruction.
"""
from decimal import Decimal
from hashlib import sha256
from math import isfinite,fsum
import json
from src.indicators import compute_indicators

def _digest(value):
    return sha256(json.dumps(value,sort_keys=True,default=str,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def _valid(row):
    o,h,l,c=(float(row[k]) for k in ("open","high","low","close"))
    return all(isfinite(v) and v>0 for v in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h and row.get("is_closed",True) in (True,1)

def _independent_pattern(prev,bar,pattern,direction):
    # Original strict wick and two opposing body edges; no invented
    # cutoff/epsilon or alternate shape. Independent scalar arithmetic.
    if not _valid(bar):return False
    if pattern=="PINBAR":
        o,h,l,c=map(lambda k:Decimal(str(bar[k])),("open","high","low","close"))
        width=h-l
        if width<=0:return False
        up=h-max(o,c);down=min(o,c)-l
        return (down*3>width*2 and up*5<=width) if direction=="long" else (up*3>width*2 and down*5<=width)
    if pattern!="ENGULFING" or not _valid(prev):return False
    po,pc=float(prev["open"]),float(prev["close"]);o,c=float(bar["open"]),float(bar["close"])
    if direction=="long":return po>pc and c>o and o<=pc and c>=po and (o<pc or c>po)
    return po<pc and c<o and o>=pc and c<=po and (o>pc or c<po)

def _role_pool(views,idx):
    v=views[idx]["strategy_candidate_view"];out=[]
    for zones in (v.get("reaction_proven_zones") or {}).values():
        for z in zones:
            if z.active and z.associated_mn_w1:out.append(z)
    if len(set(z.zone_id for z in out))!=len(out):raise ValueError("RECONSTRUCTED_PA_ROLE_POOL_DUPLICATE")
    return sorted(out,key=lambda z:z.zone_id)

def _local_geometry(b,i,j,z,direction,pattern,prior_clock):
    # Independently reproduce existing diagnostic geometry, strict arrival
    # and K1-K3 only. No formal A, K4/K5 or target is inferred.
    atr=float(compute_indicators(b).iloc[j].atr20_prev)
    if j<21 or not isfinite(atr) or atr<=0:raise ValueError("PRE_PATTERN_ATR_NOT_PROVED")
    tr=[max(float(b.iloc[k].high-b.iloc[k].low),abs(float(b.iloc[k].high-b.iloc[k-1].close)),abs(float(b.iloc[k].low-b.iloc[k-1].close))) for k in range(j-20,j)]
    # Independent arithmetic consistency only; original stored ATR is used
    # for threshold comparisons, no numerical tolerance on criteria.
    if abs(fsum(tr)/20.-atr)>1e-10:raise ValueError("PRE_PATTERN_ATR_MISMATCH")
    f=b.iloc[j:i+1];low=float(f.low.min());high=float(f.high.max());o=float(f.iloc[0].open);c=float(f.iloc[-1].close);width=high-low
    gap=lambda x,y:max(0.,float(z.zone_lower)-y,x-float(z.zone_upper))
    geo=gap(low,high)<=.25*atr and gap(c,c)<=5*atr
    if not geo:return None
    prev=b.iloc[j-3:j];p=tuple(map(float,prev.close));left=b.iloc[j-1];pre=b.iloc[j-20:j]
    arr=(p[0]>p[1]>p[2] and low<=float(prev.low.min())) if direction=="long" else (p[0]<p[1]<p[2] and high>=float(prev.high.max()))
    k1=width>=atr and width>=1.5*float((pre.high-pre.low).median())
    k2=(low<=z.zone_lower-.3*atr and c>z.zone_upper) if direction=="long" else (high>=z.zone_upper+.3*atr and c<z.zone_lower)
    k3=float(left.low)<=min(o,c) and max(o,c)<=float(left.high) and width>float(left.high-left.low)
    return {"pattern":pattern,"direction":direction,"signal_idx":i,"zone_id":z.zone_id,
            "prior_as_of":str(prior_clock),"local_A_geometry":bool(geo),"B_strict":bool(arr),
            "K1":bool(k1),"K2":bool(k2),"K3":bool(k3),"K4":None,"K5":None,
            "observed_2plus2_components":bool(geo and arr and sum((k1,k2,k3))>=2),"formal_A":None,
            "PA_Signal":None,"PA_Pass":None,"formal_eligible":False}

def compare_pa_archives(fresh,report,birth_receipt):
    # Internal comparison only: public audit always reconstructs independently.
    try:
        roots=set(fresh["roots"]);prior={x["index"]:x for x in report["proofs"]}
        if any(prior.get(i)!=p for i,p in fresh["proofs"].items()):raise ValueError("ARCHIVED_PA_SOURCE_PREFIX_MISMATCH")
        old={x["slot_id"]:x for x in report["slots"] if x["method"]=="PA" and x["signal_index"] in roots}
        new={x["slot_id"]:x for x in fresh["slots"]}
        old_count=sum(x["method"]=="PA" and x["signal_index"] in roots for x in report["slots"])
        if len(old)!=old_count or old!=new:raise ValueError("ARCHIVED_PA_SLOT_OR_TECHNICAL_OUTCOME_MISMATCH")
        expected={x["event_id"]:x for x in fresh["events"]};observed={x["event_id"]:x for x in birth_receipt["events"]}
        if len(observed)!=len(birth_receipt["events"]) or expected!=observed:raise ValueError("ARCHIVED_PA_BIRTH_OR_FROZEN_UNKNOWN_TRAIL_MISMATCH")
        return {"status":"SOURCE_BOUND_PA_ARCHIVES_EXACT","source_slot_count":len(new),"source_event_count":len(expected),"formal_eligible":False}
    except (KeyError,TypeError,ValueError,AttributeError) as exc:return {"status":"BLOCKED","reason":str(exc),"formal_eligible":False}
