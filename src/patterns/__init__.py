"""Strict price-action patterns from v4.2-V §11; completed OHLC only."""
from math import isfinite
from decimal import Decimal
from typing import Mapping


def valid_bar(row: Mapping) -> bool:
    try:
        o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
        if not all(isfinite(v) and v > 0 for v in (o,h,l,c)):
            return False
        if "is_closed" in row:
            flag = row["is_closed"]
            if flag not in (True, 1):
                return False
        return l <= min(o,c) <= max(o,c) <= h
    except (KeyError, TypeError, ValueError):
        return False


def pinbar(row: Mapping, direction: str) -> bool:
    """Main wick strictly > 2/3 range, opposite wick <= 20% range."""
    if not valid_bar(row):
        return False
    o,h,l,c = (Decimal(str(row[k])) for k in ("open","high","low","close"))
    f=h-l
    if f<=0:
        return False
    upper = h - max(o,c)
    lower = min(o,c) - l
    if direction == "long":
        return 3*lower > 2*f and 5*upper <= f
    if direction == "short":
        return 3*upper > 2*f and 5*lower <= f
    raise ValueError("direction must be long or short")


def engulfing(previous: Mapping, current: Mapping, direction: str) -> bool:
    """Opposing candle colors; current body covers prior body, one strict edge."""
    if not valid_bar(previous) or not valid_bar(current):
        return False
    po, pc = float(previous["open"]), float(previous["close"])
    o, c = float(current["open"]), float(current["close"])
    if direction == "long":
        return po > pc and c > o and o <= pc and c >= po and (o < pc or c > po)
    if direction == "short":
        return po < pc and c < o and o >= pc and c <= po and (o > pc or c < po)
    raise ValueError("direction must be long or short")
