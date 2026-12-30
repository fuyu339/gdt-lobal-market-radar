"""Index owner-reviewed actual PreparedRequests by exact canonical V2 slots.

This is only a typed input selector. The original lifecycle coverage builder
independently replays the technical outcomes and still requires complete prior
seed evidence. No packet or index independently grants formal authority.
"""
from . import formal_v2_transport as transport
from .formal_v2_clock import V2SnapshotClockEvidence
from .historical_inventory import CandidateSlot,VerifiedCalendar
from .pa_adapter import historical_prefix_digests
from .pa_inventory_v2_component import PAInventoryV2ComponentInput,V2PAClosedPacket
from .formal_v2_kernels import _actual_current_source
import pandas as pd

def _clock(v):
    t=pd.Timestamp(v)
    if t.tzinfo is None or pd.isna(t):raise ValueError('FORMAL_A_SLOT_CLOCK_INVALID')
    return t.tz_convert('UTC')
def _decision(p):return _clock(p.as_of if p.strategy=='PA' else p.request.cutoff)
def _end(p,slot):return _clock(p.frames[slot.timeframe].index[-1])
def _scope_clock(c,s,market,evidence,prefix):
    if type(c)is not V2SnapshotClockEvidence:return False
    r=c.universe.root
    return ((r.lane,r.instrument_id,r.snapshot_id,r.execution_timeframe,r.rules_hash)==
            ('ACTUAL_REVIEW_ONLY',s.instrument_id,s.snapshot_id,s.timeframe,s.rules_hash)
            and _clock(r.market_as_of)==_clock(market)
            and c.independently_registered_review_sha256==evidence
            and dict(r.prefix_digests)==dict(prefix))
def _same_clock(a,b):
    if type(a)is not V2SnapshotClockEvidence or type(b)is not V2SnapshotClockEvidence:return False
    return (a.universe==b.universe and a.independently_registered_review_sha256==b.independently_registered_review_sha256
            and a.source_snapshot_id==b.source_snapshot_id and a.db_path==b.db_path and a.registry_scope==b.registry_scope
            and _clock(a.decision_at)==_clock(b.decision_at) and a.native_calendar==b.native_calendar)
def _matches(p,slot,group,clocks):
    """Exact obligation, logical identity, independently loaded prefix; no rebinding."""
    if type(p)is not transport.PreparedRequest or p.synthetic or p.strategy!=slot.method:return False
    r=p.universe.root
    if ((r.lane,r.instrument_id,r.snapshot_id,r.execution_timeframe,r.rules_hash)!=
        ('ACTUAL_REVIEW_ONLY',slot.instrument_id,slot.snapshot_id,slot.timeframe,slot.rules_hash)
        or p.asset!=group.asset or p.db_path!=(group.source_db_path if hasattr(group,'source_db_path') else group.primary.db_path) or not p.current_source_snapshot_id
        or _clock(r.market_as_of)!=_clock(slot.cutoff) or _decision(p)>_clock(group.decision_at)
        or set(p.frames)!=set(group.frames)):
        return False
    end=_end(p,slot)
    if end>_clock(group.market_as_of) or not slot.signal_idx<len(p.frames[slot.timeframe]) or _clock(p.frames[slot.timeframe].index[slot.signal_idx])!=_clock(slot.cutoff):
        return False
    if any(not f.equals(group.frames[k].loc[group.frames[k].index<=end]) for k,f in p.frames.items()):return False
    if slot.method=='PA':
        h=p.historical;z=h.zone
        if (p.signal_idx!=slot.signal_idx or p.direction!=slot.direction or h.pattern_name!=slot.rule or h.instrument_id!=slot.instrument_id
            or h.snapshot_id!=slot.snapshot_id or h.execution_timeframe!=slot.timeframe or z is None
            or (z.zone_id,z.zone_version)!=(slot.zone_id,slot.zone_version)
            or _clock(h.signal_as_of)!=_clock(slot.cutoff) or _clock(h.prior_as_of)!=_clock(slot.prior_as_of)):
            return False
        pc,sc=h.prior_clock,h.signal_clock
    else:
        q=p.request;z=q.zone.zone;ob=q.obstacles
        direction='long' if q.path in ('G1','G3') else 'short'
        if (q.path!=slot.rule or direction!=slot.direction or (z.zone_id,z.version)!=(slot.zone_id,slot.zone_version)
            or q.zone.proof_id!=slot.zone_freeze_proof_id or ob.signal_index!=slot.signal_idx or z.frozen_idx!=slot.signal_idx-1
            or _clock(ob.as_of)!=_clock(slot.cutoff) or _clock(q.zone.as_of)!=_clock(slot.prior_as_of)):
            return False
        pc,sc=q.zone.clock,ob.clock
    return (_scope_clock(pc,slot,slot.prior_as_of,slot.prior_evidence_id,slot.prior_prefix_digests)
            and _scope_clock(sc,slot,slot.cutoff,slot.signal_evidence_id,slot.signal_prefix_digests)
            and _same_clock(pc,clocks.get((slot.timeframe,_clock(slot.prior_as_of).isoformat())))
            and _same_clock(sc,clocks.get((slot.timeframe,_clock(slot.cutoff).isoformat()))))

