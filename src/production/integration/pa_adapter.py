"""Runtime PA evidence adapter, distinct from strategy/research scanners.

This is an explicit, fail-closed input contract, not a historical enumerator.
The caller must supply verified frozen prior/pattern-close structural snapshots
from approved prefixes; current structure is PARTIAL and cannot self-certify
required historical evidence. No credentials, broker orders or simulated fills.
"""
from __future__ import annotations
from dataclasses import dataclass,replace
from hashlib import sha256
from math import isfinite
from numbers import Real
import json
import sqlite3
from typing import Any,Mapping
import pandas as pd
from src.patterns import valid_bar
from src.production.decisions.score import make_execution_binding,cost_basis_payload,score_input_sha256,typed_obstacle_bounds,typed_obstacle_id
from src.production.data.quality import CHECKS,MINIMUM
from src.production.pa import (
    ZoneEvidence,ObstacleEvidence,PAContext,EntryEvidence,
    evaluate_pa,TRUE,FALSE,UNKNOWN,
)

@dataclass(frozen=True)
class SnapshotClockEvidence:
    """Actual-time receipt, not a simulated historical clock.

    Registry is the actual opened ZoneRegistry, read only here; proof must
    resolve its original immutable batch. Decision is the consuming action's
    deadline, distinct from the snapshot's input availability deadline.
    """
    snapshot:Any
    registry:Any
    decision_at:Any

@dataclass(frozen=True)
class HistoricalPAEvidence:
    """Verified, frozen evidence from two causal historical prefixes.

    prior_as_of must equal the complete execution bar BEFORE the *first*
    pattern bar. signal_as_of must equal the selected pattern close.
    Digests bind exact approved OHLC/source prefixes, not today's snapshots.
    The independent evidence reference must be a persisted/rebuilt record,
    not merely an asserted creation timestamp of a current zone.
    """
    snapshot_id:str
    instrument_id:str
    execution_timeframe:str
    pattern_name:str
    prior_as_of:Any
    signal_as_of:Any
    prior_prefix_digests:Mapping[str,str]
    signal_prefix_digests:Mapping[str,str]
    zone:ZoneEvidence|None
    parent_zone:ZoneEvidence|None
    obstacles:tuple[ObstacleEvidence,...]
    linked_parent_id:str|None
    origin:str
    evidence_reference:str
    prior_verified:bool|None
    parent_link_verified:bool|None
    obstacle_set_verified:bool|None
    zone_set_verified:bool|None
    # Exactly these directions were observed as of the signal close.
    signal_market_directions:Mapping[str,str]
    higher_retracement:float|None=None
    higher_structure_verified:bool|None=None
    point_in_time_revisions_verified:bool|None=None
    prior_clock:SnapshotClockEvidence|None=None
    signal_clock:SnapshotClockEvidence|None=None

def _utc(value):
    try:
        t=pd.Timestamp(value)
        if pd.isna(t) or t.tzinfo is None:return None
        return t.tz_convert("UTC")
    except (TypeError,ValueError):return None

def _positive(v):
    try:return not isinstance(v,bool) and isfinite(float(v)) and float(v)>0
    except (TypeError,ValueError):return False

def _nonnegative(v):
    try:return not isinstance(v,bool) and isfinite(float(v)) and float(v)>=0
    except (TypeError,ValueError):return False

def _truth(v):
    return True if v is True or v==TRUE else False if v is False or v==FALSE else None

def _result(status,reasons,*,result=None,plans=(),provenance=None):
    return {"status":status,"candidate_evaluated":result is not None,
            "asset_analysis_completed":False, # independent candidate != full replay
            "reasons":list(dict.fromkeys(reasons)),"result":result,"plans":list(plans),
            "provenance":provenance,
            "historical_enumerator_status":"NOT_RUN",
            "formal_path_rr_evidence":{},"formal_path_rr_state":"UNKNOWN_UNLESS_COMPLETED_ADAPTER_PATH_JOIN"}

def _scalar(x):
    if isinstance(x,pd.Timestamp):return x.isoformat()
    if hasattr(x,"item"):
        try:return _scalar(x.item())
        except (TypeError,ValueError):pass
    if isinstance(x,float) and not isfinite(x):return None
    if x is pd.NA:return None
    return x

_PREFIX_COLUMNS=("bar_start","bar_end","published_at","instrument_id","timeframe","source_id",
                 "price_unit","adjustment_type","contract_id","timezone","open","high","low","close","is_closed",
                 "volume","turnover","revision","revision_id","adjustment_factor")

def historical_prefix_digest_series(frames:Mapping[str,pd.DataFrame],cutoffs)->dict[str,dict[str,str]]:
    """Compute the same exact historical_prefix_digests over many cutoffs with
    one incremental row pass per timeframe, rather than quadratic replay.
    JSON bytes/hash intentionally match the original digest format.
    """
    times={_utc(x) for x in cutoffs}
    if None in times:raise ValueError("causal cutoff must be timezone-aware")
    times=sorted(times)
    output={t.isoformat():{} for t in times}
    j=lambda obj:json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,default=str)
    for tf,frame in sorted(frames.items()):
        if tf not in MINIMUM:raise ValueError("unsupported timeframe")
        idx=pd.DatetimeIndex(frame.index)
        if idx.tz is None or not idx.is_unique or not idx.is_monotonic_increasing:
            raise ValueError("causal prefix requires original chronological aware index")
        h=sha256((j([tf,_PREFIX_COLUMNS])[:-1]+", [").encode())
        rows=iter(frame.iterrows()); nxt=next(rows,None); added=0
        for cutoff in times:
            while nxt is not None and _utc(nxt[0])<=cutoff:
                x,row=nxt
                if added:h.update(b", ")
                h.update(j([x.isoformat(),*[_scalar(row.get(k)) for k in _PREFIX_COLUMNS]]).encode())
                added+=1;nxt=next(rows,None)
            copy=h.copy();copy.update(b"]]")
            output[cutoff.isoformat()][tf]=copy.hexdigest()
    return output

