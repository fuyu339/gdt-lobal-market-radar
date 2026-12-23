"""Private, causal observed-sequence structure replay for candidate data.

No real-time availability is claimed: historical bars may have been acquired
much later. The replay never writes to the formal ZoneRegistry, never promotes
candidate quality and never publishes source bars, levels or derived signals.
This is a horizontal-only diagnostic engine, not full production chapters
10–16, not a substitute for exact calendar and entitlement qualification.
"""
from __future__ import annotations

from dataclasses import dataclass, replace, asdict
from typing import Iterator
import hashlib
import json
import math

import numpy as np
import pandas as pd
from src.indicators import compute_indicators
from src.structure import confirmed_pivots
from . import ProductionZone, Reaction, _utc

LABEL = "PRIVATE_DIAGNOSTIC_ONLY"
UNVERIFIED = ("calendar/entitlement/5-check gate separate", "single timeframe horizontal diagnostic",
              "no cross-method fusion, formal star rating, parent-zone proof or executable signal")

@dataclass(frozen=True)
class DiagnosticEvidence:
    instrument_id: str
    source_id: str
    evidence_grade: str
    diagnostic_allowed: bool
    calendar_verified: bool
    entitlement_verified: bool
    checks_passed: int
    provenance_id: str
    acquired_at: object
    label: str = LABEL

    def __post_init__(self):
        if not all(isinstance(v,str) and v for v in (self.instrument_id,self.source_id,self.provenance_id)):
            raise ValueError("instrument/source/provenance required")
        if self.diagnostic_allowed is not True or self.label != LABEL:
            raise ValueError("explicit local private diagnostic permission required")
        if self.evidence_grade not in {"S","A","B","C","D","E","CANDIDATE_UNGRADED"}:
            raise ValueError("unknown evidence grade")
        if not isinstance(self.checks_passed,int) or not 0<=self.checks_passed<=5:
            raise ValueError("checks_passed must be actual 0..5 count")
        _utc(self.acquired_at)


@dataclass(frozen=True)
class HistoricalStructurePoint:
    instrument_id: str
    timeframe: str
    source_id: str
    provenance_id: str
    acquired_at: str
    evidence_grade: str
    bar_idx: int
    as_of: object
    segment_start_idx: int
    atr20: float|None
    atr20_prev: float|None
    atr14: float|None
    adx: float|None
    plus_di: float|None
    minus_di: float|None
    confirmed_pivot_events: tuple
    reaction_events: tuple
    zone_events: tuple
    zones: tuple[ProductionZone,...]
    prior_zones: tuple[ProductionZone,...]
    prefix_hash: str
    zone_membership_hash: str
    diagnostic_only: bool=True
    formal_eligible: bool=False
    label: str=LABEL


def _num(value):
    return float(value) if value is not None and math.isfinite(float(value)) else None

def _stable(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,default=str,allow_nan=False)

def _digest(value):
    return hashlib.sha256(_stable(value).encode()).hexdigest()

def _zone_id(evidence,tf,segment,kind,first,second):
    return _digest([evidence.instrument_id,evidence.source_id,tf,segment,kind,str(first.anchor_date),str(second.anchor_date)])[:24]

