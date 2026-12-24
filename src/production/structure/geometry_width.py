"""Exact represented-price span comparison for the original 1ATR cap.

No tolerance: rounded binary64 subtraction is sufficient when it differs
from the representable ATR. Equality is ambiguous and is resolved using
integer ratios of the actual inputs. This does NOT change the price grid
or interpret a density's mathematical bin span as represented boundaries.
"""
from fractions import Fraction
import math

def represented_span_within(lower,upper,atr):
    try:lo,hi,a=map(float,(lower,upper,atr))
    except (TypeError,ValueError,OverflowError):return False
    if not all(map(math.isfinite,(lo,hi,a))) or hi<lo or a<=0:
        return False
    span=hi-lo
    if span!=a:return span<a
    return Fraction.from_float(hi)-Fraction.from_float(lo)<=Fraction.from_float(a)