def historical_prefix_digests(frames:Mapping[str,pd.DataFrame],as_of)->dict[str,str]:
    """Stable hashes for each exact causal prefix of approved source data.

    The source validator must already have established actual close and
    publication times. Delayed availability mapping is intentionally NOT_RUN;
    the adapter refuses it rather than assuming historical publication time.
    """
    cutoff=_utc(as_of)
    if cutoff is None:raise ValueError("causal cutoff must be timezone-aware")
    output={}
    columns=_PREFIX_COLUMNS
    for tf,frame in sorted(frames.items()):
        if tf not in MINIMUM:raise ValueError("unsupported timeframe")
        index=pd.DatetimeIndex(frame.index)
        if index.tz is None or not index.is_unique or not index.is_monotonic_increasing:
            raise ValueError("causal prefix requires original chronological aware index")
        prefix=frame.loc[index.tz_convert("UTC")<=cutoff]
        # Include actual observations (not just dates) and available provenance.
        rows=[]
        for x,row in prefix.iterrows():
            rows.append([x.isoformat(),*[_scalar(row.get(k)) for k in columns]])
        payload=json.dumps([tf,columns,rows],ensure_ascii=False,sort_keys=True,allow_nan=False,default=str).encode()
        output[tf]=sha256(payload).hexdigest()
    return output

def verify_snapshot_clock(evidence,frames,*,snapshot_id,instrument_id,timeframe,market_as_of,latest_decision_at,
                          require_obstacle_set=True):
    """Verify independently stored actual-clock and availability bindings.

    Returns None on failure. This narrow receipt never confers extra market
    authorization or proof of a full multi-method universe. Actual PA/G
    callers retain the default mandatory complete first-obstacle proof.
    Explicit current Attention/watch use may verify structure/registry only;
    this never establishes a formal executable plan.
    """
    from .formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock
    if type(evidence) is V2SnapshotClockEvidence:
        return verify_actual_clock(evidence,frames,snapshot_id=snapshot_id,instrument_id=instrument_id,
            timeframe=timeframe,market_as_of=market_as_of,latest_decision_at=latest_decision_at)
    from src.production.structure.formal_replay import FormalSnapshot,_availability_digests
    from src.production.structure.registry import ZoneRegistry
    if not isinstance(evidence,SnapshotClockEvidence) or not isinstance(evidence.snapshot,FormalSnapshot) or not isinstance(evidence.registry,ZoneRegistry):return None
    s=evidence.snapshot;market=_utc(market_as_of);actual=_utc(evidence.decision_at);latest=_utc(latest_decision_at)
    deadline=_utc(s.decision_at);known=_utc(s.registry_known_at);reviewed=_utc(s.actual_verified_at)
    if None in (market,actual,latest,deadline,known,reviewed) or not market<=deadline<=reviewed<=known<=actual<=latest or actual>pd.Timestamp.now(tz="UTC"):return None
    if (s.snapshot_id,s.instrument_id,s.execution_timeframe,_utc(s.as_of))!=(snapshot_id,instrument_id,timeframe,market) or s.status!="VERIFIED_HORIZONTAL_CASE" or not s.structure_verified or (require_obstacle_set is not False and s.obstacle_set_verified is not True) or not s.proof_bound():return None
    try:
        if set(frames)!=set(s.prefix_digests):return None
        used={tf:f.loc[f.index<=market] for tf,f in frames.items()}
        if historical_prefix_digests(used,market)!=dict(s.prefix_digests):return None
        for f in used.values():
            if f.empty or "published_at" not in f:return None
            for ix,row in f.iterrows():
                pub=_utc(row["published_at"]);rev=_utc(row["revision_published_at"]) if "revision_published_at" in f else pub
                if None in (pub,rev) or not _utc(ix)<=pub<=rev<=deadline:return None
                if s.clock_scope=="EXACT_CLOSE_DEFAULT" and pub!=_utc(ix):return None
                if "retrieved_at" in f:
                    rt=_utc(row["retrieved_at"])
                    if rt is None or not rev<=rt<=deadline:return None
        if _availability_digests(used,market,deadline)!=dict(s.availability_digests):return None
        scope=json.loads(s.proof_manifest)["registry_scope"]
        batch=evidence.registry.as_of(scope,known)
        if not batch or batch["batch_id"]!=s.registry_batch_id or _utc(batch["known_at"])!=known:return None
        # No caller-asserted registry IDs. Resolve the reviewed child's exact
        # constituent geometry and parent linkage from the stored batch.
        saved={tuple(x["constituent_ids"]):x for x in batch["zones"]}
        if set(saved)!={(z.zone_id,) for z in s.zones}:return None
        for z in s.zones:
            rr=saved[(z.zone_id,)]
            parent=saved.get((z.parent_zone_id,)) if z.parent_zone_id else None
            if (rr["timeframe"],rr["kind"],rr["zone_lower"],rr["zone_upper"])!=(z.timeframe,z.kind,z.zone_lower,z.zone_upper):return None
            if rr["parent_zone_id"]!=(parent["zone_id"] if parent else None) or rr["parent_zone_version"]!=(parent["zone_version"] if parent else None):return None
            if not _utc(rr["first_known_at"])<=_utc(rr["version_known_at"])<=known:return None
        return s
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,sqlite3.Error):return None

def _typed_source_price(value):
    """Approved original OHLC must be a numeric observation, never coercible text/bool."""
    try:return isinstance(value,Real) and not isinstance(value,bool) and isfinite(value) and value>0
    except (TypeError,ValueError,OverflowError):return False