def _validate(frame,evidence,timeframe):
    if timeframe not in ("MN","W1","D1","H4"):
        raise ValueError("unknown timeframe")
    if not isinstance(evidence,DiagnosticEvidence):
        raise ValueError("DiagnosticEvidence required")
    mandatory={"open","high","low","close","is_closed"}
    if not mandatory.issubset(frame.columns):
        raise ValueError("OHLC plus explicit is_closed required")
    if not isinstance(frame.index,pd.DatetimeIndex) or frame.index.tz is None or not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("ascending unique timezone-aware actual candidate bar-end index required")
    if len(frame) and _utc(frame.index[-1])>_utc(evidence.acquired_at):
        raise ValueError("cannot replay bars beyond acquisition time")
    if not frame.is_closed.isin([True,1]).all():
        raise ValueError("unclosed candidate bars disallowed")
    x=frame[["open","high","low","close"]].to_numpy(float)
    if not np.isfinite(x).all() or not (x>0).all():
        raise ValueError("nonfinite/nonpositive OHLC")
    if len(x) and ((x[:,1]<np.maximum(x[:,0],x[:,3])).any() or (x[:,2]>np.minimum(x[:,0],x[:,3])).any() or (x[:,1]<x[:,2]).any()):
        raise ValueError("OHLC envelope invalid; reject candidate row upstream")
    if "continuity_break_before" in frame and not frame.continuity_break_before.isin([True,False,1,0]).all():
        raise ValueError("continuity_break_before must be explicit boolean when supplied")


def _split_positions(frame):
    if "continuity_break_before" not in frame:return [0,len(frame)]
    return [0]+[i for i,b in enumerate(frame.continuity_break_before) if i>0 and bool(b)]+[len(frame)]


