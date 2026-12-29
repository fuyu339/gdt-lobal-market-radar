"""v4.2 production hard gates, independent scoring and deterministic rankings.

No historical research defaults or estimated-only costs are acceptable as formal
qualification. A plan contains its own quote/entry/stop/target and its separate
strategy facts; no combining price fields between plans.
"""
from __future__ import annotations
from pathlib import Path
import json
from math import isfinite
from collections import Counter
from datetime import datetime,timezone
from .score import score_receipt,recompute_score,audit_execution_binding,direction_of,score_input_sha256

UNKNOWN=None
QUALITY={"S":0,"A":1,"B":2}
PASS="TRUE"
FAIL="FALSE"
COMMON_NAMES=("data_quality","checks_5_of_5","effective_mw_zone","direction_known",
              "entry_verified","stop_valid","target_verified","rr_current_net",
              "active_lifecycle","path_resolved","tool_direction_allowed","special_risk_resolved")
SOURCE_ROOT=Path(__file__).resolve().parents[3]

def config():
    return json.loads((SOURCE_ROOT/"config/production_ranking.json").read_text(encoding="utf-8"))

def truth(v):
    if v is True or v in ("TRUE","PASS"): return True
    if v is False or v in ("FALSE","FAIL"): return False
    return None

def AND(*items):
    values=[truth(x) for x in items]
    return False if False in values else (True if all(v is True for v in values) else None)

def OR(*items):
    values=[truth(x) for x in items]
    return True if True in values else (False if all(v is False for v in values) else None)

def num(v):
    try:
        x=float(v)
        return x if not isinstance(v,bool) and isfinite(x) else None
    except (TypeError,ValueError):return None

def _gte(v,t):
    v=num(v)
    return v>=t if v is not None else None

def _eq_direction(x,direction):
    d=str(direction).upper(); x=str(x).upper()
    return (d in {"UP","LONG"} and x in {"UP","LONG","BULL","BULLISH"}) or (d in {"DOWN","SHORT"} and x in {"DOWN","SHORT","BEAR","BEARISH"})

def score_independent(method,*,direction,periods,zone_stars,zone_touched,reaction_atr,
                     pa_stars=None,g_checks=None,rr_net=None,rr_high_reviewed=False,
                     entry_state=None,confirmed_age_bars=None):
    """Mathematical observation score; no formal execution entitlement.

    Unknown inputs are explicitly preserved in the receipt. The legacy
    score field is the awarded points, never a production qualification.
    """
    receipt=score_receipt(method,direction=direction,periods=periods,zone_stars=zone_stars,
        zone_touched=zone_touched,reaction_atr=reaction_atr,pa_stars=pa_stars,
        signal_checks=g_checks if method=="G" else None,rr_net=rr_net,
        rr_verified=True if rr_net is not None else None,rr_high_reviewed=rr_high_reviewed,
        entry_state=entry_state,confirmed_age_bars=confirmed_age_bars)
    return {**receipt["points"],"score":receipt["score"],
            "unknown_scoring_inputs":receipt["unknown_or_review_required_inputs"],
            "score_kind":"OBSERVATION_ONLY",
            **({"sixth_close_history_freshness":1} if receipt["sixth_close_history_freshness"] else {})}


def rank_grade(eligible,score,status=None):
    if status in {"INVALID","EXPIRED","MISSED","COMPLETED","PATH_UNKNOWN","CONFLICT"}:return "D"
    if status in {"WAIT_CONFIRM","WAIT_ENTRY","WAIT_RETEST","SIGNAL","WATCH","TOUCH"}:return "C"
    if eligible is None:return "U"
    if eligible is False or score is None or score<70:return "C"
    return "A+" if score>=90 else "A" if score>=80 else "B"