def _calendar(p,slot):
    # Re-open admitted raw source and exact calendar; flags below are the
    # result of that function, never claims from the indexing JSON.
    end=_end(p,slot)
    _actual_current_source(p.universe.root,p.frames,p.db_path,p.current_source_snapshot_id,end,_decision(p),p.native_calendar)
    bars=p.frames[slot.timeframe];sources=tuple(set(bars.source_id))
    if len(sources)!=1:raise ValueError('FORMAL_A_SLOT_PA_CALENDAR_SOURCE_AMBIGUOUS')
    return VerifiedCalendar(slot.instrument_id,slot.timeframe,end,tuple(bars.index),
        historical_prefix_digests(p.frames,end)[slot.timeframe],sources[0],True,True,True)

def _select_g(slot,group,clocks,matched,freshness):
    from .current_inventory_contexts import V2SlotReplayInput
    if not matched:return None
    f=group.frames[slot.timeframe];candidates={}
    for name,p in matched.items():
        cc=p.request.quote.confirmation_clock
        if type(cc)is not V2SnapshotClockEvidence:continue
        when=_clock(cc.universe.root.market_as_of);key=(slot.timeframe,when.isoformat())
        if not _same_clock(cc,clocks.get(key)) or when<=_clock(slot.cutoff):continue
        end=_end(p,slot);cur=clocks.get((slot.timeframe,end.isoformat()))
        if (end<when or (end==when and slot.rule not in ('G3','G4')) or cur is None or _decision(p)!=_clock(cur.decision_at)
                or p.current_source_snapshot_id!=(cur.source_snapshot_id or slot.snapshot_id)
                or p.db_path!=cur.db_path or p.registry_scope!=cur.registry_scope or p.native_calendar!=cur.native_calendar):continue
        # Ambiguous alternative packet cannot be picked by arrival order.
        if end in candidates:return None
        candidates[end]=(p,when)
    if not candidates:return None
    if len({x[1] for x in candidates.values()})!=1:return None
    confirmation=next(iter(candidates.values()))[1]
    if confirmation not in f.index:return None
    ci=f.index.get_loc(confirmation);end=min(len(f)-1,ci+6)
    expected=tuple(f.index[ci+1:end+1])
    if confirmation in candidates and expected: return None
    if not expected and set(candidates)=={confirmation} and slot.rule in ('G3','G4') and ci==len(f)-1:
        p=candidates[confirmation][0]
        return V2SlotReplayInput(slot.slot_id,prepared=p if _decision(p)==_clock(group.decision_at) else None,freshness_evidence=freshness)
    # A genuine original terminal may end before all six bars. A short
    # exact contiguous prefix is only an input; the slot consumer must
    # independently prove terminal or reject incomplete coverage.
    prefix=expected[:len(candidates)]
    if not prefix or set(candidates)!=set(prefix):return None
    steps=tuple(candidates[t][0]for t in prefix)
    current=steps[-1] if prefix[-1]==f.index[-1] and _decision(steps[-1])==_clock(group.decision_at) else None
    return V2SlotReplayInput(slot.slot_id,prepared=current,prepared_requests=steps,freshness_evidence=freshness)