def _process_segment(frame,evidence,timeframe,offset,prior_hash):
    indicator=compute_indicators(frame)
    span=1 if timeframe=="MN" else 2
    by_confirm={}
    for pivot in confirmed_pivots(frame,span,span):
        by_confirm.setdefault(pivot.confirmed_idx,[]).append(pivot)
    kept={"support":[],"resistance":[]}
    reaction_state={}
    reacted={"support":[],"resistance":[]}
    zones={} # pending conversion or valid diagnostic horizontal regions
    zone_hashes={} # hash only changed immutable versions; avoid O(n) deep serialization per bar
    pending_break={}
    zone_test_anchors={}
    known_ids=set() # once retired, never redraw exact old pair
    previous_zones=()
    prefix=prior_hash
    ops=frame.open.to_numpy(float); highs=frame.high.to_numpy(float); lows=frame.low.to_numpy(float); closes=frame.close.to_numpy(float)
    atr=indicator["atr20"].to_numpy(float); prior_atr=indicator["atr20_prev"].to_numpy(float)

    def emit_zone(z,reason):
        zones[z.zone_id]=z
        zone_hashes[z.zone_id]=_digest(asdict(z))
        zone_events.append((z.zone_id,z.zone_version,reason))
    def discard(zid,reason):
        if zid in zones:
            old=zones.pop(zid)
            zone_hashes.pop(zid,None)
            pending_break.pop(zid,None)
            zone_test_anchors.pop(zid,None)
            zone_events.append((zid,old.zone_version+1,reason))
    def make_reaction(p,i):
        a=p.anchor_idx; ra=_num(prior_atr[a])
        upto=min(i,a+5)
        if ra is None or ra<=0:
            return Reaction(p.anchor_date,p.confirmed_at,frame.index[upto],offset+a,offset+p.confirmed_idx,None,None,"UNKNOWN")
        excursion=[(highs[j]-p.price)/ra if p.kind=="support" else (p.price-lows[j])/ra for j in range(a+1,upto+1)]
        hit=next((a+1+k for k,v in enumerate(excursion) if v>=.5),None)
        state="CONFIRMED" if hit is not None else "FAILED" if i>=a+5 else "TESTING"
        return Reaction(p.anchor_date,p.confirmed_at,frame.index[upto],offset+a,offset+p.confirmed_idx,
                        offset+max(p.confirmed_idx,hit) if hit is not None else None,max([0.]+excursion),state)
    for i, row in enumerate(frame.itertuples()):
        zone_events=[]; pivot_events=[]; reaction_events=[]; new_reacted=[]
        # Incorporate only pivots whose right-side confirmation is now known.
        for p in by_confirm.get(i,()):
            group=kept[p.kind]
            if group and p.anchor_idx-group[-1].anchor_idx<3:
                old=group[-1]
                more_extreme=p.price<old.price if p.kind=="support" else p.price>old.price
                if not more_extreme:
                    pivot_events.append((offset+p.anchor_idx,offset+i,p.kind,"WEAKER_SUPPRESSED"))
                    continue
                group.pop()
                key=(old.kind,old.anchor_idx)
                reacted[old.kind]=[q for q in reacted[old.kind] if q.anchor_idx!=old.anchor_idx]
                reaction_state.pop(key,None)
                for zid,anchor_set in list(zone_test_anchors.items()):
                    if offset+old.anchor_idx in anchor_set:
                        discard(zid,"PIVOT_EVIDENCE_SUPERSEDED")
                pivot_events.append((offset+old.anchor_idx,offset+i,old.kind,"SUPERSEDED_NOW"))
            kept[p.kind].append(p)
            reaction_state[(p.kind,p.anchor_idx)]=(p,None)
            pivot_events.append((offset+p.anchor_idx,offset+i,p.kind,"CONFIRMED_NOW"))
        # Evaluate only reactions whose anchors are confirmed and whose 5-bar
        # observation horizon is still open. Never inspect the later suffix.
        for key,(p,old_r) in list(reaction_state.items()):
            if old_r is not None and (old_r.state in ("FAILED","UNKNOWN") or i>p.anchor_idx+5):
                continue
            new=make_reaction(p,i)
            reaction_state[key]=(p,new)
            if old_r is None or old_r.state!=new.state:
                reaction_events.append((new.anchor_idx,new.available_idx,new.state,new.reaction_atr))
                if new.state=="CONFIRMED":
                    reacted[p.kind].append(p);new_reacted.append(p)
        # Newly confirmed reaction can independently add a test to an older
        # fixed-geometry zone. Existing historical geometry never changes.
        for p in sorted(new_reacted,key=lambda x:x.anchor_idx):
            r=reaction_state[(p.kind,p.anchor_idx)][1]
            for zid,z in list(zones.items()):
                indices=zone_test_anchors[zid]
                if not z.active or z.kind!=p.kind or not z.zone_lower<=p.price<=z.zone_upper or offset+p.anchor_idx in indices:
                    continue
                if offset+p.anchor_idx-max(indices)<5:continue
                indices.add(offset+p.anchor_idx)
                updated=replace(z,test_count=len(indices),last_test_at=p.anchor_date,
                                reaction_atr=max(z.reaction_atr or 0,r.reaction_atr or 0),
                                reactions=(z.reactions+(r,))[-5:],zone_version=z.zone_version+1)
                emit_zone(updated,"ADDITIONAL_CONFIRMED_TEST")
            # Pair with every older independent confirmed anchor (no arbitrary
            # history lookback in the production spec).
            for q in reacted[p.kind]:
                if q.anchor_idx==p.anchor_idx:continue
                a,b=sorted((q,p),key=lambda v:v.anchor_idx)
                if b.anchor_idx-a.anchor_idx<5:continue
                zid=_zone_id(evidence,timeframe,str(frame.index[0]),p.kind,a,b)
                if zid in known_ids:continue
                known_ids.add(zid)
                # Threshold observed at second pivot confirmation close; the
                # pair becomes active only after both effective reactions.
                c=max(a.confirmed_idx,b.confirmed_idx); width=_num(atr[c])
                if width is None or width<=0 or abs(a.price-b.price)>.5*width:continue
                lo=min(a.price,b.price)-.1*width;hi=max(a.price,b.price)+.1*width
                if hi-lo>width:continue
                rr=(reaction_state[(a.kind,a.anchor_idx)][1],reaction_state[(b.kind,b.anchor_idx)][1])
                if any(x.state!="CONFIRMED" or x.available_idx is None or x.available_idx>offset+i for x in rr):continue
                z=ProductionZone(zid,timeframe,p.kind,float(lo),float(hi),(a.anchor_date,b.anchor_date),
                    frame.index[i],frame.index[i],offset+i,offset+i,2,max(x.reaction_atr for x in rr),
                    zone_stars=2.,role_status="VALID",active=True,evidence_types=("horizontal_diagnostic",),
                    last_test_at=b.anchor_date,reactions=rr,anchor_confirmation_dates=(a.confirmed_at,b.confirmed_at),
                    unresolved=(LABEL,)+UNVERIFIED,first_recognized_at=frame.index[i])
                zone_test_anchors[zid]={offset+a.anchor_idx,offset+b.anchor_idx}
                emit_zone(z,"REACTION_QUALIFIED_ZONE_CREATED")
        # Update state from this closed bar only. Pending polarity breaks
        # cannot be presented as valid support/resistance before real retest.
        av=_num(prior_atr[i])
        if av is not None and av>0:
            for zid,z in list(zones.items()):
                if z.active:
                    crossed=(z.kind=="support" and closes[i]<=z.zone_lower-.1*av) or (z.kind=="resistance" and closes[i]>=z.zone_upper+.1*av)
                    if crossed:
                        pending_break[zid]=i
                        emit_zone(replace(z,active=False,role_status="CONVERSION_PENDING",zone_stars=1.5,zone_version=z.zone_version+1),"BREAKOUT_PENDING")
                elif z.role_status=="CONVERSION_PENDING":
                    begun=pending_break[zid]
                    failed=(z.kind=="resistance" and closes[i]<z.zone_lower) or (z.kind=="support" and closes[i]>z.zone_upper)
                    if failed:
                        discard(zid,"FAILED_BREAK")
                    elif i>begun:
                        retested=z.touches(lows[i],highs[i]) and ((z.kind=="resistance" and closes[i]>z.zone_upper and closes[i]>ops[i]) or (z.kind=="support" and closes[i]<z.zone_lower and closes[i]<ops[i]))
                        if retested:
                            role="support" if z.kind=="resistance" else "resistance"
                            # Preserve identity + geometry; new role available
                            # only now. No formal stars or parent proof.
                            pending_break.pop(zid,None)
                            emit_zone(replace(z,kind=role,active=True,role_status="VALID",zone_stars=2.,
                                created_at=frame.index[i],confirmed_at=frame.index[i],created_idx=offset+i,confirmed_idx=offset+i,
                                zone_version=z.zone_version+1,evidence_types=("horizontal_diagnostic","role_conversion_diagnostic")),"RETEST_CONVERSION_CONFIRMED")
                        elif i-begun>=6:
                            discard(zid,"CONVERSION_EXPIRED")
        current=tuple(zones[zid] for zid in sorted(zones))
        # Full-price hashes kept internal only. Prefix hash intentionally
        # excludes source archive hash (which may encode later bars).
        row_snapshot=[str(frame.index[i]),float(ops[i]),float(highs[i]),float(lows[i]),float(closes[i]),bool(i==0)]
        prefix=_digest([prefix,row_snapshot])
        membership=_digest([(z.zone_id,zone_hashes[z.zone_id]) for z in current])
        get=lambda field:_num(indicator[field].iloc[i])
        yield HistoricalStructurePoint(evidence.instrument_id,timeframe,evidence.source_id,evidence.provenance_id,
                    _utc(evidence.acquired_at).isoformat(),evidence.evidence_grade,offset+i,frame.index[i],offset,
                    get("atr20"),get("atr20_prev"),get("atr14"),get("adx"),get("plus_di"),get("minus_di"),
                    tuple(pivot_events),tuple(reaction_events),tuple(zone_events),current,previous_zones,prefix,membership)
        previous_zones=current