def _special_asset(asset,plan):
    """Asset-specific gates, independent from strategy scoring."""
    iid=asset.get("instrument_id","")
    a=asset.get("asset_class","").upper()
    direction=plan.get("direction")
    down=_eq_direction(direction,"DOWN")
    reasons=[]; gates=[]
    if iid.startswith("A") or a=="ETF":
        if down:gates.append(False);reasons.append("ETF_DOWN_RISK_ONLY")
        turnover=num(asset.get("avg_turnover_20_cny")); gates.append(_gte(turnover,50_000_000))
        if turnover is None or turnover<50_000_000:reasons.append("ETF_LIQUIDITY_UNVERIFIED_OR_LOW")
        stop_atr=num(plan.get("stop_distance_d1_atr"))
        gates.append(_gte(stop_atr,1.5))
        if stop_atr is None or stop_atr<1.5:reasons.append("ETF_STOP_DISTANCE_RECHECK_REQUIRED")
        for field in ("tradable_scale_verified","historical_rules_verified","availability_verified"):
            v=truth(asset.get(field));gates.append(v)
            if v is not True: reasons.append("ETF_"+field.upper())
        if iid in {"A21","A22","A23","A24"} or asset.get("is_cross_border") is True:
            comparable=truth(asset.get("comparable_valuation_verified"))
            premium=num(asset.get("premium_pct"))
            gates.append(AND(comparable,premium<10 if premium is not None else None,
                             asset.get("cross_border_checks_passed")))
            if comparable is not True or premium is None:reasons.append("ETF_VALUATION_UNKNOWN")
            elif premium>=10:reasons.append("ETF_HIGH_PREMIUM_EXCLUDED")
            elif premium>5:reasons.append("ETF_PREMIUM_RISK_WARNING")
    if iid in {"G01","G02","G03","R01","R02","R03","R04","R05"}:
        gates.append(truth(plan.get("mapped_trade_tool_verified")))
        if truth(plan.get("mapped_trade_tool_verified")) is not True:reasons.append("STRUCTURE_ONLY_NO_TRADABLE_TOOL")
    if iid in {"G13","G14","R06","R07","R08"}:
        v=truth(plan.get("specific_contract_verified"));gates.append(v)
        if v is not True:reasons.append("SPECIFIC_TRADABLE_CONTRACT_UNVERIFIED")
    if iid in {"G15","G16"} and down:
        v=truth(plan.get("mapped_short_tool_verified"));gates.append(v)
        if v is not True:reasons.append("CRYPTO_SPOT_DOWN_RISK_ONLY")
    liquidity=num(asset.get("avg_turnover_20_usd"))
    if not iid.startswith("A") and a not in {"FX","FOREX"} and liquidity is not None and liquidity<10_000_000:
        v=truth(plan.get("actual_liquidity_execution_verified"));gates.append(v)
        if v is not True:reasons.append("LOW_LIQUIDITY_EXECUTION_UNVERIFIED")
    return AND(*gates),reasons