def _verify_approved(frames,asset,context,cutoff,*,decision_at=None):
    reasons=[]
    deadline=cutoff if decision_at is None else decision_at
    needed={"MN","W1","D1"}
    if context.timeframe=="H4":needed.add("H4")
    required=set(asset.get("required_structure",()))|set(asset.get("required_execution",()))
    needed|=required
    if _truth(asset.get("common_data_pass")) is not True:reasons.append("APPROVED_DATA_COMMON_GATE_UNVERIFIED")
    if asset.get("quality_grade") not in {"S","A","B"} or asset.get("checks_passed")!=5:
        reasons.append("APPROVED_DATA_QUALITY_OR_5_OF_5_MISSING")
    checks=asset.get("data_checks",{})
    if set(checks)!=set(CHECKS) or not all(_truth(checks.get(k)) is True for k in CHECKS):
        reasons.append("APPROVED_DATA_CHECK_DETAILS_UNVERIFIED")
    if context.data_quality!=asset.get("quality_grade") or len(context.data_checks)!=5 or not all(_truth(v) is True for v in context.data_checks):
        reasons.append("PA_CONTEXT_DATA_QUALITY_MISMATCH")
    if asset.get("symbol")!=context.instrument or not asset.get("instrument_id"):
        reasons.append("MANIFEST_CONTEXT_IDENTITY_MISMATCH")
    if context.timeframe not in {"MN","W1","D1","H4"}:reasons.append("UNSUPPORTED_EXECUTION_TIMEFRAME")
    elif context.timeframe not in set(asset.get("required_execution",())):
        reasons.append("EXECUTION_TIMEFRAME_NOT_ALLOWED_FOR_ASSET")
    if not needed.issubset(frames):reasons.append("REQUIRED_APPROVED_PERIOD_MISSING")
    meta=asset.get("periods") or {}
    for tf,frame in frames.items():
        p=meta.get(tf) or {}
        if tf not in MINIMUM or p.get("approved") is not True or not p.get("source_id"):
            reasons.append(f"{tf}_APPROVED_SOURCE_MISSING");continue
        if not isinstance(frame,pd.DataFrame):
            reasons.append(f"{tf}_APPROVED_FRAME_INVALID");continue
        cols={"open","high","low","close","is_closed","bar_start","bar_end","published_at",
              "instrument_id","timeframe","source_id"}
        if frame.columns.has_duplicates:
            reasons.append(f"{tf}_APPROVED_PROVENANCE_COLUMNS_DUPLICATE");continue
        if not cols.issubset(frame.columns):
            reasons.append(f"{tf}_APPROVED_PROVENANCE_COLUMNS_MISSING");continue
        if tf in needed and len(frame)<MINIMUM[tf]:reasons.append(f"{tf}_MIN_HISTORY_MISSING")
        try:index=pd.DatetimeIndex(frame.index)
        except (ValueError,TypeError):
            reasons.append(f"{tf}_INDEX_INVALID");continue
        if index.tz is None or not index.is_unique or not index.is_monotonic_increasing or index.isna().any():
            reasons.append(f"{tf}_INDEX_NOT_AWARE_CHRONOLOGICAL_UNIQUE");continue
        if len(index) and index[-1].tz_convert("UTC")>cutoff:
            reasons.append(f"{tf}_FRAME_CONTAINS_FUTURE_BARS")
        if not frame["instrument_id"].eq(asset["instrument_id"]).all() or not frame["timeframe"].eq(tf).all() or not frame["source_id"].eq(p["source_id"]).all():
            reasons.append(f"{tf}_APPROVED_RECORD_ID_SOURCE_MISMATCH")
        previous_end=None
        for i,(x,row) in enumerate(frame.iterrows()):
            # Check original column scalars across the full approved snapshot,
            # including newly completed bars after frozen historical prefixes.
            # iterrows/float coercion must not authenticate a malformed token.
            if not all(_typed_source_price(frame[k].iat[i]) for k in ("open","high","low","close")):
                reasons.append(f"{tf}_APPROVED_TYPED_OHLC_INVALID");break
            start,end,published=(_utc(row[k]) for k in ("bar_start","bar_end","published_at"))
            if start is None or end is None or published is None or end<=start or end!=x.tz_convert("UTC"):
                reasons.append(f"{tf}_BAR_AVAILABILITY_OR_TIME_INVALID");break
            if previous_end is not None and start<previous_end:
                reasons.append(f"{tf}_BAR_TIME_OVERLAP");break
            previous_end=end
            if published>end and decision_at is None:
                # Publication delay needs the actual availability timestamp
                # transformation across periods. NOT_RUN, never replay as if
                # bar was known at the close.
                reasons.append(f"{tf}_DELAYED_PUBLICATION_MAPPING_NOT_RUN");break
            if published<end:
                reasons.append(f"{tf}_PUBLISHED_BEFORE_COMPLETE_BAR_INVALID");break
            if published>deadline or not valid_bar(row):
                reasons.append(f"{tf}_BAR_INCOMPLETE_OR_OHLC_INVALID");break
            if "revision_published_at" in frame:
                rtime=_utc(row["revision_published_at"])
                if rtime is None or not published<=rtime<= (end if decision_at is None else deadline):
                    reasons.append(f"{tf}_BAR_REVISION_AVAILABILITY_UNVERIFIED");break
            else:rtime=published
            if decision_at is not None and "retrieved_at" in frame:
                rtime2=_utc(row["retrieved_at"])
                if rtime2 is None or not rtime<=rtime2<=deadline:
                    reasons.append(f"{tf}_BAR_RETRIEVAL_AVAILABILITY_UNVERIFIED");break
    return reasons

def _verified_zone(z,prior):
    if z is None:return False
    times=[_utc(z.confirmed_at),_utc(z.created_at)]
    version=z.zone_version
    # v4.2 §12.9: a signal binds the frozen pre-touch zone version.
    # Unknown identifiers/versions are not valid historical zone evidence.
    version_known=(type(version) is int and version>=1 or isinstance(version,str)
                   and bool(version.strip()) and version.strip().upper() not in
                   {"UNKNOWN","N/A","NA","NONE","NULL","NOT_RUN","UNVERIFIED","MISSING"})
    return (z.source_verified is True and z.active is True and all(t is not None and t<=prior for t in times)
            and isinstance(z.zone_id,str) and bool(z.zone_id.strip()) and version_known
            and _positive(z.zone_lower) and _positive(z.zone_upper) and z.zone_lower<=z.zone_upper)

