"""One chapter-31 calculator for PA, G and ranking consumer.

The scoring table is unchanged. Missing evidence receives no awarded points,
but is explicitly different from a known opposite/failed/approach-only zero.
The result is only an observation/awarded score; independent executable
pre-score gates in the strategy engine determine whether it is formal.
"""
from __future__ import annotations
from math import isfinite
from numbers import Real
from collections.abc import Mapping

ENV_WEIGHTS={"MN":6,"W1":8,"D1":6}
PA_KEYS=("K1","K2","K3","K4","K5")
G_KEYS=("zone","trigger","confirm","confirmation_body","confirmation_distance")
TERMINAL={"INVALID","EXPIRED","MISSED","COMPLETED","NOT_APPLICABLE","PATH_UNKNOWN"}
LONG={"UP","LONG","BULL","BULLISH","上涨"}
SHORT={"DOWN","SHORT","BEAR","BEARISH","下跌"}
RANGE={"RANGE","SIDEWAYS","RANGING","震荡"}
SCHEMA="V4_2_CH31_INDEPENDENT_AWARDED_SCORE_V1"


def finite_number(v):
    try:
        if isinstance(v,bool) or type(v).__name__=="bool_":return None
        x=float(v)
        return x if isfinite(x) else None
    except (ValueError,TypeError,OverflowError):return None


def typed_obstacle_id(value):
    """Stable explicit identity is required even for reviewed exclusions."""
    return isinstance(value,str) and bool(value.strip())


def typed_obstacle_bounds(lower,upper):
    """The frozen obstacle universe requires actual numeric price geometry.

    In particular numpy/Python booleans and numeric strings are not known
    market prices. Coercing them could silently exclude an unknown member.
    """
    if not all(isinstance(v,Real) and not isinstance(v,bool) for v in (lower,upper)):
        return False
    lo,hi=finite_number(lower),finite_number(upper)
    return lo is not None and hi is not None and 0<lo<=hi


def horizontal_obstacle_stars(value):
    """Known horizontal quality is finite, nonnegative numeric evidence.

    Do not coerce booleans or strings into a low rating (verified exclusion)
    or a qualifying >=3 rating. This is not a change to the frozen cutoff.
    """
    if not isinstance(value,Real) or isinstance(value,bool):
        return None
    stars=finite_number(value)
    return stars if stars is not None and stars>=0 else None


def _truth(v):
    if v is True or type(v).__name__=="bool_" and bool(v) or v=="TRUE":return True
    if v is False or type(v).__name__=="bool_" and not bool(v) or v=="FALSE":return False
    return None


def direction_of(v):
    token=str(v).strip().upper()
    return "long" if token in LONG else "short" if token in SHORT else None


def _env_state(v,d):
    token=str(v).strip().upper()
    if token in RANGE:return "RANGE"
    actual=direction_of(v)
    if actual is None or d is None:return "UNKNOWN"
    return "MATCH" if actual==d else "OPPOSITE"


def _normalized_checks(method,checks):
    keys=PA_KEYS if method=="PA" else G_KEYS
    if isinstance(checks,Mapping):
        return {k:_truth(checks.get(k)) for k in keys}
    if isinstance(checks,(list,tuple)):
        values=list(checks)
        # A list with wrong scope must not make arbitrary extras scoreable.
        if len(values)>len(keys):return dict.fromkeys(keys,None)
        return {k:_truth(values[i]) if i<len(values) else None for i,k in enumerate(keys)}
    return dict.fromkeys(keys,None)


