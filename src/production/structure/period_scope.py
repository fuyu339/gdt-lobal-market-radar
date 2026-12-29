"""Canonical independent-review period scope, not a source or rights grant."""
from pathlib import Path
import json
FOUR=("MN","W1","D1","H4")
ETF=("MN","W1","D1")
ROOT=Path(__file__).resolve().parents[3]

def configured_etf_scope(instrument_id):
    """Exact original configured domestic ETF only; never arbitrary D1-only FX.

    Reading canonical configuration is intentional: callers cannot claim an
    ETF class or customize required periods. The proof component can consume
    this scope without saying that today's provider or actual ETF data passed.
    """
    if not isinstance(instrument_id,str) or not instrument_id.startswith("A"):return None
    config=json.loads((ROOT/"config/production_instruments.json").read_bytes())["instruments"]
    rows=[a for a in config if a["instrument_id"]==instrument_id]
    if len(rows)!=1:return None
    a=rows[0]
    if (a["pool"]!="etf" or a["asset_class"]!="ETF" or a["timezone"]!="Asia/Shanghai" or a["exchange"] not in ("SSE","SZSE")
            or tuple(a["required_structure"])!=ETF or tuple(a["required_execution"])!=("D1",)):
        return None
    return a

def review_periods(instrument_id,supplied):
    """Preserve complete prior four-period non-ETF/synthetic scope."""
    periods=ETF if configured_etf_scope(instrument_id) is not None else FOUR
    if set(supplied)!=set(periods):
        raise ValueError("EXACT_CONFIGURED_ETF_THREE_PERIODS_REQUIRED" if periods==ETF else "exact four instrument periods required")
    return periods

def detector_scope_matches(detected,periods,method_receipts=None):
    """Automatic always has four output keys, but omitted ETF H4 must be empty.

    It is not a fictitious evaluated H4 or a fourth method ledger; independent
    audits below cover the exact supplied/configured periods only.
    """
    if set(periods)==set(FOUR) and method_receipts is not None:
        return method_receipts==detected.get("method_reviews")
    if set(detected.get("raw_method_evidence") or {})!=set(FOUR):return False
    if set(detected.get("zones") or {})!=set(FOUR) or set(detected.get("method_reviews") or {})!=set(FOUR):return False
    for t in set(FOUR)-set(periods):
        if any(detected["raw_method_evidence"][t].values()) or detected["zones"][t]:return False
        m=detected["method_reviews"][t]
        if not m or any(v.get("status")!="UNKNOWN" or v.get("independently_verified") is not False
                        or tuple(v.get("reasons",()))!=("INSUFFICIENT_HISTORY",) for v in m.values()):return False
    if method_receipts is not None:
        if set(method_receipts)!=set(periods) or any(method_receipts[t]!=detected["method_reviews"][t] for t in periods):return False
    return True
