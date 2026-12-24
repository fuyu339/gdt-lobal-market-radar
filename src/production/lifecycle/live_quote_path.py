"""Shared source-bound live quote suffix: technical terminal evidence only."""
from dataclasses import dataclass
from typing import Any
from hashlib import sha256
from math import isfinite
import json
import pandas as pd


@dataclass(frozen=True)
class VerifiedLiveQuotePath:
    source:str
    known_from:Any
    cutoff:Any
    rows:tuple[tuple[str,float,float], ...]  # UTC time, bid, ask
    evidence_sha256:str


def live_quote_path_digest(source,known_from,cutoff,rows):
    return sha256(json.dumps([source,str(known_from),str(cutoff),rows],
                  separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def _ts(value):
    try:
        t=pd.Timestamp(value)
        return None if pd.isna(t) or t.tz is None else t
    except (TypeError,ValueError):return None


def review_live_quote_path(tape,*,direction,stop,target,source,ref_source,ref_at,ref_price,current_at,
                           current_bid,current_ask,last_completed,known_not_before,cutoff):
    """First definite boundary in chronological verified suffix, never a fill.

    A missing optional tape cannot create evidence. A supplied but malformed
    tape or straddled spread is explicitly unknown, not favorable ordering.
    Completed-bar lifecycle belongs to the strategy consumer and precedes this.
    """
    if tape is None:return None
    def unknown(reason,at=None):return "PATH_UNKNOWN",reason,at
    try:
        if not isinstance(tape,VerifiedLiveQuotePath):return unknown("LIVE_QUOTE_PATH_EVIDENCE_INVALID")
        start,actual_end,known_cut=map(_ts,(tape.known_from,current_at,tape.cutoff))
        st,last,cut,ref_at=map(_ts,(known_not_before,last_completed,cutoff,ref_at))
        if (None in (start,actual_end,known_cut,st,last,cut,ref_at) or direction not in {"long","short"}
                or not max(last,st)<=start<=actual_end<=known_cut==cut
                or not tape.source or tape.source!=source or tape.source!=ref_source
                or not tape.rows or tape.evidence_sha256!=live_quote_path_digest(tape.source,tape.known_from,tape.cutoff,tape.rows)
                or not all(isfinite(float(x)) and float(x)>0 for x in (stop,target,ref_price,current_bid,current_ask))
                or not (stop<target if direction=="long" else target<stop)
                or current_bid>current_ask or not st<ref_at<=actual_end):
            return unknown("LIVE_QUOTE_PATH_IDENTITY_OR_CUTOFF_UNVERIFIED")
        parsed=[];previous=start
        for t,bid,ask in tape.rows:
            t=_ts(t)
            if t is None or not previous<t<=actual_end or not (isfinite(float(bid)) and isfinite(float(ask)) and 0<bid<=ask):
                return unknown("LIVE_QUOTE_PATH_CHRONOLOGY_OR_PRICE_UNVERIFIED")
            previous=t;parsed.append((t,bid,ask))
        if parsed[-1]!=(actual_end,current_bid,current_ask):return unknown("LIVE_QUOTE_PATH_CURRENT_ENDPOINT_MISMATCH")
        if ref_at>start and not any(t==ref_at and (ask if direction=="long" else bid)==ref_price for t,bid,ask in parsed):
            return unknown("LIVE_QUOTE_PATH_REFERENCE_ENDPOINT_MISSING")
        for t,bid,ask in parsed:
            if direction=="long":
                st,st_possible=ask<=stop,bid<=stop; tg,tg_possible=bid>=target,ask>=target
            else:
                st,st_possible=bid>=stop,ask>=stop; tg,tg_possible=ask<=target,bid<=target
            if (st_possible and tg_possible or st_possible and not st or tg_possible and not tg):
                return unknown("LIVE_QUOTE_BOUNDARY_SIDE_OR_ORDER_UNKNOWN",t)
            if st:return "INVALID","VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED",t
            if tg:return ("MISSED" if t<=ref_at else "COMPLETED"),"VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED",t
        return None
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return unknown("LIVE_QUOTE_PATH_EVIDENCE_INVALID")
