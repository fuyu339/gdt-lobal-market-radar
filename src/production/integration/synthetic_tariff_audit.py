"""Independent audit of the explicit synthetic tariff and its quote endpoints.

The toy contract is not broker cost evidence. This function does not call the
production cost evaluator, does not grant a source entitlement and does not
assume a caller's cost totals are correct.
"""
from dataclasses import asdict
from hashlib import sha256
import json
import math
import pandas as pd
from src.production.costs import CostBasis

LANE="SYNTHETIC_ONLY_NOT_PRODUCTION"

def _utc(t):
    t=pd.Timestamp(t)
    if pd.isna(t) or t.tz is None:raise ValueError("TARIFF_TIMEZONE_REQUIRED")
    return t.tz_convert("UTC")

def _numeric(x):
    return type(x) in (float,int) and math.isfinite(x) and x>=0

def _eq(a,b):
    return _numeric(a) and _numeric(b) and math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10)

def _hash(obj):
    return sha256(json.dumps(obj,sort_keys=True,default=str,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def audit_toy_tariff(basis,quote_frame,instrument_id,direction,reference_at,current_at,*,commission=.005,slippage=.005):
    """Verify separately the deterministic tariff and exact two-sided quotes.

    The reference/current timestamps must be distinct or identical known
    quote records. A causal receipt hashes only the prefix through current;
    tape completeness is a separate independent calendar/tape audit.
    """
    out={"lane":LANE,"verified":False,"production_entitlement":False,
         "status":"BLOCKED","reasons":[]}
    try:
        if not isinstance(instrument_id,str) or not instrument_id.startswith("SYNTHETIC_"):
            raise ValueError("NOT_SYNTHETIC_INSTRUMENT")
        if direction not in ("long","short") or not all(_numeric(x) for x in (commission,slippage)):
            raise ValueError("INVALID_TARIFF_CONTRACT")
        sides=("ask","bid") if direction=="long" else ("bid","ask")
        if not isinstance(basis,CostBasis) or (basis.instrument_id,basis.direction,basis.source,basis.evidence_kind,basis.unit)!=(instrument_id,direction,"SYNTHETIC_TARIFF","SYNTHETIC","PRICE_PER_UNIT"):
            raise ValueError("TARIFF_SCOPE_OR_PROVENANCE_MISMATCH")
        if (basis.entry_side,basis.exit_side)!=sides or basis.spread_embedded is not True:
            raise ValueError("TARIFF_EXECUTION_SIDE_OR_SPREAD_MISMATCH")
        expected={"spread":(0.,0.,"APPLICABLE"),"commission":(commission,commission,"APPLICABLE"),
                  "slippage":(slippage,slippage,"APPLICABLE"),
                  **{k:(0.,0.,"NOT_APPLICABLE") for k in ("financing","overnight","tax")}}
        if set(basis.components)!=set(expected):raise ValueError("TARIFF_COMPONENTS_INCOMPLETE")
        for k,(w,l,app) in expected.items():
            c=basis.components[k]
            if not (_eq(c.win,w) and _eq(c.loss,l) and c.applicability==app and isinstance(c.evidence,str) and c.evidence.strip()):
                raise ValueError("TARIFF_COMPONENT_MISMATCH:"+k)
        if not isinstance(quote_frame.index,pd.DatetimeIndex) or quote_frame.index.tz is None or not quote_frame.index.is_unique or not quote_frame.index.is_monotonic_increasing:
            raise ValueError("TARIFF_QUOTE_INDEX_INVALID")
        ref,cur=_utc(reference_at),_utc(current_at)
        if ref>cur:raise ValueError("TARIFF_REFERENCE_AFTER_CURRENT")
        q=quote_frame.loc[quote_frame.index<=cur]
        if q.empty or _utc(q.index[-1])!=cur or ref not in q.index or not q["lane"].eq(LANE).all():
            raise ValueError("TARIFF_EXACT_QUOTE_ENDPOINTS_OR_LANE_MISSING")
        rows=[]
        for t in (ref,cur):
            b,a=map(float,q.loc[t,["bid","ask"]])
            if not (_numeric(b) and _numeric(a) and 0<b<a and _eq(a-b,basis.observed_spread)):
                raise ValueError("TARIFF_SPREAD_ENDPOINT_MISMATCH")
            rows.append([t.isoformat(),b.hex(),a.hex()])
        payload={"instrument_id":instrument_id,"direction":direction,"sides":sides,
                 "quote_endpoints":rows,"tariff":asdict(basis),"contract":expected}
        out.update(verified=True,status="VERIFIED_SYNTHETIC_TARIFF_ONLY",sha256=_hash(payload),
                   win=commission+slippage,loss=commission+slippage,
                   reference_at=ref.isoformat(),current_at=cur.isoformat(),
                   entry_side=sides[0],exit_side=sides[1],spread_embedded=True)
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
        out["reasons"].append(str(exc))
    return out