def enumerate_diagnostic_structure(frame,evidence,timeframe="D1")->Iterator[HistoricalStructurePoint]:
    """Yield every observed closed bar's immutable diagnostic state.

    Optional continuity_break_before=True restarts indicators and anchor/zone
    state exactly on that row. Without a verified calendar, adjacency means
    observed valid candidate sequence only, never proven session continuity.
    prior_zones is the previous close's snapshot within the same segment.
    """
    _validate(frame,evidence,timeframe)
    positions=_split_positions(frame)
    last_hash=_digest([LABEL,evidence.instrument_id,evidence.source_id,timeframe])
    for start,end in zip(positions,positions[1:]):
        if start==end:continue
        for point in _process_segment(frame.iloc[start:end],evidence,timeframe,start,last_hash):
            last_hash=point.prefix_hash
            yield point


def summarize_diagnostic_structure(frame,evidence,timeframe="D1",verify_prefix=True):
    """Private aggregate diagnostics: no raw prices, zones or signals returned."""
    count=0;confirmed=0;reactions=0;zone_created=0;segments=0;last=None
    cutoff=max(1,int(len(frame)*.7))
    from_full=None
    for point in enumerate_diagnostic_structure(frame,evidence,timeframe):
        count+=1
        confirmed+=sum(e[-1]=="CONFIRMED_NOW" for e in point.confirmed_pivot_events)
        reactions+=sum(e[2]=="CONFIRMED" for e in point.reaction_events)
        zone_created+=sum(e[-1]=="REACTION_QUALIFIED_ZONE_CREATED" for e in point.zone_events)
        segments+=point.bar_idx==point.segment_start_idx
        if point.bar_idx==cutoff-1:from_full=(point.prefix_hash,point.zone_membership_hash)
        last=point
    prefix_check=None
    if verify_prefix and count:
        prior=None
        for p in enumerate_diagnostic_structure(frame.iloc[:cutoff],evidence,timeframe):
            prior=(p.prefix_hash,p.zone_membership_hash)
        prefix_check=prior==from_full
    return {"instrument_id":evidence.instrument_id,"source_id":evidence.source_id,
        "evidence_grade":evidence.evidence_grade,"provenance_id":evidence.provenance_id,
        "label":LABEL,"formal_eligible":False,"status":"PRIVATE_DIAGNOSTIC_COMPLETED" if count else "NOT_RUN",
        "observed_bars":count,"segments":segments,"confirmed_pivots":confirmed,
        "confirmed_reactions":reactions,"reaction_qualified_horizontal_pairs":zone_created,
        "prefix_hash_check":prefix_check,"prefix_final_digest":last.prefix_hash if last else None,
        "membership_final_digest":last.zone_membership_hash if last else None,
        "calendar_verified":evidence.calendar_verified,"entitlement_verified":evidence.entitlement_verified,
        "checks_passed":evidence.checks_passed,"unresolved":UNVERIFIED}


