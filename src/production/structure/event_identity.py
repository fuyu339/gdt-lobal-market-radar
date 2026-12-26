"""Same-source reaction identity: derived from exact nesting, never assumed.

The finest source is a research input, not evidence of market licensing.
A reaction is mapped only if its complete anchor interval aggregates to the
period OHLC and the relevant extremum occurs at a unique finest bar, or
an exact complete contiguous episode within a verified continuous toy source.
"""
from dataclasses import replace
from hashlib import sha256
import pandas as pd
from . import _utc,_overlap,_finite

def _toy_episode_context(frame,finest):
    """Explicit synthetic continuous 4h source only; never infer real calendar."""
    if not len(frame) or len(finest)<2:return False
    for f in (frame,finest):
        if not {"instrument_id","source_id","is_closed","published_at"}.issubset(f.columns):return False
        if not f.instrument_id.eq("SYNTHETIC_RAW_SCENARIO").all() or not f.source_id.eq("SYNTHETIC_CONTINUOUS_4H").all():return False
        if not f.is_closed.isin([True,1]).all():return False
        if not isinstance(f.index,pd.DatetimeIndex) or f.index.tz is None or not f.index.is_unique or not f.index.is_monotonic_increasing:return False
        try:
            if not pd.DatetimeIndex(f.published_at).equals(f.index):return False
        except (ValueError,TypeError):return False
    return bool((finest.index.to_series().diff().iloc[1:]==pd.Timedelta(hours=4)).all())

def _episode_hash(kind,first,last,price):
    return sha256(f"{kind}|CONTIGUOUS_EPISODE|SYNTHETIC_RAW_SCENARIO|SYNTHETIC_CONTINUOUS_4H|{_utc(first).isoformat()}|{_utc(last).isoformat()}|{float(price).hex()}".encode()).hexdigest()

def identify_event(frame, finest, zone, reaction):
    return _identify_event(frame,finest,zone,reaction,_toy_episode_context(frame,finest))

def _identify_event(frame, finest, zone, reaction, toy_context):
    i=reaction.anchor_idx
    if zone.kind not in ("support","resistance") or i<1 or i>=len(frame):
        return None
    start,end=_utc(frame.index[i-1]),_utc(frame.index[i])
    part=finest.loc[(finest.index>start)&(finest.index<=end)]
    if part.empty or _utc(part.index[-1])!=end:
        return None
    actual=(part.open.iloc[0],part.high.max(),part.low.min(),part.close.iloc[-1])
    expected=tuple(frame.iloc[i][x] for x in ("open","high","low","close"))
    if tuple(map(float,actual))!=tuple(map(float,expected)):
        return None
    series=part.low if zone.kind=="support" else part.high
    extremum=series.min() if zone.kind=="support" else series.max()
    matching=series[series==extremum]
    scoped=toy_context
    if len(matching)==1:
        event=_utc(matching.index[0])
        if scoped:
            # A single interval hit may be a clipped multi-bar episode.
            # Inspect adjacent observations only if already available at the
            # reaction's confirmation. Never choose a boundary fragment.
            j=finest.index.get_loc(event)
            avail=reaction.available_idx
            if avail is None or not 0<=avail<len(frame):return None
            available=_utc(frame.index[avail]);column="low" if zone.kind=="support" else "high"
            if j==0:return None
            if float(finest.iloc[j-1][column])==float(extremum):return None
            if j+1<len(finest) and _utc(finest.index[j+1])<=available and float(finest.iloc[j+1][column])==float(extremum):return None
        return sha256(f"{zone.kind}|{event.isoformat()}|{float(extremum).hex()}".encode()).hexdigest()
    if not scoped or len(matching)<2:return None
    # Complete contiguous episode inside the exact aggregate interval.
    # Both surrounding different extrema must be known inside interval.
    step=pd.Timedelta(hours=4)
    if part.index[0]!=start+step or len(part)!=(end-start)//step:return None
    positions=part.index.get_indexer(matching.index)
    if positions[0]<=0 or positions[-1]>=len(part)-1 or any(b-a!=1 for a,b in zip(positions,positions[1:])):return None
    return _episode_hash(zone.kind,matching.index[0],matching.index[-1],extremum)

