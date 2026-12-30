"""Construct V2 candidate input evidence from independent recomputation.

Candidate registry versions are NOT raw formal role versions.  Reconstructing
a market prefix today is NOT an independent historical observation.  This
module produces typed, partial inputs without issuing a Universe or authority.
"""
from dataclasses import asdict, dataclass
import sqlite3
import pandas as pd
from .formal_obstacle_v2 import (Root, Universe, MethodEvidence, Exclusion,
    PERIODS, METHODS, digest, verify, _time, inspect_independent_audits)
from .formal_obstacle_v2_source import (ActualAttentionRequest, Blocked,
    _approved_current_source, _utc_nested_prefix_receipt)
from .registry import ZoneRegistry, candidate_prefix_commitment
from .automatic import calculate_automatic_structure
from .reviewer import review_automatic_structure, digest as review_digest
from .full_fusion_audit import audit_full_fused_candidate_roles, _hash
from .formal_obstacle_v2_registry import _member_map
from .formal_replay import _availability_digests
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.__main__ import rule_hash


@dataclass(frozen=True)
class RawRoleDraft:
    stable_id: str
    period: str
    method: str
    raw_digest: str
    disposition: str
    proof_digest: str
    bounds: tuple | None
    current_role: str | None
    raw_created_at: str
    raw_confirmed_at: str
    source_available_by: str
    reaction_ids: tuple
    stars: float | None
    candidate_registry_id: str | None
    candidate_registry_version: int | None
    dynamic_review_digest: str | None
    conversion_review_digest: str | None
    impulse_review_digest: str | None
    raw_formal_version: int | None = None
    historical_role_known_at: str | None = None
    auxiliary_witness: dict | None = None


@dataclass(frozen=True)
class FusionDraft:
    fused_id: str
    member_ids: tuple
    bounds: tuple
    role: str
    boundary_review_digest: str
    ledger: tuple | None
    stars: float | None
    parent_candidate_id: str | None
    parent_link_verified: bool
    all_members_verified: bool
    candidate_registry_id: str | None
    candidate_registry_version: int | None


@dataclass(frozen=True)
class V2CandidateInputs:
    lane: str
    status: str
    reason: str
    root_fields: dict
    methods: tuple
    exclusions: tuple
    raw_roles: tuple
    fusions: tuple
    universe: Universe | None = None
    formal_obstacle_set_verified: bool = False
    formal_trade_eligible: bool | None = None
    formal_net_RR: float | None = None

    @property
    def proof_digest(self):
        return digest(asdict(self))


def _empty(lane,reason):
    return V2CandidateInputs(lane,"UNKNOWN",reason,{},(),(),(),())


def _singleton_stars(row):
    # A merged rating cannot be assigned to constituent raw positions.
    if (len(row['constituents']) == 1 and row['all_actual_members_verified'] is True
            and row['local_rating_exact'] is True and row['parent_rating_exact'] is True
            and row['local_ledger_verified'] is True):
        value=row.get('independently_calculated_rating')
        if type(value) in (int,float) and 0 <= value <= 5:
            return value
    return None


