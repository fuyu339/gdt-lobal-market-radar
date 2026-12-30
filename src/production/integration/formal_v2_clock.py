"""Independently admitted V2 actual clocks; no issuance or self-approval.

The required private review packet is created only by an independent reviewer.
Its SHA-256 must be separately registered by the lawful operator, not derived
from the request packet. This is an ordinary pinned review artifact, not a
signature service. Every source/registry/role input is independently re-read.
"""
from dataclasses import dataclass,asdict
from hashlib import sha256
import json,math,sqlite3
import pandas as pd
from src.production.structure.formal_obstacle_v2 import Universe,verify,_rows,_time,digest,PERIODS
from src.production.pa import ObstacleEvidence

@dataclass(frozen=True)
class V2SnapshotClockEvidence:
    universe:Universe
    db_path:object
    registry:object
    registry_scope:str
    decision_at:object
    independent_review_bytes:bytes
    independently_registered_review_sha256:str
    source_snapshot_id:str|None=None
    native_calendar:object|None=None

@dataclass(frozen=True)
class V2Zone:
    zone_id:str
    zone_version:int
    timeframe:str
    kind:str
    zone_lower:float
    zone_upper:float
    zone_stars:float|None
    active:bool
    created_at:object
    confirmed_at:object
    parent_zone_id:str|None
    parent_stars:float|None
    evidence_types:tuple
    @property
    def associated_mn_w1(self):
        return bool(self.active and ((self.timeframe in ('MN','W1') and self.zone_stars is not None and self.zone_stars>=3.5)
               or (self.parent_zone_id and self.parent_stars is not None and self.parent_stars>=3.5)))

@dataclass(frozen=True)
class V2VerifiedSnapshot:
    universe:Universe
    evidence_reference:str
    zones:tuple
    obstacles:tuple
    direction_by_tf:dict
    higher_retracement:float|None
    higher_structure_verified:bool|None
    @property
    def snapshot_id(self):return self.universe.root.snapshot_id
    @property
    def instrument_id(self):return self.universe.root.instrument_id
    @property
    def as_of(self):return self.universe.root.market_as_of
    @property
    def execution_timeframe(self):return self.universe.root.execution_timeframe
    @property
    def prefix_digests(self):return dict(self.universe.root.prefix_digests)
    @property
    def registry_batch_id(self):return self.universe.root.registry_batch_id
    @property
    def registry_known_at(self):return self.universe.root.registry_known_at
    @property
    def structure_verified(self):return True
    @property
    def obstacle_set_verified(self):return True
    @property
    def status(self):return 'VERIFIED_V2_TYPED_CASE'
    def zone_proof_id(self,zone_id):
        z=next((z for z in self.zones if z.zone_id==zone_id),None)
        if z is None:raise ValueError('V2_ACTUAL_ZONE_ABSENT')
        return digest([self.evidence_reference,asdict(z)])
    @property
    def obstacle_set_proof_id(self):return digest([self.evidence_reference,[asdict(o) for o in self.obstacles]])

def _unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:raise ValueError('V2_DUPLICATE_REVIEW_KEY')
        result[k]=v
    return result

def _reference(v):
    return isinstance(v,str) and 0<len(v.strip())<=512 and not v.upper().startswith(('SYNTHETIC','MOCK','FIXTURE'))

def _review_map(rows,values,key):
    # Each individual exact method/member/exclusion/fusion must carry an
    # independently reviewed source reference (not merely an asserted flag).
    if not isinstance(rows,list) or len(rows)!=len(values):return False
    expected={key(x):digest(asdict(x)) for x in values}
    seen=set()
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={'id','sha256','actual_review_reference'}
            or row['id'] in seen or expected.get(row['id'])!=row['sha256'] or not _reference(row['actual_review_reference'])):return False
        seen.add(row['id'])
    return seen==set(expected)

