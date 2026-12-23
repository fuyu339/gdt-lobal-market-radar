"""Legacy Dukascopy D1 candle decoder (experimental, not source-approved)."""
from __future__ import annotations
import calendar, lzma, math, struct
from datetime import datetime, timedelta, timezone, date

RECORD = struct.Struct(">IIIIIf")  # seconds since Jan 1 UTC, open, close, low, high, bid volume


def decode_daily(blob: bytes, instrument: dict, year: int,
                 retrieved_at: datetime, start: date, until: date,
                 *, cutoff_utc: datetime) -> list[dict]:
    """Decode and range-check the legacy year file; retain suspect OHLC for audit.

    Provider docs establish its older D1 aggregation used UTC day. Exact legacy
    binary offsets/order and scale must still be validated independently.
    """
    raw=lzma.decompress(blob, format=lzma.FORMAT_AUTO, memlimit=32*1024*1024)
    if not raw or len(raw)%RECORD.size:
        raise ValueError("invalid D1 legacy record length")
    if len(raw)//RECORD.size > (366 if calendar.isleap(year) else 365):
        raise ValueError("too many D1 records")
    origin=datetime(year,1,1,tzinfo=timezone.utc)
    result=[]
    scale=instrument["price_scale"]
    if not (scale>0): raise ValueError("unknown scale")
    for offset, o,c,l,h,v in RECORD.iter_unpack(raw):
        if offset%86400 or offset//86400 >= (366 if calendar.isleap(year) else 365):
            raise ValueError("non-daily or out-of-year offset")
        stamp=origin+timedelta(seconds=offset)
        d=stamp.date()
        if not start <= d <= until: continue
        end=stamp+timedelta(days=1)
        vals={
            "instrument_id":instrument["instrument_id"],"source_id":"dukascopy_bid_d1",
            "timeframe":"D1","bar_start":stamp.isoformat(),"bar_end":end.isoformat(),
            "trade_date":d.isoformat(),"timezone":"UTC",
            "open":o/scale,"high":h/scale,"low":l/scale,"close":c/scale,
            "volume":float(v) if math.isfinite(v) else None,"turnover":None,
            "bid_ask_type":"BID","tick_size":instrument.get("tick_size"),
            "adjustment_type":"NONE","adjustment_factor":None,
            "retrieved_at":retrieved_at.isoformat(),"is_closed":int(end<=cutoff_utc),"revision":0
        }
        result.append(vals)
    return result
