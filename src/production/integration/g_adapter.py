"""Fail-closed runtime boundary for original v4.2 G paths.

Only accepts explicitly approved production snapshot bars, historical frozen
zones and signal-time obstacle sets, directional actual quotes, and auditable
cost/special-field evidence. Never reads v4.2-V research output, fabricates
evidence, submits trade orders or claims full-market enumeration.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from math import isfinite
import json
from typing import Literal
import pandas as pd
from src.production.g import (
    FrozenZone, Obstacle, QuoteEvidence, CommonEvidence, GEvent, replay_g,
)
from src.production.decisions import AND
from src.production.decisions.score import make_execution_binding,score_input_sha256


@dataclass(frozen=True)
class ApprovedGFrame:
    bars: pd.DataFrame
    snapshot_id: str
    instrument_id: str
    symbol: str
    timeframe: str
    source_id: str
    approved_as_of: str | datetime | pd.Timestamp
    approved: bool | None
    identity_verified: bool | None
    continuity_verified: bool | None
    timestamp_semantics_verified: bool | None
    freshness_verified: bool | None
    dataset: str = "v4.2-production"


@dataclass(frozen=True)
class GZoneArchive:
    zone: FrozenZone
    proof_id: str
    instrument_id: str
    timeframe: str
    as_of: str | datetime | pd.Timestamp
    max_input_bar_end: str | datetime | pd.Timestamp
    prefix_sha256: str
    provenance: Literal["archived", "causal_replay"]
    causality_verified: bool | None
    archived_at: str | datetime | pd.Timestamp | None = None
    dataset: str = "v4.2-production"
    clock: object | None = None


@dataclass(frozen=True)
class GObstacleArchive:
    obstacles: tuple[Obstacle, ...]
    proof_id: str
    instrument_id: str
    timeframe: str
    signal_index: int
    as_of: str | datetime | pd.Timestamp
    max_input_bar_end: str | datetime | pd.Timestamp
    prefix_sha256: str
    provenance: Literal["archived", "causal_replay"]
    causality_verified: bool | None
    complete: bool | None
    archived_at: str | datetime | pd.Timestamp | None = None
    dataset: str = "v4.2-production"
    clock: object | None = None


@dataclass(frozen=True)
class GQuoteArchive:
    quote: QuoteEvidence
    proof_id: str
    instrument_id: str
    timeframe: str
    side: Literal["ask", "bid"]
    reference_at: str | datetime | pd.Timestamp
    current_at: str | datetime | pd.Timestamp
    verified_at: str | datetime | pd.Timestamp
    cost_verified_at: str | datetime | pd.Timestamp
    cost_effective_at: str | datetime | pd.Timestamp
    cost_valid_through: str | datetime | pd.Timestamp
    # This is an explicit independent freshness determination: timestamp<=cutoff
    # alone does not establish that a quote is current by the market's calendar.
    freshness_verified: bool | None
    special_fields_verified: bool | None
    dataset: str = "v4.2-production"


@dataclass(frozen=True)
class GAdapterInput:
    frame: ApprovedGFrame | None
    zone: GZoneArchive | None
    obstacles: GObstacleArchive | None
    quote: GQuoteArchive | None
    common: CommonEvidence | None
    environment: dict[str, str] | None
    tick_size: float | None
    path: Literal["G1", "G2", "G3", "G4"]
    cutoff: str | datetime | pd.Timestamp
    # caller separately attests 30-bar+warmup archive continuity/history proof
    history_complete: bool | None
    synthetic_fixture: bool = False
    synthetic_scoped_receipt: object | None = None
    market_as_of: object | None = None
    approved_structure_frames: object | None = None


@dataclass
class GAdapterResult:
    status: str
    attempted: bool = False
    events: dict[str, GEvent] = field(default_factory=dict)
    reject_reasons: list[str] = field(default_factory=list)
    eligible: bool | None = None
    evidence: dict = field(default_factory=dict)


def _timestamp(value):
    """Do not silently interpret a naive timestamp as UTC."""
    try:
        t=pd.Timestamp(value)
        if pd.isna(t) or t.tz is None:
            return None
        return t.tz_convert("UTC")
    except (TypeError, ValueError, OverflowError):
        return None


def _finite(x, positive=False):
    if isinstance(x, bool):
        return False
    try:
        return isfinite(float(x)) and (float(x)>0 if positive else float(x)>=0)
    except (TypeError, ValueError):
        return False


def _bar_end_index(bars):
    if not isinstance(bars,pd.DataFrame) or not isinstance(bars.index,pd.DatetimeIndex) or bars.index.tz is None:
        return None
    idx=bars.index.tz_convert("UTC")
    if idx.hasnans or not idx.is_unique or not idx.is_monotonic_increasing:
        return None
    return idx


def prefix_digest(bars: pd.DataFrame, end_idx: int) -> str:
    """Stable digest of *only* the execution-bar prefix through end_idx.

    Includes canonical UTC bar-close timestamps, open/high/low/close, closed
    status and optional bar-start timestamps to bind the archive's actual input
    and not simply trust a current snapshot projected backward.
    """
    idx = _bar_end_index(bars)
    if idx is None or not isinstance(end_idx,int) or isinstance(end_idx,bool) or not 0<=end_idx<len(bars):
        raise ValueError("Invalid prefix positions/time index")
    if not {"open","high","low","close","is_closed"}.issubset(bars.columns):
        raise ValueError("Missing explicit completed OHLC")
    records=[]
    for i in range(end_idx+1):
        row=bars.iloc[i]
        vals=[float(row[c]) for c in ("open","high","low","close")]
        if not all(isfinite(x) and x>0 for x in vals) or row["is_closed"] not in (1,True):
            raise ValueError("Invalid prefix bars")
        if vals[1]<max(vals[0],vals[2],vals[3]) or vals[2]>min(vals[0],vals[1],vals[3]):
            raise ValueError("OHLC bounds invalid")
        start=None
        if "bar_start" in bars:
            start=_timestamp(row["bar_start"])
            if start is None or start>=idx[i] or i>0 and start<idx[i-1]:
                raise ValueError("Invalid explicit bar start")
        records.append([idx[i].isoformat(),*(float(x).hex() for x in vals),True,start.isoformat() if start is not None else None])
    return sha256(json.dumps(records,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _blocked(reason, *, evidence=None, attempted=False):
    return GAdapterResult("BLOCKED",attempted=attempted,reject_reasons=[reason],evidence=evidence or {})


def _check_archive(archive, approved_frame, bars, idx, *, event_index, actual_deadline=None, structure_frames=None):
    """Verify historical envelope timing, same identity, and prefix hash.

    An actual archived record must pre-date the event boundary (<= its
    execution close); causal replay may be generated today but only when
    independently attested using the historical prefix. Hash proves input
    binding, not authorship; trusted upstream source/auth checks remain needed.
    """
    if archive.dataset!="v4.2-production":
        return "ARCHIVE_NOT_PRODUCTION"
    if not archive.proof_id or archive.causality_verified is not True:
        return "ARCHIVE_CAUSAL_PROOF_UNVERIFIED"
    if (archive.instrument_id,archive.timeframe)!=(approved_frame.instrument_id,approved_frame.timeframe):
        return "ARCHIVE_IDENTITY_OR_TIMEFRAME_MISMATCH"
    if type(event_index) is not int or not 0<=event_index<len(bars):
        return "ARCHIVE_INDEX_OUTSIDE_APPROVED_FRAME"
    cutoff=idx[event_index]
    asof=_timestamp(archive.as_of)
    max_input=_timestamp(archive.max_input_bar_end)
    if asof!=cutoff or max_input is None or max_input>cutoff:
        return "ARCHIVE_RETROSPECTIVE_OR_WRONG_EVENT_AS_OF"
    if actual_deadline is not None:
        from src.production.integration.pa_adapter import verify_snapshot_clock
        from src.production.structure.formal_replay import build_g_zone_archive,build_g_obstacle_archive
        if not isinstance(structure_frames,dict) or archive.provenance!="archived":
            return "ACTUAL_CLOCK_ARCHIVE_PROOF_REQUIRED"
        # Do not substitute caller's unapproved execution bars.
        frames={**structure_frames,approved_frame.timeframe:bars}
        snap=verify_snapshot_clock(archive.clock,frames,snapshot_id=approved_frame.snapshot_id,
            instrument_id=approved_frame.instrument_id,timeframe=approved_frame.timeframe,
            market_as_of=cutoff,latest_decision_at=actual_deadline)
        if snap is None or _timestamp(archive.archived_at)!=_timestamp(snap.registry_known_at):
            return "ACTUAL_CLOCK_REGISTRY_OR_AVAILABILITY_PROOF_UNVERIFIED"
        try:
            if isinstance(archive,GZoneArchive):
                expected=build_g_zone_archive(snap,bars,archive.zone.zone_id)
                if archive.zone!=expected.zone or archive.proof_id!=expected.proof_id:return "ACTUAL_CLOCK_FROZEN_ZONE_PAYLOAD_MISMATCH"
            else:
                expected=build_g_obstacle_archive(snap,bars)
                if archive.obstacles!=expected.obstacles or archive.proof_id!=expected.proof_id:return "ACTUAL_CLOCK_OBSTACLE_PAYLOAD_MISMATCH"
        except (ValueError,TypeError,KeyError,AttributeError):return "ACTUAL_CLOCK_ARCHIVE_PAYLOAD_UNVERIFIED"
    elif archive.clock is not None:return "EXPLICIT_CLOCK_MODE_REQUIRED"
    elif archive.provenance=="archived":
        recorded=_timestamp(archive.archived_at)
        if recorded is None or not max_input<=recorded<=cutoff:
            return "ARCHIVE_RECORDED_TOO_LATE_OR_UNKNOWN"
    elif archive.provenance!="causal_replay":
        return "ARCHIVE_PROVENANCE_UNSUPPORTED"
    try:
        expected=prefix_digest(bars,event_index)
    except (ValueError,TypeError,OverflowError):
        return "ARCHIVE_PREFIX_INVALID"
    if archive.prefix_sha256!=expected:
        return "ARCHIVE_PREFIX_HASH_MISMATCH"
    return None


def _quote_bucket(ts, pos, idx, bars):
    """Bind a quote to its containing execution interval, not a closed gap.

    Preserve the original (previous close, next close] convention, so
    a shared boundary belongs to the earlier bar. With an explicit start
    later than the previous close, the new bar may include its own start
    but not the intervening gap. For the next live bar (len), this contract
    has no observed close/start yet; its independent quote freshness proof
    is still required by the caller, not inferred from a presumed calendar.
    """
    if type(pos) is not int or not 0<pos<=len(idx) or ts is None:
        return False
    if not ts>idx[pos-1]:
        return False
    if pos==len(idx):
        return True
    if ts>idx[pos]:
        return False
    if "bar_start" in bars:
        start=_timestamp(bars.iloc[pos]["bar_start"])
        if start is None or ts<start:
            return False
    return True


def run_g_adapter(request: GAdapterInput | None) -> GAdapterResult:
    """Check causal/approved inputs, replay and return only the requested path.

    Missing input is NOT_RUN, rejected evidence is BLOCKED. An attempted
    valid replay yields COMPLETE (eligible only if original G hard gates pass)
    or BLOCKED if the replay disagrees with the historical archived signal or
    fails. Upstream enumerates all historical candidate zones/path-specific
    records: one successful result neither proves exhaustive scan nor actual
    market trading was successful.
    """
    if request is None:
        return GAdapterResult("NOT_RUN",reject_reasons=["NO_FORMAL_G_INPUT"])
    cutoff=_timestamp(request.cutoff)
    if cutoff is None:
        return _blocked("CUTOFF_TIMEZONE_UNVERIFIED")
    market=cutoff if request.market_as_of is None else _timestamp(request.market_as_of)
    explicit=request.market_as_of is not None
    if market is None or market>cutoff or (explicit and cutoff>pd.Timestamp.now(tz="UTC")):
        return _blocked("ACTUAL_DECISION_CLOCK_INVALID")
    path=request.path
    if path not in {"G1","G2","G3","G4"}:
        return _blocked("UNSUPPORTED_G_PATH")
    if request.frame is None or request.zone is None or request.obstacles is None or request.quote is None or request.common is None:
        return _blocked("MISSING_APPROVED_FRAME_ZONE_OBSTACLES_QUOTE_OR_COMMON_EVIDENCE")
    f,z,o,q,c=request.frame,request.zone,request.obstacles,request.quote,request.common
    bars=f.bars
    evidence={"snapshot_id":f.snapshot_id,"instrument_id":f.instrument_id,"symbol":f.symbol,"data_source":f.source_id,"zone_proof_id":z.proof_id,
              "obstacle_proof_id":o.proof_id,"quote_proof_id":q.proof_id,"path":path,"cutoff":cutoff.isoformat()}
    def blocked(reason,attempted=False):
        return _blocked(reason,evidence=evidence,attempted=attempted)
    if not(f.dataset=="v4.2-production" and f.approved is True and
           f.identity_verified is True and f.continuity_verified is True and
           f.timestamp_semantics_verified is True and f.freshness_verified is True and
           f.snapshot_id and f.instrument_id and f.symbol and f.source_id):
        return blocked("PRODUCTION_FRAME_NOT_APPROVED_OR_PROOF_MISSING")
    approved_at=_timestamp(f.approved_as_of)
    idx=_bar_end_index(bars)
    if idx is None or len(idx)<30 or not {"open","high","low","close","is_closed"}.issubset(bars):
        return blocked("MISSING_CHRONOLOGICAL_COMPLETED_FRAME_OR_30_BAR_HISTORY")
    if approved_at is None or not idx[-1]<=approved_at<=cutoff or idx[-1]>market:
        return blocked("FRAME_AFTER_CUTOFF_OR_APPROVAL_MISMATCH")
    try:
        prefix_digest(bars,len(bars)-1)
    except (ValueError,TypeError,OverflowError):
        return blocked("FRAME_OHLC_OR_COMPLETION_REJECTED")
    if explicit:
        if "published_at" not in bars:return blocked("ACTUAL_FRAME_AVAILABILITY_PROOF_MISSING")
        for i,(_,row) in enumerate(bars.iterrows()):
            pub=_timestamp(row["published_at"]);rev=_timestamp(row["revision_published_at"]) if "revision_published_at" in bars else pub
            if None in (pub,rev) or not idx[i]<=pub<=rev<=approved_at:return blocked("ACTUAL_FRAME_PUBLICATION_OR_REVISION_UNVERIFIED")
            if "retrieved_at" in bars:
                ret=_timestamp(row["retrieved_at"])
                if ret is None or not rev<=ret<=approved_at:return blocked("ACTUAL_FRAME_RETRIEVAL_UNVERIFIED")
    elif "published_at" in bars:
        # Legacy close-time fixture path does not implicitly allow lag.
        for i,(_,row) in enumerate(bars.iterrows()):
            pub=_timestamp(row["published_at"]);rev=_timestamp(row["revision_published_at"]) if "revision_published_at" in bars else pub
            if pub!=idx[i] or rev!=idx[i]:return blocked("DELAYED_OR_UNVERIFIED_PUBLICATION_REQUIRES_EXPLICIT_CLOCK")
    if request.history_complete is not True:
        return blocked("HISTORICAL_REPLAY_OR_WARMUP_NOT_VERIFIED")
    if f.timeframe not in {"D1","H4"} or not _finite(request.tick_size,positive=True):
        return blocked("TIMEFRAME_OR_TICK_UNVERIFIED")
    if not(c.quality in {"S","A","B"} and c.necessary_checks is not None and
           len(c.necessary_checks)==5 and all(x is True for x in c.necessary_checks) and
           c.direction_allowed is True and c.protection_reasonable is True and
           c.liquidity_valuation_ok is True and c.path_conflict_free is True and
           q.special_fields_verified is True):
        return blocked("COMMON_OR_SPECIAL_FIELD_EVIDENCE_UNVERIFIED")
    # A frozen version is part of the event's immutable identity. Unknown
    # placeholders (including booleans, zero, and explicit sentinel text)
    # are not version identifiers; use the same contract as the PA adapter.
    version=z.zone.version
    version_known=(type(version) is int and version>=1 or isinstance(version,str)
                   and bool(version.strip()) and version.strip().upper() not in
                   {"UNKNOWN","N/A","NA","NONE","NULL","NOT_RUN","UNVERIFIED","MISSING"})
    if (z.zone.valid is not True or not _finite(z.zone.formal_stars,positive=True) or
        z.zone.formal_stars not in {3.5,4,4.5,5} or not isinstance(z.zone.zone_id,str) or
        not z.zone.zone_id.strip() or not version_known or
        not _finite(z.zone.lower,positive=True) or not _finite(z.zone.upper,positive=True) or
        z.zone.lower>z.zone.upper):
        return blocked("HISTORICAL_ZONE_VALIDITY_OR_MW_LINK_UNVERIFIED")
    compatible=(z.zone.role=="support" and path in ("G1","G4")) or (z.zone.role=="resistance" and path in ("G2","G3"))
    if not compatible:
        return blocked("ARCHIVED_ZONE_ROLE_PATH_MISMATCH")
    if explicit:
        # No independently proven intrabar initial touch is provided by this
        # contract. Only a prior version available by first possible touch
        # (following execution bar start) has proven chronology.
        zi=z.zone.frozen_idx
        if type(zi) is not int or not 0<=zi<len(idx)-1 or "bar_start" not in bars:
            return blocked("PRE_TOUCH_ACTUAL_CLOCK_UNKNOWN")
        first_possible=_timestamp(bars.iloc[zi+1]["bar_start"])
        if first_possible is None:return blocked("PRE_TOUCH_ACTUAL_CLOCK_UNKNOWN")
        if z.clock is not None:
            actual_prior=_timestamp(getattr(z.clock,"decision_at",None))
            if actual_prior is None or actual_prior>first_possible:
                # No more precise independently mapped touch time is in this
                # API; this is unresolved timing evidence, not a signal fail.
                return blocked("PRE_TOUCH_ACTUAL_CLOCK_UNKNOWN")
    else:first_possible=None
    reject=_check_archive(z,f,bars,idx,event_index=z.zone.frozen_idx,actual_deadline=first_possible,
        structure_frames=request.approved_structure_frames)
    if reject:
        return blocked("ZONE_"+reject)
    if type(o.signal_index) is not int or o.signal_index<=z.zone.frozen_idx:
        return blocked("SIGNAL_NOT_AFTER_FROZEN_ZONE")
    reject=_check_archive(o,f,bars,idx,event_index=o.signal_index,actual_deadline=cutoff if explicit else None,
        structure_frames=request.approved_structure_frames)
    if reject:
        return blocked("OBSTACLE_SET_"+reject)
    if explicit:
        # The original signal-root structure—not a caller's current or
        # string-substituted trend—supplies the independent environment score.
        try:expected_environment=dict(o.clock.snapshot.direction_by_tf)
        except (TypeError,AttributeError,ValueError):
            return blocked("ACTUAL_SIGNAL_ENVIRONMENT_SNAPSHOT_MISSING")
        if not isinstance(request.environment,dict) or request.environment!=expected_environment:
            return blocked("SIGNAL_ENVIRONMENT_SNAPSHOT_MISMATCH")
    scoped_verified=False
    if request.synthetic_scoped_receipt is not None:
        # This isolated synthetic receipt is not a global obstacle signer.
        # It is issued only by the direct in-process independently recomputed
        # raw decision bridge, bound to this exact request and nearest scope.
        from src.production.integration.automatic_strategy import _validate_synthetic_scoped_g_input
        scoped_verified=(request.synthetic_fixture is True and o.complete is not True
                         and _validate_synthetic_scoped_g_input(request))
        if not scoped_verified:return blocked("SYNTHETIC_SCOPED_PROOF_INVALID_OR_WRONG_LANE")
        evidence.update(synthetic_scope_only=True,
                        synthetic_scope_receipt_sha256=request.synthetic_scoped_receipt.proof_sha256)
    if o.complete is not True and not scoped_verified:
        return blocked("FIRST_OBSTACLE_UNIVERSE_INCOMPLETE")
    ids=set()
    for obstacle in o.obstacles:
        if (not obstacle.obstacle_id or obstacle.obstacle_id in ids or
            type(obstacle.available_idx) is not int or not 0<=obstacle.available_idx<=o.signal_index or
            obstacle.valid is not True or obstacle.evidence_verified is not True or
            obstacle.role not in {"support","resistance","both"} or
            obstacle.kind not in {"horizontal","density","trendline","channel","gap","role_conversion"} or
            (obstacle.kind=="horizontal" and (not _finite(obstacle.stars) or obstacle.stars<3)) or
            not _finite(obstacle.lower,positive=True) or not _finite(obstacle.upper,positive=True) or
            obstacle.lower>obstacle.upper):
            return blocked("OBSTACLE_UNKNOWN_RETROSPECTIVE_DUPLICATE_OR_INVALID")
        ids.add(obstacle.obstacle_id)
    # Quotes are bound by actual source, side, observed times and historical
    # validity of applicable cost evidence; never default missing costs to zero.
    if (q.dataset!="v4.2-production" or not q.proof_id or
        (q.instrument_id,q.timeframe)!=(f.instrument_id,f.timeframe) or
        q.side!=("ask" if path in ("G1","G3") else "bid") or
        q.freshness_verified is not True):
        return blocked("QUOTE_SCOPE_SIDE_FRESHNESS_OR_PROVENANCE_UNVERIFIED")
    qq=q.quote
    if (qq.quote_verified is not True or qq.reference_is_first is not True or
        qq.costs_verified is not True or not qq.quote_source or not qq.cost_source or
        not _finite(qq.reference_price,positive=True) or not _finite(qq.current_price,positive=True) or
        not _finite(qq.c_win) or not _finite(qq.c_loss)):
        return blocked("ACTUAL_QUOTE_REFERENCE_OR_COSTS_UNVERIFIED")
    from src.production.costs import validate_cost_basis,review_cost_basis
    cost_opts=dict(expected_win=qq.c_win,expected_loss=qq.c_loss,expected_source=qq.cost_source,
        instrument_id=f.instrument_id,direction="long" if path in ("G1","G3") else "short")
    review=review_cost_basis(qq.cost_basis,**cost_opts)
    if validate_cost_basis(qq.cost_basis,allow_synthetic=request.synthetic_fixture is True,**cost_opts) is not True:
        return blocked("TYPED_ACTUAL_COST_BASIS_UNVERIFIED")
    evidence.update({"cost_evidence_kind":review.evidence_kind,"cost_review_status":review.status,
                     "synthetic_fixture":request.synthetic_fixture is True})
    ref,cur,verified=_timestamp(q.reference_at),_timestamp(q.current_at),_timestamp(q.verified_at)
    cost_verified,cost_from,cost_to=map(_timestamp,(q.cost_verified_at,q.cost_effective_at,q.cost_valid_through))
    if any(x is None for x in (ref,cur,verified,cost_verified,cost_from,cost_to)):
        return blocked("QUOTE_OR_COST_TIMESTAMP_UNVERIFIED")
    if explicit:
        sd=_timestamp(o.clock.decision_at)
        if sd is None or ref<=sd:return blocked("QUOTE_PRECEDES_ACTUAL_SIGNAL_DECISION")
        latest=bars.iloc[-1]
        available=_timestamp(latest.get("revision_published_at",latest.get("published_at")))
        if available is None or cur<available:return blocked("CURRENT_QUOTE_PRECEDES_LAST_BAR_AVAILABILITY")
    if not idx[o.signal_index]<ref<=cur<=verified<=cutoff or cur<idx[-1]:
        return blocked("QUOTE_RETROSPECTIVE_STALE_OR_AFTER_CUTOFF")
    if not (cost_from<=ref<=cur<=cost_to and cost_verified<=cutoff):
        return blocked("COST_EVIDENCE_NOT_APPLICABLE_AS_OF")
    if not _quote_bucket(ref,qq.reference_idx,idx,bars) or not _quote_bucket(cur,qq.current_idx,idx,bars):
        return blocked("QUOTE_TIME_TO_EXECUTION_BAR_INDEX_MISMATCH")
    # A quote attested as at-open is used to prove same-bar path ordering by
    # replay_g. If the bar supplies explicit start timestamps enforce equality.
    if qq.reference_at_open is True and qq.reference_idx<len(bars) and "bar_start" in bars:
        start=_timestamp(bars.iloc[qq.reference_idx]["bar_start"])
        if start is None or ref!=start:
            return blocked("FIRST_QUOTE_AT_OPEN_CLAIM_MISMATCH")
    if not explicit and request.synthetic_fixture is not True:
        return blocked("ACTUAL_TWO_CLOCK_RECEIPT_REQUIRED_FOR_PRODUCTION")
    try:
        result=replay_g(bars,z.zone,o.obstacles,instrument=f.symbol,timeframe=f.timeframe,
                        tick_size=float(request.tick_size),quote=qq,common=c,
                        environment=request.environment,obstacles_complete=(o.complete is True or scoped_verified),history_complete=True)
        event=result[path]
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError) as e:
        return blocked("G_REPLAY_FAILED:"+type(e).__name__,attempted=True)
    if event.signal_idx!=o.signal_index:
        return blocked("REPLAY_SIGNAL_DISAGREES_WITH_ARCHIVED_OBSTACLE_AS_OF",attempted=True)
    # Exact post-confirm quote check must be after the *actual* reconstructed
    # confirming close. Never treat a quote after trigger but before confirms
    # as legitimate. Pending/failed G events may have no confirmation at all.
    if event.confirmation_idx is not None:
        if ref<=idx[event.confirmation_idx] or qq.reference_idx<=event.confirmation_idx:
            return blocked("QUOTE_NOT_AFTER_ACTUAL_CONFIRMATION",attempted=True)
        if explicit:
            row=bars.iloc[event.confirmation_idx]
            publication=_timestamp(row["published_at"])
            revision=_timestamp(row["revision_published_at"]) if "revision_published_at" in bars else publication
            if publication is None or revision is None or ref<=max(publication,revision):
                return blocked("QUOTE_BEFORE_CONFIRMATION_PUBLICATION_OR_REVISION",attempted=True)
    if event.eligible is True and (event.confirmation_idx is None or event.gates.get("quote") is not True or
                                   event.gates.get("cost") is not True or event.common_pass is not True):
        return blocked("REPLAY_RETURNED_ELIGIBLE_WITHOUT_ALL_HARD_GATES",attempted=True)
    evidence.update({"signal_index":o.signal_index,"signal_as_of":idx[o.signal_index].isoformat(),
                     "zone_freeze_index":z.zone.frozen_idx,"zone_as_of":idx[z.zone.frozen_idx].isoformat(),
                     "quote_reference_at":ref.isoformat(),"quote_current_at":cur.isoformat(),
                     "market_as_of":market.isoformat(),"clock_scope":"ACTUAL_EXPLICIT" if explicit else "EXACT_CLOSE_LEGACY"})
    # Runtime status is distinct from qualification; UNKNOWN/WAIT_* cannot
    # be reinterpreted as a verified formal pass.
    return GAdapterResult("COMPLETE",attempted=True,events={path:event},eligible=event.eligible,evidence=evidence)


def decision_plan_from_g_event(event: GEvent, *, evidence: dict | None = None) -> dict:
    """Map one independently evaluated G event into Chapter 32 decision facts.

    Does not set hard booleans from confidence scores or synthesize quotes.
    Unverified/missing facts remain None. A blocked/invalid/waiting G path is
    not a reason to modify the independent PA plan. No price stitching.
    For production supply only events returned by the verified G adapter;
    source proof IDs are retained by the caller alongside the decision.
    """
    gates=event.gates
    path_unknown="PATH_UNKNOWN" in event.flags
    status="PATH_UNKNOWN" if path_unknown else event.status
    ready=gates.get("formal_score_ready") is True
    # Verified current reference but below score is not a missing/failed
    # lifecycle. Use CURRENT for that independent known threshold rejection.
    if ready and status=="WAIT_ENTRY":status="CURRENT"
    elif (status=="WAIT_ENTRY" and event.confirmation_idx is not None
          and (gates.get("quote") is not True or gates.get("cost") is not True)):
        status="UNKNOWN"
    rr_verified=AND(gates.get("quote"),gates.get("cost"),gates.get("price_order"))
    source={k:(evidence or {}).get(k) for k in ("zone_proof_id","obstacle_proof_id","quote_proof_id","clock_scope","cost_review_status")}
    source["score_inputs_sha256"]=score_input_sha256(event.score_receipt)
    geometry=event.target_geometry or {}
    atr=geometry.get("atr20_before_signal")
    stop_atr=(abs(event.effective_entry-event.stop)/atr if event.timeframe=="D1"
              and _finite(event.effective_entry,positive=True) and _finite(event.stop,positive=True)
              and _finite(atr,positive=True) else None)
    active_now=None if status=="UNKNOWN" else status in {"ELIGIBLE","CURRENT"}
    quote_fact=True if gates.get("quote") is True else None
    cost_fact=True if gates.get("cost") is True else None
    plan={
        "method":"G", "path":event.path,"path_id":event.path, "status":status,
        "instrument_id":(evidence or {}).get("instrument_id"),"symbol":event.instrument,
        "snapshot_id":(evidence or {}).get("snapshot_id"),"analysis_cutoff":(evidence or {}).get("cutoff"),
        "cost_evidence_kind":(evidence or {}).get("cost_evidence_kind"),"synthetic_fixture":(evidence or {}).get("synthetic_fixture",False),
        "g_lifecycle_status":event.status, "direction":event.direction,
        "confirmed_age_bars":(event.last_status_idx-event.confirmation_idx
                              if event.confirmation_idx is not None and event.last_status_idx is not None else None),
        "timeframe":event.timeframe, "event_id":event.event_id,
        "zone_id":event.zone_id,"zone_version":event.zone_version,
        "zone_lower":event.zone_lower,"zone_upper":event.zone_upper,
        "zone_stars":event.zone_stars,
        "signal_time":event.signal_time,"confirmation_time":event.confirmation_time,
        "entry_type":"post_confirmation_quote","confirmation_boundary":event.confirmation_boundary,
        "entry":event.effective_entry,"stop":event.stop,"target":event.target,
        "rr_standard":event.rr_standard,"rr_plan":event.rr_plan,"rr_best":event.rr_best,
        "rr_current":event.rr_current if gates.get("quote") is True else None,
        "rr_net":event.rr_net if rr_verified is True else None,
        "rr_estimated":event.rr_net if rr_verified is not True else None,"quote_verified":quote_fact,
        "cost_verified":cost_fact,"rr_high_reviewed":gates.get("rr_gt8"),
        "score":event.score if ready else None,"score_verified":ready,
        "score_details":{"score":event.score,**event.score_breakdown} if ready else None,
        "score_receipt":event.score_receipt or None,"observation_score":event.score,
        "observation_score_details":dict(event.score_breakdown),
        "score_status":"INDEPENDENT_AWARDED" if ready else "OBSERVATION_ONLY_FORMAL_SCORE_UNAVAILABLE",
        "first_obstacle_id":event.target_obstacle,"adapter_source_binding":source,
        "stop_distance_d1_atr":stop_atr,
        "common":{
            "data_quality":gates.get("data_quality"),
            "checks_5_of_5":gates.get("five_necessary_checks"),
            "effective_mw_zone":gates.get("zone"),
            "direction_known":event.direction in {"long","short"},
            "entry_verified":quote_fact,
            "stop_valid":AND(gates.get("protection_reasonable"),gates.get("price_order")),
            "target_verified":AND(gates.get("target"),gates.get("price_order")),
            "rr_current_net":AND(gates.get("rr"),gates.get("rr_gt8")),
            "active_lifecycle":AND(gates.get("active"),active_now),
            "path_resolved":False if path_unknown else gates.get("path_order"),
            "tool_direction_allowed":AND(gates.get("direction_allowed"),gates.get("timeframe")),
            "special_risk_resolved":gates.get("liquidity_valuation"),
        },
        "independent":{
            "signal":AND(gates.get("trigger"),gates.get("confirm")),
            "entry_path_current":AND(gates.get("confirmation_boundary"),quote_fact,active_now),
            "specific_conditions":AND(gates.get("history"),gates.get("zone"),gates.get("target"),
                                      gates.get("price_order"),gates.get("active")),
            "adx_pass":event.adx_pass,
        },
        "risk_flags":list(event.flags),"notes":list(event.notes),
        **({"sixth_close_history_freshness":1} if any(x.get("history_freshness")==1 for x in event.transitions) else {}),
        "observation_only":"ADX_OBSERVATION_ONLY" in event.flags,
        "production_g_evidence":dict(evidence) if evidence is not None else None,
    }
    costs=event.execution_costs or {}
    if rr_verified is True and event.rr_net is not None:
        plan["execution_binding"]=make_execution_binding(plan,first_reference=event.confirmation_price,
            current_quote=event.current_quote,cost_win=costs.get("c_win"),cost_loss=costs.get("c_loss"),
            basis_payload=costs.get("cost_basis"),target_geometry=geometry,source=source)
    else:plan["execution_binding"]=None
    return plan