def score_receipt(method, *, direction, periods, zone_stars, zone_touched,reaction_atr,
                  signal_checks=None,pa_stars=None,rr_net=None,rr_verified=None,
                  rr_high_reviewed=None,entry_state=None,confirmed_age_bars=None):
    """Pure deterministic calculator with explicit unknown/known-zero states."""
    if method not in {"PA","G"}:raise ValueError("UNKNOWN_SCORE_METHOD")
    d=direction_of(direction);periods=periods if isinstance(periods,Mapping) else {}
    periods={k:str(periods.get(k,"UNKNOWN")) for k in ENV_WEIGHTS}
    stars=finite_number(zone_stars);reaction=finite_number(reaction_atr)
    touched=_truth(zone_touched);rr=finite_number(rr_net);verified=_truth(rr_verified)
    high_review=_truth(rr_high_reviewed);age=finite_number(confirmed_age_bars)
    age=age if age is not None and age.is_integer() and age>=0 else None
    age=int(age) if age is not None else None
    state=str(entry_state).upper() if isinstance(entry_state,str) else None
    checks=_normalized_checks(method,signal_checks)
    nstars=finite_number(pa_stars)
    nstars=int(nstars) if nstars is not None and nstars.is_integer() else None
    # PA core passes its original five K states; the legacy mathematical
    # score-only API may provide a frozen PA_Stars count instead.
    if method=="PA" and signal_checks is not None:
        exact=sum(v is True for v in checks.values())
        if nstars is not None and nstars!=exact:raise ValueError("PA_STAR_COUNT_CHECK_SCOPE_MISMATCH")
        nstars=exact
    states={};env_detail={}
    for k,w in ENV_WEIGHTS.items():
        s=_env_state(periods[k],d)
        states["environment."+k]=s
        env_detail[k]=w if s=="MATCH" else w//2 if s=="RANGE" else 0
    base={3.5:14,4.:16,4.5:18,5.:20}.get(stars,0)
    states["zone.stars"]=("KNOWN_STAR" if stars in {3.5,4.,4.5,5.} else
                         "BELOW_FORMAL_ZONE" if stars is not None and 0<=stars<=3. else "UNKNOWN")
    if touched is False:
        test=0;states["zone.reaction"]="APPROACH_ONLY"
    elif touched is True and reaction is not None and reaction>=0:
        test=5 if reaction>=1 else 4 if reaction>=.5 else 2
        states["zone.reaction"]="REACTION_MEASURED"
    else:
        test=0;states["zone.reaction"]="UNKNOWN"
    if method=="PA":
        quality=5*nstars if nstars is not None and 2<=nstars<=5 else 0
        states["signal.PA_Stars"]=("KNOWN_STAR_COUNT" if nstars is not None and 0<=nstars<=5 else "UNKNOWN")
        if signal_checks is not None:
            states.update({"signal."+k:"SATISFIED" if v is True else "NOT_SATISFIED" if v is False else "UNKNOWN"
                           for k,v in checks.items()})
    else:
        quality=5*sum(v is True for v in checks.values())
        states.update({"signal."+k:"SATISFIED" if v is True else "NOT_SATISFIED" if v is False else "UNKNOWN"
                       for k,v in checks.items()})
    rrscore=0
    if rr is None or verified is not True:
        states["net_rr"]="UNKNOWN"
    elif rr>8 and high_review is not True:
        states["net_rr"]="HIGH_RR_REVIEW_UNPROVEN"
    elif rr<1.5:
        states["net_rr"]="KNOWN_BELOW_THRESHOLD"
    else:
        states["net_rr"]="VERIFIED_NET"
        rrscore=20 if rr>=3 else 17 if rr>=2.5 else 14 if rr>=2 else 10
    maturity={"CURRENT":6,"EXECUTABLE":6,"ELIGIBLE":6,"WAIT_ENTRY":3,"WAIT_CONFIRM":1,"WAIT_RETEST":1}.get(state,0)
    fresh=0
    if age is not None and age<6 and state not in TERMINAL|{"UNKNOWN",None}:
        fresh=4 if age<=1 else 3 if age<=3 else 2
    if age is not None and age>=6:maturity=0
    states["execution.maturity"]=("KNOWN_STATE" if state in TERMINAL|{"CURRENT","EXECUTABLE","ELIGIBLE","WAIT_ENTRY",
                                                       "WAIT_CONFIRM","WAIT_RETEST","WATCH","TOUCH","SIGNAL","BREAKOUT"} else "UNKNOWN")
    states["execution.freshness"]="KNOWN_AGE" if age is not None else "UNKNOWN"
    points={"environment":sum(env_detail.values()),"zone_quality":base+test,"signal_quality":quality,
            "net_rr":rrscore,"execution":maturity+fresh}
    inputs={"method":method,"direction":d,"periods":periods,"zone_stars":stars,"zone_touched":touched,
            "reaction_atr":reaction,"signal_checks":checks if method=="G" or signal_checks is not None else None,
            "pa_stars":nstars if method=="PA" else None,"rr_net":rr,"rr_verified":verified,
            "rr_high_reviewed":high_review,"entry_state":state,"confirmed_age_bars":age}
    return {"schema":SCHEMA,"inputs":inputs,"points":points,"score":sum(points.values()),
            "environment_detail":env_detail,"criterion_evidence":states,
            "unknown_or_review_required_inputs":sorted(k for k,v in states.items() if v in {"UNKNOWN","HIGH_RR_REVIEW_UNPROVEN"}),
            "sixth_close_history_freshness":1 if age==6 else None}


