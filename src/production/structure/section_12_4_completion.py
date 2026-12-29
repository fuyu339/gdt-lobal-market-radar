"""Independent approved §12.4 A completion computation, research only.

No market authorization, authoritative calendar signer, actual registry or
directional role proof is created by this pure calculator. Explicit synthetic
schedule and separately authorized development reconstruction are distinct
from actual historical availability. Consumer must independently bind exact
approved source and calendar, then separately qualify role and prior version.
"""
from hashlib import sha256
from pathlib import Path
import math
from numbers import Integral,Real
import pandas as pd
from .reviewer import prefix,stamp,digest,_nominal_h4_fast_rows

DEFINITION_SHA256="afd95fd58a91ae980e21ffe852d9d47aa980dfe08f59f5d46fc7663950d8c9a2"
DEFINITION_VERSION="V1.2-SECTION-12.4-COMPLETION-A-FROZEN-20261224.1"
DEFINITION=Path(__file__).resolve().parents[3]/"docs/research-v1.2/section-12-4-completion-A-frozen-2026-12-24.json"
TF=("MN","W1","D1","H4")
RESEARCH_LANES=("SYNTHETIC_ONLY","AUTHORIZED_DEVELOPMENT_RECONSTRUCTION")
def _numeric(v):
    # Exact represented source numeric ordering; canonical pipeline uses
    # real float/int OHLC. Never coerce strings, Decimal or unknown units.
    if isinstance(v,bool) or not isinstance(v,Real) or not math.isfinite(v) or v<=0:
        raise ValueError("CANONICAL_NUMERIC_PRICE_REQUIRED")
    x=float(v)
    if v!=x:raise ValueError("CANONICAL_PRICE_REPRESENTATION_LOSS")
    return x
def _clock_rows(f):
    return tuple((str(t),str(r.published_at),
                  str(r.revision_published_at) if "revision_published_at" in f else str(r.published_at),
                  str(r.retrieved_at),int(r.revision)) for t,r in f.iterrows())
def _material(f,explicit):
    bars=([(str(t),*(_numeric(v) for v in row)) for t,row in
           zip(f.index,f[["open","high","low","close"]].itertuples(index=False,name=None))]
          if not explicit and _nominal_h4_fast_rows(f) else
          [(str(t),*(_numeric(r[k]) for k in ("open","high","low","close"))) for t,r in f.iterrows()])
    return {"bars":bars,
            "source":str(f.source_id.iloc[0]),"instrument":str(f.instrument_id.iloc[0]),"timeframe":str(f.timeframe.iloc[0]),
            "clock_rows":_clock_rows(f) if explicit else tuple((str(t),str(v)) for t,v in zip(f.index,f.published_at)) if "published_at" in f else None}
def audit_section_12_4_completion(frame,zone,*,expected_bar_ends,market_as_of,decision_at,
                                  instrument_id,source_id,lane):
    """Single receipt; no caller-supplied prepared data or scope cache."""
    return _audit_completion(frame,zone,expected_bar_ends=expected_bar_ends,market_as_of=market_as_of,
        decision_at=decision_at,instrument_id=instrument_id,source_id=source_id,lane=lane,memo={})

def audit_section_12_4_completion_batch(frame,zones,*,expected_bar_ends,market_as_of,decision_at,
                                        instrument_id,source_id,lane):
    """Exact same independent receipts for one immutable source/calendar scope.

    The cache is local to a single invocation, keyed by timeframe only
    because frame, expected schedule, instrument, source, cut and lane are
    fixed by this call. No caller can supply a valid-looking cached receipt.
    Every raw zone's threshold, id, origin, completion and proof are still
    independently checked. Never persist this cache or reuse across cutoffs.
    """
    safe=frame.copy(deep=True) if isinstance(frame,pd.DataFrame) else frame
    try:expected=tuple(expected_bar_ends)
    except TypeError:expected=expected_bar_ends
    memo={}
    return tuple(_audit_completion(safe,z,expected_bar_ends=expected,market_as_of=market_as_of,
        decision_at=decision_at,instrument_id=instrument_id,source_id=source_id,lane=lane,memo=memo) for z in zones)

