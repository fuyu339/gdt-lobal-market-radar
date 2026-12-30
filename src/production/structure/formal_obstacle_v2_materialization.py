"""Assemble a complete typed V2 Universe from exact independent evidence.

Actual callers cannot supply a hand-made Universe or self-pin an approval.
The existing private trust.json independently pins a role-completion input and
the original V2 independent full-review artifact. The ordinary actual source,
registry and clock verifiers remain mandatory; this module issues no authority.
"""
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import sqlite3
from .formal_obstacle_v2 import (Root,Universe,Member,Fusion,MethodEvidence,
    PERIODS,METHODS,digest,verify,_time)
from .formal_obstacle_v2_producer import V2CandidateInputs,produce_actual_v2_role_inputs
from .formal_obstacle_v2_source import _approved_current_source,Blocked
from .formal_raw_role_state import read_raw_role_observation
from src.production.integration import formal_v2_transport as t
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence,verify_actual_clock,_parse_review

SCHEMA='GDT_V2_MEMBER_FUSION_COMPLETION_V1'

def _need(ok,reason):
    if not ok:raise ValueError(reason)
def _fields(root):
    result={k:v for k,v in root.items()if k in {'snapshot_id','instrument_id','execution_timeframe','market_as_of','decision_at','registry_known_at','registry_batch_id','rules_hash','prefix_digests','availability_digests','audit_digest'}}
    result['prefix_digests']=tuple(sorted(dict(result['prefix_digests']).items()))
    result['availability_digests']=tuple(sorted(dict(result['availability_digests']).items()))
    return result

def _match_member(m,d):
    _need(type(m)is Member and (m.stable_id,m.period,m.method,m.role)==(d.stable_id,d.period,d.method,d.current_role)
        and d.disposition in {'VERIFIED_HORIZONTAL','VERIFIED_AUXILIARY','VERIFIED_CONVERTED'}
        and m.bounds==d.bounds and m.role_proof_digest==d.proof_digest and tuple(m.reaction_ids)==tuple(d.reaction_ids)
        and _time(m.confirmed_at)==_time(d.raw_confirmed_at) and _time(m.created_at)==_time(d.raw_created_at)
        and _time(m.known_at)<=_time(d.source_available_by),
        'V2_COMPLETION_MEMBER_OR_ORIGINAL_ROLE_MISMATCH')
    if d.stars is not None:_need(m.stars==d.stars,'V2_COMPLETION_RAW_STAR_MISMATCH')
    if d.disposition=='VERIFIED_CONVERTED':
        w=d.auxiliary_witness or {};ret=w.get('retest');c=m.conversion
        _need(w.get('kind')=='INDEPENDENT_CONVERSION_RETEST_ONLY' and c is not None and ret is not None
            and c.original_role==w['original_role'] and c.retest_event_id==ret[1]
            and c.independent_role_audit_digest==ret[2] and tuple(ret[0])==m.reaction_ids,
            'V2_COMPLETION_INDEPENDENT_CONVERSION_UNPROVED')
    else:_need(m.conversion is None,'V2_COMPLETION_UNEXPECTED_CONVERSION')
    if d.method in ('trendline','channel'):
        from .formal_raw_role_auxiliary import dynamic_model_for_draft
        model=dynamic_model_for_draft(d);w=d.auxiliary_witness or {};p=m.dynamic
        _need(model is not None and p is not None and p.recognition==w['dynamic_audit']['recognition']
              and p.projected_idx==w['projected_idx'] and _time(p.projected_at)==_time(w['projected_at']),
              'V2_COMPLETION_DYNAMIC_NATIVE_MODEL_UNPROVED')
    else:_need(m.dynamic is None,'V2_COMPLETION_UNEXPECTED_DYNAMIC_MODEL')
    # An impulse completion-only draft cannot claim §13.2 origin without
    # independently verified actual position role. The current producer
    # does not establish that role, so never infer it from the payload.
    if m.method=='impulse_origin' and m.impulse_origin is not None:
        _need(d.disposition=='VERIFIED_AUXILIARY' and (d.auxiliary_witness or {}).get('independent_position_role_verified') is True,
              'V2_COMPLETION_IMPULSE_POSITION_ROLE_UNPROVED')