def recompute_score(receipt):
    """Arithmetic/transport consistency only, never source authentication."""
    if not isinstance(receipt,Mapping) or receipt.get("schema")!=SCHEMA or not isinstance(receipt.get("inputs"),Mapping):return None
    try:
        expected=score_receipt(**dict(receipt["inputs"]))
        return expected if dict(receipt)==expected else None
    except (ValueError,TypeError,KeyError):return None


RR_BINDING_SCHEMA="V4_2_CH29_ADAPTER_RR_ARITHMETIC_V1"
SCOPE_KEYS=("method","instrument_id","symbol","snapshot_id","analysis_cutoff","timeframe",
            "path_id","event_id","zone_id","zone_version","direction")


def cost_basis_payload(basis):
    """Keep typed cost arithmetic with hashes, not raw tariff/evidence text."""
    from hashlib import sha256
    from src.production.costs import CostBasis,CostComponent
    if not isinstance(basis,CostBasis):return None
    if not all(isinstance(c,CostComponent) and isinstance(c.evidence,str) and c.evidence.strip()
               for c in basis.components.values()):return None
    return {"instrument_id":basis.instrument_id,"direction":basis.direction,"source":basis.source,
            "evidence_kind":basis.evidence_kind,"entry_side":basis.entry_side,"exit_side":basis.exit_side,
            "spread_embedded":basis.spread_embedded,"observed_spread":basis.observed_spread,"unit":basis.unit,
            "components":{k:{"win":v.win,"loss":v.loss,"applicability":v.applicability,
                           "evidence":sha256(v.evidence.encode()).hexdigest()} for k,v in basis.components.items()}}