def _construct(detected,review,full,records,*,lane,root_fields,frames=None):
    inv=inspect_independent_audits(review,full)
    keys={(p,m) for p in PERIODS for m in METHODS}
    if len(inv.get('inventory',()))!=28 or len(review.method_results)!=28:
        raise ValueError('INDEPENDENT_AUDITS_UNBOUND')
    rows={r[:2]:r for r in review.method_results}
    if set(rows)!=keys:raise ValueError('METHOD_KEYS_INVALID')
    raw={}
    for p,m in sorted(keys):
        for z in detected['raw_method_evidence'][p][m]:
            if z.zone_id in raw:raise ValueError('DUPLICATE_RAW_ID')
            raw[z.zone_id]=(p,m,z)
    receipts={}
    for a in review.candidate_receipts:
        ident=a['zone_id']
        if ident in receipts or ident not in raw:raise ValueError('RAW_RECEIPT_ID_MISMATCH')
        p,m,z=raw[ident]
        if ((p,m)!=(a['timeframe'],a['method']) or a['raw_digest']!=review_digest(asdict(z))
                or tuple(a['geometry'])!=(z.zone_lower,z.zone_upper)):
            raise ValueError('RAW_RECEIPT_GEOMETRY_MISMATCH')
        receipts[ident]=a
    # Detector-only identities lack an independent receipt; never infer exclusion.
    excluded={x[:3] for x in review.verified_exclusions}
    roles=[];exclusions=[];drafts=[];members={}
    for fid,row in full['rows'].items():
        ids=tuple(row['constituents'])
        if len(set(ids))!=len(ids) or not set(ids)<=set(raw):raise ValueError('FUSION_RAW_MEMBERS_MISMATCH')
        for ident in ids:
            if ident in members:raise ValueError('RAW_REUSED_ACROSS_FUSIONS')
            members[ident]=fid
        events=tuple(e[0] for e in row.get('full_event_ledger',()))
        ledger=(events if row['local_ledger_verified'] is True and len(set(events))==len(events) else None)
        record=records.get(fid,{})
        drafts.append(FusionDraft(fid,ids,tuple(row['bounds']),row['kind'],_hash(row),ledger,
            _singleton_stars(row),row.get('actual_parent_id'),row['parent_link_exact'] is True,
            row['all_actual_members_verified'] is True,record.get('zone_id'),record.get('zone_version')))
    for ident,(p,m,z) in sorted(raw.items()):
        a=receipts.get(ident)
        if a is None:
            roles.append(RawRoleDraft(ident,p,m,review_digest(asdict(z)),'UNKNOWN_MISSING_INDEPENDENT_RECEIPT',
                '',None,None,str(z.created_at),str(z.confirmed_at),'',(),None,None,None,None,None,None))
            continue
        disposition=a['disposition']
        if disposition=='EXCLUDED_THIS_CUTOFF' and (p,m,ident) in excluded and rows[p,m][-1] is True:
            exclusions.append(Exclusion(ident,p,m,a['basis'],_hash(a)))
            continue
        verified=((p,m,ident) in {r[:3] for r in (*review.verified_horizontal_obstacles,
            *review.verified_auxiliary_obstacles,*review.verified_converted_obstacles)} and
            disposition in {'VERIFIED_HORIZONTAL','VERIFIED_AUXILIARY','VERIFIED_CONVERTED'})
        fid=members.get(ident);fr=full['rows'].get(fid,{})
        record=records.get(fid,{})
        from .formal_raw_role_auxiliary import auxiliary_witness
        witness=auxiliary_witness(a,z,review,frames)
        roles.append(RawRoleDraft(ident,p,m,a['raw_digest'],disposition if verified else 'UNKNOWN',
            _hash(a),tuple(a['geometry']) if verified else None,a['current_role'] if verified else None,
            str(z.created_at),a['raw_confirmed_at'],a['known_at'],tuple(a['reaction_event_ids']) if verified else (),
            _singleton_stars(fr) if fr and verified else None,record.get('zone_id'),record.get('zone_version'),
            _hash(a['dynamic_role_audit']) if a.get('dynamic_role_audit') else None,
            _hash(a['role_path']) if verified and disposition=='VERIFIED_CONVERTED' else None,
            _hash(a['impulse_completion']) if a.get('impulse_completion') else None,auxiliary_witness=witness))
    by_ex={e.raw_id:e for e in exclusions};methods=[]
    for p,m in sorted(keys):
        ids=tuple(sorted(i for i,(p1,m1,z) in raw.items() if (p,m)==(p1,m1)))
        ei=tuple(i for i in ids if i in by_ex)
        row=rows[p,m]
        complete_geometry=(row[-1] is True and row[3]==row[4]==len(ids) and all(i in receipts for i in ids))
        empty=(complete_geometry and not ids and row[2]=='GEOMETRY_MATCH' and row[-2]=='AUDITED_EMPTY_RAW_GEOMETRY')
        # Actual Member and Fusion objects require historical raw version,
        # independent historical clock, role-specific exact proof and lineage.
        # Candidate fused registry cannot substitute. Only exact exclusions
        # are typed and consumed here. Unknowns remain explicit.
        disposition=('AUDITED_EMPTY' if empty else 'COMPLETE_VERIFIED_SET'
                     if complete_geometry and ids and set(ei)==set(ids) and row[-2]=='ROLE_EXCLUSIONS_RESOLVED'
                     else 'UNRESOLVED')
        methods.append(MethodEvidence(p,m,digest(sorted(ids)),digest([asdict(by_ex[i])for i in ei]),
            _hash([row]),disposition,ids,(),ei))
    root_fields={**root_fields,'audit_digest':digest([review.proof_digest,full['proof_sha256']]),
                 'raw_geometry_complete':review.raw_geometry_complete,'actual_verified_at':None}
    return V2CandidateInputs(lane,'PARTIAL_REVIEWED_INPUTS',
        'RAW_FORMAL_ROLE_VERSION_AND_INDEPENDENT_HISTORICAL_CLOCK_REQUIRED',
        root_fields,tuple(methods),tuple(exclusions),tuple(roles),tuple(drafts))