def _match_fusion(f,d):
    _need(type(f)is Fusion and d.all_members_verified is True and d.parent_link_verified is True
          and f.fused_id==d.fused_id and len(set(f.member_ids))==len(f.member_ids)
          and set(f.member_ids)==set(d.member_ids) and f.bounds==d.bounds and f.role==d.role
          and f.boundary_proof_digest==d.boundary_review_digest and d.ledger is not None
          and len(set(f.ledger))==len(f.ledger) and set(f.ledger)==set(d.ledger),
          'V2_COMPLETION_FUSION_ORIGINAL_MEMBERSHIP_UNPROVED')
    if d.stars is not None:_need(f.stars==d.stars,'V2_COMPLETION_FUSION_STAR_MISMATCH')

def _assemble(inputs,root,members,fusions):
    """Deterministic mathematics only, independent of actual admission."""
    _need(type(inputs)is V2CandidateInputs and inputs.status=='PARTIAL_REVIEWED_INPUTS'
          and inputs.universe is None and inputs.formal_obstacle_set_verified is False
          and type(root)is Root and root.lane==inputs.lane
          and inputs.root_fields.get('raw_geometry_complete') is True
          and _fields(inputs.root_fields)==_fields(asdict(root)),'V2_COMPLETION_ORIGINAL_DRAFT_SCOPE_MISMATCH')
    members=tuple(sorted(members,key=lambda x:x.stable_id));fusions=tuple(sorted(fusions,key=lambda x:x.fused_id))
    mm={m.stable_id:m for m in members};dd={d.stable_id:d for d in inputs.raw_roles}
    ee={e.raw_id:e for e in inputs.exclusions};fd={d.fused_id:d for d in inputs.fusions if len(d.member_ids)>1}
    _need(len(mm)==len(members)==len(dd)==len(inputs.raw_roles) and set(mm)==set(dd)
          and len(ee)==len(inputs.exclusions) and not set(mm)&set(ee),'V2_COMPLETION_RAW_PARTITION_INCOMPLETE')
    _need(len(fd)==len(fusions) and set(fd)=={f.fused_id for f in fusions},'V2_COMPLETION_FUSION_INVENTORY_INCOMPLETE')
    for m in members:_match_member(m,dd[m.stable_id])
    for f in fusions:_match_fusion(f,fd[f.fused_id])
    _need(len(inputs.methods)==28 and {(x.period,x.method)for x in inputs.methods}=={(p,m)for p in PERIODS for m in METHODS},
          'V2_COMPLETION_METHOD_INVENTORY_INCOMPLETE')
    rows=[];used=set()
    for x in sorted(inputs.methods,key=lambda x:(x.period,x.method)):
        raw=set(x.raw_ids);_need(len(raw)==len(x.raw_ids) and x.raw_set_digest==digest(sorted(raw)) and not raw&used,
                                'V2_COMPLETION_RAW_SET_INTEGRITY')
        mi=tuple(sorted(raw&set(mm)));ei=tuple(sorted(raw&set(ee)))
        _need(raw==set(mi)|set(ei) and tuple(sorted(x.exclusion_ids))==ei and not x.member_ids
              and (raw or x.disposition=='AUDITED_EMPTY'),'V2_COMPLETION_METHOD_PARTITION_INCOMPLETE')
        rows.append(MethodEvidence(x.period,x.method,x.raw_set_digest,
                    digest([asdict(mm[i])for i in mi]+[asdict(ee[i])for i in ei]),x.review_reference,
                    'COMPLETE_VERIFIED_SET' if raw else 'AUDITED_EMPTY',tuple(sorted(raw)),mi,ei))
        used|=raw
    _need(used==set(mm)|set(ee),'V2_COMPLETION_UNACCOUNTED_RAW_ID')
    u=Universe(root,tuple(rows),members,tuple(sorted(inputs.exclusions,key=lambda e:e.raw_id)),fusions)
    valid,reason=verify(u);_need(valid,reason)
    return u

