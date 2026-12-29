"""v4.2 §29.8 research-only round-trip estimates for configured assets.

A headline estimate cannot supply the six actual cost components. It never
produces a CostBasis, actual spread, permission, order, or formal eligibility.
A real execution side already embedding spread must not be combined with
this undivided estimate (it includes potentially overlapping costs).
"""
from decimal import Decimal, InvalidOperation
from math import isfinite

def _positive(value):
    if type(value) not in (int,float) or not isfinite(value) or value<=0:
        raise ValueError("POSITIVE_FINITE_PRICE_OR_PIP_REQUIRED")
    return Decimal(str(value))

def estimate_round_trip(instrument,entry_price,*,pip_size=None,price_basis):
    """Derive the literal original-table estimate, never an actual cost.

    For FX, the price-unit pip size must be supplied; tick size or a symbol
    string is not evidence. For reserve assets use the separate reserve rule.
    Price basis is an explicit research proxy without embedded spread.
    """
    out={"status":"NOT_RUN","formal_eligible":False,"actual_rr_net":None,
         "actual_cost_verified":False,"cost_status":"ESTIMATED_ONLY","reasons":[]}
    try:
        if price_basis not in ("SINGLE_PRICE_RESEARCH_PROXY","OBSERVED_BID_RESEARCH_PROXY"):
            raise ValueError("UNDIVIDED_COST_ESTIMATE_REQUIRES_NON_EMBEDDED_PRICE_PROXY")
        p=_positive(entry_price)
        pool,asset,category=(instrument[k] for k in ("pool","asset_class","category"))
        iid=instrument["instrument_id"]
        if not isinstance(iid,str) or not iid:
            raise ValueError("INSTRUMENT_ID_REQUIRED")
        if instrument.get("allowed_direction")=="STRUCTURE_ONLY" or asset=="YIELD" or pool not in ("global","etf","reserve"):
            raise ValueError("NON_EXECUTION_OR_UNSUPPORTED_ASSET")
        if pool=="reserve" and asset in ("INDEX","FUTURE"):
            kind,number,unit="RESERVE","0.001","ENTRY_FRACTION"
        elif pool=="etf" and asset=="ETF":
            kind,number,unit="ETF","0.001","ENTRY_FRACTION"
        elif pool=="global" and asset=="FX" and category in ("fx_direct","fx_cross"):
            kind,number,unit=("FX_DIRECT","2","PIP") if category=="fx_direct" else ("FX_CROSS","4","PIP")
        elif pool=="global" and asset=="METAL_SPOT" and category=="commodity":
            kind,number,unit="PRECIOUS_METAL","0.0005","ENTRY_FRACTION"
        elif pool=="global" and asset=="FUTURE" and category=="commodity":
            kind,number,unit="COMMODITY","0.001","ENTRY_FRACTION"
        elif pool=="global" and asset=="CRYPTO_SPOT" and category=="crypto":
            kind,number,unit="CRYPTO","0.002","ENTRY_FRACTION"
        else:
            raise ValueError("UNSUPPORTED_OR_INCONSISTENT_ASSET_CLASS")
        if unit=="PIP":
            amount=Decimal(number)*_positive(pip_size)
        else:
            if pip_size is not None:raise ValueError("PIP_NOT_APPLICABLE_TO_ASSET")
            amount=Decimal(number)*p
        out.update(status="RESEARCH_ESTIMATE",instrument_id=iid,asset_cost_class=kind,
                   literal=number,literal_unit=unit,round_trip_price_per_unit=float(amount),
                   estimated_win=float(amount),estimated_loss=float(amount),price_basis=price_basis,
                   source="v4.2-original-29.8",actual_cost_basis=None)
    except (ValueError,KeyError,TypeError,InvalidOperation,OverflowError) as exc:
        out["reasons"].append(str(exc))
    return out
