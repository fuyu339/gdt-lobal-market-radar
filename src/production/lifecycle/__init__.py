"""Frozen production technical events, not simulated/user executions."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import dataclass,asdict
from datetime import datetime
import hashlib
import json
from math import isfinite

TERMINAL={"COMPLETED","INVALID","EXPIRED","MISSED"}
ACTIVE={"WATCH","TOUCH","SIGNAL","WAIT_CONFIRM","CONFIRMED","WAIT_ENTRY","ELIGIBLE","WAIT_RETEST","BREAKOUT","UNKNOWN","PATH_UNKNOWN"}
DEFAULT_TTL={"G_WATCH":12,"PA_WAIT_ENTRY":3,"PA_PLUS_WAIT_CONFIRM":3,"GR_WAIT_CONFIRM":3,"GB_WAIT_RETEST":6,"CONFIRMED":6}

def _dt(value):
    d=datetime.fromisoformat(str(value).replace("Z","+00:00"))
    if d.tzinfo is None:raise ValueError("Lifecycle timestamps require explicit timezone")
    return d

def make_event(*,instrument,timeframe,zone_id,strategy,direction,signal_time,frozen,ttl,status="SIGNAL",version=1):
    """freeze all initial event evidence. An amended plan must get new version."""
    _dt(signal_time)
    if status not in ACTIVE or ttl<1 or version<1:raise ValueError("invalid lifecycle state/expiry/version")
    identity=[instrument,timeframe,zone_id,strategy,direction,str(signal_time)]
    event_id=hashlib.sha256(json.dumps(identity,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    return {"event_id":event_id,"version":version,"instrument_id":instrument,"timeframe":timeframe,"zone_id":zone_id,
            "strategy":strategy,"direction":direction,"signal_time":str(signal_time),"frozen":deepcopy(frozen),
            "ttl":ttl,"age":0,"status":status,"last_bar_time":str(signal_time),"confirmed_age":0,
            "technical_only":True,"actual_fill":None,"actual_pnl":None,"history":[]}

def revise_event(event,new_frozen,reason):
    if not reason:raise ValueError("revision reason required")
    result=deepcopy(event);result["version"]+=1
    result["history"].append({"type":"PLAN_REVISION","old_version":event["version"],
                              "old_frozen":deepcopy(event["frozen"]),"reason":reason})
    result["frozen"]=deepcopy(new_frozen)
    return result

def advance_event(event,bars):
    """Advance through complete chronological bars only. Price paths are not
    inferred when ambiguous. Caller supplies explicitly verified confirmation/
    entry evidence and lower-timeframe sequence when available. Technical
    completion never implies an order filled or money earned.
    """
    e=deepcopy(event)
    if e["status"] in TERMINAL:return e
    # A censored sixth bar is a terminal historical observation. A later
    # bar cannot resolve its order or resurrect the original event version.
    if e.get("confirmed_age",0)>=6 and e["status"] in {"PATH_UNKNOWN","UNKNOWN"}:return e
    # An older persisted event may have survived the old off-by-one limit.
    # Expire before reading a seventh bar, without revising frozen geometry.
    if e.get("confirmed_age",0)>=6 and e["status"] in {"CONFIRMED","WAIT_ENTRY","ELIGIBLE"}:
        e["status"]="EXPIRED"
        e["history"].append({"bar_end":e["last_bar_time"],"status":"EXPIRED","reason":"CONFIRMED_TRACKING_LIMIT_ALREADY_REACHED"})
        return e
    last=_dt(e["last_bar_time"])
    direction=str(e["direction"]).upper();long=direction in {"LONG","UP"}
    if direction not in {"LONG","UP","SHORT","DOWN"}:raise ValueError("Unspecified direction")
    f=e["frozen"]
    stop=f.get("stop");target=f.get("target");entry=f.get("entry")
    for bar in bars:
        time=_dt(bar["bar_end"])
        if time<=last:continue
        if bar.get("is_closed") is not True and bar.get("is_closed")!=1:continue
        e["last_bar_time"]=str(bar["bar_end"]);last=time;e["age"]+=1
        previous=e["status"]
        if previous in TERMINAL:break
        if previous=="PATH_UNKNOWN" and bar.get("resolve_previous_path") is not True:
            e["history"].append({"bar_end":e["last_bar_time"],"status":"PATH_UNKNOWN","reason":"UNRESOLVED_PREVIOUS_PATH"})
            continue
        try:
            o,h,l,c=map(float,(bar["open"],bar["high"],bar["low"],bar["close"]))
            if not all(isfinite(x) for x in (o,h,l,c)) or l>min(o,c) or h<max(o,c):raise ValueError
        except (KeyError,ValueError,TypeError):
            e["status"]="UNKNOWN";e["history"].append({"bar_end":e["last_bar_time"],"status":"UNKNOWN","reason":"BAR_INVALID_OR_MISSING"})
            break
        # Signal close's own extrema may never be reused; last timestamp check above.
        hit_t=target is not None and (h>=target if long else l<=target)
        hit_s=stop is not None and (l<=stop if long else h>=stop)
        style=f.get("entry_style")
        hit_e=entry is not None and (h>=entry if long else l<=entry) if style=="breakout" else (
            entry is not None and (l<=entry if long else h>=entry) if style=="limit" else bar.get("entry_touch") is True)
        seq=bar.get("verified_sequence")
        waiting=previous in {"CONFIRMED","WAIT_ENTRY","SIGNAL"}
        if previous=="ELIGIBLE":
            if hit_s and hit_t:
                if seq=="TARGET_FIRST":e["status"]="COMPLETED"
                elif seq=="STOP_FIRST":e["status"]="INVALID"
                else:e["status"]="PATH_UNKNOWN"
            elif hit_t:e["status"]="COMPLETED"
            elif hit_s or bar.get("invalidated") is True:e["status"]="INVALID"
        elif waiting:
            if hit_e and (hit_t or hit_s):
                if hit_t and seq=="TARGET_FIRST":
                    e["status"]="MISSED"
                elif hit_s and seq=="STOP_FIRST":
                    e["status"]="INVALID"
                elif seq=="ENTRY_FIRST" and bar.get("verified_entry_path") is True and bar.get("quote_verified") is True:
                    # ENTRY_FIRST alone does not order two later boundaries.
                    if hit_s and hit_t:e["status"]="PATH_UNKNOWN"
                    elif hit_t:e["status"]="COMPLETED"
                    else:e["status"]="INVALID"
                else:
                    e["status"]="PATH_UNKNOWN"
            elif hit_t and not hit_e:e["status"]="MISSED"
            elif hit_s and (not hit_e or seq=="STOP_FIRST"):e["status"]="INVALID"
            elif bar.get("invalidated") is True:e["status"]="INVALID"
            elif hit_e and bar.get("verified_entry_path") is True and bar.get("quote_verified") is True:
                e["status"]="ELIGIBLE"
            else:e["status"]="WAIT_ENTRY"
        elif previous in {"WAIT_CONFIRM","WAIT_RETEST","BREAKOUT","WATCH","TOUCH","UNKNOWN"}:
            if bar.get("invalidated") is True or hit_s:
                e["status"]="INVALID"
            elif hit_t:e["status"]="MISSED"
            elif bar.get("strategy_confirmation_verified") is True:
                e["status"]="CONFIRMED";e["confirmed_age"]=0
                # No pre-confirmation extrema used for execution.
            elif previous in {"WAIT_CONFIRM","WAIT_RETEST","BREAKOUT","WATCH","TOUCH"}:
                e["status"]=previous
        tracking=(previous in {"CONFIRMED","WAIT_ENTRY","ELIGIBLE"} or
                  (previous=="SIGNAL" and e["status"] in {"WAIT_ENTRY","ELIGIBLE"}))
        if tracking:
            e["confirmed_age"]+=1
        sixth=tracking and e["confirmed_age"]==6
        # Every event has its strategy-specific frozen max length. Evaluate final bar first.
        if e["age"]>=e["ttl"] and e["status"] not in TERMINAL and e["status"] not in {"ELIGIBLE","CONFIRMED","PATH_UNKNOWN","UNKNOWN"}:
            e["status"]="EXPIRED"
        if e["confirmed_age"]>=6 and e["status"] in {"CONFIRMED","WAIT_ENTRY","ELIGIBLE"}:e["status"]="EXPIRED"
        history={"bar_end":e["last_bar_time"],"previous":previous,"status":e["status"],
                 "reason":"TECHNICAL_SCENARIO_ONLY","remaining":max(0,e["ttl"]-e["age"])}
        if sixth:history["history_freshness"]=1
        e["history"].append(history)
        if e["status"] in TERMINAL or sixth:break
    return e

def compare_reports(previous,current):
    """Compare explicit fields, never describe first baseline as new opportunities.
    Changes in rule version/quality/source/revision are distinguished from market changes.
    """
    rows=[]
    old={r["instrument_id"]:r for r in (previous or {}).get("core_rows",[])}
    if not old:
        return [{"instrument_id":r["instrument_id"],"code":"BASELINE","changes":{}} for r in current.get("core_rows",[])]
    fields=("MN_structure","W1_structure","D1_structure","zone_lower","zone_upper","zone_stars","attention",
            "pa_status","g_status","rank_score","formal_status","quality_grade","rankings")
    rule_changed=previous.get("rules_hash")!=current.get("rules_hash")
    for r in current["core_rows"]:
        p=old.get(r["instrument_id"])
        if p is None:
            rows.append({"instrument_id":r["instrument_id"],"code":"BASELINE","changes":{}});continue
        changed={f:{"previous":p.get(f),"current":r.get(f)} for f in fields if p.get(f)!=r.get(f)}
        revised=p.get("source_signature")!=r.get("source_signature") or r.get("source_revision") is True
        if rule_changed:code="RULE_CHANGE"
        elif revised:code="DATA_REVISION_OR_SWITCH"
        elif r.get("formal_status")=="UNKNOWN" or p.get("formal_status")=="UNKNOWN":code="UNKNOWN"
        elif r.get("formal_status") in TERMINAL and r.get("formal_status")!=p.get("formal_status"):code=r["formal_status"]
        elif r.get("eligible") is True and p.get("eligible") is not True:code="ELIGIBLE"
        elif changed:code="CHANGED"
        else:code="UNCHANGED"
        causes=[]
        if revised:causes.append("DATA_REVISION_OR_SWITCH")
        if rule_changed:causes.append("RULE_CHANGE")
        if not causes and changed:causes.append("OBSERVED_FIELD_CHANGE")
        rows.append({"instrument_id":r["instrument_id"],"code":code,"changes":changed,"change_causes":causes})
    return rows