def synthetic_materialize(inputs,root,members=(),fusions=()):
    """Synthetic protocol control, never creates an actual clock."""
    _need(type(root)is Root and root.lane=='SYNTHETIC_ONLY','V2_COMPLETION_SYNTHETIC_ONLY')
    return _assemble(inputs,root,members,fusions)

def _member(x):
    from .formal_obstacle_v2 import DynamicProjection,RoleConversionEvidence,ImpulseOriginEvidence
    def dynamic(y):
        # The original independent role audit stores tuple rows; JSON emits
        # arrays without changing canonical SHA. Restore the exact typed rows
        # so existing independent readback equality is meaningful.
        y=dict(y);rec=y.get('recognition')
        if type(rec)is dict:
            rec=dict(rec)
            for key in ('anchor_time_price_confirmations','causal_reactions_at_own_availability'):
                if key in rec:rec[key]=t._tuple(rec[key])
            y['recognition']=rec
        return t.typed(DynamicProjection,y,tuples=('anchors','projected_bounds'))
    return t.typed(Member,x,tuples=('bounds','reaction_ids'),nested={
        'dynamic':dynamic,
        'conversion':lambda y:t.typed(RoleConversionEvidence,y),
        'impulse_origin':lambda y:t.typed(ImpulseOriginEvidence,y,tuples=('two_test_ids',))})

def _read_completion(root,packet_name):
    root=t.private_dir(Path(root))
    _need(t.NAME.fullmatch(packet_name) and packet_name!='trust.json','V2_COMPLETION_PACKET_NAME')
    trust=t._json(t._read(root,'trust.json',t.MAX_REVIEW),t.MAX_REVIEW)
    t.shape(trust,('schema','requests'))
    _need(trust['schema']==t.TRUST_SCHEMA,'V2_COMPLETION_OWNER_TRUST_SCHEMA')
    pin=trust['requests'].get(packet_name)
    _need(type(pin)is dict and set(pin)=={'packet_sha256','reviews'} and type(pin['reviews'])is dict
          and set(pin['reviews'])=={'completion'},'V2_COMPLETION_NOT_OWNER_REGISTERED')
    raw=t._read(root,packet_name,t.MAX_PACKET)
    _need(t.SHA.fullmatch(pin['packet_sha256']) and sha256(raw).hexdigest()==pin['packet_sha256'],'V2_COMPLETION_INPUT_NOT_PINNED')
    x=t._json(raw);t.shape(x,('schema','members','fusions','review_file','raw_observation_refs'))
    _need(x['schema']==SCHEMA and type(x['raw_observation_refs'])is dict and t.NAME.fullmatch(x['review_file'])
          and x['review_file'] not in ('trust.json',packet_name),'V2_COMPLETION_PAYLOAD_SHAPE')
    rp=pin['reviews']['completion'];review=t._read(root,x['review_file'],t.MAX_REVIEW)
    _need(t.SHA.fullmatch(rp) and sha256(review).hexdigest()==rp,'V2_COMPLETION_REVIEW_NOT_PINNED')
    return t.seq(_member)(x['members']),t.seq(lambda y:t.typed(Fusion,y,tuples=('member_ids','bounds','ledger')))(x['fusions']),x['raw_observation_refs'],review,rp