def assess_plan(asset,plan,*,require_scope=True,allow_synthetic=False):
    """Return all gates and independent score; only literal verified facts pass.

    Canonical plan keys: method PA/G, direction, timeframe, status, score or
    score_details, common (mapping of 12 boolean/None facts), independent
    (specific booleans), rr_net, quote_verified, cost_verified, zone_stars,
    entry, stop, target, confirmation_time and event_id. Missing facts fail
    closed; score can come from independently-calculated verified score.
    Scope binding is a consumer integrity proof, not a strategy threshold.
    Only explicit isolated mathematical fixtures may opt out of scope; real
    production callers use the strict default and never enable synthetic lanes.
    """
    method=plan.get("method")
    if method not in {"PA","G"}:raise ValueError("method must be PA or G")
    common=plan.get("common") or {}
    gates={name:truth(common.get(name)) for name in COMMON_NAMES}
    grade=asset.get("quality_grade")
    gates["data_quality"]=AND(gates["data_quality"],grade in QUALITY if grade is not None else None)
    gates["checks_5_of_5"]=AND(gates["checks_5_of_5"],num(asset.get("checks_passed"))==5 if num(asset.get("checks_passed")) is not None else None)
    gates["effective_mw_zone"]=AND(gates["effective_mw_zone"],_gte(plan.get("zone_stars"),3.5))
    rr=num(plan.get("rr_net"))
    gates["rr_current_net"]=AND(gates["rr_current_net"],_gte(rr,1.5),
         truth(plan.get("cost_verified")),truth(plan.get("quote_verified")),
         truth(plan.get("rr_high_reviewed")) if rr is not None and rr>8 else True)
    status=plan.get("status")
    gates["active_lifecycle"]=AND(gates["active_lifecycle"],
        None if status in {None,"UNKNOWN"} else status in {"ELIGIBLE","CURRENT"})
    # Canonical adapters bind the native confirmed-age clock. A stale active
    # label cannot override a proved sixth close or terminal history marker.
    age=num(plan.get("confirmed_age_bars"))
    if (age is not None and age>=6) or plan.get("sixth_close_history_freshness")==1:
        gates["active_lifecycle"]=False
    gates["path_resolved"]=AND(gates["path_resolved"],False if status=="PATH_UNKNOWN" else True)
    entry,stop,target=(num(plan.get(k)) for k in ("entry","stop","target"))
    if all(x is not None for x in (entry,stop,target)):
        good=(stop<entry<target) if _eq_direction(plan.get("direction"),"UP") else (target<entry<stop) if _eq_direction(plan.get("direction"),"DOWN") else None
        gates["stop_valid"]=AND(gates["stop_valid"],good)
        gates["target_verified"]=AND(gates["target_verified"],good)
    else:
        gates["entry_verified"]=AND(gates["entry_verified"],None)
    special,reasons=_special_asset(asset,plan)
    # Actual runtime adapter plans carry their source asset identity. Never
    # let a second symbol's independent method qualify this asset's OR.
    scope_bad=any(plan.get(k) is not None and asset.get(k) is not None and plan[k]!=asset[k]
                  for k in ("instrument_id","symbol","snapshot_id"))
    scope_missing=any(not isinstance(x.get(k),str) or not x[k].strip()
                      for x in (asset,plan) for k in ("instrument_id","symbol","snapshot_id"))
    if scope_bad:
        gates["data_quality"]=False
        reasons.append("PLAN_ASSET_SCOPE_MISMATCH")
    elif require_scope and scope_missing:
        gates["data_quality"]=AND(gates["data_quality"],None)
        reasons.append("PLAN_ASSET_SCOPE_UNVERIFIED")
    # The configured execution periods differ from structure periods.
    # Preserve the independent method's gate rather than relying on a
    # candidate which declared its own timeframe/tool pass.
    if "required_execution" in asset:
        allowed=asset.get("required_execution")
        if not isinstance(allowed,(tuple,list,set)) or not isinstance(plan.get("timeframe"),str):
            gates["tool_direction_allowed"]=AND(gates["tool_direction_allowed"],None)
            reasons.append("PLAN_EXECUTION_TIMEFRAME_UNVERIFIED")
        elif plan["timeframe"] not in allowed:
            gates["tool_direction_allowed"]=False
            reasons.append("PLAN_EXECUTION_TIMEFRAME_NOT_ALLOWED_FOR_ASSET")
    if plan.get("synthetic_fixture") is True and allow_synthetic is not True:
        gates["data_quality"]=False
        reasons.append("SYNTHETIC_PLAN_FORBIDDEN_IN_REAL_PRODUCTION")
    gates["special_risk_resolved"]=AND(gates["special_risk_resolved"],special)
    facts=plan.get("independent") or {}
    required=("signal","entry_path_current","specific_conditions") if method=="PA" else ("signal","entry_path_current","specific_conditions","adx_pass")
    independent={n:truth(facts.get(n)) for n in required}
    # Numeric lower-bound observation points are never a substitute for
    # formal score readiness. Recompute the exact adapter receipt and each
    # current net-RR operand before accepting an emitted formal score.
    observation=num(plan.get("observation_score",plan.get("score")))
    claimed=num(plan.get("score_details",{}).get("score")) if isinstance(plan.get("score_details"),dict) else num(plan.get("score"))
    if plan.get("score_verified") is not True:claimed=None
    if claimed is not None and not 0<=claimed<=100:claimed=None
    require_actual_source=require_scope and allow_synthetic is not True
    receipt=plan.get("score_receipt")
    recomputed=recompute_score(receipt)
    if receipt is not None and recomputed is None:
        claimed=None;reasons.append("INDEPENDENT_SCORE_RECEIPT_RECOMPUTATION_MISMATCH")
    elif claimed is not None:
        if receipt is None:
            if require_actual_source:
                claimed=None;reasons.append("INDEPENDENT_SCORE_RECEIPT_MISSING")
        else:
            inp=recomputed["inputs"];points=recomputed["points"];details=plan.get("score_details") or {}
            keys={"environment":"environment","zone_quality":"zone_quality"}
            keys.update({"pa_quality":"signal_quality","net_rr_score":"net_rr","execution_score":"execution"} if method=="PA"
                        else {"g_quality":"signal_quality","net_rr":"net_rr","execution":"execution"})
            exact=(claimed==num(plan.get("score"))==recomputed["score"] and inp["method"]==method
                   and inp["direction"]==direction_of(plan.get("direction")) and inp["zone_stars"]==num(plan.get("zone_stars"))
                   and inp["rr_net"]==num(plan.get("rr_net")) and inp["rr_verified"] is True
                   and inp["confirmed_age_bars"]==num(plan.get("confirmed_age_bars"))
                   and inp["entry_state"] in {"CURRENT","EXECUTABLE","ELIGIBLE"}
                   and (plan.get("adapter_source_binding") or {}).get("score_inputs_sha256")==score_input_sha256(recomputed)
                   and all(num(details.get(k))==points[v] for k,v in keys.items()))
            if method=="PA":exact=exact and details.get("environment_detail")==recomputed["environment_detail"]
            if not exact:claimed=None;reasons.append("INDEPENDENT_SCORE_PLAN_FACT_MISMATCH")
    if plan.get("execution_binding") is not None or (require_actual_source and plan.get("score_verified") is True) or (receipt is not None and claimed is not None):
        rr_ok,rr_reason=audit_execution_binding(plan,require_actual_source=require_actual_source)
        gates["rr_current_net"]=AND(gates["rr_current_net"],rr_ok)
        if rr_ok is not True:
            claimed=None;reasons.append(rr_reason)
    elif require_actual_source and status in {"ELIGIBLE","CURRENT"}:
        # A caller cannot suppress the verified flag/binding to evade the
        # independent source and arithmetic prerequisite.
        gates["rr_current_net"]=AND(gates["rr_current_net"],None)
        reasons.append("INDEPENDENT_RR_BINDING_MISSING")
        rr_ok=None;rr_reason="INDEPENDENT_RR_BINDING_MISSING"
    else:rr_ok=None;rr_reason="NOT_RUN_OR_EXPLICIT_MATHEMATICAL_FIXTURE"
    # Original adapter RR gate-only proof must reach the actual decision,
    # not stop at the adapter receipt. A computed numeric RR cannot become
    # a proved positive OR negative while full obstacle/quote/cost evidence
    # or actual-known time is missing. Synthetic fixture math remains an
    # explicitly isolated engineering control, not formal qualification.
    from src.production.integration.formal_rr_join import verify_join_for_plan
    rr_join=verify_join_for_plan(plan,allow_synthetic=allow_synthetic)
    if require_actual_source or plan.get("formal_path_rr_evidence") is not None:
        gate=rr_join["gate"]
        gates["rr_current_net"]=None if gate is None else AND(gates["rr_current_net"],gate)
        if gate is not True:
            reasons.append(rr_join["reason"])
    common_pass=AND(*gates.values())
    method_hard_pass=AND(*independent.values())
    method_score=claimed if method_hard_pass is True else None
    score=method_score if common_pass is True else None
    method_pass=AND(method_hard_pass,_gte(method_score,70))
    eligible=AND(common_pass,method_pass)
    for name,v in gates.items():
        if v is not True:reasons.append(name.upper()+"_"+("FAILED" if v is False else "UNKNOWN"))
    for name,v in independent.items():
        if v is not True:reasons.append(method+"_"+name.upper()+"_"+("FAILED" if v is False else "UNKNOWN"))
    if score is None:reasons.append("INDEPENDENT_SCORE_UNKNOWN")
    elif score<70:reasons.append("INDEPENDENT_SCORE_INSUFFICIENT")
    return {**plan,"method":method,"score":score,"score_verified":score is not None,
            "score_details":plan.get("score_details") if score is not None else None,
            "observation_score":observation,"independent_method_score":method_score,
            "score_status":"FORMAL_AWARDED" if score is not None else "FORMAL_SCORE_UNAVAILABLE",
            "rr_binding_verified":rr_ok,"rr_binding_status":rr_reason,
            "formal_path_rr_classification":rr_join["classification"],
            "synthetic_path_rr_classification":rr_join["synthetic_classification"],
            "formal_path_rr_receipt_verified":rr_join["receipt_verified"],
            "formal_path_rr_reason":rr_join["reason"],
            "pre_score_method_pass":method_hard_pass,"common_pass":common_pass,"method_pass":method_pass,
            "eligible":eligible,"common_facts":gates,"independent_facts":independent,
            "reasons":list(dict.fromkeys(reasons)),"grade":rank_grade(eligible,score,status)}

