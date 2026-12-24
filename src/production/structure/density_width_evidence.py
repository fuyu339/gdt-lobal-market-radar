"""Independent original density grid span versus represented fusion envelope.

Diagnostic receipt only. Neither exact 4-bin width nor an endpoint rounding
discrepancy authorizes directional role, fusion, or removal from influence.
"""
from fractions import Fraction
from hashlib import sha256
import json,math

REASON="DENSITY_FORMATION_GRID_VALID_REPRESENTED_ENVELOPE_OVERWIDTH_UNRESOLVED"

def _digest(x):
    return sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def density_grid_width_witness(frame,z,anchors,arrays,*,prefix_sha256,raw_digest):
    """Use independent source close/ATR arrays, exact represented grid products.
    No approximate geometry matching and no new tolerance.
    """
    try:
        k=len(frame)-1;h,l,c,a=arrays
        if (k<19 or z.timeframe not in ("MN","W1","D1","H4") or z.kind!="unknown"
            or z.evidence_types!=("density",) or z.confirmed_idx!=k or z.created_idx!=k
            or tuple(frame.index[i] for i in anchors)!=tuple(z.anchor_dates)):return None
        atr=float(a[k]);quarter=.25*atr
        if not math.isfinite(quarter) or quarter<=0:return None
        bins=[math.floor(float(v)/quarter) for v in c[k-19:k+1]]
        matches=[]
        for b in sorted(set(bins)):
            hits=tuple(k-19+j for j,v in enumerate(bins) if b<=v<=b+3)
            occupied=sorted({bins[j-(k-19)] for j in hits})
            if len(hits)<6 or occupied!=list(range(occupied[0],occupied[-1]+1)):continue
            lo,hi=occupied[0]*quarter,(occupied[-1]+1)*quarter
            if hits==tuple(anchors) and (lo,hi)==(z.zone_lower,z.zone_upper):
                matches.append((occupied[0],occupied[-1]+1,lo,hi))
        if len(matches)!=1:return None
        lowbin,highbin,lo,hi=matches[0]
        exact_grid=(highbin-lowbin)*Fraction.from_float(quarter)
        represented=Fraction.from_float(float(hi))-Fraction.from_float(float(lo))
        cap=Fraction.from_float(atr)
        payload={"status":"EXACT_SOURCE_DENSITY_GRID_WIDTH_DIAGNOSTIC_ONLY","timeframe":z.timeframe,"zone_id":z.zone_id,
            "source_prefix_sha256":prefix_sha256,"raw_digest":raw_digest,"low_bin":lowbin,"high_bin_exclusive":highbin,
            "atr_hex":atr.hex(),"quarter_atr_hex":quarter.hex(),"lower_hex":float(lo).hex(),"upper_hex":float(hi).hex(),
            "grid_width_at_most_ATR":exact_grid<=cap,"grid_width_equals_ATR":exact_grid==cap,
            "represented_width_at_most_ATR":represented<=cap,"formal_role_eligible":False,"formal_exclusion_verified":False}
        return {**payload,"proof_sha256":_digest(payload)}
    except (TypeError,ValueError,IndexError,OverflowError,AttributeError):
        return None

def density_grid_representation_discrepancy(receipt,atr):
    """Internal integrity/arithmetic check, not independent source authority.
    Used only to choose a diagnostic reason after an overwidth gate fails.
    """
    try:
        p=receipt["density_grid_width_witness"]
        if (receipt["method"]!="density" or receipt["disposition"]!="VERIFIED_AUXILIARY"
            or receipt["basis"]!="AUDITED_HISTORICAL_DENSITY_BOTH_ROLES"
            or p["status"]!="EXACT_SOURCE_DENSITY_GRID_WIDTH_DIAGNOSTIC_ONLY"
            or p["proof_sha256"]!=_digest({k:v for k,v in p.items() if k!="proof_sha256"})
            or (p["timeframe"],p["zone_id"],p["raw_digest"])!=(receipt["timeframe"],receipt["zone_id"],receipt["raw_digest"])
            or p["formal_role_eligible"] is not False or p["formal_exclusion_verified"] is not False):return False
        a=float(atr);quarter=.25*a;lo,hi=map(float,receipt["geometry"]);b,c=p["low_bin"],p["high_bin_exclusive"]
        if (type(b) is not int or type(c) is not int or not 1<=c-b<=4
            or p["atr_hex"]!=a.hex() or p["quarter_atr_hex"]!=quarter.hex()
            or p["lower_hex"]!=lo.hex() or p["upper_hex"]!=hi.hex()
            or (b*quarter,c*quarter)!=(lo,hi)):return False
        width=(c-b)*Fraction.from_float(quarter);cap=Fraction.from_float(a)
        represented=Fraction.from_float(hi)-Fraction.from_float(lo)
        return (width<=cap<represented
                and p["grid_width_at_most_ATR"] is True and p["grid_width_equals_ATR"] is (width==cap)
                and p["represented_width_at_most_ATR"] is False)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return False