def pa_reference_in_execution_bucket(frame,observed_at):
    """Use the same approved completed-session bucket check as G.

    A quote in a gap before a later completed session begins cannot
    establish entry in that session. For a quote beyond the last completed
    bar, independent current-source freshness still applies.
    """
    from src.production.integration.g_adapter import _quote_bucket
    try:
        at=_utc(observed_at);idx=pd.DatetimeIndex(frame.index).tz_convert("UTC")
        if at is None:return False
        return _quote_bucket(at,int(idx.searchsorted(at,side="left")),idx,frame)
    except (ValueError,TypeError,AttributeError,IndexError,OverflowError):
        return False


def _exclude_outside_session_references(context,frame):
    # This is intentionally path-local. An invalid gap reference cannot
    # block a different legally verified independent PA entry path.
    if not isinstance(context.path_references,Mapping):return context,[]
    refs={};rejections=[]
    for key,ref in context.path_references.items():
        if (isinstance(ref,EntryEvidence) and _utc(ref.observed_at) is not None
                and not pa_reference_in_execution_bucket(frame,ref.observed_at)):
            rejections.append({"path_id":key,"status":"UNKNOWN","reason":"PA_REFERENCE_OUTSIDE_APPROVED_EXECUTION_SESSION"})
        else:refs[key]=ref
    return replace(context,path_references=refs),rejections


def _precheck(ctx,as_of):
    reasons=[]
    if ctx.tick_verified is not True or not _positive(ctx.tick):reasons.append("ACTUAL_TICK_UNVERIFIED")
    q=ctx.quote
    if (q is None or q.verified is not True or ctx.quote_current is not True or not q.source
            or not _positive(q.buy) or not _positive(q.sell) or q.sell>q.buy or _utc(q.observed_at) is None
            or _utc(q.observed_at)>as_of):
        reasons.append("CURRENT_EXECUTABLE_QUOTE_UNVERIFIED")
    if (ctx.costs_verified is not True or not ctx.cost_source or not _nonnegative(ctx.cost_win)
            or not _nonnegative(ctx.cost_loss)):reasons.append("ACTUAL_COSTS_UNVERIFIED")
    if not ctx.path_references or not all(isinstance(v,EntryEvidence) and v.verified is True and bool(v.source)
                and _positive(v.price) and _utc(v.observed_at) is not None and _utc(v.observed_at)<=as_of
                for v in ctx.path_references.values()):
        reasons.append("ACTUAL_PATH_REFERENCE_EVIDENCE_UNVERIFIED")
    if "E1" in ctx.path_references and ctx.path_references["E1"].first_available is not True:
        reasons.append("E1_FIRST_AVAILABLE_QUOTE_UNVERIFIED")
    if ctx.direction_allowed is not True:reasons.append("TRADE_DIRECTION_PERMISSION_UNVERIFIED_OR_FORBIDDEN")
    if ctx.liquidity_valuation_clear is not True:reasons.append("LIQUIDITY_VALUATION_TOOL_RISK_UNVERIFIED")
    if ctx.path_conflict_clear is not True:reasons.append("PATH_ORDER_CONFLICT_UNVERIFIED")
    if ctx.confirmation_boundary_clear is not True:reasons.append("CURRENT_CONFIRMATION_BOUNDARY_UNVERIFIED")
    if _utc(ctx.analysis_cutoff)!=as_of:reasons.append("PA_CONTEXT_CUTOFF_NOT_MATCHED")
    return reasons

