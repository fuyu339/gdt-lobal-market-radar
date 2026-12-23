from __future__ import annotations

import math
from statistics import mean
from typing import Iterable
import numpy as np


def _number(x):
    if x is None:
        return None
    try:
        value=float(x)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def moving_block_ci(values: Iterable[float], *, block_size=10, repetitions=2000, seed=42):
    """Non-circular moving-block bootstrap of a chronologically ordered R series.

    Not applicable to pooled cross-asset trades: this implementation preserves
    consecutive trades within one asset/model, not calendar-aligned dependence.
    Suppress CI if fewer than 20 trades or fewer than two complete blocks.
    """
    a=np.asarray(list(values),dtype=float)
    n=len(a)
    if block_size<=0 or repetitions<2000:
        raise ValueError("positive block_size and at least 2000 repetitions required")
    if n < max(20, 2*block_size) or not np.isfinite(a).all():
        return None
    rng=np.random.default_rng(seed)
    blocks=(n+block_size-1)//block_size
    starts=rng.integers(0,n-block_size+1,size=(repetitions,blocks))
    draws=(starts[:,:,None]+np.arange(block_size)[None,None,:]).reshape(repetitions,-1)[:,:n]
    expected=a[draws].mean(axis=1)
    return {"lower":float(np.quantile(expected,.025)), "upper":float(np.quantile(expected,.975)),
            "block_size":block_size,"repetitions":repetitions,"seed":seed,
            "method":"moving_block_chronological_single_asset_trade_R"}


def trade_metrics(trades: Iterable[dict], *, signals: int | None=None,
                  eligible: int | None=None, orders: int | None=None,
                  observation_bars: int | None=None, years: float | None=None,
                  filled: int | None=None,
                  bootstrap=True):
    """Each dict must be a closed trade, ordered by exit. None is unknown, not zero."""
    rows=list(trades)
    rs=[]
    for row in rows:
        r=_number(row.get("result_r"))
        if r is None:
            raise ValueError("closed trade without finite net result_r")
        rs.append(r)
    n=len(rs)
    wins=[r for r in rs if r>0]
    losses=[r for r in rs if r<0]
    zeros=n-len(wins)-len(losses)
    total=sum(rs)
    equity=0.0
    peak=0.0
    drawdown=0.0
    longest=loss_run=0
    for r in rs:
        equity+=r
        peak=max(peak,equity)
        drawdown=max(drawdown,peak-equity)
        loss_run=loss_run+1 if r<0 else 0
        longest=max(longest,loss_run)
    def avgfield(name):
        numbers=[_number(x.get(name)) for x in rows]
        return mean(numbers) if numbers and all(x is not None for x in numbers) else None
    exposed=set()
    valid_exposure=observation_bars is not None and observation_bars>0
    for row in rows:
        start,end=row.get("entry_index"),row.get("exit_index")
        if isinstance(start,int) and isinstance(end,int) and end>=start:
            exposed.update(range(start,end+1))
        else:
            valid_exposure=False
    return {
        "raw_signals":signals, "eligible_signals":eligible, "orders":orders,
        "closed_trade_count":n, "filled_trade_count":filled if filled is not None else n,
        "fill_rate":(filled if filled is not None else n)/orders if orders else None,
        "annual_trade_frequency":n/years if years and years>0 else None,
        "win_count":len(wins),"loss_count":len(losses),"breakeven_count":zeros,
        "win_rate":len(wins)/n if n else None,
        "avg_win_r":mean(wins) if wins else None,
        "avg_loss_r":-mean(losses) if losses else None,
        "expectancy_r":total/n if n else None,
        "signal_expectancy_r":total/signals if signals else None,
        "cumulative_r":total, "profit_factor":sum(wins)/(-sum(losses)) if losses else None,
        "profit_factor_note":"undefined_no_losses" if not losses else None,
        "max_realized_drawdown_r":drawdown,
        "max_consecutive_losses":longest,
        "avg_holding_bars":avgfield("holding_bars"),
        "mean_mae_r":avgfield("mae_r"), "mean_mfe_r":avgfield("mfe_r"),
        "closed_trade_bar_exposure_ratio":len(exposed)/observation_bars if valid_exposure else None,
        "expectancy_95ci":moving_block_ci(rs) if bootstrap else None
    }