def _time_rank(v):
    if v is None:return 0
    try:
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        if d.tzinfo is None:return 0
        return d.timestamp()
    except (ValueError,OverflowError):return 0

def _op_key(p,iid=""):
    return (-float(p["score"]),-float(p.get("zone_stars") or 0),-float(p.get("rr_net") or 0),
            QUALITY.get(p.get("quality_grade"),9),-_time_rank(p.get("confirmation_time")),iid,str(p.get("event_id") or ""),p["method"])

def _similar_zone(a,b):
    if a.get("zone_id") is not None and a.get("zone_id")==b.get("zone_id"):return True
    lo1,hi1,lo2,hi2=map(num,(a.get("zone_lower"),a.get("zone_upper"),b.get("zone_lower"),b.get("zone_upper")))
    # Missing proximity evidence on the same timeframe is handled cautiously.
    if None in (lo1,hi1,lo2,hi2):return True
    return max(lo1,lo2)<=min(hi1,hi2)

def combine_asset(asset,plans,*,require_scope=True,allow_synthetic=False):
    """Preserve all independent plans, select one display plan without price
    stitching. Qualified opposite methods in comparable zone/timeframe go to
    CONFLICT; cross-timeframe divergences are independently disclosed.
    """
    assessed=[{**assess_plan(asset,p,require_scope=require_scope,allow_synthetic=allow_synthetic),"quality_grade":asset.get("quality_grade")} for p in plans]
    qualified=[p for p in assessed if p["eligible"] is True]
    pa=[p for p in assessed if p["method"]=="PA"]
    gg=[p for p in assessed if p["method"]=="G"]
    # If a method was genuinely NOT_RUN/UNKNOWN, preserve unknown.
    def method_state(rows,key):
        state=asset.get(key)
        completed=asset.get(key.replace("_status","_analysis_completed"))
        # A known failing candidate is not proof that every independent path
        # of an incomplete method failed. Conversely a verified qualifying
        # candidate remains TRUE even if other candidates were not evaluated.
        partial=(completed is False or state in {"UNKNOWN","NOT_RUN","PARTIAL","BLOCKED"}
                 or (state in {None,"","RUN"} and completed is not True))
        if rows:
            outcomes=[p["eligible"] for p in rows]
            if partial:outcomes.append(None)
            return OR(*outcomes)
        if partial:return None
        return False if state in {"NO_SIGNAL","INSUFFICIENT","INVALID","EXPIRED"} else None
    pa_state,g_state=method_state(pa,"pa_status"),method_state(gg,"g_status")
    conflicts=[]; divergences=[]
    for p in qualified:
        for q in qualified:
            if p["method"]!="PA" or q["method"]!="G" or _eq_direction(p.get("direction"),q.get("direction")):continue
            if p.get("timeframe")==q.get("timeframe") and _similar_zone(p,q):
                conflicts.append([p.get("event_id"),q.get("event_id")])
            else:
                divergences.append([p.get("event_id"),q.get("event_id")])
    result={**asset,"plans":assessed,"pa_pass":pa_state,"g_pass":g_state,
            "eligible":OR(pa_state,g_state),"conflicts":conflicts,"timeframe_or_zone_divergences":divergences,
            "rank_score":None,"display_plan":None,"method_label":None,"qualified_plans":qualified}
    if conflicts:
        result.update({"formal_status":"CONFLICT","eligible":False,"formal_direction":None,"primary_reason":"方向冲突"})
        return result
    if not qualified:
        statuses=[p.get("status") for p in assessed]
        if result["eligible"] is None or asset.get("quality_grade") not in QUALITY:
            status="UNKNOWN"
        elif "PATH_UNKNOWN" in statuses:status="PATH_UNKNOWN"
        elif "WAIT_CONFIRM" in statuses:status="WAIT_CONFIRM"
        elif "WAIT_RETEST" in statuses:status="WAIT_RETEST"
        elif "WAIT_ENTRY" in statuses:status="WAIT_ENTRY"
        elif "SIGNAL" in statuses:status="SIGNAL"
        elif all(asset.get(k)=="NO_SIGNAL" for k in ("pa_status","g_status")):status="NO_SIGNAL"
        elif "NOT_RUN" in {asset.get("pa_status"),asset.get("g_status")}:status="NOT_RUN"
        else:status="INSUFFICIENT"
        result.update({"formal_status":status,"primary_reason":"数据限制" if asset.get("quality_grade") not in QUALITY else status})
        return result
    best=sorted(qualified,key=lambda p:_op_key(p,asset.get("instrument_id","")))[0]
    # Legends are combined only for independent plans in same direction and
    # comparable zone and same timeframe. Unrelated qualified plans stay intact.
    same=[p for p in qualified if _eq_direction(p.get("direction"),best.get("direction"))
          and _similar_zone(p,best) and p.get("timeframe")==best.get("timeframe")]
    methods={p["method"] for p in same}
    label="老耿交易法＋裸K线交易法" if methods=={"PA","G"} else "裸K线交易法" if best["method"]=="PA" else "老耿交易法"
    result.update({"rank_score":best["score"],"display_plan":best,"method_label":label,"formal_status":"ELIGIBLE",
                   "formal_direction":best.get("direction"),"primary_reason":None,"display_related_plans":same})
    return result