def _audit_completion(frame,zone,*,expected_bar_ends,market_as_of,decision_at,
                      instrument_id,source_id,lane,memo):
    out={"definition_version":DEFINITION_VERSION,"definition_sha256":DEFINITION_SHA256,
         "lane":lane,"instrument_id":instrument_id,"source_id":source_id,
         "status":"UNKNOWN","reason":None,"threshold_index":None,"threshold_market_at":None,
         "completion_index":None,"completion_market_at":None,"completion_source_available_at":None,
         "completion_research_known_at":None,"completion_actual_known_at":None,
         "completion_admits_independent_position_audit":False,"formal_role_eligible":False,
         "formal_eligible":False,"role_lifecycle_verified":False,"fusion_verified":False,
         "historical_actual_registry_verified":False,"actual_source_authority_verified":False,
         "actual_calendar_authority_verified":False,"actual_historical_publication_verified":False,
         "immutable_completion_proof":None}
    def finish(status,reason=None):
        out.update(status=status,reason=reason)
        return {**out,"proof_sha256":digest(out)}
    try:
        if sha256(DEFINITION.read_bytes()).hexdigest()!=DEFINITION_SHA256:
            return finish("UNKNOWN","FROZEN_DEFINITION_HASH_MISMATCH")
        if lane not in (*RESEARCH_LANES,"ACTUAL_OBSERVED"):
            return finish("UNKNOWN","EXPLICIT_COMPLETION_LANE_REQUIRED")
        tf=zone.timeframe;cut=stamp(market_as_of);deadline=stamp(decision_at)
        out.update(market_as_of=cut.isoformat(),decision_at=deadline.isoformat(),timeframe=tf,raw_zone_id=zone.zone_id)
        if tf not in TF or deadline<cut:return finish("UNKNOWN","INVALID_TIMEFRAME_OR_DECISION_CLOCK")
        if tf not in memo:
            expected=tuple(stamp(v) for v in expected_bar_ends)
            if not expected or any(a>=b for a,b in zip(expected,expected[1:])):
                return finish("UNKNOWN","INVALID_EXPECTED_BAR_CALENDAR")
            expected=tuple(v for v in expected if v<=cut)
            if not expected or expected[-1]!=cut:
                return finish("UNKNOWN","EXPECTED_CALENDAR_NOT_THROUGH_CUTOFF")
            # Authority of this expected schedule is external. Exact observed
            # membership is checked here, never infer a holiday from absent bars.
            required={"source_id","instrument_id","open","high","low","close","is_closed"}
            if lane!="SYNTHETIC_ONLY":required.add("timeframe")
            if not isinstance(frame,pd.DataFrame) or not required.issubset(frame.columns):
                return finish("UNKNOWN","SOURCE_IDENTITY_OR_RAW_FIELDS_MISSING")
            if (not isinstance(frame.index,pd.DatetimeIndex) or frame.index.tz is None
                or not frame.index.is_unique or not frame.index.is_monotonic_increasing):
                return finish("UNKNOWN","DUPLICATE_OR_UNORDERED_SOURCE_BARS")
            candidate=frame.loc[:cut].copy()
            if lane=="SYNTHETIC_ONLY" and "timeframe" not in candidate:candidate["timeframe"]=tf
            if tuple(stamp(t) for t in candidate.index)!=expected:
                return finish("UNKNOWN","EXPECTED_BAR_MISSING_OR_EXTRA")
            if (not instrument_id or not source_id or not candidate.instrument_id.eq(instrument_id).all()
                or not candidate.source_id.eq(source_id).all() or not candidate.timeframe.eq(tf).all()):
                return finish("UNKNOWN","CROSS_SOURCE_INSTRUMENT_OR_PERIOD")
            if lane=="SYNTHETIC_ONLY" and not (instrument_id.startswith("SYNTHETIC_") and source_id.startswith("SYNTHETIC_")):
                return finish("UNKNOWN","ISOLATED_SYNTHETIC_SOURCE_REQUIRED")
            explicit={"bar_start","bar_end","published_at","revision","retrieved_at"}.issubset(candidate.columns)
            clock_fields={"published_at","revision_published_at","retrieved_at","revision"}
            # Existing isolated closed-bar toy contract explicitly publishes at
            # each bar close; it has no real retrieval/revision vintage. Never
            # extend this exception to actual or development market data.
            toy_close_clock=(lane=="SYNTHETIC_ONLY" and not explicit
                and clock_fields.intersection(candidate.columns)=={"published_at"}
                and all(stamp(v)==stamp(t) for t,v in zip(candidate.index,candidate.published_at)))
            if lane!="AUTHORIZED_DEVELOPMENT_RECONSTRUCTION" and not (explicit or toy_close_clock):
                return finish("UNKNOWN","SOURCE_AVAILABLE_CLOCK_REQUIRED")
            if not explicit and not toy_close_clock and clock_fields.intersection(candidate.columns):
                return finish("UNKNOWN","PARTIAL_SOURCE_AVAILABLE_CLOCK")
            f=prefix(candidate,cut,instrument_id,availability_cutoff=deadline if explicit else None)
            fields={k:[_numeric(v) for v in f[k]] for k in ("open","high","low","close")}
            o,h,l,c=(fields[k] for k in ("open","high","low","close"))
            material=_material(f,explicit)
            calendar_material=tuple(v.isoformat() for v in expected)
            cal_sha=digest(calendar_material);prefix_sha=digest(material)
            availability_by_idx=[]
            last_available=None
            for row_idx in range(len(f)):
                raw_clock=material["clock_rows"][row_idx] if material["clock_rows"] is not None else None
                observed=(max(stamp(v) for v in raw_clock[1:4]) if explicit else
                          stamp(raw_clock[1]) if toy_close_clock else None)
                if observed is not None:last_available=max(last_available,observed) if last_available is not None else observed
                availability_by_idx.append(last_available)
            memo[tf]=(f,expected,explicit,toy_close_clock,o,h,l,c,material,calendar_material,cal_sha,prefix_sha,availability_by_idx)
        f,expected,explicit,toy_close_clock,o,h,l,c,material,calendar_material,cal_sha,prefix_sha,availability_by_idx=memo[tf]
        out["calendar_input_sha256"]=cal_sha
        out["calendar_membership_exact"]=True
        out["current_source_prefix_sha256"]=prefix_sha
        if (zone.kind not in ("support","resistance") or zone.evidence_types!=("impulse_origin",)
            or zone.active is not False or zone.role_status!="AUXILIARY_CANDIDATE" or zone.zone_version!=1
            or zone.zone_stars!=2. or zone.test_count!=0 or zone.reactions or zone.reaction_atr is not None
            or zone.last_test_at is not None or zone.first_recognized_at is not None
            or zone.parent_zone_id is not None or zone.parent_stars is not None or len(zone.anchor_dates)!=1):
            return finish("UNKNOWN","IMPULSE_RAW_STATE_UNVERIFIED")
        i=int(f.index.get_loc(zone.anchor_dates[0]));s=1 if zone.kind=="support" else -1
        if i<20:return finish("UNKNOWN","ATR20_PREVIOUS_CLOSE_WARMUP_UNPROVED")
        if i+1>=len(c):return finish("UNKNOWN","NO_ADVANCE_OBSERVED")
        # Independent 20 TR ending immediately before the first advance; no
        # startup TR without previous close or later ATR substitution.
        tr=[max(h[j]-l[j],abs(h[j]-c[j-1]),abs(l[j]-c[j-1])) for j in range(i-19,i+1)]
        atr=math.fsum(tr)/20
        if not math.isfinite(atr) or atr<=0:return finish("UNKNOWN","FROZEN_ATR20_UNPROVED")
        # Run baseline must immediately precede first strict advance.
        if s*(c[i]-c[i-1])>0:return finish("UNKNOWN","ORIGIN_INSIDE_EXISTING_ADVANCING_RUN")
        threshold=k=None
        for j in range(i+1,len(c)):
            if s*(c[j]-c[j-1])<=0:k=j;break
            if threshold is None and j-i>=3 and s*(c[j]-c[i])>=1.5*atr:threshold=j
        if threshold is None:return finish("THRESHOLD_NOT_MET","INDEPENDENT_FIRST_THRESHOLD_NOT_REPRODUCED")
        expected_id=sha256((tf+"|"+zone.kind+"|impulse_origin|"+repr(tuple(str(x) for x in zone.anchor_dates))).encode()).hexdigest()[:20]
        # No epsilon on represented threshold, geometry or timestamp identity.
        if (zone.zone_id!=expected_id or zone.created_idx!=threshold or zone.confirmed_idx!=threshold
            or stamp(zone.created_at)!=stamp(f.index[threshold]) or stamp(zone.confirmed_at)!=stamp(f.index[threshold])
            or zone.zone_lower!=l[i] or zone.zone_upper!=h[i]):
            return finish("UNKNOWN","THRESHOLD_GEOMETRY_ID_CLOCK_OR_NUMERIC_MISMATCH")
        out.update(threshold_index=threshold,threshold_market_at=stamp(f.index[threshold]).isoformat(),
                   origin_index=i,origin_market_at=stamp(f.index[i]).isoformat(),frozen_ATR20=atr,
                   geometry=(l[i],h[i]),threshold_displacement=s*(c[threshold]-c[i]))
        if k is None:
            # Future completion remains right censored, but in the isolated
            # exact-calendar synthetic lane the entire known prefix can prove
            # the narrower negative: this candidate cannot be used yet.
            # A missing/late source clock or non-synthetic lane never receives
            # this cutoff-only evidence. It grants no role or future exclusion.
            last_available=availability_by_idx[-1]
            if lane=="SYNTHETIC_ONLY" and last_available is not None and cut<=last_available<=deadline:
                out["known_current_cutoff_noncompletion"]={
                    "scope":"SYNTHETIC_CURRENT_CUTOFF_ONLY",
                    "last_complete_bar_index":len(c)-1,
                    "strict_advances_through_cutoff":len(c)-1-i,
                    "last_complete_market_at":cut.isoformat(),
                    "last_source_available_at":last_available.isoformat(),
                    "source_prefix_sha256":prefix_sha,"calendar_sha256":cal_sha,
                    "future_completion":"RIGHT_CENSORED_UNKNOWN",
                    "formal_role_eligible":False}
            return finish("RIGHT_CENSORED_UNKNOWN","NO_FIRST_NONADVANCING_COMPLETE_CLOSE")
        end=stamp(f.index[k])
        availability=availability_by_idx[k]
        if explicit and availability>deadline:return finish("UNKNOWN","COMPLETION_SOURCE_LATE_AT_DECISION")
        # Slicing already validated canonical material yields exactly the
        # previous independent prefix serialization, without re-reading
        # source rows or changing the hash/availability at that prefix.
        through_material={**material,"bars":material["bars"][:k+1],
            "clock_rows":material["clock_rows"][:k+1] if material["clock_rows"] is not None else None}
        # Reconstruction never claims actual historical publication or
        # independently signed registry knowledge. At best causal market
        # completion + selected source's validated availability metadata.
        known=max(end,availability) if availability is not None else end
        imm={"raw_zone_id":zone.zone_id,"instrument_id":instrument_id,"source_id":source_id,"timeframe":tf,
             "definition_sha256":DEFINITION_SHA256,"origin_index":i,"origin_market_at":out["origin_market_at"],
             "threshold_index":threshold,"threshold_market_at":out["threshold_market_at"],
             "geometry":out["geometry"],"frozen_ATR20":atr,"strict_advances":k-i-1,
             "threshold_displacement":out["threshold_displacement"],"last_advancing_index":k-1,
             "last_advancing_market_at":stamp(f.index[k-1]).isoformat(),
             "completion_index":k,"completion_market_at":end.isoformat(),
             "completion_source_available_at":availability.isoformat() if availability is not None else None,
             "completion_research_known_at":known.isoformat() if lane in RESEARCH_LANES else None,
             "completion_actual_known_at":None,
             "termination":"FLAT" if c[k]==c[k-1] else "OPPOSITE",
             "source_prefix_through_completion_sha256":digest(through_material),
             "calendar_through_completion_sha256":digest(calendar_material[:k+1]),
             "actual_historical_registry_verified":False,"formal_role_eligible":False}
        imm["completion_proof_sha256"]=digest(imm)
        out.update(completion_index=k,completion_market_at=end.isoformat(),
                   completion_source_available_at=imm["completion_source_available_at"],
                   completion_research_known_at=imm["completion_research_known_at"],immutable_completion_proof=imm)
        if lane not in RESEARCH_LANES:
            return finish("UNKNOWN","ACTUAL_SOURCE_CALENDAR_AUDIT_REGISTRY_AUTHENTICATION_REQUIRED")
        out["completion_admits_independent_position_audit"]=True
        return finish("COMPLETION_PROVED_RESEARCH_ONLY","CONDITIONAL_EXACT_INPUTS_NO_FORMAL_ROLE_OR_ACTUAL_TIME")
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OSError,OverflowError) as exc:
        return finish("UNKNOWN","INVALID_COMPLETION_SOURCE_OR_PROVENANCE:"+str(exc))