def load_private_candidate(path, *, checks_passed=0):
    """Load an explicitly private, mechanically decoded HistData candidate.

    Refuse non-private/ambiguous provenance or row mismatch. Gap policy:
    adjacent buckets kept; ordinary Fri17→Sun17 NY-aligned interval retained as
    observed sequence only (NOT calendar confirmation). Other positive bucket
    gaps reset the entire segment; no missing bucket is imputed. This cautious
    diagnostic policy does not claim a holiday/missing-session determination.
    """
    from pathlib import Path
    data=json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("diagnostic_only") is not True or data.get("formal_eligible") is not False or data.get("private_usage_only") is not True:
        raise ValueError("explicit private candidate artifact markers required")
    if data.get("source_id")!="histdata_ny17_bid_m1_diagnostic":
        raise ValueError("adapter is limited to the validated private HistData candidate schema")
    import re
    if not re.fullmatch(r"[0-9a-f]{64}",data.get("source_sha256","")):
        raise ValueError("source archive hash required")
    rows=data.get("bars")
    if not isinstance(rows,list) or not rows:
        raise ValueError("candidate contains no observed bars")
    required={"open","high","low","close","is_closed","bar_start","bar_end","retrieved_at",
              "instrument_id","source_id","source_sha256","timeframe","diagnostic_only","calendar_complete","timezone"}
    starts=[];ends=[];acquired=[];breaks=[];gaps=[];previous_end=None
    for r in rows:
        if not required.issubset(r):
            raise ValueError("missing mechanical validation metadata")
        if (r["instrument_id"]!=data.get("instrument_id") or r["source_id"]!=data["source_id"] or
            r["source_sha256"]!=data["source_sha256"] or r["timeframe"]!=data.get("timeframe") or
            r["diagnostic_only"] is not True or r["calendar_complete"]!="UNVERIFIED" or
            r["timezone"]!="America/New_York"):
            raise ValueError("inconsistent candidate row identity or qualification")
        start=_utc(r["bar_start"]);end=_utc(r["bar_end"]);got=_utc(r["retrieved_at"])
        if not start<end or end>got:
            raise ValueError("invalid candidate observed interval/retrieval cutoff")
        reset=False
        if previous_end is not None:
            if start<previous_end:
                raise ValueError("overlapping candidate buckets")
            gap=(start-previous_end).total_seconds()/3600
            gaps.append(gap)
            if gap>0:
                fri=previous_end.tz_convert("America/New_York");sun=start.tz_convert("America/New_York")
                observed_weekend_pattern=(fri.weekday()==4 and sun.weekday()==6 and fri.hour==17 and sun.hour==17 and
                                          fri.minute==sun.minute==0 and 47<=gap<=49)
                reset=not observed_weekend_pattern
        starts.append(start);ends.append(end);acquired.append(got);breaks.append(reset);previous_end=end
    frame=pd.DataFrame(rows,index=pd.DatetimeIndex(ends))
    frame["continuity_break_before"]=breaks
    evidence=DiagnosticEvidence(data["instrument_id"],data["source_id"],"CANDIDATE_UNGRADED",
                      True,False,False,checks_passed,data["source_sha256"],max(acquired))
    # Only summary-level gap diagnostics; source prices never exported.
    metadata={"symbol":data.get("symbol"),"timeframe":data["timeframe"],"observed_positive_bucket_gaps":sum(g>0 for g in gaps),
              "conservative_gap_resets":sum(breaks),"calendar_continuity":"UNVERIFIED_OBSERVED_SEQUENCE_ONLY",
              "gap_policy":"reset positive bucket gap except observed NY Fri17 to Sun17 47–49h pattern"}
    _validate(frame,evidence,data["timeframe"])
    return frame,evidence,metadata


