"""Completed synthetic weekly start/end context parity; no score authority."""
from .hybrid_math import _partial_R
from math import isfinite

def completed_context(frame,points,atr,derived_frame,derived_points,derived_atr):
    """Recompute common R only once per exact source prefix/clock view."""
    def material(f,p,a):
        close=float(f.close.iloc[-1])
        if not all(isfinite(v) and v>0 for v in (close,a)):return None
        r=_partial_R(f,p,a)
        return close,a,{k:r[k] for k in ('R_structure','R_slope','R_retracement')}
    start=material(frame,points,atr)
    end=material(derived_frame,derived_points,derived_atr)
    if start is None or start!=end:return None
    return start