def completion_receipt_hash_bound(receipt):
    """Internal consistency only, NEVER a signer, authorization or producer proof."""
    try:
        if not isinstance(receipt,dict) or receipt.get("definition_sha256")!=DEFINITION_SHA256 or receipt.get("formal_eligible") is not False or receipt.get("formal_role_eligible") is not False:
            return False
        if receipt.get("proof_sha256")!=digest({k:v for k,v in receipt.items() if k!="proof_sha256"}):return False
        imm=receipt.get("immutable_completion_proof")
        if imm is None:return receipt.get("completion_admits_independent_position_audit") is False
        return (imm.get("completion_proof_sha256")==digest({k:v for k,v in imm.items() if k!="completion_proof_sha256"})
                and receipt.get("completion_actual_known_at") is None and imm.get("formal_role_eligible") is False
                and all(receipt.get(k)==imm.get(k) for k in ("raw_zone_id","origin_index","threshold_index","completion_index",
                    "completion_market_at","completion_source_available_at","completion_research_known_at","completion_actual_known_at")))
    except (ValueError,TypeError,KeyError):return False


def current_cutoff_noncompletion_proved(proof):
    """Narrow negative of §12.4, only on an exact known synthetic prefix.

    A future completion time remains right-censored. This is internal proof
    consistency, not a signer: callers must recompute source/calendar, and
    the independent structure reviewer binds the specific raw identity.
    """
    try:
        n=proof["known_current_cutoff_noncompletion"]
        i,j,k=(proof["origin_index"],proof["threshold_index"],n["last_complete_bar_index"])
        return (completion_receipt_hash_bound(proof)
            and proof["lane"]=="SYNTHETIC_ONLY"
            and str(proof["instrument_id"]).startswith("SYNTHETIC_")
            and str(proof["source_id"]).startswith("SYNTHETIC_")
            and proof["status"]=="RIGHT_CENSORED_UNKNOWN"
            and proof["reason"]=="NO_FIRST_NONADVANCING_COMPLETE_CLOSE"
            and proof["calendar_membership_exact"] is True
            and proof["completion_index"] is None and proof["immutable_completion_proof"] is None
            and proof["completion_market_at"] is None and proof["completion_actual_known_at"] is None
            and proof["completion_research_known_at"] is None
            and proof["completion_admits_independent_position_audit"] is False
            and all(type(v) is int for v in (i,j,k))
            and 0<=i<i+3<=j<=k and n["strict_advances_through_cutoff"]==k-i
            and n["scope"]=="SYNTHETIC_CURRENT_CUTOFF_ONLY"
            and n["future_completion"]=="RIGHT_CENSORED_UNKNOWN"
            and n["formal_role_eligible"] is False
            and stamp(proof["threshold_market_at"])<=stamp(n["last_complete_market_at"])
            and stamp(n["last_complete_market_at"])==stamp(proof["market_as_of"])
            and stamp(proof["market_as_of"])<=stamp(n["last_source_available_at"])<=stamp(proof["decision_at"])
            and n["source_prefix_sha256"]==proof["current_source_prefix_sha256"]
            and n["calendar_sha256"]==proof["calendar_input_sha256"])
    except (ValueError,TypeError,KeyError,AttributeError):return False