def _verify_historical(h,frames,asset,context,snapshot_id,signal_idx,pattern_name,*,decision_at=None):
    reasons=[]
    if h is None:return ["FROZEN_HISTORICAL_ZONE_OBSTACLE_EVIDENCE_MISSING"]
    frame=frames[context.timeframe]
    if pattern_name not in {"PINBAR","ENGULFING"}:
        return ["EXPLICIT_CORE_PATTERN_NAME_REQUIRED"]
    start=signal_idx-(1 if pattern_name=="ENGULFING" else 0)
    if start<=0:return ["PATTERN_PRIOR_COMPLETE_BAR_MISSING"]
    prior=_utc(frame.index[start-1]);signal=_utc(frame.index[signal_idx])
    if h.snapshot_id!=snapshot_id or h.instrument_id!=asset.get("instrument_id") or h.execution_timeframe!=context.timeframe or h.pattern_name!=pattern_name:
        reasons.append("HISTORICAL_SNAPSHOT_IDENTITY_MISMATCH")
    if h.origin not in {"REBUILT_FROM_APPROVED_PREFIX","PERSISTED_HISTORICAL_SNAPSHOT"} or not h.evidence_reference:
        reasons.append("HISTORICAL_ORIGIN_EVIDENCE_UNVERIFIED")
    if _utc(h.prior_as_of)!=prior or _utc(h.signal_as_of)!=signal:
        reasons.append("HISTORICAL_AS_OF_NOT_EXACT_CAUSAL_CUTOFF")
    if decision_at is not None:
        # Conservative pre-pattern start bound: no intrabar touch timestamp
        # is supplied by this API. A later-known prior version cannot qualify.
        first_start=_utc(frame.iloc[start].get("bar_start"))
        p=verify_snapshot_clock(h.prior_clock,frames,snapshot_id=snapshot_id,instrument_id=asset["instrument_id"],
            timeframe=context.timeframe,market_as_of=prior,latest_decision_at=first_start)
        sg=verify_snapshot_clock(h.signal_clock,frames,snapshot_id=snapshot_id,instrument_id=asset["instrument_id"],
            timeframe=context.timeframe,market_as_of=signal,latest_decision_at=decision_at)
        if p is None:
            reasons.append("ACTUAL_PRIOR_CLOCK_OR_PRE_TOUCH_TIME_UNVERIFIED")
        if sg is None:
            reasons.append("ACTUAL_SIGNAL_CLOCK_PROOF_UNVERIFIED")
        if p is not None and sg is not None:
            from .formal_v2_clock import V2VerifiedSnapshot
            if type(p)is V2VerifiedSnapshot or type(sg)is V2VerifiedSnapshot:
                from src.production.structure.formal_obstacle_v2 import digest
                if (type(p)is not V2VerifiedSnapshot or type(sg)is not V2VerifiedSnapshot
                        or h.evidence_reference!=digest([p.evidence_reference,sg.evidence_reference])):
                    reasons.append("ACTUAL_V2_PAIRED_REVIEW_REFERENCE_MISMATCH")
            lookup={z.zone_id:z for z in p.zones}
            expected=lookup.get(h.zone.zone_id) if h.zone else None
            parent=lookup.get(h.parent_zone.zone_id) if h.parent_zone else None
            if (h.zone!=(ZoneEvidence.from_structure(expected,source_verified=True) if expected else None)
                or h.parent_zone!=(ZoneEvidence.from_structure(parent,source_verified=True) if parent else None)
                or h.obstacles!=sg.obstacles
                or dict(sg.direction_by_tf)!=dict(h.signal_market_directions)
                or sg.higher_retracement!=h.higher_retracement or sg.higher_structure_verified!=h.higher_structure_verified):
                reasons.append("ACTUAL_CLOCK_SNAPSHOT_ZONE_OR_OBSTACLE_PAYLOAD_MISMATCH")
            actual_signal=_utc(h.signal_clock.decision_at)
            if any(_utc(v.observed_at) is None or _utc(v.observed_at)<=actual_signal for v in context.path_references.values()) or (context.quote is not None and (_utc(context.quote.observed_at) is None or _utc(context.quote.observed_at)<=actual_signal)):
                reasons.append("QUOTE_PRECEDES_ACTUAL_SIGNAL_DECISION")
    elif h.prior_clock is not None or h.signal_clock is not None:
        reasons.append("EXPLICIT_CLOCK_MODE_REQUIRED")
    if h.point_in_time_revisions_verified is not True:
        reasons.append("POINT_IN_TIME_SOURCE_REVISION_EVIDENCE_MISSING")
    if h.prior_verified is not True or h.zone_set_verified is not True or h.obstacle_set_verified is not True:
        reasons.append("HISTORICAL_STRUCTURE_OR_OBSTACLE_SET_NOT_VERIFIED")
    # Require independently rebuilt prefix (bar counts and content, not
    # metadata that can be accidentally taken from today's snapshot).
    if dict(h.prior_prefix_digests)!=historical_prefix_digests(frames,prior) or dict(h.signal_prefix_digests)!=historical_prefix_digests(frames,signal):
        reasons.append("HISTORICAL_PREFIX_DATA_DIGEST_MISMATCH")
    for tf in {"MN","W1","D1",context.timeframe}:
        count=int((pd.DatetimeIndex(frames[tf].index).tz_convert("UTC")<=prior).sum())
        if count<MINIMUM[tf]:
            reasons.append(f"{tf}_HISTORICAL_PREFIX_INSUFFICIENT")
    if h.zone is not None:
        if not _verified_zone(h.zone,prior) or h.zone.associated_mn_w1 is not True:
            reasons.append("PRE_SIGNAL_FROZEN_ZONE_NOT_VERIFIED")
        parent=h.parent_zone
        if (not _verified_zone(parent,prior) or parent.timeframe not in {"MN","W1"} or parent.kind!=h.zone.kind
                or not _nonnegative(parent.zone_stars) or parent.zone_stars<3.5 or h.parent_link_verified is not True
                or h.linked_parent_id!=parent.zone_id):
            reasons.append("PRE_SIGNAL_MONTH_WEEK_PARENT_LINK_NOT_VERIFIED")
        elif h.zone.timeframe in {"D1","H4"} and h.zone.parent_stars!=parent.zone_stars:
            reasons.append("PARENT_STAR_VERSION_MISMATCH")
        elif h.zone.timeframe in {"MN","W1"} and h.zone.zone_id!=parent.zone_id:
            reasons.append("MONTH_WEEK_SELF_PARENT_ID_MISMATCH")
    elif h.parent_zone is not None:
        reasons.append("NO_ZONE_MUST_NOT_HAVE_PARENT")
    for o in h.obstacles:
        times=(_utc(o.created_at),_utc(o.confirmed_at))
        if (not typed_obstacle_id(o.obstacle_id) or o.evidence_verified is not True or o.valid is not True or any(t is None or t>signal for t in times)
                or not typed_obstacle_bounds(o.lower,o.upper)):
            reasons.append("SIGNAL_TIME_OBSTACLE_EVIDENCE_UNVERIFIED_OR_FUTURE")
            break
    if dict(h.signal_market_directions)!=dict(context.market_directions):
        reasons.append("SIGNAL_TIME_STRUCTURE_CONTEXT_MISMATCH")
    if h.higher_structure_verified!=context.higher_structure_verified or h.higher_retracement!=context.higher_retracement:
        reasons.append("SIGNAL_TIME_RETRACEMENT_CONTEXT_MISMATCH")
    if any(_utc(v.observed_at) is None or _utc(v.observed_at)<=signal for v in context.path_references.values()):
        reasons.append("ACTUAL_PATH_REFERENCE_PRECEDES_SIGNAL")
    if context.quote is not None and (_utc(context.quote.observed_at) is None or _utc(context.quote.observed_at)<=signal):
        reasons.append("CURRENT_QUOTE_PRECEDES_SIGNAL")
    # Historical snapshot provides verified evidence for flags the scanner uses.
    if context.zone_set_verified is not True or context.obstacles_verified is not True:
        reasons.append("PA_CONTEXT_ZONE_OBSTACLE_EVIDENCE_UNVERIFIED")
    return reasons