def main(argv=None):
    """CLI writes metadata-only result exclusively to ignored data/candidate."""
    from pathlib import Path
    import argparse, os
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate",action="append",required=True,help="Private candidate filename under data/candidate")
    parser.add_argument("--output-filename",required=True,help="New metadata-only .json filename within data/candidate")
    opts=parser.parse_args(argv)
    directory=Path(__file__).resolve().parents[3]/"data"/"candidate"
    def safe_name(name):
        p=Path(name)
        if p.name!=name or p.suffix!=".json":
            parser.error("use a local JSON basename only")
        return directory/p
    target=safe_name(opts.output_filename)
    if target.exists():parser.error("output already exists; use a new versioned filename")
    records=[]
    for name in opts.candidate:
        path=safe_name(name)
        if path.is_symlink():parser.error("candidate symlinks forbidden")
        frame,evidence,meta=load_private_candidate(path)
        records.append(meta|summarize_diagnostic_structure(frame,evidence,meta["timeframe"]))
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW
    fd=os.open(target,flags,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as stream:
        json.dump({"private_usage_only":True,"formal_eligible":False,"records":records},stream,ensure_ascii=False,indent=2)
    # No OHLC, levels, derived signals or detailed candidate counts to stdout.
    print(f"{len(records)} private diagnostic metadata records stored; formal gate unchanged")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