def _check_observations(path,refs,members):
    """Optional exact local origins are evidence, never approval or backfill."""
    if not refs:return
    _need(path is not None and set(refs)<={m.stable_id for m in members},'V2_COMPLETION_LOCAL_OBSERVATION_SCOPE')
    for m in members:
        if m.stable_id not in refs:continue
        ref=refs[m.stable_id]
        _need(type(ref)is str and t.SHA.fullmatch(ref),'V2_COMPLETION_LOCAL_OBSERVATION_REF')
        got=read_raw_role_observation(path,ref,m.stable_id,known_by=m.known_at)
        raw=got.get('reviewed_raw')or{}
        _need(got.get('status')=='LOCAL_RAW_ROLE_OBSERVATION_RECONCILED' and got.get('lane')=='ACTUAL_REVIEW_ONLY'
              and got['version']==m.version and _time(got['observed_at'])<=_time(m.known_at)
              and raw.get('proof_digest')==m.role_proof_digest and tuple(raw.get('bounds')or())==m.bounds
              and raw.get('current_role')==m.role and tuple(raw.get('reaction_ids')or())==m.reaction_ids,
              'V2_COMPLETION_LOCAL_RAW_ROLE_OR_CLOCK_UNPROVED')

def materialize_actual_v2_clock(directory,packet_name,request,*,registry,registry_scope,logical_snapshot_id,
                               registry_known_at,native_calendar=None,raw_state_db=None):
    """Return an existing independently admitted typed clock, or explicit UNKNOWN."""
    result={'status':'UNKNOWN','actual_source_verified':False,'formal_obstacle_set_verified':False,
            'formal_trade_eligible':None,'formal_net_RR':None,'M5':'LOCKED','clock':None,'snapshot':None}
    try:
        members,fusions,refs,review,rp=_read_completion(directory,packet_name)
        draft=produce_actual_v2_role_inputs(request,registry=registry,registry_scope=registry_scope,
            logical_snapshot_id=logical_snapshot_id,registry_known_at=registry_known_at,native_calendar=native_calendar)
        if draft.status!='PARTIAL_REVIEWED_INPUTS':return {**result,'reason':draft.reason}
        x=t._json(review,t.MAX_REVIEW)
        _need(x.get('schema')=='GDT_V2_INDEPENDENT_FORMAL_REVIEW_V1','V2_COMPLETION_ORIGINAL_REVIEW_REQUIRED')
        # Reviewer-supplied actual clock bytes already independently pinned,
        # never current clock copied into a historical source deadline.
        r=Root(**_fields(draft.root_fields),actual_verified_at=x['reviewed_at'],lane='ACTUAL_REVIEW_ONLY')
        u=_assemble(draft,r,members,fusions)
        _check_observations(raw_state_db,refs,members)
        clock=V2SnapshotClockEvidence(u,request.db_path,registry,registry_scope,registry_known_at,review,rp,
                                      request.snapshot_id,native_calendar)
        _parse_review(clock)
        frames,_,_=_approved_current_source(request,_time(request.market_as_of),_time(request.decision_at),
                          lambda *a,**k:None,**({} if native_calendar is None else {'native_calendar':native_calendar}))
        snap=verify_actual_clock(clock,frames,snapshot_id=r.snapshot_id,instrument_id=r.instrument_id,
                    timeframe=r.execution_timeframe,market_as_of=r.market_as_of,latest_decision_at=registry_known_at)
        if snap is None:return {**result,'reason':'V2_COMPLETION_ACTUAL_SOURCE_REGISTRY_CLOCK_UNVERIFIED'}
        return {**result,'status':'ACTUAL_V2_CLOCK_INDEPENDENTLY_VERIFIED','actual_source_verified':True,
                'formal_obstacle_set_verified':True,'clock':clock,'snapshot':snap,'universe_sha256':u.proof_digest}
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError,OSError,sqlite3.Error,Blocked) as ex:
        return {**result,'reason':'V2_COMPLETION_UNVERIFIED:'+type(ex).__name__}

# Reference is scope metadata only. The actual owner trust and full independent
# review remain separate private objects.
REFERENCE_SCHEMA='GDT_V2_MATERIALIZATION_REFERENCE_V1'
from dataclasses import dataclass
import pandas as pd