def _plan(result,path,ctx,h,asset,*,cutoff_idx,provenance):
    """Canonical plan for decisions.combine_asset; keep all prices tied to path."""
    q_verified=ctx.quote is not None and ctx.quote.verified is True and ctx.quote_current is True
    price=path.effective_current_price
    actual=path.current_valid==TRUE and path.rr_status=="VERIFIED"
    valid_prices=price is not None and path.stop is not None and path.target is not None and (
        path.stop<price<path.target if result.direction=="long" else path.target<price<path.stop)
    current=path.status=="CURRENT"
    ready=path.formal_score_ready==TRUE
    if current:
        status="ELIGIBLE" if path.eligible==TRUE else "CURRENT" if ready else "UNKNOWN"
    else:
        status=path.status
    zone=h.zone
    parent=h.parent_zone
    atr=result.evidence.get("atr20_before_pattern")
    # D1 ATR for ETF stop-distance is NOT inferred from H4 nor research.
    stop_atr=(abs(price-path.stop)/atr if result.timeframe=="D1" and valid_prices and _positive(atr) else None)
    from .formal_v2_clock import V2SnapshotClockEvidence
    def clock_batch(clock):
        # Only called after historical validation has passed; the actual V2
        # clock root is independently read by verify_snapshot_clock.
        if type(clock)is V2SnapshotClockEvidence:return clock.universe.root.registry_batch_id
        return getattr(getattr(clock,"snapshot",None),"registry_batch_id",None)
    source={"historical_evidence_ref":h.evidence_reference,"clock_scope":provenance.get("clock_scope"),
            "prior_registry_batch":clock_batch(h.prior_clock),
            "signal_registry_batch":clock_batch(h.signal_clock),
            "cost_review_status":provenance.get("cost_review_status"),
            "score_inputs_sha256":score_input_sha256(path.score_receipt)}
    live_path=next((x for x in reversed(path.life)
                    if x.get("interpretation")=="TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL"),None)
    if live_path is not None:
        source["live_quote_path_receipt"]={"status":"VERIFIED_NO_BOUNDARY" if live_path["status"]=="LIVE_QUOTE_PATH_VERIFIED_NO_BOUNDARY" else live_path["status"],
            "evidence_sha256":live_path.get("quote_path_sha256"),"actual_order_fill":None}
    full_history=next((x for x in reversed(path.life)
                       if x.get("interpretation")=="TYPED_FULL_QUOTE_HISTORY_NOT_FILL"),None)
    if full_history is not None:
        source["typed_full_quote_history_receipt"]={"status":full_history["status"],
            "evidence_sha256":full_history.get("quote_path_sha256"),"actual_order_fill":None}
    barrier=(result.evidence.get("path_obstacles") or {}).get(path.path_id) or {}
    # E1 freezes scope at signal close; all other paths use their own
    # legal planned entry. The kernel records the actual search origin.
    origin_kind="FROZEN_SIGNAL_CLOSE" if path.path_id=="E1" else "FROZEN_PLANNED_ENTRY"
    source["obstacle_search_origin"]=(result.evidence.get("signal_ohlc") or {}).get("close") if path.path_id=="E1" else path.intended_entry
    source["obstacle_search_origin_kind"]=origin_kind
    geometry={"obstacle_id":barrier.get("obstacle_id"),"lower":barrier.get("lower"),"upper":barrier.get("upper"),
              "role":barrier.get("kind"),"stars":barrier.get("stars"),
              "kind":"horizontal" if barrier.get("evidence_type")=="support_resistance" else barrier.get("evidence_type"),
              "target_buffer":max(ctx.tick,.05*atr) if _positive(ctx.tick) and _positive(atr) else None,
              "atr20_before_signal":atr,"tick_size":ctx.tick,
              "search_origin":(result.evidence.get("path_obstacle_search_origins") or {}).get(path.path_id),
              "search_origin_kind":origin_kind,
              "confirmed_at":barrier.get("confirmed_at"),"created_at":barrier.get("created_at")}
    plan={"method":"PA","direction":result.direction,"timeframe":result.timeframe,
      "instrument_id":h.instrument_id,"symbol":ctx.instrument,"snapshot_id":h.snapshot_id,
      "analysis_cutoff":_utc(ctx.analysis_cutoff).isoformat(),
      "status":status,"path_id":path.path_id,"score":path.score if ready else None,"score_verified":ready,
      "confirmed_age_bars":cutoff_idx-result.signal_idx,
      "score_details":{**path.score_detail,"score":path.score} if ready else None,
      "score_receipt":path.score_receipt or None,"observation_score":path.score,
      "observation_score_details":dict(path.score_detail),
      "score_status":"INDEPENDENT_AWARDED" if ready else "OBSERVATION_ONLY_FORMAL_SCORE_UNAVAILABLE",
      "first_obstacle_id":barrier.get("obstacle_id"),"adapter_source_binding":source,
      "rr_net":path.rr_net if path.rr_status=="VERIFIED" else None,
      "rr_estimated":path.rr_net if path.rr_status=="ESTIMATED" else None,
      "rr_current":path.rr_current,"rr_plan":path.rr_plan,"rr_standard":result.RR_standard,"rr_best":result.RR_best,
      "cost_evidence_kind":ctx.cost_basis.evidence_kind if ctx.cost_basis else None,
      "quote_verified":q_verified,"cost_verified":(
          None if status=="UNKNOWN" and path.rr_status=="UNKNOWN" and ctx.costs_verified is not False
          else ctx.costs_verified is True and path.rr_status=="VERIFIED"),
      "rr_high_reviewed":ctx.rr_gt8_reviewed,
      "zone_stars":parent.zone_stars if parent else None,"zone_id":zone.zone_id if zone else None,
      "zone_version":zone.zone_version if zone else None,
      "parent_zone_id":parent.zone_id if parent else None,"parent_zone_version":parent.zone_version if parent else None,
      "zone_lower":zone.zone_lower if zone else None,"zone_upper":zone.zone_upper if zone else None,
      "entry":price,"entry_type":path.entry_type,"planned_entry":path.intended_entry,"stop":path.stop,"target":path.target,
      "signal_time":result.signal_time,"confirmation_time":result.signal_time,
      "event_id":result.event_id+"|"+path.path_id,
      "stop_distance_d1_atr":stop_atr,"pa_plus":(result.PA_plus if path.rr_status=="VERIFIED" and path.rr_net is not None and path.rr_net>=2 else FALSE),
      "common":{"data_quality":ctx.data_quality in {"S","A","B"},"checks_5_of_5":len(ctx.data_checks)==5 and all(_truth(v) is True for v in ctx.data_checks),
        "effective_mw_zone":_truth(result.A_pass),"direction_known":result.direction in {"long","short"},
        "entry_verified":actual if current else None,"stop_valid":valid_prices if current else None,
        "target_verified":valid_prices and h.obstacle_set_verified is True if current else None,
        "rr_current_net":path.rr_net>=1.5 if path.rr_net is not None and path.rr_status=="VERIFIED" else None,
        "active_lifecycle":None if status=="UNKNOWN" else current,
        "path_resolved":ctx.path_conflict_clear is True and path.status!="PATH_UNKNOWN",
        "tool_direction_allowed":ctx.direction_allowed,"special_risk_resolved":ctx.liquidity_valuation_clear},
      "independent":{"signal":_truth(result.PA_Signal),"entry_path_current":_truth(path.current_valid),
         "specific_conditions":_truth(result.PA_Signal)},
      "adapter_path_reason":path.reason,
      **({"sixth_close_history_freshness":1} if any(x.get("history_freshness")==1 for x in path.life) else {}),
      # Intentionally no special asset flags are invented here. decisions.py
      # independently requires explicit mapped tool/contract/liquidity facts.
    }
    if path.rr_status=="VERIFIED" and path.rr_net is not None and q_verified:
        current_quote=ctx.quote.buy if result.direction=="long" else ctx.quote.sell
        plan["execution_binding"]=make_execution_binding(plan,first_reference=path.entry_reference,
             current_quote=current_quote,cost_win=ctx.cost_win,cost_loss=ctx.cost_loss,
             basis_payload=cost_basis_payload(ctx.cost_basis),target_geometry=geometry,source=source)
    else:plan["execution_binding"]=None
    return plan

