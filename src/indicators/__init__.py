"""Causal OHLC indicators for v4.2-V, specification chapter 9.

All output values are indexed by the input bar's close. Signal-time ATR
thresholds must use the explicitly shifted atr14_prev or atr20_prev,
not the ATR of the signal bar. No backwards filling is performed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

__all__ = ["true_range", "wilder_smooth", "compute_indicators"]


def _check_frame(frame: pd.DataFrame) -> None:
    missing = {"open", "high", "low", "close"} - set(frame.columns)
    if missing:
        raise ValueError(f"Missing OHLC columns: {sorted(missing)}")
    if not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        raise ValueError("OHLC index must be chronological and unique")
    if "is_closed" in frame and not frame["is_closed"].eq(True).fillna(False).all():
        raise ValueError("Unclosed bars are not allowed in formal indicators")


def _numeric(series: pd.Series) -> pd.Series:
    """Preserve non-finite or non-numeric inputs as missing; never impute."""
    values = pd.to_numeric(series, errors="coerce").astype(float)
    return values.where(np.isfinite(values))


def true_range(frame: pd.DataFrame) -> pd.Series:
    """TR[t] uses current H/L and previous close, or H-L on the first bar.

    Later bars without a valid preceding close return missing; gaps are
    not silently bridged. Data validation precedes indicator calculation.
    """
    _check_frame(frame)
    high, low, close = (_numeric(frame[c]) for c in ("high", "low", "close"))
    prev = close.shift(1)
    raw = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1)
    tr = raw.max(axis=1, skipna=False)
    if len(tr):
        tr.iloc[0] = high.iloc[0] - low.iloc[0]
    return tr.where(high.ge(low)).rename("tr")


def wilder_smooth(series: pd.Series, period: int = 14) -> pd.Series:
    """Wilder mean: initial arithmetic mean of n consecutive observations.

    Subsequently S[t]=((n-1)*S[t-1]+x[t])/n. A missing observation resets
    the seed; no information from future observations is used.
    """
    if not isinstance(period, (int, np.integer)) or period < 1:
        raise ValueError("period must be a positive integer")
    values = _numeric(series).to_numpy()
    result = np.full(len(values), np.nan)
    seed = []
    previous = np.nan
    for i, value in enumerate(values):
        if not np.isfinite(value):
            seed = []
            previous = np.nan
            continue
        if not np.isfinite(previous):
            seed.append(value)
            if len(seed) == period:
                previous = float(np.mean(seed))
                result[i] = previous
                seed = []
        else:
            previous = ((period - 1) * previous + value) / period
            result[i] = previous
    return pd.Series(result, index=series.index, name=series.name)


def compute_indicators(frame: pd.DataFrame, adx_period: int = 14) -> pd.DataFrame:
    """Return TR, SMA ATR14/20 and lagged ATRs, Wilder DI/DX/ADX.

    For DI, the first bar has no preceding bar and hence no directional
    observation; the first valid smoothed DM is at bar index adx_period.
    The same observation window is used for smoothed TR in DI. Zero
    denominators produce NaN (specification 9.3) rather than false ADX=0.
    """
    _check_frame(frame)
    if not isinstance(adx_period, (int, np.integer)) or adx_period < 1:
        raise ValueError("adx_period must be a positive integer")
    tr = true_range(frame)
    high, low = (_numeric(frame[c]) for c in ("high", "low"))
    up = high.diff()
    down = -low.diff()
    valid_dm = up.notna() & down.notna() & tr.notna()
    plus_dm = up.where((up > down) & (up > 0), 0.0).where(valid_dm)
    minus_dm = down.where((down > up) & (down > 0), 0.0).where(valid_dm)
    sm_tr = wilder_smooth(tr.where(valid_dm), adx_period)
    sm_plus = wilder_smooth(plus_dm, adx_period)
    sm_minus = wilder_smooth(minus_dm, adx_period)
    denominator = sm_tr.where(sm_tr > 0)
    plus_di = 100.0 * sm_plus / denominator
    minus_di = 100.0 * sm_minus / denominator
    di_sum = plus_di + minus_di
    dx = 100.0 * (plus_di - minus_di).abs() / di_sum.where(di_sum > 0)
    atr14 = tr.rolling(window=14, min_periods=14).mean()
    atr20 = tr.rolling(window=20, min_periods=20).mean()
    return pd.DataFrame(
        {
            "tr": tr,
            "atr14": atr14,
            "atr20": atr20,
            "atr14_prev": atr14.shift(1),
            "atr20_prev": atr20.shift(1),
            "plus_di": plus_di,
            "minus_di": minus_di,
            "dx": dx,
            "adx": wilder_smooth(dx, adx_period),
        },
        index=frame.index,
    )