@dataclass(frozen=True)
class V2CompletionReference:
    completion_file:str
    instrument_id:str
    execution_timeframe:str
    logical_snapshot_id:str
    source_snapshot_id:str
    market_as_of:str
    decision_at:str
    registry_known_at:str
    registry_scope:str

def parse_completion_reference(value):
    if not isinstance(value,dict) or value.get('schema')!=REFERENCE_SCHEMA:return None
    keys={'schema',*V2CompletionReference.__dataclass_fields__}
    t.shape(value,keys)
    x=V2CompletionReference(**{k:v for k,v in value.items()if k!='schema'})
    _need(all(type(v)is str and bool(v.strip()) for v in asdict(x).values()) and
          t.NAME.fullmatch(x.completion_file) and x.completion_file.startswith('request-')
          and x.execution_timeframe in {'D1','H4'} and
          _time(x.market_as_of)<=_time(x.decision_at)<=_time(x.registry_known_at)<=pd.Timestamp.now(tz='UTC'),
          'V2_COMPLETION_REFERENCE_INVALID')
    return x

def resolve_actual_completion(directory,ref,*,db_path,registry,native_calendar,latest_decision_at,
                              expected_asset=None,expected_timeframe=None,expected_source_snapshot=None,
                              expected_registry_scope=None,expected_market_as_of=None,
                              expected_review_bytes=None,expected_review_sha256=None,raw_state_db=None):
    """Strict actual reference resolver used by ordinary private consumers."""
    _need(type(ref)is V2CompletionReference and _time(ref.registry_known_at)<=_time(latest_decision_at)
          and (expected_asset is None or ref.instrument_id==expected_asset)
          and (expected_timeframe is None or ref.execution_timeframe==expected_timeframe)
          and (expected_source_snapshot is None or ref.source_snapshot_id==expected_source_snapshot)
          and (expected_registry_scope is None or ref.registry_scope==expected_registry_scope)
          and (expected_market_as_of is None or _time(ref.market_as_of)==_time(expected_market_as_of)),
          'V2_COMPLETION_REFERENCE_SCOPE_MISMATCH')
    from .formal_obstacle_v2_source import ActualAttentionRequest
    q=ActualAttentionRequest(db_path,ref.source_snapshot_id,ref.instrument_id,ref.execution_timeframe,
                             ref.market_as_of,ref.decision_at)
    result=materialize_actual_v2_clock(directory,ref.completion_file,q,registry=registry,registry_scope=ref.registry_scope,
             logical_snapshot_id=ref.logical_snapshot_id,registry_known_at=ref.registry_known_at,
             native_calendar=native_calendar,raw_state_db=raw_state_db)
    _need(result.get('status')=='ACTUAL_V2_CLOCK_INDEPENDENTLY_VERIFIED'
          and result.get('actual_source_verified') is True and result.get('formal_obstacle_set_verified') is True
          and type(result.get('clock'))is V2SnapshotClockEvidence,'V2_COMPLETION_ACTUAL_REFERENCE_UNVERIFIED')
    c=result['clock'];r=c.universe.root
    _need((r.instrument_id,r.execution_timeframe,r.snapshot_id,c.source_snapshot_id,c.registry_scope)==
           (ref.instrument_id,ref.execution_timeframe,ref.logical_snapshot_id,ref.source_snapshot_id,ref.registry_scope)
          and _time(r.market_as_of)==_time(ref.market_as_of) and _time(r.decision_at)==_time(ref.decision_at)
          and _time(r.registry_known_at)==_time(ref.registry_known_at)
          and (expected_review_bytes is None or c.independent_review_bytes==expected_review_bytes)
          and (expected_review_sha256 is None or c.independently_registered_review_sha256==expected_review_sha256),
          'V2_COMPLETION_RESOLVED_CLOCK_OR_REVIEW_PIN_MISMATCH')
    return c