def evaluate_pa_adapter(frames:Mapping[str,pd.DataFrame],asset:Mapping,
                        snapshot_id:str|None,signal_idx:int,direction:str,
                        context:PAContext,historical:HistoricalPAEvidence|None=None,
                        *,as_of,pattern_name:str|None=None,synthetic_fixture:bool=False,market_as_of=None,
                        quote_archive=None,timed_cost=None):
    """Evaluate ONE formal PA candidate only with complete approved evidence.

    No automatic historical enumeration or live quote/actual-cost acquisition
    happens here. Missing provenance returns NOT_RUN/UNKNOWN; candidate
    qualification is never substituted with research PA0.
    """
    cutoff=_utc(as_of)
    if cutoff is None:return _result("NOT_RUN",["ANALYSIS_AS_OF_NOT_TIMEZONE_AWARE"])
    if not snapshot_id or not isinstance(context,PAContext):return _result("NOT_RUN",["APPROVED_SNAPSHOT_OR_PA_CONTEXT_MISSING"])
    if direction not in {"long","short"}:return _result("NOT_RUN",["DIRECTION_UNKNOWN"])
    if context.scoped_targets is not None or context.scoped_target_lane is not None:
        return _result("NOT_RUN",["SCOPED_PA_TARGET_REQUIRES_ISOLATED_SOURCE_BRIDGE_NOT_ACTUAL_ADAPTER"])
    market=cutoff if market_as_of is None else _utc(market_as_of)
    if market is None or market>cutoff or (market_as_of is not None and cutoff>pd.Timestamp.now(tz="UTC")):
        return _result("NOT_RUN",["ACTUAL_DECISION_CLOCK_INVALID"])
    reasons=_verify_approved(frames,asset,context,market,decision_at=cutoff if market_as_of is not None else None)
    if reasons:return _result("NOT_RUN",reasons)
    frame=frames[context.timeframe]
    if not isinstance(signal_idx,int) or isinstance(signal_idx,bool) or not 0<=signal_idx<len(frame):
        return _result("NOT_RUN",["SIGNAL_INDEX_NOT_IN_APPROVED_FRAME"])
    if pattern_name is None and historical is not None:pattern_name=historical.pattern_name
    context,reference_rejections=_exclude_outside_session_references(context,frame)
    try:
        reasons=_verify_historical(historical,frames,asset,context,snapshot_id,signal_idx,pattern_name,decision_at=cutoff if market_as_of is not None else None)
    except (ValueError,TypeError,KeyError,AttributeError) as ex:
        return _result("NOT_RUN",["HISTORICAL_EVIDENCE_CONTRACT_ERROR:"+type(ex).__name__])
    reasons.extend(_precheck(context,cutoff))
    q_at=_utc(context.quote.observed_at) if context.quote else None
    if q_at is not None and q_at<_utc(frame.index[-1]):
        reasons.append("CURRENT_QUOTE_PRECEDES_LAST_COMPLETE_BAR")
    if market_as_of is not None and q_at is not None:
        latest=frame.iloc[-1];available=_utc(latest.get("retrieved_at",latest.get("revision_published_at",latest.get("published_at"))))
        if available is None or q_at<available:
            reasons.append("CURRENT_QUOTE_PRECEDES_LAST_BAR_AVAILABILITY")
    if q_at is not None and any(_utc(ref.observed_at) is not None and _utc(ref.observed_at)>q_at
                                 for ref in context.path_references.values() if isinstance(ref,EntryEvidence)):
        reasons.append("PATH_REFERENCE_AFTER_CURRENT_QUOTE")

    from src.production.costs import validate_cost_basis,review_cost_basis
    cb=context.cost_basis
    opts=dict(expected_win=context.cost_win,expected_loss=context.cost_loss,
      expected_source=context.cost_source,instrument_id=asset.get("instrument_id"),direction=direction)
    review=review_cost_basis(cb,**opts)
    if validate_cost_basis(cb,allow_synthetic=synthetic_fixture is True,**opts) is not True:
        reasons.append("TYPED_ACTUAL_COST_BASIS_UNVERIFIED")
        reasons.extend(review.reasons)
    elif cb.evidence_kind=="SYNTHETIC" and synthetic_fixture is not True:
        reasons.append("SYNTHETIC_COST_NOT_ALLOWED_IN_PRODUCTION")

    if market_as_of is None and synthetic_fixture is not True:
        reasons.append("ACTUAL_TWO_CLOCK_RECEIPT_REQUIRED_FOR_PRODUCTION")
    if reasons:
        response=_result("NOT_RUN",reasons)
        from .formal_rr_join import unknown
        response['formal_path_rr_evidence']={p:unknown(p,'PRECHECK_SOURCE_OR_COST_UNVERIFIED',synthetic=synthetic_fixture is True)
            for p in context.path_references if p in {f'E{i}'for i in range(1,8)}}
        response["path_reference_rejections"]=reference_rejections
        return response
    provenance={"snapshot_id":snapshot_id,"instrument_id":asset.get("instrument_id"),"analysis_cutoff":cutoff.isoformat(),
      "market_as_of":market.isoformat(),"clock_scope":"ACTUAL_EXPLICIT" if market_as_of is not None else "EXACT_CLOSE_LEGACY",
      "prior_as_of":_utc(historical.prior_as_of).isoformat(),"signal_as_of":_utc(historical.signal_as_of).isoformat(),
      "prior_prefix_digests":dict(historical.prior_prefix_digests),"signal_prefix_digests":dict(historical.signal_prefix_digests),
      "origin":historical.origin,"evidence_reference":historical.evidence_reference,
      "cost_evidence_kind":review.evidence_kind,"cost_review_status":review.status,
      "synthetic_fixture":synthetic_fixture is True}
    try:
        from .formal_rr_join import classify_bound_plan,unknown
        from .pa_execution_clock import prepare
        rr_evidence={};clock_evidence={}
        def safe_clock_error(exc):
            msg=str(exc)
            return msg if msg and len(msg)<=160 and all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_:,' for c in msg) else 'PA_EXECUTION_CLOCK_REJECTED:'+type(exc).__name__

        clock_requested=quote_archive is not None or timed_cost is not None
        binder=None;clock_error=None
        if clock_requested:
            try:
                original_tape=context.live_quote_path
                context,binder=prepare(frame,asset,context,historical,signal_idx,cutoff,quote_archive,timed_cost,
                    synthetic=synthetic_fixture is True,explicit=market_as_of is not None)
                provenance["typed_live_quote_path_source"]="RECONSTRUCTED_FROM_EXACT_QUOTE_ARCHIVE"
                provenance["typed_caller_live_quote_tape_replaced"]=original_tape is not None and original_tape!=context.live_quote_path
            except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError) as exc:
                clock_error=safe_clock_error(exc)

        result=evaluate_pa(frame,direction,signal_idx,historical.zone,historical.obstacles,context,
                           cutoff_idx=len(frame)-1,pattern_name=pattern_name)
        plans=[_plan(result,p,context,historical,asset,cutoff_idx=len(frame)-1,provenance=provenance) for p in result.paths if not p.path_id.startswith("E8_")]
        for p in plans:p["synthetic_fixture"]=synthetic_fixture is True
        # decisions.assess_plan treats non-ELIGIBLE plan lifecycle as false.
        # Keep unresolved candidate paths in result/observed_plans rather than
        # flattening UNKNOWN into a false method-state at asset aggregation.
        unresolved=result.eligible!=TRUE and (result.eligible==UNKNOWN or any(p.status in {"UNKNOWN","PATH_UNKNOWN"} for p in result.paths))
        response=_result("UNKNOWN" if unresolved else "RUN",result.reasons,
                         result=result.to_dict(),plans=() if unresolved else plans,provenance=provenance)
        # Retain strict Path-RR qualification separately from the original
        # full strategy/ranking gate. Missing actual cost clock remains
        # UNKNOWN rather than converting an estimated/conditional RR.
        by_path={p.path_id:p for p in result.paths}
        for p in plans:
            path=by_path[p['path_id']]
            times=None;receipt=None;error=clock_error
            if binder is not None:
                try:times,receipt=binder(path,direction,p)
                except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError) as exc:error=safe_clock_error(exc)
            if clock_requested and receipt is None:
                # This independent path may fail its quote/tariff proof
                # without poisoning an already verified sibling path.
                rr_evidence[p['path_id']]=unknown(p['path_id'],'PA_TYPED_EXECUTION_CLOCK_UNPROVED',synthetic=synthetic_fixture is True)
                clock_evidence[p['path_id']]={'status':'UNKNOWN','reason':error or 'PA_EXECUTION_CLOCK_UNAVAILABLE'}
                continue
            if receipt is not None:
                clock_evidence[p['path_id']]=receipt
                p['pa_execution_clock_evidence']=receipt
                # Exact clock receipt belongs to both the source and RR
                # arithmetic transport; neither is a new market signer.
                p['adapter_source_binding']['pa_execution_clock_sha256']=receipt['receipt_sha256']
                for k in ('obstacle_universe_sha256','selected_geometry_sha256','rr_high_reviewed'):
                    p['adapter_source_binding'][k]=receipt[k]
                p['execution_binding']['source']=p['adapter_source_binding']
            rr_evidence[p['path_id']]=classify_bound_plan(p,
                synthetic=synthetic_fixture is True,obstacle_complete=historical.obstacle_set_verified is True,
                protection_verified=(path.stop is not None and path.target is not None and result.A_pass==TRUE),
                entry_reference_verified=path.rr_status=='VERIFIED' and path.entry_reference is not None,
                cost_review_status=review.status,
                source_clock_verified=receipt is not None and receipt['actual_clock_verified'] is True,
                clock_times=times)
        for p in plans:p['formal_path_rr_evidence']=rr_evidence[p['path_id']]
        response['pa_execution_clock_evidence']=clock_evidence
        response['formal_path_rr_evidence']=rr_evidence
        response["observed_plans"]=plans
        response["path_reference_rejections"]=reference_rejections
        return response
    except (ValueError,TypeError,KeyError,AttributeError,IndexError) as ex:
        return _result("UNKNOWN",["FORMAL_PA_EVALUATION_ERROR:"+type(ex).__name__],provenance=provenance)