def link_exact_events(zones,frames,finest,w_atr,as_of,*,full_reaction_ledgers=None):
    events={};display_events={};ledger_lengths={};unmapped=0;total=0
    if full_reaction_ledgers is not None and set(full_reaction_ledgers)!={z.zone_id for zs in zones.values() for z in zs}:
        raise ValueError("FUSED_FULL_LEDGER_SCOPE_MISMATCH")
    contexts={t:_toy_episode_context(f,finest) for t,f in frames.items()}
    for t,zs in zones.items():
        for z in zs:
            found={};display={}
            ledger=z.reactions if full_reaction_ledgers is None else tuple(full_reaction_ledgers[z.zone_id])
            if full_reaction_ledgers is not None:
                from .reaction_ledger_transport import validate_member_full_ledger
                validate_member_full_ledger(frames[t],z,ledger)
            ledger_lengths[z.zone_id]=len(ledger)
            for r in ledger:
                total+=1
                eid=_identify_event(frames[t],finest,z,r,contexts[t])
                if eid is None:unmapped+=1
                else:
                    found[eid]=r
                    if r in z.reactions:display[eid]=r
            events[z.zone_id]=found;display_events[z.zone_id]=display
    result={t:list(zs) for t,zs in zones.items()}
    boosts={}
    for m in result["MN"]:
        for w in result["W1"]:
            if m.kind!=w.kind:continue
            # Missing identities cannot award a cross-period upgrade.
            if not m.reactions or not w.reactions or len(events[m.zone_id])!=ledger_lengths[m.zone_id] or len(events[w.zone_id])!=ledger_lengths[w.zone_id]:continue
            a,b=events[m.zone_id],events[w.zone_id]
            union=dict(a)
            for k,r in b.items():
                if k not in union or r.reaction_atr>union[k].reaction_atr:union[k]=r
            n=len(union);overlap=_overlap(m,w)
            strong=any(_utc(r.anchor_at)>=_utc(as_of)-pd.DateOffset(months=12) and r.reaction_atr>=1.5 for r in union.values())
            gap=max(0.,m.zone_lower-w.zone_upper,w.zone_lower-m.zone_upper)
            rating=5. if overlap>=.5 and n>=3 and strong else 4.5 if overlap>=.5 and n>=2 else 4. if _finite(w_atr) and gap<=w_atr else 0.
            for z in (m,w):boosts[z.zone_id]=max(boosts.get(z.zone_id,z.zone_stars),rating,z.zone_stars)
    for t in ("MN","W1"):
        result[t]=[replace(z,zone_stars=boosts.get(z.zone_id,z.zone_stars)) for z in result[t]]
    parents=[z for t in ("MN","W1") for z in result[t] if z.associated_mn_w1 and z.reactions and len(events[z.zone_id])==ledger_lengths[z.zone_id]]
    for t in ("D1","H4"):
        for i,z in enumerate(result[t]):
            if not z.reactions or len(events[z.zone_id])!=ledger_lengths[z.zone_id]:continue
            choices=[p for p in parents if p.kind==z.kind and _overlap(z,p)>0]
            if choices:
                p=max(choices,key=lambda x:(x.zone_stars,_overlap(x,z),x.test_count,x.zone_id))
                result[t][i]=replace(z,parent_zone_id=p.zone_id,parent_stars=p.zone_stars)
    receipt={"state":"EXACT_ANCHOR_MATCHES_ONLY","total_reactions":total,"unmapped_reactions":unmapped,
             "event_ids":{z:tuple(sorted(es)) for z,es in display_events.items()},"crossperiod_upgrades":len(boosts)}
    if full_reaction_ledgers is not None:
        from .reaction_ledger_transport import VERSION,versioned_ledger_digest
        receipt.update(reaction_ledger_version=VERSION,full_event_ids={z:tuple(sorted(es)) for z,es in events.items()},
                       full_reaction_ledger_sha256=versioned_ledger_digest(full_reaction_ledgers))
    return {t:tuple(zs) for t,zs in result.items()},receipt