def obstacle_archive_sha256(obstacles):
    """Digest exact normalized full causal obstacle archive; not a source signer."""
    from dataclasses import asdict
    from hashlib import sha256
    import json
    rows=sorted((asdict(o) for o in obstacles),key=lambda o:o['obstacle_id'])
    return sha256(json.dumps(rows,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()


def selected_geometry_sha256(binding):
    """Bind the adapter's original selected obstacle and price geometry."""
    from hashlib import sha256
    import json
    row={k:binding[k]for k in ('first_obstacle','entry','stop','target')}
    return sha256(json.dumps(row,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()


def make_execution_binding(plan,*,first_reference,current_quote,cost_win,cost_loss,basis_payload,target_geometry,source):
    # This is not a source signer; the existing verified strategy adapter must
    # have independently authenticated these exact price/obstacle/cost inputs.
    return {"schema":RR_BINDING_SCHEMA,"scope":{k:plan.get(k) for k in SCOPE_KEYS},
            "first_reference":first_reference,"current_quote":current_quote,
            "entry":plan.get("entry"),"stop":plan.get("stop"),"target":plan.get("target"),
            "entry_type":plan.get("entry_type"),"planned_entry":plan.get("planned_entry"),
            "confirmation_boundary":plan.get("confirmation_boundary"),
            "rr_current":plan.get("rr_current"),"rr_net":plan.get("rr_net"),
            "cost_win":cost_win,"cost_loss":cost_loss,"cost_basis":basis_payload,
            "first_obstacle":target_geometry,"source":source}


def _close(a,b):
    from math import isclose
    x,y=finite_number(a),finite_number(b)
    return x is not None and y is not None and isclose(x,y,rel_tol=1e-12,abs_tol=1e-12)


def _nonempty(x):return isinstance(x,str) and bool(x.strip())


def audit_execution_binding(plan, *, require_actual_source=True):
    """Recompute exact emitted RR from this path's reference/cost/target.

    This prevents arithmetic/transport drift and cross-path proof reuse. The
    adapter's causal source authentication remains a prerequisite. A
    self-computed dictionary is not independent proof of market inputs.
    """
    row=plan.get("execution_binding")
    if not isinstance(row,Mapping):return None,"INDEPENDENT_RR_BINDING_MISSING"
    try:
        if row.get("schema")!=RR_BINDING_SCHEMA or row.get("scope")!={k:plan.get(k) for k in SCOPE_KEYS}:
            return False,"INDEPENDENT_RR_SCOPE_MISMATCH"
        if row.get("source")!=plan.get("adapter_source_binding"):
            return False,"INDEPENDENT_RR_SOURCE_REFERENCE_MISMATCH"
        if any(not _close(row.get(k),plan.get(k)) for k in ("entry","stop","target","rr_current","rr_net")):
            return False,"INDEPENDENT_RR_PRICE_OR_RESULT_MISMATCH"
        d=direction_of(plan.get("direction"))
        if d is None:return False,"INDEPENDENT_RR_DIRECTION_UNKNOWN"
        first,current,entry,stop,target,win,loss=(finite_number(row.get(k)) for k in
                   ("first_reference","current_quote","entry","stop","target","cost_win","cost_loss"))
        if None in (first,current,entry,stop,target,win,loss):return None,"INDEPENDENT_RR_INPUT_UNVERIFIED"
        if min(first,current,entry,stop,target)<=0 or min(win,loss)<0:return False,"INDEPENDENT_RR_NUMERIC_INVALID"
        effective=max(first,current) if d=="long" else min(first,current)
        if not _close(entry,effective):return False,"INDEPENDENT_EFFECTIVE_PRICE_MISMATCH"
        sign=1 if d=="long" else -1;risk=sign*(effective-stop);reward=sign*(target-effective)
        if (min(risk,reward)<=0 or min(sign*(first-stop),sign*(current-stop),
                                      sign*(target-first),sign*(target-current))<=0):
            return False,"INDEPENDENT_RR_BOUNDARY_ORDER_INVALID"
        if (row.get("entry_type")!=plan.get("entry_type") or row.get("planned_entry")!=plan.get("planned_entry")
                or row.get("confirmation_boundary")!=plan.get("confirmation_boundary")):
            return False,"INDEPENDENT_EXECUTION_PATH_BOUNDARY_BINDING_MISMATCH"
        entry_type=row.get("entry_type");boundary=finite_number(row.get("planned_entry"))
        if entry_type in {"breakout","limit"}:
            if boundary is None:return None,"INDEPENDENT_PATH_TRIGGER_BOUNDARY_UNVERIFIED"
            factor=sign if entry_type=="breakout" else -sign
            if min(factor*(first-boundary),factor*(current-boundary))<0:
                return False,"INDEPENDENT_PATH_TRIGGER_OR_RETENTION_MISMATCH"
        elif entry_type=="post_confirmation_quote":
            boundary=finite_number(row.get("confirmation_boundary"))
            if boundary is None or sign*(current-boundary)<=0:return False,"INDEPENDENT_G_CONFIRMATION_RETENTION_MISMATCH"
        elif entry_type!="next_quote":
            return None,"INDEPENDENT_ENTRY_PATH_TYPE_UNVERIFIED"
        if not _close(reward/risk,row["rr_current"]) or not _close((reward-win)/(risk+loss),row["rr_net"]):
            return False,"INDEPENDENT_NET_RR_RECOMPUTATION_MISMATCH"
        z=row.get("first_obstacle")
        if not isinstance(z,Mapping):return None,"INDEPENDENT_FIRST_OBSTACLE_BINDING_MISSING"
        if not typed_obstacle_bounds(z.get("lower"),z.get("upper")):
            return False,"INDEPENDENT_FIRST_OBSTACLE_GEOMETRY_INVALID"
        lo,hi,buffer,atr,tick=(finite_number(z.get(k)) for k in
                             ("lower","upper","target_buffer","atr20_before_signal","tick_size"))
        if None in (lo,hi,buffer,atr,tick):return None,"INDEPENDENT_FIRST_OBSTACLE_INPUT_UNVERIFIED"
        if (min(lo,hi,buffer,atr,tick)<=0 or lo>hi or not _close(buffer,max(tick,.05*atr))
                or not _nonempty(z.get("obstacle_id")) or z.get("obstacle_id")==plan.get("zone_id")
                or z.get("obstacle_id")!=plan.get("first_obstacle_id")
                or z.get("role") not in (("resistance","both") if d=="long" else ("support","both"))
                or z.get("kind") not in {"horizontal","density","trendline","channel","gap","role_conversion"}):
            return False,"INDEPENDENT_FIRST_OBSTACLE_GEOMETRY_INVALID"
        # Chapter 29 freezes the search around the signal close (G/E1)
        # or each individual PA planned entry. Target arithmetic alone is
        # not evidence that the selected obstacle lies in this 4ATR scope.
        origin=finite_number(z.get("search_origin"))
        origin_kind=z.get("search_origin_kind")
        source=row.get("source")
        expected_origin_kind=("FROZEN_SIGNAL_CLOSE" if plan.get("method")=="G" or plan.get("path_id")=="E1"
                              else "FROZEN_PLANNED_ENTRY")
        if (origin is None or origin<=0 or not isinstance(source,Mapping)
                or finite_number(source.get("obstacle_search_origin")) is None):
            return None,"INDEPENDENT_FROZEN_OBSTACLE_SEARCH_ORIGIN_UNVERIFIED"
        if (origin_kind!=expected_origin_kind or source.get("obstacle_search_origin_kind")!=origin_kind
                or not _close(origin,source["obstacle_search_origin"])):
            return False,"INDEPENDENT_FROZEN_OBSTACLE_SEARCH_ORIGIN_MISMATCH"
        if origin_kind=="FROZEN_PLANNED_ENTRY" and not _close(origin,row.get("planned_entry")):
            return False,"INDEPENDENT_FROZEN_OBSTACLE_PATH_ORIGIN_MISMATCH"
        if (d=="long" and hi<origin) or (d=="short" and lo>origin):
            return False,"INDEPENDENT_FROZEN_OBSTACLE_WRONG_SIDE"
        distance=max(0.,lo-origin if d=="long" else origin-hi)
        if distance>4*atr:
            return False,"INDEPENDENT_FROZEN_OBSTACLE_OUTSIDE_4ATR"
        if plan.get("method")=="G" and (type(source.get("obstacle_signal_index")) is not int
                or source["obstacle_signal_index"]!=z.get("signal_idx")):
            return False,"INDEPENDENT_FROZEN_OBSTACLE_SIGNAL_INDEX_MISMATCH"
        if z["kind"]=="horizontal":
            stars=horizontal_obstacle_stars(z.get("stars"))
            if stars is None or stars<3:return False,"INDEPENDENT_FIRST_OBSTACLE_HORIZONTAL_STARS_INVALID"
        if not _close(target,lo-buffer if d=="long" else hi+buffer):
            return False,"INDEPENDENT_FROZEN_TARGET_RECOMPUTATION_MISMATCH"
        if plan.get("timeframe")=="D1" and plan.get("stop_distance_d1_atr") is not None:
            if not _close(abs(entry-stop)/atr,plan["stop_distance_d1_atr"]):
                return False,"INDEPENDENT_D1_STOP_DISTANCE_RECOMPUTATION_MISMATCH"
        # G's prefix-index witness and PA's timestamp witness have distinct
        # causal domains. Missing G availability cannot skip causal auditing;
        # injected PA indices cannot replace the original signal-time clocks.
        if plan.get("method")=="G":
            available=z.get("available_idx");signal=z.get("signal_idx")
            if available is None:
                return None,"INDEPENDENT_FIRST_OBSTACLE_AVAILABILITY_UNVERIFIED"
            if (type(available) is not int or type(signal) is not int
                    or not 0<=available<=signal):
                return False,"INDEPENDENT_FIRST_OBSTACLE_AFTER_SIGNAL"
        elif plan.get("method")=="PA":
            from datetime import datetime
            def aware(value):
                try:
                    t=datetime.fromisoformat(str(value).replace("Z","+00:00"))
                    return t if t.tzinfo is not None else None
                except (TypeError,ValueError,OverflowError):
                    return None
            created,confirmed,signal=map(aware,(z.get("created_at"),z.get("confirmed_at"),plan.get("signal_time")))
            if None in (created,confirmed,signal):
                return None,"INDEPENDENT_FIRST_OBSTACLE_AVAILABILITY_UNVERIFIED"
            if not (created<=signal and confirmed<=signal):
                return False,"INDEPENDENT_FIRST_OBSTACLE_AFTER_SIGNAL"
        basis=row.get("cost_basis")
        if basis is None:
            if require_actual_source:return None,"INDEPENDENT_TYPED_COST_BASIS_MISSING"
        else:
            from src.production.costs import CostBasis,CostComponent,review_cost_basis
            b=dict(basis)
            b["components"]={k:CostComponent(**v) for k,v in b["components"].items()}
            typed=CostBasis(**b)
            review=review_cost_basis(typed,expected_win=win,expected_loss=loss,
                        instrument_id=plan.get("instrument_id"),direction=d)
            if review.status not in ({"VERIFIED"} if require_actual_source else {"VERIFIED","SYNTHETIC_VERIFIED"}):
                return False,"INDEPENDENT_TYPED_COST_REVIEW_NOT_VERIFIED"
            if typed.evidence_kind!=plan.get("cost_evidence_kind"):
                return False,"INDEPENDENT_COST_EVIDENCE_KIND_MISMATCH"
        if plan.get("method")=="G":
            from src.production.costs import quote_cost_endpoint_verified
            pair=source.get("quote_cost_endpoints") if isinstance(source,Mapping) else None
            if pair is None and require_actual_source:
                return None,"INDEPENDENT_G_QUOTE_COST_ENDPOINTS_MISSING"
            if pair is not None:
                names={"reference_bid","reference_ask","current_bid","current_ask"}
                if not isinstance(pair,Mapping) or set(pair)!=names or basis is None:
                    return False,"INDEPENDENT_G_QUOTE_COST_ENDPOINTS_INVALID"
                side="ask" if d=="long" else "bid"
                for prefix,price in (("reference",first),("current",current)):
                    if not quote_cost_endpoint_verified(pair[prefix+"_bid"],pair[prefix+"_ask"],price,
                              side=side,observed_spread=typed.observed_spread):
                        return False,"INDEPENDENT_G_QUOTE_COST_ENDPOINTS_INVALID"
        source=row.get("source")
        if require_actual_source:
            if not isinstance(source,Mapping) or source.get("clock_scope")!="ACTUAL_EXPLICIT" or plan.get("cost_evidence_kind")!="ACTUAL":
                return None,"INDEPENDENT_ACTUAL_SOURCE_CLOCK_OR_COST_UNVERIFIED"
            fields=("historical_evidence_ref","prior_registry_batch","signal_registry_batch") if plan.get("method")=="PA" else ("zone_proof_id","obstacle_proof_id","quote_proof_id")
            if any(not _nonempty(source.get(k)) for k in fields):
                return None,"INDEPENDENT_SOURCE_PROOF_REFERENCES_MISSING"
        return True,"INDEPENDENT_RR_ARITHMETIC_BOUND_NOT_SOURCE_AUTHORIZATION"
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return False,"INDEPENDENT_RR_BINDING_INVALID"


def score_input_sha256(receipt):
    import json,hashlib
    if not isinstance(receipt,Mapping) or not isinstance(receipt.get("inputs"),Mapping):return None
    return hashlib.sha256(json.dumps(receipt["inputs"],sort_keys=True,separators=(",",":"),
                             ensure_ascii=False,allow_nan=False).encode()).hexdigest()