def _group_caps(board,conf):
    if board.startswith("global"):
        return [(set(g["ids"]),g["max"],g["name"]) for g in conf["global_groups"]]
    if board=="etf_opportunities":
        return [(set(c["ids"]),conf["max_per_etf_category"],c["name"]) for c in conf["etf_categories"]]+[
                (set(t["ids"]),conf["max_etf_per_theme"],t["name"]) for t in conf["etf_themes"]]
    return []

def _select(sorted_items,board,conf,existing=()):
    selected=list(existing);excluded=[]
    ids={r["instrument_id"] for r in selected}
    caps=_group_caps(board,conf)
    for item in sorted_items:
        if item["instrument_id"] in ids:continue
        blocked=[label for members,cap,label in caps if item["instrument_id"] in members and sum(r["instrument_id"] in members for r in selected)>=cap]
        if blocked:
            excluded.append({"instrument_id":item["instrument_id"],"board":board,"reason":"CORRELATION_LIMIT","groups":blocked})
        elif len(selected)>=conf["max_entries"]:
            excluded.append({"instrument_id":item["instrument_id"],"board":board,"reason":"RANK_LIMIT"})
        else:
            selected.append(item);ids.add(item["instrument_id"])
    return selected,excluded

def rank_boards(assets,conf=None):
    conf=conf or config()
    boards={};excluded=[]
    def pool(a):return a.get("pool")
    def attention_ok(a):
        attention=num(a.get("attention"))
        premium=num(a.get("premium_pct"))
        return (a.get("structure_qualified") is True and a.get("zone_valid") is True and
                a.get("structure_state") in {"WATCH","TOUCH","BREAKOUT","WAIT_RETEST","RETEST","APPROACH","TESTING"}
                and attention is not None and attention>=conf["attention_min"]
                and not (a["instrument_id"].startswith("A") and a.get("comparable_valuation_verified") is True and premium is not None and premium>=15))
    for prefix in ("global","etf"):
        attention=sorted((a for a in assets if pool(a)==prefix and attention_ok(a)),
                         key=lambda a:(-a["attention"],a["instrument_id"]))
        board=prefix+"_attention"
        entries,removed=_select(attention,board,conf)
        boards[board]=entries; excluded.extend(removed)
        opportunities=sorted((a for a in assets if pool(a)==prefix and a.get("eligible") is True and a.get("display_plan") and a.get("formal_status")=="ELIGIBLE"),
          key=lambda a:_op_key(a["display_plan"],a["instrument_id"]))
        board=prefix+"_opportunities"
        entries,removed=_select(opportunities,board,conf)
        excluded.extend(removed)
        if prefix=="global" and len(entries)<conf["max_entries"]:
            reserve=sorted((a for a in assets if pool(a)=="reserve" and a.get("eligible") is True and a.get("display_plan") and a.get("formal_status")=="ELIGIBLE"),
            key=lambda a:_op_key(a["display_plan"],a["instrument_id"]))
            entries,removed=_select(reserve,board,conf,entries)
            excluded.extend(removed)
        boards[board]=entries
    return {"boards":boards,"excluded":excluded,"counts":{key:len(value) for key,value in boards.items()},
            "core_global_formal_count":sum(a.get("pool")=="global" and a.get("eligible") is True for a in assets),
            "reserve_used":any(a.get("pool")=="reserve" for a in boards["global_opportunities"])}