def _parse_review(c):
    raw=c.independent_review_bytes;u=c.universe;r=u.root
    if type(raw)is not bytes or not 0<len(raw)<=8*1024*1024 or sha256(raw).hexdigest()!=c.independently_registered_review_sha256:
        raise ValueError('V2_INDEPENDENT_REVIEW_NOT_EXTERNALLY_PINNED')
    x=json.loads(raw,object_pairs_hook=_unique)
    needed={'schema','universe_digest','registry_scope','source_snapshot_id','registry_member_binding_sha256','reviewed_at',
            'actual_clock_reference','chronology','methods','members','exclusions','fusions',
            'higher_retracement','higher_structure_verified','higher_context_reference'}
    if c.native_calendar is not None:
        from src.production.structure.formal_native_fx_calendar import NativeFXCalendarEvidence
        if type(c.native_calendar)is not NativeFXCalendarEvidence or x.get('native_calendar_sha256')!=c.native_calendar.independently_registered_sha256:
            raise ValueError('V2_NATIVE_CALENDAR_REVIEW_PIN_MISMATCH')
        needed.add('native_calendar_sha256')
    if (set(x)!=needed or x['schema']!='GDT_V2_INDEPENDENT_FORMAL_REVIEW_V1' or x['universe_digest']!=u.proof_digest
        or x['registry_scope']!=c.registry_scope or x['source_snapshot_id']!=(c.source_snapshot_id or r.snapshot_id) or not isinstance(x['source_snapshot_id'],str) or not x['source_snapshot_id'] or _time(x['reviewed_at'])!=_time(r.actual_verified_at)
        or not _reference(x['actual_clock_reference'])):raise ValueError('V2_INDEPENDENT_REVIEW_SCOPE_OR_CLOCK_INVALID')
    cs=x['chronology']
    if not isinstance(cs,dict) or set(cs)!=set(PERIODS):raise ValueError('V2_INDEPENDENT_CHRONOLOGY_MISSING')
    for p,row in cs.items():
        if (set(row)!={'prefix_sha256','availability_sha256','actual_publication_revision_reference'}
            or row['prefix_sha256']!=dict(r.prefix_digests)[p] or row['availability_sha256']!=dict(r.availability_digests)[p]
            or not _reference(row['actual_publication_revision_reference'])):raise ValueError('V2_INDEPENDENT_CHRONOLOGY_UNBOUND')
    if not all((_review_map(x['methods'],u.methods,lambda v:v.period+'/'+v.method),
                _review_map(x['members'],u.members,lambda v:v.stable_id),
                _review_map(x['exclusions'],u.exclusions,lambda v:v.raw_id),
                _review_map(x['fusions'],u.fusions,lambda v:v.fused_id))):
        raise ValueError('V2_INDEPENDENT_EXACT_ROLE_VERSION_OR_METHOD_REVIEW_MISSING')
    h=x['higher_retracement'];v=x['higher_structure_verified']
    if h is None:
        if v is not None or x['higher_context_reference'] is not None:raise ValueError('V2_INDEPENDENT_HIGHER_CONTEXT_MISMATCH')
    elif not (type(h) in (int,float) and math.isfinite(h) and h>=0 and v is True and _reference(x['higher_context_reference'])):
        raise ValueError('V2_INDEPENDENT_HIGHER_CONTEXT_MISMATCH')
    return x

