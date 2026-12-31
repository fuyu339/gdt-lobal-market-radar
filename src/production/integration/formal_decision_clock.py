"""Resolve the analysis clock from existing independently registered reviews.

This clock selects a lane, never grants source, lifecycle, or quote authority.
An earlier review is historical only: there is deliberately no implicit
continuity inference or clock tolerance.
"""
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import pandas as pd

CURRENT = 'EXACT_CURRENT_DECISION'
HISTORY = 'AS_OF_REVIEWED_CUTOFF_NOT_CURRENT'
BLOCKED = 'FORMAL_DECISION_CLOCK_UNVERIFIED'

def _utc(t):
    t = pd.Timestamp(t)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError('FORMAL_DECISION_CLOCK_UNAWARE')
    return t.tz_convert('UTC')

@dataclass(frozen=True)
class FormalDecisionClock:
    mode: str
    run_at: pd.Timestamp
    decision_at: pd.Timestamp
    # Different per-source market cutoffs are valid; the decision is common.
    market_cutoffs: tuple = ()
    independently_reviewed_at: pd.Timestamp | None = None
    reason: str | None = None

    def report(self):
        return {'mode':self.mode,'run_analysis_at_utc':self.run_at.isoformat(),
                'current_decision_boundary_at_utc':self.run_at.isoformat(),
                'formal_decision_at_utc':self.decision_at.isoformat(),
                'independent_review_at_utc':None if self.independently_reviewed_at is None else self.independently_reviewed_at.isoformat(),
                'market_cutoffs_utc':dict(self.market_cutoffs),'reason':self.reason,
                'formal_availability_cutoff_utc':self.decision_at.isoformat(),
                'current_promotion_from_clock_alone':False}

def resolve(directory, *, assets, analysis_at):
    """Use existing registered pin bytes; no manifest self-pin or new trust."""
    run = _utc(analysis_at)
    wanted = tuple(assets)
    default = FormalDecisionClock(CURRENT, run, run,reason="INDEPENDENT_CURRENT_CLOCK_REVIEW_NOT_REGISTERED")
    if directory is None:
        return default
    from . import formal_v2_transport as tr
    from .current_inventory_producer import _current_trust
    from .current_source_report_freshness import _read_pin
    try:
        if not wanted or len(set(wanted)) != len(wanted):
            raise ValueError('FORMAL_DECISION_CLOCK_SCOPE')
        root = tr.private_dir(Path(directory))
        pins = _current_trust(root,set(wanted))
        if not pins:
            # Independent path and Attention lanes without a current review
            # retain the original exact run-time check, not inferred freshness.
            return default
        clocks = set()
        markets = []
        for asset in sorted(pins):
            _, review = _read_pin(root,pins[asset])
            decision = _utc(review['analysis_at'])
            market = _utc(review['market_as_of'])
            if (review['instrument_id'] != asset or
                not market <= decision == _utc(review['reviewed_at']) <= run):
                raise ValueError('FORMAL_DECISION_CLOCK_SCOPE_OR_FUTURE')
            clocks.add(decision)
            markets.append((asset,market.isoformat()))
        if len(clocks)!=1:
            raise ValueError('FORMAL_DECISION_CLOCK_MIXED_REVIEWS')
        cutoff = clocks.pop()
        return FormalDecisionClock(CURRENT if cutoff==run else HISTORY,
                                   run,cutoff,tuple(markets),cutoff)
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError,sqlite3.Error):
        return FormalDecisionClock(BLOCKED,run,run,reason='FORMAL_DECISION_CLOCK_REVIEW_REJECTED')
