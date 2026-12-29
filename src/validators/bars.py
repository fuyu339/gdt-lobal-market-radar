"""Deterministic validation of daily market bars; no price imputation."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
import math


def parse_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("naive timestamp")
    return dt.astimezone(timezone.utc)


def weekdays(start: date, until: date) -> set[str]:
    """Screen only, NEVER a substitute for an official trading calendar."""
    return {(start + timedelta(days=i)).isoformat()
            for i in range((until - start).days + 1)
            if (start + timedelta(days=i)).weekday() < 5}


def inspect_bars(rows: list[dict], as_of: datetime,
                 expected_dates: set[str] | None = None) -> tuple[list[dict], list[dict], dict]:
    """Return structurally valid bars, rejected rows, and audit indicators.

    No missing/suspicious price is synthesized. A suspicious jump is reported,
    not removed. Eligibility for research is a separate dataset-level gate.
    """
    counts = Counter((r["trade_date"], r["timeframe"]) for r in rows)
    good, bad = [], []
    prev_date = None
    chronological = True
    for bar in rows:
        reason = []
        dt = bar["trade_date"]
        if prev_date and dt < prev_date:
            chronological = False
        prev_date = dt
        try:
            if counts[(dt, bar["timeframe"])] > 1:
                reason.append("duplicate_session")
            if (bar.get("bar_start") is None or bar.get("bar_end") is None
                    or not bar.get("timezone")):
                reason.append("unknown_bar_boundary")
            else:
                start, end = parse_utc(bar["bar_start"]), parse_utc(bar["bar_end"])
                if start >= end:
                    reason.append("invalid_boundary")
                if end > as_of:
                    reason.append("unclosed_as_of")
            if bar.get("is_closed") != 1:
                reason.append("not_closed")
            vals = [float(bar[x]) for x in ("open", "high", "low", "close")]
            o, h, l, c = vals
            if not all(math.isfinite(v) and v > 0 for v in vals):
                reason.append("nonfinite_or_nonpositive_price")
            elif not (l <= min(o,c) and h >= max(o,c) and h >= l):
                reason.append("invalid_ohlc")
            # Provider day files may include empty, weekend, or holiday buckets.
            # Zero-volume flat price with no activity is not a tradable bar.
            if bar.get("volume") is not None:
                vol = float(bar["volume"])
                if not math.isfinite(vol) or vol < 0:
                    reason.append("invalid_volume")
                if vol == 0 and o == h == l == c:
                    reason.append("empty_flat_zero_volume")
            if bar.get("adjustment_factor") is not None and bar["adjustment_factor"] <= 0:
                reason.append("invalid_adjustment_factor")
        except (TypeError, ValueError, KeyError, OverflowError):
            reason.append("malformed_bar")
        (bad if reason else good).append(dict(bar, validation_reasons=reason))
    good.sort(key=lambda r: r["trade_date"])
    actual_dates = {r["trade_date"] for r in good}
    missing = sorted(expected_dates - actual_dates) if expected_dates is not None else []
    unexpected = sorted(actual_dates - expected_dates) if expected_dates is not None else []
    jumps = []
    for a,b in zip(good,good[1:]):
        if abs(b["close"]/a["close"] - 1) > 0.15:
            jumps.append({"trade_date": b["trade_date"], "type":"close_change_gt_15pct"})
    return good,bad,{
        "candidate_count":len(rows), "valid_count":len(good),
        "rejected_count":len(bad),
        "first_date":good[0]["trade_date"] if good else None,
        "last_date":good[-1]["trade_date"] if good else None,
        "coverage": len(actual_dates & expected_dates)/len(expected_dates) if expected_dates else None,
        "expected_count":len(expected_dates) if expected_dates is not None else None,
        "missing_expected_dates":missing,
        "unexpected_dates":unexpected, "order_monotonic":chronological,
        "jump_flags":jumps,
        "rejected_reasons":dict(Counter(reason for r in bad for reason in r["validation_reasons"]))
    }
