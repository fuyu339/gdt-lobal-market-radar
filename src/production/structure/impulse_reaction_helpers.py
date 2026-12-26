"""Exact extracted pure impulse knowledge-time helpers for public core.
No fusion, formal role, actual source, or private proof authority.
"""
from .fusion_audit import _stamp

def _impulse_completion_admitted_for_influence(receipt):
    """Internal consistency of recomputed reviewer receipt, not a role grant."""
    try:
        from .section_12_4_completion import completion_receipt_hash_bound
        proof=receipt["impulse_completion"]
        return (completion_receipt_hash_bound(proof)
                and proof["status"]=="COMPLETION_PROVED_RESEARCH_ONLY"
                and proof["completion_admits_independent_position_audit"] is True
                and proof["raw_zone_id"]==receipt["zone_id"]
                and proof["timeframe"]==receipt["timeframe"]
                and tuple(proof["geometry"])==tuple(receipt["geometry"])
                and _stamp(proof["threshold_market_at"])==_stamp(receipt["raw_confirmed_at"])
                and (receipt.get("clock_scope") is None
                     or (proof["lane"]=="SYNTHETIC_ONLY" and str(proof["instrument_id"]).startswith("SYNTHETIC_"))
                     or proof["completion_actual_known_at"] is not None))
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ImportError):
        return False


def _impulse_reaction_known_time(receipt,frame,raw,*,actual=False):
    """A completed impulse only admits independently later reaction evidence.

    The raw identity remains threshold-time. A completion receipt must originate
    in the freshly recomputed independent reviewer, not a caller's display
    score. The helper itself cannot grant a valid role or formal permission.
    """
    try:
        if not _impulse_completion_admitted_for_influence(receipt):return None
        proof=receipt["impulse_completion"]
        i,k=proof["origin_index"],proof["completion_index"]
        if (type(i) is not int or type(k) is not int or not i<raw.created_idx<k<len(frame)
                or proof["threshold_index"]!=raw.created_idx or proof["raw_zone_id"]!=raw.zone_id
                or _stamp(proof["origin_market_at"])!=_stamp(raw.anchor_dates[0])
                or _stamp(proof["origin_market_at"])!=_stamp(frame.index[i])
                or tuple(proof["geometry"])!=(raw.zone_lower,raw.zone_upper)
                or not frame.instrument_id.eq(proof["instrument_id"]).all()
                or not frame.source_id.eq(proof["source_id"]).all()):
            return None
        market=_stamp(proof["completion_market_at"])
        if market!=_stamp(frame.index[k]):return None
        known=proof["completion_actual_known_at"] if actual else proof["completion_research_known_at"]
        if known is None:return None
        known=_stamp(known)
        available=proof["completion_source_available_at"]
        if known<market or known>_stamp(frame.index[-1]):return None
        if available is not None and not market<=_stamp(available)<=known:return None
        if available is None and (actual or proof["lane"]!="AUTHORIZED_DEVELOPMENT_RECONSTRUCTION"):return None
        return (k,known)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError):
        return None


def _impulse_anchor_after_known(frame,i,bound):
    # OHLC touch within a candle may precede its close: only accept the
    # whole reaction anchor candle starting after source/knowledge availability.
    k,known=bound
    if i<=k or i<1:return False
    start=frame.iloc[i].get("bar_start",frame.index[i-1])
    return _stamp(start)>=known