def bind_current_cutoff_noncompletion(proof,raw,*,expected_bar_ends,review_prefix_sha256,review_market_at,review_decision_at):
    """Fresh reviewer-only source binding, no grant from a display status."""
    if not current_cutoff_noncompletion_proved(proof):return None
    try:
        market=stamp(review_market_at)
        expected=tuple(stamp(t) for t in expected_bar_ends if stamp(t)<=market)
        if (not expected or any(a>=b for a,b in zip(expected,expected[1:]))
            or expected[-1]!=stamp(proof["market_as_of"])
            or digest(tuple(t.isoformat() for t in expected))!=proof["calendar_input_sha256"]
            or not isinstance(review_prefix_sha256,str) or len(review_prefix_sha256)!=64
            or any(c not in "0123456789abcdef" for c in review_prefix_sha256)):
            return None
        if (proof["raw_zone_id"]!=raw.zone_id or proof["timeframe"]!=raw.timeframe
            or proof["threshold_index"]!=raw.confirmed_idx
            or stamp(proof["threshold_market_at"])!=stamp(raw.confirmed_at)
            or tuple(proof["geometry"])!=(raw.zone_lower,raw.zone_upper)
            or raw.active is not False or raw.role_status!="AUXILIARY_CANDIDATE"
            or stamp(proof["decision_at"])!=stamp(review_decision_at)
            or not stamp(proof["market_as_of"])<=stamp(review_market_at)<=stamp(review_decision_at)):
            return None
        from dataclasses import asdict
        body={"scope":"SYNTHETIC_CURRENT_CUTOFF_ONLY","reason":"SECTION_12_4_COMPLETE_PUSH_NOT_YET_KNOWN",
            "raw_zone_id":raw.zone_id,"timeframe":raw.timeframe,"raw_digest":digest(asdict(raw)),
            "geometry":(raw.zone_lower,raw.zone_upper),"threshold_market_at":proof["threshold_market_at"],
            "completion_proof_sha256":proof["proof_sha256"],"instrument_id":proof["instrument_id"],
            "source_id":proof["source_id"],"review_prefix_sha256":review_prefix_sha256,
            "expected_complete_period_calendar_sha256":proof["calendar_input_sha256"],
            "expected_last_period_market_at":expected[-1].isoformat(),
            "review_market_at":str(stamp(review_market_at)),"review_decision_at":str(stamp(review_decision_at)),
            "future_completion":"RIGHT_CENSORED_UNKNOWN","formal_role_eligible":False,
            "global_exclusion_verified":False}
        return {**body,"witness_sha256":digest(body)}
    except (ValueError,TypeError,KeyError,AttributeError):return None