def _select_pa(slot,group,matched,root,index,freshness):
    from .current_inventory_contexts import V2SlotReplayInput
    if index is None:return None
    # Separate owner index is just packet filenames. Exact independent packet
    # pins and source/clocks above already validated; no asserted calendar.
    if type(index)is not dict or set(index)!={'current','paths'} or type(index['paths'])is not dict:return None
    name=index['current'];current=matched.get(name)
    if current is None or _decision(current)!=_clock(group.decision_at) or _end(current,slot)!=group.frames[slot.timeframe].index[-1]:return None
    valid={'E1','E2','E3_BODY','E3_RANGE','E4','E5','E6','E7'}
    if not set(index['paths'])<=valid:return None
    prepared={};packets={};calendar_cache={}
    for path,names in index['paths'].items():
        if type(names)is not list or not names or len(set(names))!=len(names):return None
        if not all(n in matched for n in names):return None
        values=tuple(matched[n] for n in names)
        if any(_decision(v)<=_clock(current.historical.signal_clock.decision_at) for v in values):return None
        ends=tuple(_end(v,slot)for v in values);decisions=tuple(_decision(v)for v in values)
        if any(x>=y for x,y in zip(decisions,decisions[1:])):return None
        signal=_clock(slot.cutoff)
        if any(t<signal or (t==signal and path!='E1') for t in ends):return None
        closed=tuple(t for t in ends if t>signal)
        if closed and closed!=tuple(group.frames[slot.timeframe].index[slot.signal_idx+1:slot.signal_idx+1+len(closed)]):return None
        if path=='E1' and sum(t==signal for t in ends)>1:return None
        results=[]
        for i,(n,v) in enumerate(zip(names,values)):
            if path=='E1' and ends[i]==signal:cal=None
            else:
                if n not in calendar_cache:calendar_cache[n]=_calendar(v,slot)
                cal=calendar_cache[n]
            results.append(V2PAClosedPacket(n,cal))
        packets[path]=tuple(results);prepared[path]=values
    return V2SlotReplayInput(slot.slot_id,prepared=current,freshness_evidence=freshness,pa_path_requests=prepared,
           pa_component=PAInventoryV2ComponentInput(root,name,packets))

def assemble_slot_inputs(group,requirements,*,named_requests,catalog_clocks,root,pa_index,freshness):
    """Select only exact previously loaded inputs. No exhaustive claim."""
    if type(requirements)is not dict or requirements.get('requirements_verified')is not True:return ()
    slots=tuple(requirements['slots'])
    if any(type(s)is not CandidateSlot for s in slots) or len({s.slot_id for s in slots})!=len(slots):
        raise ValueError('FORMAL_A_SLOT_REQUIREMENT_IDENTITY_CONFLICT')
    if not set(pa_index)<={s.slot_id for s in slots if s.method=='PA'}:
        raise ValueError('FORMAL_A_PA_SLOT_INDEX_OUTSIDE_REQUIREMENTS')
    result=[]
    for s in slots:
        if s.zone_id is None:continue
        matches={}
        for name,p in named_requests.items():
            try:
                if _matches(p,s,group,catalog_clocks):matches[name]=p
            except (ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):continue
        item=(_select_pa(s,group,matches,root,pa_index.get(s.slot_id),freshness) if s.method=='PA'
              else _select_g(s,group,catalog_clocks,matches,freshness))
        if item is not None:result.append(item)
    return tuple(result)