def produce_actual_v2_role_inputs(request,*,registry,registry_scope,logical_snapshot_id,registry_known_at,native_calendar=None):
    """Read actual owner-held approved source and candidate registry; no writes."""
    lane='ACTUAL_REVIEW_ONLY'
    try:
        if type(request)is not ActualAttentionRequest or type(registry)is not ZoneRegistry or not registry_scope or not logical_snapshot_id:
            return _empty(lane,'APPROVED_ACTUAL_SOURCE_AND_REGISTRY_REQUIRED')
        market,decision,known=map(_time,(request.market_as_of,request.decision_at,registry_known_at))
        if not market<=decision<=known<=pd.Timestamp.now(tz='UTC') or request.execution_tf not in {'D1','H4'}:
            return _empty(lane,'ACTUAL_CLOCK_OR_PERIOD_MISMATCH')
        frames,source,_=_approved_current_source(request,market,decision,lambda *a,**k:None,
                  **({} if native_calendar is None else {'native_calendar':native_calendar}))
        if set(frames)!=set(PERIODS) or market not in frames[request.execution_tf].index:
            return _empty(lane,'ACTUAL_EXACT_FOUR_PERIOD_ROOT_REQUIRED')
        if native_calendar is None and _utc_nested_prefix_receipt(frames,market,decision,request.instrument_id,source)['verified'] is not True:
            return _empty(lane,'ACTUAL_EXACT_SOURCE_NESTING_REQUIRED')
        batch=registry.as_of(registry_scope,known)
        if not batch or _time(batch['known_at'])!=known or batch.get('formal_eligible') is not False or batch.get('status')!='CANDIDATE_ONLY':
            return _empty(lane,'ACTUAL_EXACT_CANDIDATE_BATCH_NOT_FOUND')
        expected=candidate_prefix_commitment(frames,market,known,request.execution_tf,
                                             snapshot_id=logical_snapshot_id,event_frame=frames['H4'])
        if expected!=batch.get('prefix_commitment'):
            return _empty(lane,'ACTUAL_REGISTRY_PREFIX_MISMATCH')
        detector=calculate_automatic_structure(frames,market,execution_tf=request.execution_tf,event_frame=frames['H4'],include_raw_evidence=True)
        review=review_automatic_structure(frames,market,instrument_id=request.instrument_id,event_frame=frames['H4'],detected=detector,availability_cutoff=decision)
        full=audit_full_fused_candidate_roles(frames,frames['H4'],market,detector,instrument_id=request.instrument_id,availability_cutoff=decision)
        records=_member_map(full,batch,registry,registry_scope,known)
        return _construct(detector,review,full,records,lane=lane,root_fields={
            'snapshot_id':logical_snapshot_id,'source_snapshot_id':request.snapshot_id,'source_id':source,'instrument_id':request.instrument_id,
            'execution_timeframe':request.execution_tf,'market_as_of':str(market),'decision_at':str(decision),
            'registry_known_at':str(known),'registry_batch_id':batch['batch_id'],'rules_hash':rule_hash(),
            'prefix_digests':historical_prefix_digests(frames,market),'availability_digests':_availability_digests(frames,market,decision)},frames=frames)
    except Blocked as ex:return _empty(lane,str(ex).split(':',1)[0])
    except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError,sqlite3.Error,OSError) as ex:
        return _empty(lane,'ACTUAL_V2_INPUT_UNVERIFIED:'+type(ex).__name__)


def synthetic_typed_completion(root,methods,members,exclusions,fusions):
    """Protocol-only positive control. Cannot issue ACTUAL_REVIEW_ONLY Universe."""
    if type(root)is not Root or root.lane!='SYNTHETIC_ONLY':
        raise ValueError('SYNTHETIC_ROOT_ONLY')
    mm={x.stable_id:x for x in members};ee={x.raw_id:x for x in exclusions}
    rows=[]
    for row in methods:
        mi=tuple(sorted(i for i in row.raw_ids if i in mm));ei=tuple(sorted(i for i in row.raw_ids if i in ee))
        rows.append(MethodEvidence(row.period,row.method,row.raw_set_digest,
           digest([asdict(mm[i])for i in mi]+[asdict(ee[i])for i in ei]),row.review_reference,
           row.disposition,tuple(row.raw_ids),mi,ei))
    u=Universe(root,tuple(rows),tuple(members),tuple(exclusions),tuple(fusions))
    valid,reason=verify(u)
    if not valid:raise ValueError(reason)
    return u