def verify_actual_clock(c,frames,*,snapshot_id,instrument_id,timeframe,market_as_of,latest_decision_at):
    """Return exact verified V2 snapshot or None, never create a review pin."""
    from src.production.structure.registry import ZoneRegistry
    from src.production.structure.formal_obstacle_v2_registry import read_actual_v2_registry
    from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest,_approved_current_source
    from src.production.structure.formal_replay import _availability_digests
    from src.production.structure import build_market_snapshot
    from .pa_adapter import historical_prefix_digests
    from src.production.data.pipeline import load_config
    try:
        if type(c)is not V2SnapshotClockEvidence or type(c.registry)is not ZoneRegistry or type(c.universe)is not Universe:return None
        u=c.universe;r=u.root
        if r.lane!='ACTUAL_REVIEW_ONLY' or not verify(u)[0]:return None
        market=_time(market_as_of);actual=_time(c.decision_at);deadline=_time(r.decision_at)
        if (r.snapshot_id,r.instrument_id,r.execution_timeframe,_time(r.market_as_of))!=(snapshot_id,instrument_id,timeframe,market):return None
        if not market<=deadline<=_time(r.actual_verified_at)<=_time(r.registry_known_at)<=actual<=_time(latest_decision_at)<=pd.Timestamp.now(tz='UTC'):return None
        x=_parse_review(c)
        if set(frames)!=set(PERIODS):return None
        used={k:f.loc[f.index<=market] for k,f in frames.items()}
        if historical_prefix_digests(used,market)!=dict(r.prefix_digests) or _availability_digests(used,market,deadline)!=dict(r.availability_digests):return None
        reviewed=read_actual_v2_registry(u,db_path=c.db_path,registry=c.registry,registry_scope=c.registry_scope,source_snapshot_id=x['source_snapshot_id'],**({} if c.native_calendar is None else {'native_calendar':c.native_calendar}))
        if not all(reviewed.get(k)is True for k in ('source_verified','prefix_verified','candidate_registry_verified',
             'independent_methods_recomputed','typed_raw_identity_verified','typed_roles_reconciled')):return None
        if reviewed.get('registry_member_binding_sha256')!=x['registry_member_binding_sha256']:return None
        # The pinned independent artifact covers actual role/version evidence
        # which the candidate registry cannot independently assert. Source is
        # read again to confirm the specific admitted native price prefix.
        q=ActualAttentionRequest(c.db_path,x['source_snapshot_id'],r.instrument_id,r.execution_timeframe,market,deadline)
        approved,_,_=_approved_current_source(q,market,deadline,lambda *a,**k:None,**({} if c.native_calendar is None else {'native_calendar':c.native_calendar}))
        if historical_prefix_digests(approved,market)!=dict(r.prefix_digests):return None
        asset=next(a for a in load_config()[0]['instruments'] if a['instrument_id']==instrument_id)
        d=build_market_snapshot(approved,market,asset_class=asset['asset_class'],data_qualified=True,execution_tf=timeframe)
        directions={k:d['periods'][k]['direction'] for k in PERIODS}
        mm={m.stable_id:m for m in u.members}
        zones=[]
        for m in u.members:
            # Origin linkage must refer to a qualifying independently reviewed
            # higher-period member with same role; adjunct alone cannot be A
            # unless specifically admitted §13.2 two-test evidence.
            if m.method=='fibonacci' or (m.method=='impulse_origin' and m.impulse_origin is None):continue
            p=mm.get(m.parent_id);parent_stars=None
            if m.parent_id is not None:
                if p is None or p.period not in ('MN','W1') or p.role!=m.role or p.stars is None or p.stars<3.5:return None
                if min(p.bounds[1],m.bounds[1])<=max(p.bounds[0],m.bounds[0]):return None
                parent_stars=p.stars
            confirmed=m.conversion.retest_at if m.conversion is not None else m.confirmed_at
            created=m.conversion.retest_at if m.conversion is not None else m.created_at
            evidence=('role_conversion',m.method) if m.conversion is not None else (m.method,)
            zones.append(V2Zone(m.stable_id,m.version,m.period,m.role,*m.bounds,m.stars,True,created,confirmed,m.parent_id,parent_stars,evidence))
        obs=tuple(ObstacleEvidence(i,*b,role,confirmed,created,True,True,s,'support_resistance'if k=='horizontal'else k)
                  for i,b,role,s,k,confirmed,created in _rows(u))
        return V2VerifiedSnapshot(u,c.independently_registered_review_sha256,tuple(zones),obs,directions,x['higher_retracement'],x['higher_structure_verified'])
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,StopIteration,OSError,sqlite3.Error):
        return None
